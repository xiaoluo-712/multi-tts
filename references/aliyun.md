# 阿里云语音合成

仅在用户选用云端时运行合成。文本会分段发送给阿里云，可能产生费用。下列命令在技能目录下运行，`check` 只检查本地配置，不验证服务是否已开通或凭证是否有效。

## 智能语音交互 NLS

根据[语音合成 RESTful API 的前提条件](https://help.aliyun.com/zh/isi/user-guide/restful-api-3)创建项目并获取凭证。在运行 Codex 的环境中设置 `ALIYUN_NLS_APPKEY` 和 `ALIYUN_NLS_TOKEN`。Token 到期后需更新。密钥只从环境变量读取，请勿粘贴进对话、命令参数或 JSON 文件。

```powershell
python -X utf8 scripts/tts.py check --provider aliyun
python -X utf8 scripts/tts.py synth --provider aliyun --voice xiaoyun --speed 1.1 --text '今天的故事开始了。' --output nls.wav
```

适配器使用上海地域 `cn-shanghai`，每段最多 300 字符。默认 `xiaoyun`，可从[音色列表](https://help.aliyun.com/zh/isi/user-guide/overview-of-speech-synthesis)选择支持 16000 Hz 的发音人，语速支持 0.5 至 2 倍。为避免流式文件头造成时长误差，按[官方建议](https://help.aliyun.com/zh/isi/support/faq-about-speech-synthesis)将返回的 PCM 封装成 WAV。

## 百炼 Qwen-TTS

从[百炼控制台获取 API Key](https://help.aliyun.com/zh/model-studio/get-api-key)，将其设为环境变量 `DASHSCOPE_API_KEY`。可将业务空间 ID 设为 `DASHSCOPE_WORKSPACE_ID` 以使用专属域名，省略时使用该地域的公共 DashScope 域名。环境变量应对 Codex 进程可见，若修改了系统或用户变量，可重启 Codex 后再检查。

```powershell
python -X utf8 scripts/tts.py check --provider dashscope
python -X utf8 scripts/tts.py synth --provider dashscope --model qwen3-tts-flash --voice Cherry --text '听一听这段示例。' --output qwen.wav
```

默认使用北京 `cn-beijing`、`qwen3-tts-flash` 和 `Cherry`。新加坡凭证请加 `--region ap-southeast-1`。使用[非实时 Qwen-TTS HTTP 接口](https://help.aliyun.com/zh/model-studio/qwen-tts-api)，每段最多 600 字符，按模型原速合成。避免使用实时模型名或指定其他语速。

## 可选配置

将所需配置节合并到已有配置文件。两个服务的单次网络操作超时默认 120 秒，可用 `--timeout` 调整。

```json
{
  "aliyun": {"voice": "xiaoyun", "speed": 1.1},
  "dashscope": {"region": "cn-beijing", "model": "qwen3-tts-flash", "voice": "Cherry"}
}
```
