# 本机 GPT-SoVITS

技能调用 [GPT-SoVITS 官方 api_v2.py](https://github.com/RVC-Boss/GPT-SoVITS/blob/main/api_v2.py) 的 `POST /tts`，使用服务当前加载的权重，接收非流式 WAV。服务已启动时直接调用。需要手动启动时，在已配置好模型和依赖的 GPT-SoVITS 项目根目录运行以下命令。

```powershell
python api_v2.py -a 127.0.0.1 -p 9880 -c GPT_SoVITS/configs/tts_infer.yaml
```

使用自己的或已获授权的清晰单人录音，建议 3 至 10 秒。`--prompt-text` 填写录音中的原话，`--text` 填写要生成的新内容。[官方推理代码](https://github.com/RVC-Boss/GPT-SoVITS/blob/main/GPT_SoVITS/TTS_infer_pack/TTS.py) 中 V3、V4、V5 需要提供录音原文。以下示例在技能目录运行，请替换路径和原文。

```powershell
python -X utf8 scripts/tts.py synth --provider sovits --ref-audio 'D:\声音\参考.wav' --prompt-text '春天到了，窗外的玉兰花开了。' --text '欢迎收听今天的节目。' --output '开场.wav'
```

常用设置可放入配置文件的 `sovits` 节。

```json
{
  "sovits": {
    "endpoint": "http://127.0.0.1:9880",
    "ref_audio": "D:/声音/参考.wav",
    "prompt_text": "春天到了，窗外的玉兰花开了。",
    "prompt_lang": "zh",
    "text_lang": "zh",
    "speed": 1.0,
    "timeout": 120
  }
}
```

- 默认地址为 `http://127.0.0.1:9880`，也接受带 `/tts` 的地址。只连接回环地址，`localhost` 使用 IPv4。请确认端口对应 API 服务。WebUI 页面不能直接接收该请求。
- 客户端只传递参考文件路径，服务进程需能读取该文件。Docker 或 WSL 中的路径不同时，将 `ref_audio` 换为 `server_ref_audio`，例如 `/data/参考.wav`，命令行用 `--server-ref-audio`。此时需提前挂载文件，客户端无法检查容器内的路径。
- `--prompt-lang` 表示录音语言，`--text-lang` 表示新文本语言，默认均为 `zh`。英文用 `en`，日语用 `ja`，其他语言按已加载模型支持的代码填写。语速 `--speed 1.0` 为原速。
- 首次推理超时可提高 `--timeout` 秒数。遇到 HTTP 400，优先检查服务端路径、音频时长、原文和语言代码。服务端控制台可能打印输入内容，分享日志前请脱敏。
