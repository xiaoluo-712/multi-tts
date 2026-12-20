"""Windows 本机语音，以及只监听回环地址的兼容语音服务。"""

import http.client
import json
import os
from pathlib import Path
import subprocess
from urllib.parse import urlsplit


def _windows_command():
    if os.name != "nt":
        raise RuntimeError("local 需要 Windows。其他系统可用 sovits 或 local-api 连接本机服务。")
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    return [str(shell), "-NoProfile", "-NonInteractive", "-File",
            str(Path(__file__).with_name("windows_voice.ps1"))]


def _run_windows(request, timeout):
    try:
        result = subprocess.run(
            _windows_command(), input=json.dumps(request, ensure_ascii=False).encode("utf-8"),
            capture_output=True, timeout=timeout, creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError("Windows 语音合成超时，请缩短分段或增加 --timeout。") from None
    if result.returncode == 3:
        raise ValueError("未找到该系统音色，请用 voices 查看可用的完整名称。")
    if result.returncode:
        raise RuntimeError("Windows 语音调用失败，请检查语音包和 Windows PowerShell 脚本执行权限。")
    return result.stdout


def voices():
    return json.loads(_run_windows({"list": True}, 30))


def _api_address(config):
    url = urlsplit(config.get("endpoint", "http://127.0.0.1:8880/v1/audio/speech"))
    if (url.scheme != "http" or url.hostname not in {"localhost", "127.0.0.1", "::1"}
            or url.username is not None or url.query or url.fragment
            or url.path.rstrip("/") not in {"", "/v1", "/v1/audio/speech"} or url.port == 0):
        raise ValueError("local-api 只接受本机 HTTP 地址，如 http://127.0.0.1:8880/v1/audio/speech。")
    return ("::1" if url.hostname == "::1" else "127.0.0.1", url.port or 80)


def validate(config):
    if config["provider"] == "local":
        _windows_command()
    else:
        _api_address(config)
        if not config.get("model") or not config.get("voice"):
            raise ValueError("local-api 需要指定 --model 和 --voice。")


def synthesize(text, config):
    speed = config.get("speed", 1.0)
    timeout = config.get("timeout", 120)
    if config["provider"] == "local":
        return _run_windows({"text": text, "speed": speed, "voice": config.get("voice")}, timeout)

    payload = {"model": config["model"], "voice": config["voice"], "input": text,
               "speed": speed, "response_format": "wav", "stream": False}
    connection = http.client.HTTPConnection(*_api_address(config), timeout=timeout)
    try:
        connection.request("POST", "/v1/audio/speech", json.dumps(payload).encode(),
                           {"Content-Type": "application/json", "Accept": "audio/wav"})
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError(f"本机语音服务返回 HTTP {response.status}，请核对模型、音色和服务地址。")
        return response.read()
    except (OSError, http.client.HTTPException):
        raise RuntimeError("本机语音服务连接失败或超时，请检查 --endpoint 和服务状态。") from None
    finally:
        connection.close()
