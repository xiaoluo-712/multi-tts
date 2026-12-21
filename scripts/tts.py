"""多引擎文字转语音命令行。使用 Python 3.10+ 标准库。"""

import argparse
import json
import math
import os
from pathlib import Path
import re
import secrets
import stat
import sys

import audio
import local_voice


DEFAULT_CONFIG = Path.home() / ".config" / "multi-tts" / "config.json"
OPTIONS = {
    "local": {"voice"},
    "local-api": {"endpoint", "model", "voice"},
    "sovits": {"endpoint", "ref_audio", "server_ref_audio", "prompt_text", "prompt_lang", "text_lang"},
    "aliyun": {"region", "voice"},
    "dashscope": {"region", "voice", "model"},
}
COMMON = {"speed", "timeout", "chunk_size"}


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="把文字合成为 WAV，默认使用 Windows 本地语音。")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("voices", help="列出 Windows 本机发音人")
    common = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    common.add_argument("--provider", choices=OPTIONS, help="引擎名")
    common.add_argument("--config", type=Path, help="UTF-8 JSON 配置文件")
    common.add_argument("--voice", help="音色或 Windows voices 中的完整名称")
    common.add_argument("--model", help="百炼或本机兼容服务的模型名")
    common.add_argument("--region", help="阿里云地域")
    common.add_argument("--speed", type=float, help="语速倍数，1 为原速")
    common.add_argument("--timeout", type=float, help="单次调用的超时秒数")
    common.add_argument("--chunk-size", type=int, help="减小每段最大字符数")
    common.add_argument("--endpoint", help="本机 HTTP 接口地址")
    refs = common.add_mutually_exclusive_group()
    refs.add_argument("--ref-audio", help="GPT-SoVITS 参考音频的本机绝对路径")
    refs.add_argument("--server-ref-audio", help="GPT-SoVITS 容器内的参考音频绝对路径")
    common.add_argument("--prompt-text", help="参考音频对应的逐字稿")
    common.add_argument("--prompt-lang", help="参考音频语言，默认 zh")
    common.add_argument("--text-lang", help="待合成文字的语言，默认 zh")
    commands.add_parser("check", parents=[common], allow_abbrev=False, help="离线检查所选引擎配置")
    synth = commands.add_parser("synth", parents=[common], allow_abbrev=False, help="合成并保存 WAV")
    source = synth.add_mutually_exclusive_group(required=True)
    source.add_argument("--text", help="待朗读的纯文本")
    source.add_argument("--input", help="UTF-8 文本文件，- 代表标准输入")
    synth.add_argument("--output", type=Path, help="输出 .wav 路径，使用 --openclaw 时可省略")
    synth.add_argument("--openclaw", action="store_true",
                       help="在当前工作区内生成 WAV 并返回 OpenClaw 附件指令，默认自动命名")
    synth.add_argument("--force", action="store_true", help="成功后替换已有输出")
    args = parser.parse_args(argv)
    if args.command == "synth" and args.output is None and not args.openclaw:
        synth.error("请指定 --output 输出路径，或用 --openclaw 自动命名。")
    return args


def openclaw_target(output):
    """附件以当前工作目录为根，拒绝可改变 MEDIA 指令含义的路径。"""
    if output is None:
        for _ in range(4):
            output = Path(f"multi-tts-{secrets.token_hex(12)}.wav")
            if not os.path.lexists(output):
                break
        else:
            raise FileExistsError("无法自动命名，请指定未占用的 --output 路径。")
    if output.anchor or output.suffix.lower() != ".wav":
        raise ValueError("--openclaw 需要当前工作区中的相对 .wav 路径。")
    current = Path()
    for part in output.parts:
        if (part.startswith((" ", ".")) or part.endswith((" ", "."))
                or not re.fullmatch(r"[\w .（）()-]+", part)):
            raise ValueError("附件路径请使用文字、数字、空格、点、括号、下划线或短横线，不能以点或空格开头或结尾。")
        current /= part
        if os.name == "nt":
            reserved = os.path.isreserved(part) if hasattr(os.path, "isreserved") else current.is_reserved()
            if reserved:
                raise ValueError("附件路径包含系统保留名称。")
        try:
            info = current.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("附件路径不能经过符号链接或目录联接。")
    reference = "./" + output.as_posix()
    if " " in reference:
        reference = f'"{reference}"'
    return output, "MEDIA:" + reference


def read_config(args):
    path = args.config or DEFAULT_CONFIG
    data = {}
    if args.config or path.exists():
        try:
            data = json.loads(path.expanduser().read_text(encoding="utf-8-sig"))
        except (ValueError, UnicodeError):
            raise ValueError("无法读取配置，请检查 UTF-8 编码和 JSON 语法。") from None
    if not isinstance(data, dict) or data.keys() - OPTIONS.keys() - {"provider"}:
        raise ValueError("配置顶层只支持 provider 和各引擎配置节。密钥请放在环境变量中。")
    provider = args.provider or data.get("provider", "local")
    if not isinstance(provider, str) or provider not in OPTIONS:
        raise ValueError("配置中的 provider 无效。")
    config = data.get(provider, {})
    if not isinstance(config, dict):
        raise ValueError(f"{provider} 配置节必须是 JSON 对象。")
    if args.ref_audio is not None or args.server_ref_audio is not None:
        config.pop("ref_audio", None)
        config.pop("server_ref_audio", None)
    for key in COMMON.union(*OPTIONS.values()):
        value = getattr(args, key)
        if value is not None:
            config[key] = value
    allowed = OPTIONS[provider] | COMMON
    if config.keys() - allowed:
        raise ValueError(f"{provider} 仅接受以下参数 " + "、".join(sorted(allowed)))
    for key, value in config.items():
        if key in COMMON:
            if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"{key} 需要正数。")
        elif not isinstance(value, str) or (key != "prompt_text" and not value.strip()):
            raise ValueError(f"{key} 需要非空字符串。")
    if type(config.get("chunk_size", 1)) is not int:
        raise ValueError("chunk_size 应为正整数。")
    if provider in {"local", "local-api"} and not 0.5 <= config.get("speed", 1) <= 2:
        raise ValueError("本地语音支持的语速倍数为 0.5 到 2。")
    return dict(config, provider=provider)


def select_adapter(config):
    provider = config["provider"]
    if provider in {"aliyun", "dashscope"}:
        import aliyun as adapter
        limit = adapter.chunk_limit(config)
    elif provider == "sovits":
        import sovits as adapter
        limit = 250
    else:
        adapter = local_voice
        limit = 800 if provider == "local" else 250
    adapter.validate(config)
    return adapter, min(limit, config.get("chunk_size", limit))


def read_text(args):
    if args.text is not None:
        text = args.text
    elif args.input == "-":
        text = sys.stdin.buffer.read().decode("utf-8-sig")
    else:
        text = Path(args.input).expanduser().read_text(encoding="utf-8-sig")
    if not text.strip() or "\0" in text:
        raise ValueError("请提供非空的 UTF-8 纯文本。")
    return text


def run(args):
    if args.command == "voices":
        return local_voice.voices()
    config = read_config(args)
    adapter, limit = select_adapter(config)
    provider = config["provider"]
    if args.command == "check":
        status = {"provider": provider, "chunk_limit": limit, "checked": "仅离线检查配置"}
        if provider == "local":
            names = [v["name"] for v in local_voice.voices()]
            if not names or ("voice" in config and config["voice"].lower() not in {n.lower() for n in names}):
                raise ValueError("找不到指定音色，请用 voices 查看本机已安装的语音包。")
            status["voices"] = names
        return status
    if args.openclaw:
        output, media = openclaw_target(args.output)
    else:
        output = args.output.expanduser()
    if output.exists():
        protected = [args.input, config.get("ref_audio"), config.get("server_ref_audio"), args.config or DEFAULT_CONFIG]
        for path in protected:
            if path and path != "-" and Path(path).expanduser().resolve() == output.resolve():
                raise ValueError("输出路径不能覆盖输入、配置或参考音频。")
    parts = audio.split_text(read_text(args), limit)
    result = audio.render(output, parts, lambda part: adapter.synthesize(part, config),
                          args.force and args.output is not None)
    if args.openclaw:
        result["openclaw_media"] = media
    return {"provider": provider, **result}


def main():
    try:
        result = run(parse_args())
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except UnicodeError:
        print("请将输入文本保存为 UTF-8。", file=sys.stderr)
    except (ValueError, RuntimeError, OSError, OverflowError) as exc:
        print(f"合成工具错误：{exc}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
