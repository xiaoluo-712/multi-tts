"""阿里云智能语音交互与百炼的非流式语音合成。"""

import io
import json
import math
import os
import re
import wave
from http.client import HTTPException, HTTPSConnection
from urllib.parse import urlsplit


_DASHSCOPE = {
    "cn-beijing": "dashscope.aliyuncs.com",
    "ap-southeast-1": "dashscope-intl.aliyuncs.com",
}
_NLS_HOST = "nls-gateway-cn-shanghai.aliyuncs.com"


def chunk_limit(config: dict) -> int:
    if config.get("provider") == "aliyun":
        return 300
    if config.get("provider") == "dashscope":
        return 600
    raise ValueError("请选择 aliyun 或 dashscope。")


def _secret(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value or not value.isascii() or not value.isprintable() or " " in value:
        raise ValueError(f"请设置有效的环境变量 {name}。")
    return value


def _dashscope_host(config: dict) -> str:
    region = config.get("region", "cn-beijing")
    if not isinstance(region, str) or region not in _DASHSCOPE:
        raise ValueError("百炼地域请用 cn-beijing 或 ap-southeast-1。")
    workspace = os.environ.get("DASHSCOPE_WORKSPACE_ID", "").strip()
    if not workspace:
        return _DASHSCOPE[region]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,62}", workspace):
        raise ValueError("DASHSCOPE_WORKSPACE_ID 应填写业务空间 ID。")
    return f"{workspace}.{region}.maas.aliyuncs.com"


def validate(config: dict) -> None:
    """只检查本地配置和鉴权变量，不发起请求。"""
    chunk_limit(config)
    for key in ("model", "voice"):
        if key in config and (not isinstance(config[key], str) or not config[key].strip()):
            raise ValueError(f"{key} 应为非空字符串。")
    speed = config.get("speed", 1.0)
    if type(speed) not in (float, int) or not 0.5 <= speed <= 2:
        raise ValueError("阿里云语速范围为 0.5 至 2。")
    timeout = config.get("timeout", 120)
    if type(timeout) not in (float, int) or timeout <= 0 or not math.isfinite(timeout):
        raise ValueError("timeout 应为正数，单位为秒。")
    if config["provider"] == "aliyun":
        if config.get("region", "cn-shanghai") != "cn-shanghai" or "model" in config:
            raise ValueError("NLS 适配器使用 cn-shanghai，请用 voice 选择发音人并省略 model。")
        _secret("ALIYUN_NLS_APPKEY")
        _secret("ALIYUN_NLS_TOKEN")
    else:
        if speed != 1:
            raise ValueError("百炼 Qwen-TTS HTTP 不支持指定倍速，请省略 speed。")
        _dashscope_host(config)
        _secret("DASHSCOPE_API_KEY")


def _request(host, path, timeout, *, payload=None, headers=None):
    # HTTPSConnection 不自动跟随重定向。错误信息不包含请求、签名地址或服务端原文。
    connection = HTTPSConnection(host, timeout=timeout)
    try:
        if payload is None:
            connection.request("GET", path)
        else:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            connection.request("POST", path, data, {"Content-Type": "application/json", **headers})
        with connection.getresponse() as response:
            if response.status != 200:
                stage = "合成" if payload is not None else "音频下载"
                raise RuntimeError(f"阿里云{stage}失败（HTTP {response.status}），请核对地域、权限和凭证。")
            return response.getheader("Content-Type", "").lower(), response.read()
    except (OSError, HTTPException, ValueError, OverflowError):
        raise RuntimeError("阿里云连接失败或超时，请检查网络及 timeout 设置。") from None
    finally:
        connection.close()


def _nls(text, config, timeout):
    speed = config.get("speed", 1.0)
    # 官方语速换算。请求 PCM，避免服务端流式 WAV 头使用预估时长。
    payload = {
        "appkey": _secret("ALIYUN_NLS_APPKEY"),
        "text": text,
        "format": "pcm",
        "sample_rate": 16000,
        "voice": config.get("voice", "xiaoyun"),
        "speech_rate": int((1 - 1 / speed) * (500 if speed < 1 else 1000)),
    }
    content_type, pcm = _request(
        _NLS_HOST, "/stream/v1/tts", timeout,
        payload=payload, headers={"X-NLS-Token": _secret("ALIYUN_NLS_TOKEN")},
    )
    if not content_type.startswith("audio/") or not pcm or len(pcm) % 2:
        raise RuntimeError("NLS 未返回有效 PCM 音频，请检查项目、Token 有效期和发音人。")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        wav.writeframes(pcm)
    return buffer.getvalue()


def _dashscope(text, config, timeout):
    payload = {
        "model": config.get("model", "qwen3-tts-flash"),
        "input": {"text": text, "voice": config.get("voice", "Cherry")},
    }
    _, response = _request(
        _dashscope_host(config), "/api/v1/services/aigc/multimodal-generation/generation", timeout,
        payload=payload, headers={"Authorization": "Bearer " + _secret("DASHSCOPE_API_KEY")},
    )
    try:
        url = json.loads(response)["output"]["audio"]["url"]
        if not isinstance(url, str):
            raise ValueError
        parts = urlsplit(url)
    except (ValueError, KeyError, TypeError):
        raise RuntimeError("百炼未返回音频地址，请检查模型、音色与地域权限。") from None
    # 官方示例的签名链接可能是 http，实际下载始终走 HTTPS 且不转发 API Key。
    if parts.scheme not in ("http", "https") or not re.fullmatch(
        r"[a-z0-9-]+\.oss-[a-z0-9-]+\.aliyuncs\.com", parts.netloc
    ):
        raise RuntimeError("百炼返回的音频地址不是受支持的阿里云 OSS 地址。")
    path = parts.path + ("?" + parts.query if parts.query else "")
    _, data = _request(parts.netloc, path, timeout)
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise RuntimeError("百炼下载的内容不是 WAV 音频。")
    return data


def synthesize(text: str, config: dict) -> bytes:
    """合成一段文字。调用方按 chunk_limit 分段，避免被云端截断。"""
    validate(config)
    limit = chunk_limit(config)
    if not text.strip() or len(text) > limit:
        raise ValueError(f"单段文本应为 1 至 {limit} 个字符，且不能全为空白。")
    engine = _nls if config["provider"] == "aliyun" else _dashscope
    return engine(text, config, config.get("timeout", 120))
