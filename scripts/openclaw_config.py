"""为 OpenClaw 自带的 tts-local-cli 生成配置片段，不读写用户配置。"""

import argparse
import json
from pathlib import Path
import sys

from tts import OPTIONS


def build_config(layout, provider, auto):
    script = Path(__file__).resolve().with_name("tts.py")
    python = sys.executable
    # Both versions split the command string but pass args as a list. Reject
    # template injection and ambiguous quoting in installation paths.
    if not python or any(c in python for c in '"\r\n') or any(
        c in str(script) for c in ("{{", "\r", "\n")
    ):
        raise ValueError("安装路径无法安全传给 OpenClaw，请更换 Python 或技能目录。")
    cli = "tts-local-cli"
    settings = {
        "auto": auto,
        "provider": cli,
        "timeoutMs": 120000,
        "modelOverrides": {"enabled": False},
        "persona": "multi-tts-only",
        "personas": {
            "multi-tts-only": {
                "provider": cli,
                "fallbackPolicy": "fail",
                "providers": {cli: {"outputFormat": "wav"}},
            },
        },
        "providers": {
            cli: {
                "command": f'"{python}"' if any(c in python for c in " \t'") else python,
                "args": [
                    "-X", "utf8", "-B", str(script), "synth", "--provider", provider,
                    "--input", "-", "--output", "{{OutputPath}}",
                ],
                "outputFormat": "wav",
                "timeoutMs": 120000,
            },
        },
    }
    patch = {"tts": settings}
    return {"messages": patch} if layout == "messages" else patch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--layout", choices=["root", "messages"], default="root",
                        help="root 用于顶层 tts，messages 用于旧版 messages.tts")
    parser.add_argument("--provider", choices=OPTIONS, default="local",
                        help="固定使用的引擎，默认 Windows 离线语音。云端可能计费。")
    parser.add_argument("--auto", choices=["off", "always", "inbound", "tagged"],
                        default="off", help="自动朗读策略，默认为 off，仍可使用 /tts audio")
    args = parser.parse_args()
    try:
        config = build_config(args.layout, args.provider, args.auto)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(config, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
