"""分段合成，逐段校验 PCM，完成后一次发布 WAV。"""

from contextlib import ExitStack
import io
import os
from pathlib import Path
import re
import struct
import tempfile
import unicodedata
import wave


def _has_content(value):
    return any(not ch.isspace() and not unicodedata.category(ch).startswith("P") for ch in value)


def split_text(text, limit):
    """优先在句末切分，长句按短语、空白或硬上限切分。"""
    if limit < 1:
        raise ValueError("分段长度必须是正整数。")
    text = text.strip()
    start = 0
    while start < len(text):
        end = start + limit
        if end < len(text):
            window = text[start:end]
            for pattern in (r'[。！？!?…\n]+[”’」』"]*|\.(?=\s)', r'[，,、；;：:\s]'):
                cuts = [match.end() for match in re.finditer(pattern, window)]
                if cuts and cuts[-1] >= limit // 3:
                    end = start + cuts[-1]
                    break
            # 标点恰好超出段长时，给末段留出正文，避免调用引擎朗读孤立标点。
            if len(text) - end < limit and not _has_content(text[end:]):
                boundary = max(len(text) - limit, (start + len(text)) // 2)
                if boundary < end and _has_content(text[start:boundary]) and _has_content(text[boundary:end]):
                    end = boundary
        part = text[start:end].strip()
        if _has_content(part):
            yield part
        start = end


def decode_pcm(data):
    try:
        with wave.open(io.BytesIO(data), "rb") as source:
            channels, width, rate, frames = source.getparams()[:4]
            if channels not in (1, 2) or not 1 <= width <= 4 or not 0 < rate <= 384000:
                raise ValueError("返回的 WAV 声道数、位深或采样率异常。")
            pcm = source.readframes(frames)
    except (wave.Error, EOFError, struct.error, OSError, OverflowError):
        raise ValueError("没有收到可读取的 PCM WAV 音频，请检查服务的返回格式。") from None
    if not pcm or len(pcm) != channels * width * frames:
        raise ValueError("返回的 WAV 音频为空或不完整。")
    return (channels, width, rate), pcm


def render(output, parts, synthesize, force=False):
    if output.suffix.lower() != ".wav":
        raise ValueError("请指定 .wav 输出文件。")
    if output.exists() and not force:
        raise FileExistsError("输出文件已存在，请换文件名或明确传入 --force。")
    output.parent.mkdir(parents=True, exist_ok=True)
    current_format = None
    total = 0
    handle = tempfile.NamedTemporaryFile(dir=output.parent, suffix=".tmp", delete=False)
    temp = Path(handle.name)
    try:
        with handle, ExitStack() as stack:
            for index, part in enumerate(parts, 1):
                try:
                    fmt, pcm = decode_pcm(synthesize(part))
                    if current_format is None:
                        current_format = fmt
                        writer = stack.enter_context(wave.open(handle, "wb"))
                        writer.setparams((*fmt, 0, "NONE", ""))
                    elif fmt != current_format:
                        raise ValueError("各段 WAV 声道数、位深或采样率不一致，无法直接拼接。")
                    total += len(pcm)
                    if total + 36 > 0xFFFFFFFF:
                        raise ValueError("合成音频超过 WAV 大小上限，请分卷导出。")
                    writer.writeframesraw(pcm)
                except (OSError, ValueError, RuntimeError) as exc:
                    raise RuntimeError(f"第 {index} 段失败，{exc}") from None
            if not current_format:
                raise ValueError("没有可朗读的文本。")
            channels, width, rate = current_format
        if force:
            os.replace(temp, output)
        elif os.name == "nt":
            os.rename(temp, output)
        else:
            os.link(temp, output)
        return {"output": str(output.absolute()), "segments": index, "sample_rate": rate,
                "seconds": round(total / (channels * width * rate), 3)}
    finally:
        temp.unlink(missing_ok=True)
