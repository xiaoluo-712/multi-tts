---
name: multi-tts
description: "把文字、文稿或 UTF-8 文本文件合成为可播放的 WAV 配音。用于朗读、旁白、文字转语音（TTS）、试听本机音色，以及配置或检查 Windows 离线语音、本地 GPT-SoVITS、本机兼容 TTS 服务和阿里云智能语音交互或百炼千问语音合成。"
---

# 多引擎语音合成

用 Python 3.10 及以上版本执行本技能的 `scripts/tts.py`，无需安装 Python 第三方包。保留用户的工作目录，将脚本路径解析为本技能目录下的绝对路径。直接生成音频并交付，除非用户只要求配置或检查。

## 选择引擎

按用户指定的引擎执行。没有指定时采用用户保存的首选项，未设置则用 `local`。只在用户选择云端合成或明确配置了云端默认引擎时把文本发给阿里云。要求离线时显式选择本机引擎。出现错误时说明原因，避免自动切换服务、音色或重复计费。

| 引擎 | 使用场景 |
| --- | --- |
| `local` | Windows 离线语音，优先普通话。用 `voices` 列举本机完整音色名，可用 `--voice` 指定。 |
| `sovits` | 连接本机 GPT-SoVITS 的 `api_v2.py`，沿用已加载的模型。按[参考音频和服务设置](references/sovits.md)处理。 |
| `local-api` | 连接本机兼容 `/v1/audio/speech` 的 HTTP 服务，要求支持非流式 PCM WAV。见下方配置。 |
| `aliyun` | 阿里云智能语音交互 NLS，使用 AppKey 和 Token。见[阿里云配置](references/aliyun.md)。 |
| `dashscope` | 阿里云百炼千问 Qwen-TTS，使用 API Key。见[阿里云配置](references/aliyun.md)。 |

## 执行

以下为 PowerShell 示例。其他安装位置按实际技能路径替换 `$tts`。

```powershell
$tts = Join-Path $HOME '.agents/skills/multi-tts/scripts/tts.py'
if (-not (Test-Path -LiteralPath $tts)) { $tts = Join-Path $HOME '.codex/skills/multi-tts/scripts/tts.py' }
python -X utf8 -B $tts voices
python -X utf8 -B $tts synth --provider local --text '你好，欢迎收听。' --output '试听.wav'
python -X utf8 -B $tts synth --provider local --voice 'Microsoft Yaoyao' --speed 1.1 --input '文稿.txt' --output '旁白.wav'
```

- `--text` 和 `--input` 二选一。复杂、私密或较长的原文优先走 UTF-8 文件或标准输入 `--input -`，避免把文本拼进命令。朗读已有文稿时忠于原文，除非用户要求改写。
- 自动按句分段并拼接。`--chunk-size` 可调低每段字符上限。`--timeout` 以秒计。`local` 的 `--speed` 接受 0.5 到 2，桌面版 SAPI 会近似取值。
- 如需诊断，运行 `check --provider 引擎名`。这只检查配置和必要凭据是否存在，不发起合成或验证远端授权。不要输出凭据、鉴权链接或整段私人文本。
- 用未占用的 `.wav` 路径。仅在用户要求替换时加 `--force`。成功后根据返回 JSON 交付文件链接或音频播放器，注明实际引擎和时长。

## 保存偏好

可选的 UTF-8 JSON 配置文件位于 `~/.config/multi-tts/config.json`。`synth` 或 `check` 后加 `--config 路径` 可改用指定文件。命令行优先于选中引擎的配置节，字段名把短横线改成下划线。用户要求保存时合并已有配置，密钥只放环境变量。

```json
{
  "provider": "local",
  "local": {"voice": "Microsoft Huihui", "speed": 1.0},
  "local-api": {
    "endpoint": "http://127.0.0.1:8880/v1/audio/speech",
    "model": "kokoro",
    "voice": "zf_xiaobei"
  }
}
```

`local-api` 的示例适用于已安装对应模型和音色的 [Kokoro-FastAPI](https://github.com/remsky/Kokoro-FastAPI)。按服务实际支持的名称填写 `--model` 和 `--voice`。只支持本机回环 HTTP 地址，无需鉴权，默认端口为 8880。使用其他端口可传 `--endpoint`。
