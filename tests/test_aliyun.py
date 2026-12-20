"""模拟两类合成服务和 OSS，测试期间不建立网络连接。"""

import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, call, patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import aliyun


def connection(content, content_type="application/json", status=200):
    conn = MagicMock()
    response = conn.getresponse.return_value.__enter__.return_value
    response.status = status
    response.getheader.return_value = content_type
    response.read.return_value = content
    return conn


def audio_url(url):
    return json.dumps({"output": {"audio": {"url": url}}}).encode()


class AliyunTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {
            "ALIYUN_NLS_APPKEY": "example-app", "ALIYUN_NLS_TOKEN": "example-token",
            "DASHSCOPE_API_KEY": "example-key",
        }, clear=True)
        env.start()
        self.addCleanup(env.stop)
        network = patch.object(aliyun, "HTTPSConnection")
        self.https = network.start()
        self.addCleanup(network.stop)

    def test_pcm_to_wav_and_speech_rate(self):
        pcm = b"\x00\x01" * 321
        for speed, rate in [(0.5, -500), (0.8, -125), (1, 0), (1.2, 166), (2, 500)]:
            conn = connection(pcm, "audio/mpeg")
            self.https.return_value = conn
            data = aliyun.synthesize("中文 + A", {"provider": "aliyun", "speed": speed})
            method, path, body, headers = conn.request.call_args.args
            self.assertEqual((method, path), ("POST", "/stream/v1/tts"))
            self.assertEqual(headers["X-NLS-Token"], "example-token")
            self.assertEqual(json.loads(body), {
                "appkey": "example-app", "voice": "xiaoyun", "text": "中文 + A",
                "sample_rate": 16000, "format": "pcm", "speech_rate": rate,
            })
            with wave.open(io.BytesIO(data)) as wav:
                self.assertEqual(wav.getparams()[:4], (1, 2, 16000, 321))
                self.assertEqual(wav.readframes(321), pcm)

    def test_dashscope_oss_https_without_bearer(self):
        host = "dashscope-result-bj.oss-cn-beijing.aliyuncs.com"
        path = "/file.wav?Signature=secret%3D&Expires=1234"
        wav = io.BytesIO()
        with wave.open(wav, "wb") as stream:
            stream.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
            stream.writeframes(b"\x01\x00" * 100)
        api = connection(audio_url("http://" + host + path))
        oss = connection(wav.getvalue(), "audio/wav")
        self.https.side_effect = [api, oss]
        result = aliyun.synthesize("你好", {"provider": "dashscope", "timeout": 10})
        self.assertEqual(result, wav.getvalue())
        self.assertEqual(self.https.call_args_list, [
            call("dashscope.aliyuncs.com", timeout=10), call(host, timeout=10),
        ])
        method, endpoint, body, headers = api.request.call_args.args
        self.assertEqual(method, "POST")
        self.assertEqual(endpoint, "/api/v1/services/aigc/multimodal-generation/generation")
        self.assertEqual(headers["Authorization"], "Bearer example-key")
        self.assertEqual(json.loads(body), {
            "model": "qwen3-tts-flash", "input": {"text": "你好", "voice": "Cherry"},
        })
        oss.request.assert_called_once_with("GET", path)

    def test_workspace_and_download_filter(self):
        os.environ["DASHSCOPE_WORKSPACE_ID"] = "llm-test"
        config = {"provider": "dashscope", "region": "ap-southeast-1"}
        for host in ["127.0.0.1", "bucket.oss-cn-beijing.aliyuncs.com.example.org",
                     "other@bucket.oss-cn-beijing.aliyuncs.com"]:
            self.https.reset_mock()
            self.https.return_value = connection(audio_url(f"https://{host}/file.wav"))
            with self.assertRaises(RuntimeError):
                aliyun.synthesize("你好", config)
            self.https.assert_called_once_with("llm-test.ap-southeast-1.maas.aliyuncs.com", timeout=120)

    def test_redirect_json_error_and_timeout_hide_details(self):
        detail = "secret-text example-token example-key"
        for provider in ["aliyun", "dashscope"]:
            for status in [200, 302, 401]:
                self.https.reset_mock()
                self.https.return_value = connection(json.dumps({"error": detail}).encode(), status=status)
                with self.assertRaises(RuntimeError) as caught:
                    aliyun.synthesize("secret-text", {"provider": provider})
                self.assertNotRegex(str(caught.exception), "secret-text|example-token|example-key")
                self.https.assert_called_once()
        self.https.return_value.request.side_effect = TimeoutError(detail)
        with self.assertRaises(RuntimeError) as caught:
            aliyun.synthesize("secret-text", {"provider": "aliyun"})
        self.assertNotIn(detail, str(caught.exception))

    def test_local_validation_and_limits(self):
        for provider, limit in [("aliyun", 300), ("dashscope", 600)]:
            config = {"provider": provider}
            aliyun.validate(config)
            self.assertEqual(aliyun.chunk_limit(config), limit)
            with self.assertRaises(ValueError):
                aliyun.synthesize("中" * (limit + 1), config)
            with self.assertRaises(ValueError):
                aliyun.validate(dict(config, region="invalid"))
        with self.assertRaises(ValueError):
            aliyun.validate({"provider": "dashscope", "speed": 1.1})
        os.environ["DASHSCOPE_WORKSPACE_ID"] = "untrusted.example.com/"
        with self.assertRaises(ValueError):
            aliyun.validate({"provider": "dashscope"})
        os.environ.clear()
        with self.assertRaisesRegex(ValueError, "ALIYUN_NLS_APPKEY"):
            aliyun.validate({"provider": "aliyun"})
        with self.assertRaisesRegex(ValueError, "DASHSCOPE_API_KEY"):
            aliyun.validate({"provider": "dashscope"})
        self.https.assert_not_called()
