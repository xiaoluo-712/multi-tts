"""验证命令行选项、实际 WAV 内容和失败时的文件保护。"""

from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import audio
import local_voice
import tts


def wav_bytes(rate=16000):
    raw = io.BytesIO()
    with wave.open(raw, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", ""))
        wav.writeframes(b"\x09\x01" * 1600)
    return raw.getvalue()


class TestTTS(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.output = root / "旁白 1.wav"
        self.config = root / "设置.json"
        setting = patch.object(tts, "DEFAULT_CONFIG", self.config)
        setting.start()
        self.addCleanup(setting.stop)

    def test_sentence_split(self):
        source = "中文旁白。第二句！" + "长" * 301 + "末尾。"
        chunks = list(audio.split_text(source, 9))
        self.assertEqual(chunks[0], "中文旁白。第二句！")
        self.assertEqual("".join(chunks), source)
        self.assertTrue(all(0 < len(p) <= 9 for p in chunks))
        self.assertEqual(list(audio.split_text("你好！\n欢迎光临。", 6)), ["你好！", "欢迎光临。"])

    def test_punctuation_stays_with_spoken_text(self):
        for sentence, limit in (("这是一个测试。", 6), ("你好世界！”。", 4),
                                ("文" * 300 + "。", 300), ("Hello!", 5)):
            with self.subTest(sentence=sentence[:8]):
                parts = list(audio.split_text(sentence, limit))
                self.assertEqual("".join(parts), sentence)
                self.assertTrue(all(len(p) <= limit and any(c.isalnum() for c in p) for p in parts))
        self.assertEqual(list(audio.split_text("…？！", 2)), [])
        self.assertEqual(list(audio.split_text("好。", 1)), ["好"])

    def test_config_isolation_and_precedence(self):
        self.config.write_text(json.dumps({
            "provider": "dashscope", "dashscope": {"voice": "Cherry"},
            "local": {"voice": "一", "speed": 1.1},
            "sovits": {"server_ref_audio": "/mnt/file.wav"},
        }), encoding="utf-8-sig")
        settings = tts.read_config(tts.parse_args(["check", "--provider", "local", "--voice", "二"]))
        self.assertEqual(settings, {"provider": "local", "voice": "二", "speed": 1.1})
        settings = tts.read_config(tts.parse_args(["check", "--provider", "sovits", "--ref-audio", "new.wav"]))
        self.assertNotIn("server_ref_audio", settings)
        self.assertEqual(settings["ref_audio"], "new.wav")
        with self.assertRaises(ValueError):
            tts.read_config(tts.parse_args(["check", "--provider", "local", "--model", "kokoro"]))

    def test_existing_output_and_failed_replacement(self):
        self.output.write_bytes(b"original")
        with self.assertRaises(FileExistsError):
            audio.render(self.output, ["一"], lambda text: self.fail("不应发起请求"))
        for invalid in (b'{"error":1}', wav_bytes()[:-2], wav_bytes(22050)):
            with self.assertRaisesRegex(RuntimeError, "第 2 段"):
                audio.render(self.output, ["一", "二"], lambda text: wav_bytes() if text == "一" else invalid, True)
            self.assertEqual(self.output.read_bytes(), b"original")
            self.assertEqual(list(self.output.parent.iterdir()), [self.output])
        audio.render(self.output, ["一"], lambda text: wav_bytes(), True)
        self.assertEqual(self.output.read_bytes(), wav_bytes())

    def test_protect_reference_even_with_force(self):
        self.output.write_bytes(wav_bytes())
        args = tts.parse_args(["synth", "--provider", "sovits", "--text", "你好", "--force",
                               "--ref-audio", str(self.output), "--output", str(self.output)])
        with self.assertRaisesRegex(ValueError, "参考音频"):
            tts.run(args)

    def test_local_endpoint_validation(self):
        for endpoint in ("http://example.com", "http://localhost@remote", "http://127.0.0.1/control",
                         "http://localhost:8880/v1/audio/speech?token=test", "http://192.168.1.22"):
            with self.subTest(endpoint=endpoint), self.assertRaises(ValueError):
                local_voice.validate(dict(provider="local-api", endpoint=endpoint, model="m", voice="v"))

    def test_local_service_and_file_input(self):
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append((self.path, request))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(wav_bytes())

        server = HTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(server.shutdown)
        source = self.output.with_suffix(".txt")
        source.write_text("第一句。第二句。", encoding="utf-8-sig")
        self.config.write_text(json.dumps({
            "provider": "local-api",
            "local-api": {"endpoint": f"http://127.0.0.1:{server.server_port}/v1",
                          "model": "model", "voice": "example", "chunk_size": 5},
        }), encoding="utf-8")
        result = tts.run(tts.parse_args(["synth", "--input", str(source), "--output", str(self.output)]))
        self.assertEqual(requests, [("/v1/audio/speech", {
            "model": "model", "voice": "example", "input": text, "speed": 1.0,
            "response_format": "wav", "stream": False,
        }) for text in ("第一句。", "第二句。")])
        self.assertEqual(result["segments"], 2)
        self.assertEqual(result["seconds"], 0.2)
        with wave.open(str(self.output), "rb") as wav:
            self.assertEqual(wav.getnframes(), 3200)
            self.assertEqual(wav.readframes(3200), b"\x09\x01" * 3200)

    @unittest.skipUnless(sys.platform == "win32", "Windows 系统语音")
    def test_windows_voice(self):
        voices = local_voice.voices()
        if not voices:
            self.skipTest("未安装本机音色")
        args = tts.parse_args(["synth", "--text", "你好，Hello!", "--output", str(self.output)])
        self.assertEqual(tts.run(args)["provider"], "local")
        _, frames = audio.decode_pcm(self.output.read_bytes())
        self.assertTrue(any(frames))
