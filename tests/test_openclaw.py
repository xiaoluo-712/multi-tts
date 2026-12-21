"""OpenClaw 工作区的附件路径和命令行兼容性。"""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import tts
import openclaw_config
from test_tts import wav_bytes


class NativeTtsConfigTests(unittest.TestCase):
    def test_layout_and_defaults(self):
        modern = openclaw_config.build_config("root", "local", "off")
        legacy = openclaw_config.build_config("messages", "local", "off")
        self.assertEqual(legacy, {"messages": modern})
        cfg = modern["tts"]
        self.assertEqual(cfg["auto"], "off")
        self.assertFalse(cfg["modelOverrides"]["enabled"])
        self.assertEqual(cfg["provider"], "tts-local-cli")
        persona = cfg["personas"][cfg["persona"]]
        self.assertEqual(persona["fallbackPolicy"], "fail")
        self.assertEqual(list(persona["providers"]), ["tts-local-cli"])

    def test_config_uses_stdin_and_never_embeds_credentials(self):
        for provider in tts.OPTIONS:
            with self.subTest(provider=provider), patch.dict(os.environ, {"DASHSCOPE_API_KEY": "fake-probe-key"}):
                cfg = openclaw_config.build_config("root", provider, "tagged")["tts"]
                cli = cfg["providers"]["tts-local-cli"]
                self.assertEqual(cli["outputFormat"], "wav")
                self.assertEqual(cli["args"][-6:], ["--provider", provider, "--input", "-", "--output", "{{OutputPath}}"])
                self.assertNotIn("{{Text}}", json.dumps(cli))
                self.assertNotIn("fake-probe-key", json.dumps(cfg))
                self.assertNotIn("env", cli)
                self.assertEqual(cfg["auto"], "tagged")
                self.assertEqual(Path(cli["args"][3]), Path(tts.__file__).resolve())

    def test_config_supports_spaces_without_shell(self):
        with patch.object(sys, "executable", "/my python/bin/python3"):
            cli = openclaw_config.build_config("root", "local", "off")["tts"]["providers"]["tts-local-cli"]
            self.assertEqual(cli["command"], '"/my python/bin/python3"')
        with patch.object(openclaw_config, "__file__", "/my/{{Text}}/scripts/openclaw_config.py"):
            with self.assertRaises(ValueError):
                openclaw_config.build_config("root", "local", "off")

    def test_generator_only_prints_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                [sys.executable, "-X", "utf8", "-B", openclaw_config.__file__, "--layout", "messages"],
                cwd=tmp, capture_output=True, check=True,
            )
            self.assertEqual(json.loads(result.stdout), openclaw_config.build_config("messages", "local", "off"))
            self.assertFalse(any(Path(tmp).iterdir()))


class OpenClawTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        self.workspace = Path(temp.name).resolve() / "语音 工作区"
        self.workspace.mkdir()
        os.chdir(self.workspace)
        config = patch.object(tts, "DEFAULT_CONFIG", self.workspace / "config.json")
        config.start()
        self.addCleanup(config.stop)
        voice = patch.object(tts.local_voice, "synthesize", return_value=wav_bytes())
        self.voice = voice.start()
        self.addCleanup(voice.stop)
        self.args = ["synth", "--provider", "local-api", "--model", "test", "--voice", "test", "--text", "你好。"]

    def synth(self, *args):
        return tts.run(tts.parse_args([*self.args, "--openclaw", *args]))

    def test_generated_attachment_preserves_json(self):
        first, second = self.synth(), self.synth()
        self.assertNotEqual(first["output"], second["output"])
        for item in (first, second):
            output = Path(item["output"])
            self.assertEqual(output.parent, self.workspace)
            self.assertEqual(output.read_bytes(), wav_bytes())
            self.assertEqual(item, {
                "output": str(output), "provider": "local-api", "sample_rate": 16000,
                "segments": 1, "seconds": 0.1, "openclaw_media": f"MEDIA:./{output.name}",
            })

    def test_automatic_name_skips_existing_files_even_with_force(self):
        existing = Path("multi-tts-aaa.wav")
        existing.write_bytes(b"original")
        with patch.object(tts.secrets, "token_hex", side_effect=["aaa", "bbb"]):
            result = self.synth("--force")
        self.assertEqual(result["openclaw_media"], "MEDIA:./multi-tts-bbb.wav")
        self.assertEqual(existing.read_bytes(), b"original")

    def test_unicode_and_spaces_in_single_media_line(self):
        output = Path("试听 样例") / "旁白 1.wav"
        stream = io.StringIO()
        with patch.object(sys, "argv", ["tts.py", *self.args, "--openclaw", "--output", str(output)]):
            with redirect_stdout(stream):
                self.assertEqual(tts.main(), 0)
        result = json.loads(stream.getvalue())
        self.assertEqual(result["openclaw_media"], 'MEDIA:"./试听 样例/旁白 1.wav"')
        self.assertEqual(Path(result["output"]), self.workspace / output)
        self.assertEqual(output.read_bytes(), wav_bytes())
        with self.assertRaises(FileExistsError):
            self.synth("--output", str(output))
        self.voice.assert_called_once()

    def test_unsafe_names_rejected_before_synthesis(self):
        for name in ("../escape.wav", "folder/../escape.wav", str(self.workspace.parent / "out.wav"),
                     "a\nMEDIA:./private.wav", 'a"b.wav', "a\u2028b.wav", "x\t.wav", "a`b.wav",
                     "x[[audio_as_voice]].wav", "x.wav:stream.wav", "x%0a.wav", "x. /unsafe.wav"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.synth("--output", name, "--force")
        self.voice.assert_not_called()
        self.assertFalse(any(self.workspace.iterdir()))

    def test_symlink_parent_and_destination_rejected(self):
        outside = self.workspace.parent / "outside" / "outside.wav"
        outside.parent.mkdir()
        outside.write_bytes(b"original")
        if os.name == "nt":
            # Windows 普通用户无需符号链接权限即可建立 NTFS 目录联接。
            import _winapi
            for path in ("linked", "voice.wav"):
                _winapi.CreateJunction(str(outside.parent), str(self.workspace / path))
                self.addCleanup(os.rmdir, self.workspace / path)
        else:
            Path("linked").symlink_to(outside.parent, target_is_directory=True)
            Path("voice.wav").symlink_to(outside)
        for path in ("linked/outside.wav", "voice.wav"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.synth("--output", path, "--force")
        self.voice.assert_not_called()
        self.assertEqual(outside.read_bytes(), b"original")

    def test_ordinary_mode_and_subcommands_unchanged(self):
        for argv in (self.args, ["check", "--openclaw"], ["voices", "--openclaw"]):
            with self.subTest(argv=argv), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                tts.parse_args(argv)
        output = self.workspace.parent / "普通输出.wav"
        result = tts.run(tts.parse_args([*self.args, "--output", str(output)]))
        self.assertNotIn("openclaw_media", result)
        self.assertEqual(output.read_bytes(), wav_bytes())
