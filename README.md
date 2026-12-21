# multi-tts

在 [Codex](#安装到-codex) 或 [OpenClaw](#openclaw) 中把一段文字或整篇文稿读成 WAV。默认使用 Windows 本机语音，也可以接入本地 GPT-SoVITS、兼容语音服务或阿里云。脚本使用 Python 3.10+ 标准库，支持独立运行。

> 用 $multi-tts 把「欢迎收听今天的故事」读成中文男声，语速稍慢，保存为开场.wav。

## 选择语音引擎

| `--provider` | 需要准备 | 适用场景 |
| --- | --- | --- |
| `local`（默认） | Windows PowerShell 5.1 和已安装的声音 | 离线朗读，优先普通话 |
| `sovits` | [GPT-SoVITS 服务、参考录音和对应原文](references/sovits.md) | 使用本机 `api_v2.py` 当前加载的模型 |
| `local-api` | [支持非流式 WAV 的本机服务](SKILL.md#保存偏好) | 兼容 `/v1/audio/speech` 的语音模型 |
| `aliyun` | [阿里云智能语音交互](references/aliyun.md#智能语音交互-nls) 的 AppKey 和 Token | NLS 短文本合成，支持调整语速 |
| `dashscope` | [阿里云百炼](references/aliyun.md#百炼-qwen-tts) 的 API Key | 千问 Qwen-TTS，默认音色 Cherry |

只有 `local` 依赖 Windows。其他引擎通过 HTTP 接口工作，本仓库不包含语音模型、录音或服务端。

## OpenClaw

### 按需合成和发送附件

在目标工作区运行以下命令。也可以将仓库解压到工作区的 `skills/multi-tts/` 或共享的 `~/.openclaw/skills/multi-tts/`。单独安装在 `~/.codex/skills/` 时，OpenClaw 默认看不到这个副本。

```sh
openclaw skills install git:xiaoluo-712/multi-tts
openclaw skills info multi-tts --json
```

新开一个会话，输入下面的请求。若列表仍未更新，请检查 [技能目录与筛选设置](https://docs.openclaw.ai/tools/skills)，必要时重启 Gateway。

> /skill multi-tts 用本机离线语音朗读「你好，欢迎收听」，把 WAV 作为附件返回当前聊天。

代理需要有权读取技能、执行 Python 和写入会话工作区。容器内的 `127.0.0.1` 指向容器自身。若需直接验证，以下 PowerShell 示例从实际安装目录定位脚本。某些客户端会在 JSON 前打印日志，这时可手动将 `$dir` 设为输出中的 `baseDir`。

```powershell
$dir = (openclaw skills info multi-tts --json | ConvertFrom-Json).baseDir
python -X utf8 -B (Join-Path $dir 'scripts/tts.py') synth --openclaw --provider local --text '你好，欢迎收听。'
```

`--openclaw` 会自动生成文件名，也接受 `--output '试听/旁白 1.wav'` 这样的工作区内相对路径。成功时 JSON 包含 `output`、`seconds` 和 `openclaw_media` 等字段。代理按 [OpenClaw 附件协议](https://docs.openclaw.ai/reference/rich-output-protocol) 将解析后的 `openclaw_media` 独占一行返回，或按渠道要求调用消息工具。附件在客户端中的展示取决于渠道。

### 可选接入内置 /tts

如果希望使用 `/tts audio` 或自动朗读回复，可复用 OpenClaw 内置的 [tts-local-cli](https://docs.openclaw.ai/tools/tts/configuration)。单独使用技能无需此步骤。先在 **Gateway 所在主机** 用该主机可执行的 Python 生成 JSON 片段。脚本只打印配置，默认使用本机语音并关闭自动朗读。

| 验证版本 | 配置位置 | 在技能目录执行 |
| --- | --- | --- |
| OpenClaw 2026.12.17 | 顶层 `tts` | `python -X utf8 -B scripts/openclaw_config.py --layout root` |
| QClaw 内置 OpenClaw 2026.6.5 | `messages.tts` | `python -X utf8 -B scripts/openclaw_config.py --layout messages` |

1. 只选与本机配置结构相符的一行。可加 `--provider sovits` 等选项固定使用已配置的引擎。脚本将 Python 和 `tts.py` 的绝对路径写入片段，目录移动后需重新生成。朗读文本通过标准输入传递。
2. 备份当前配置，将片段合并到活动的 `openclaw.json`，保留其余配置。检查原有的语音偏好、同名 persona 和渠道覆盖。运行 `openclaw config validate`，通过后让 Gateway 重新加载配置。
3. 用 `/tts status` 检查当前语音服务，必要时用 `/tts provider tts-local-cli` 和 `/tts persona multi-tts-only` 选择新设置。用 `/tts audio 你好，欢迎收听` 做单次测试。需要自动朗读时再使用 `/tts on`，关闭用 `/tts off`。详见 [语音命令](https://docs.openclaw.ai/tools/tts/commands)。

配置将 `multi-tts-only` 绑定到本地命令，关闭模型指令覆盖。OpenClaw 的其他偏好、自动摘要及服务回退仍可能影响最终行为。敏感内容请直接调用本技能的离线引擎。使用云端引擎前请确认文本可外发、Gateway 进程能读取所需环境变量，并注意自动朗读会持续产生合成请求。部分语音消息渠道需 FFmpeg 转码为 Opus。

## 安装到 Codex

1. 在仓库页面选择 **Code → Download ZIP**，解压后将包含 `SKILL.md` 的文件夹改名为 `multi-tts`。
2. 将文件夹放入 `~/.agents/skills/`，或者放在项目的 `.agents/skills/` 中供该项目使用。最终路径应为 `.agents/skills/multi-tts/SKILL.md`。如果已在 `~/.codex/skills/` 安装过此技能，更新原有副本即可。
3. 在 Codex 输入 `$multi-tts`，指定文本、音色和输出位置。若未列出技能，重启 Codex 后重试。详见 [Codex 技能说明](https://developers.openai.com/codex/skills/)。

也可以直接让 Codex 执行下列任务。

> 用 $multi-tts 列出电脑里能离线使用的中文声音。
>
> 用 $multi-tts 将文稿.txt 用本机语音朗读，保存为旁白.wav。
>
> 用 $multi-tts 检查我的 GPT-SoVITS 配置，先不生成音频。

## 命令行快速试用

在仓库目录运行。Windows 用户可以直接试用以下命令。

```powershell
python -X utf8 -B scripts/tts.py voices
python -X utf8 -B scripts/tts.py synth --provider local --text '你好，欢迎收听。' --output '试听.wav'
```

将长文保存为 UTF-8 文本文件。脚本按引擎限制分段，检查每段的声道、位深和采样率，全部成功后写入一个 WAV。默认保护已有文件，指定 `--force` 才会替换。

```powershell
python -X utf8 -B scripts/tts.py synth --provider local --speed 0.9 --input '文稿.txt' --output '旁白.wav'
python -X utf8 -B scripts/tts.py synth --help
```

Linux 和 macOS 可将 `python` 换为 `python3`，并指定已配置的 HTTP 引擎。以下示例假设兼容服务已在本机运行，并已提供相应的模型和音色。

```sh
python3 -X utf8 -B scripts/tts.py synth --provider local-api --endpoint http://127.0.0.1:8880/v1/audio/speech --model kokoro --voice zf_xiaobei --text '你好，世界。' --output demo.wav
```

## 配置与隐私

- 在 `~/.config/multi-tts/config.json` 中[保存偏好](SKILL.md#保存偏好)。命令行参数优先。`check --provider 引擎名` 只检查配置，不会验证网络、模型或云端授权。
- 本机接口只连接回环地址。云端引擎会将文本发送到所选阿里云服务，可能产生费用。不会自动切换服务或重试。私密文稿优先使用 `--input` 和离线引擎。
- 云端凭据只通过环境变量读取。提交问题时请移除密钥、签名链接、录音和个人信息。使用参考语音前请确保拥有相应授权。

## 测试与许可证

```sh
python -X utf8 -B -m unittest discover -s tests -v
```

测试使用模拟的云端响应和本机临时 HTTP 服务，无需云端密钥。Windows 有已安装的声音时还会实际合成一段音频。真实模型的音质和云端账号权限需要在各自环境中验证。

本项目代码采用 [MIT 许可证](LICENSE)。第三方语音服务、模型和音色遵循各自的使用条款。
