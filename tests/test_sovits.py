"""用本机临时 HTTP 服务验证 api_v2.py 协议，无需模型。"""

from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import sovits


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        data = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.calls.append((self.path, self.headers.get_content_type(), json.loads(data)))
        code, body = self.server.reply
        self.send_response(code)
        if code == 307:
            self.send_header("Location", "/control")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class TestSovits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setparams((1, 2, 32000, 0, "NONE", ""))
            wav.writeframes(b"\x01\x00" * 128)
        cls.wav = buf.getvalue()
        cls.server = HTTPServer(("127.0.0.1", 0), Handler)
        cls.addClassCleanup(cls.server.server_close)
        thread = threading.Thread(target=cls.server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        cls.addClassCleanup(cls.server.shutdown)
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"

    def setUp(self):
        self.server.calls = []
        self.server.reply = (200, self.wav)
        self.config = {"provider": "sovits", "endpoint": self.url, "server_ref_audio": "/app/ref.wav"}

    def test_local_request(self):
        with tempfile.TemporaryDirectory() as folder:
            ref = Path(folder, "参考 1.wav")
            ref.write_bytes(self.wav)
            config = {"endpoint": self.url.replace("127.0.0.1", "localhost") + "/tts",
                      "ref_audio": str(ref), "prompt_text": "参考原文", "prompt_lang": "zh",
                      "text_lang": "EN", "speed": 1.2, "timeout": 5}
            with patch.dict(os.environ, {"http_proxy": "http://127.0.0.1:1", "no_proxy": ""}):
                self.assertEqual(sovits.synthesize("Good morning!", config), self.wav)
        self.assertEqual(self.server.calls, [("/tts", "application/json", {
            "text": "Good morning!", "text_lang": "en", "prompt_text": "参考原文",
            "prompt_lang": "zh", "ref_audio_path": str(ref), "speed_factor": 1.2,
            "media_type": "wav", "streaming_mode": False,
        })])

    def test_server_path_and_defaults(self):
        sovits.validate({"server_ref_audio": "/app/ref.wav"})
        self.assertEqual(self.server.calls, [])
        self.assertEqual(sovits.synthesize("你好", self.config), self.wav)
        path, _, body = self.server.calls[0]
        self.assertEqual(path, "/tts")
        self.assertEqual(body["ref_audio_path"], "/app/ref.wav")
        self.assertEqual((body["text"], body["text_lang"], body["prompt_lang"]), ("你好", "zh", "zh"))

    def test_bad_endpoint(self):
        for url in ("http://192.168.1.1:9880", "http://example.org", "http://127.0.0.1@evil.org",
                    "http://user@localhost", "http://[::ffff:10.0.0.1]", "https://localhost",
                    self.url + "/control", self.url + "/tts?secret=1", self.url + ":80"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                sovits.validate({**self.config, "endpoint": url})

    def test_bad_config(self):
        for config in ({}, {"ref_audio": "relative.wav"}, {"server_ref_audio": "relative.wav"},
                       {"ref_audio": str(Path(__file__).with_suffix(".missing").resolve())},
                       {"ref_audio": r"\\host\share\file.wav"}, {**self.config, "speed": 0},
                       {**self.config, "timeout": float("nan")}, {**self.config, "text_lang": ""}):
            with self.subTest(config=config), self.assertRaises(ValueError):
                sovits.validate(config)

    def test_status_redirect_and_fake_audio(self):
        for status in (307, 400, 200):
            self.server.reply = (status, b'{"message":"private text"}')
            with self.subTest(status=status), self.assertRaises(RuntimeError) as error:
                sovits.synthesize("private text", self.config)
            self.assertNotIn("private text", str(error.exception))
        self.assertEqual([path for path, _, _ in self.server.calls], ["/tts"] * 3)
