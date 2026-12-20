"""GPT-SoVITS api_v2.py 本机非流式合成。"""

from http.client import HTTPConnection, HTTPException
from ipaddress import ip_address
import json
import math
from pathlib import Path, PurePosixPath, PureWindowsPath
from urllib.parse import urlsplit


def _endpoint(value: str) -> tuple[str, int]:
    try:
        url = urlsplit(value)
        host = "127.0.0.1" if url.hostname == "localhost" else url.hostname
        address = ip_address(host)
        port = url.port if url.port is not None else 80
        if (url.scheme == "http" and address.is_loopback and "%" not in host
                and port and url.username is None and not url.query and not url.fragment
                and url.path in ("", "/", "/tts", "/tts/")):
            return str(address), port
    except (ValueError, TypeError, AttributeError):
        pass
    raise ValueError("GPT-SoVITS 仅支持本机 HTTP 地址，例如 http://127.0.0.1:9880/tts。")


def _reference(config: dict) -> str:
    server = "server_ref_audio" in config
    value = config.get("server_ref_audio", config.get("ref_audio"))
    if (not isinstance(value, str) or not value.strip() or "\0" in value
            or value.replace("\\", "/").startswith("//")):
        raise ValueError("请提供参考音频的本机绝对路径 --ref-audio，或容器路径 --server-ref-audio。")
    if server:
        if not (PurePosixPath(value).is_absolute() or PureWindowsPath(value).is_absolute()):
            raise ValueError("--server-ref-audio 需要服务端可读取的绝对路径。")
    elif not Path(value).is_absolute() or not Path(value).is_file():
        raise ValueError("--ref-audio 需要已存在的本机文件绝对路径。")
    return value


def _settings(config: dict) -> tuple[str, int, float, dict]:
    host, port = _endpoint(config.get("endpoint", "http://127.0.0.1:9880"))
    payload = {"ref_audio_path": _reference(config), "media_type": "wav", "streaming_mode": False}
    for key in ("text_lang", "prompt_lang"):
        lang = config.get(key, "zh")
        if not isinstance(lang, str) or not lang.strip():
            raise ValueError(f"{key} 需要语言代码，例如 zh。")
        payload[key] = lang.strip().lower()
    if "prompt_text" in config:
        prompt = config["prompt_text"]
        if not isinstance(prompt, str):
            raise ValueError("prompt_text 需要字符串。")
        payload["prompt_text"] = prompt.strip()
    timeout = config.get("timeout", 120)
    speed = config.get("speed", 1.0)
    for key, value in (("timeout", timeout), ("speed", speed)):
        if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
            raise ValueError(f"{key} 需要正数。")
    payload["speed_factor"] = speed
    return host, port, timeout, payload


def validate(config: dict) -> None:
    """只检查本地配置，不发起请求。"""
    _settings(config)


def synthesize(text: str, config: dict) -> bytes:
    if not isinstance(text, str) or not text.strip():
        raise ValueError("待朗读的文字不能为空。")
    host, port, timeout, payload = _settings(config)
    payload["text"] = text
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    # 直接连接已校验的数字地址，不读取系统代理，也不跟随重定向。
    conn = HTTPConnection(host, port, timeout=timeout)
    try:
        conn.request("POST", "/tts", body, {"Content-Type": "application/json"})
        with conn.getresponse() as response:
            if response.status != 200:
                raise RuntimeError(
                    f"GPT-SoVITS 返回 HTTP {response.status}。请检查 api_v2.py 服务、"
                    "参考音频路径、时长、对应原文和语言代码。"
                )
            audio = response.read()
    except TimeoutError:
        raise RuntimeError("GPT-SoVITS 合成超时，可用 --timeout 增加等待秒数。") from None
    except (OSError, HTTPException):
        raise RuntimeError("无法完成 GPT-SoVITS 请求，请检查 api_v2.py 服务和 --endpoint。") from None
    finally:
        conn.close()
    if len(audio) < 44 or audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
        raise RuntimeError("GPT-SoVITS 未返回 WAV 音频，请核对 api_v2.py 的 /tts 接口。")
    return audio
