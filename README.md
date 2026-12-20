# multi-tts

在 Codex 中把一段文字或整篇文稿读成 WAV。默认使用 Windows 本机语音，也可以接入本地 GPT-SoVITS、兼容语音服务或阿里云。脚本使用 Python 3.10+ 标准库，支持独立运行。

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
