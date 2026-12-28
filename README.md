# Echo Agent

单轮中文语音助手。浏览器通过 WebSocket 连接 Python 服务。录音时展示中间转写，手动结束后用最终文本调用一次 LLM，完整回答交给 Breeze 流式合成并边收边播。没有自动判停、长期记忆、工具循环或 TWS。

云端实测记录与复测步骤见 [HANDOFF.md](HANDOFF.md)。

## 快速开始

在仓库根目录使用 Python 3.12。常规 Web 测试不需要 GPU 或 Alicization 子模块。

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m server
```

打开 http://127.0.0.1:8000 ，使用新版 Chrome。服务从启动进程的环境读取密钥，调整后重启。变量清单见 [.env.example](.env.example)。不会自动加载 .env。如需文件配置，在本地创建自己信任的 .env，填写实际值，运行 `set -a; . ./.env; set +a` 后再启动。不要用空值覆盖已有密钥。云环境使用 HTTPS 代理时，在启动前执行 `export WSS_PROXY="$HTTPS_PROXY"`。

| 测试 | 操作 | 所需变量 |
| --- | --- | --- |
| 本地回环 | 访问 /loopback，录制后试听原声 | 无 |
| 语音试听 | 输入文字，直接播放 Breeze 语音 | TTS |
| 文字对话 | 输入问题，显示并朗读模型回答 | TTS、byte_llm（或 LLM_API_KEY） |
| 语音对话 | 开始录音，授权麦克风，结束并发送 | 以上两项、BYTE_PLUS（或 VOLC_API_KEY） |

- [字节双向流式 ASR](https://www.volcengine.com/docs/6561/1354869) 使用 bigmodel_async。默认 VOLC_RESOURCE_ID 为 volc.seedasr.sauc.duration（2.0 小时版），请按实际开通的资源调整。旧控制台改设 VOLC_APP_ID 和 VOLC_ACCESS_TOKEN。音频按 16 kHz 单声道 PCM16LE 上传，每包约 200 ms，录音上限 60 秒。
- 方舟默认使用 `LLM_BASE_URL=https://ark.cn-beijing.volces.com/api/v3` 和 `LLM_MODEL=doubao-seed-2-2-turbo-261215`。方舟专用变量为小写 `byte_llm`。ASR 的 `BYTE_PLUS` 无法用于方舟。
- **升级注意**：通用 `LLM_API_KEY` 优先，发送到当前配置的地址。旧版用它访问 DeepSeek 的用户请先显式设置 `LLM_BASE_URL=https://api.deepseek.com` 和 `LLM_MODEL=deepseek-flash`。仅设置 `DEEPSEEK_API_KEY` 仍自动使用 DeepSeek。切换本地 Qwen 等兼容服务时请同时指定地址、模型和对应的通用密钥，地址填到 /chat/completions 前一级。
- [Breeze TTS 2](https://docs.breezeblue.ai/guides/text-to-speech) 使用环境变量 TTS。默认中文音色浅夏余音，可通过 BREEZE_VOICE_ID 修改。每次最多合成 1000 字，输出为 24 kHz 单声道 PCM16LE。
- 语音对话把录音发到字节、转写发到所选模型、回答发到 Breeze。服务不写入音频或文本文件。取消会关闭本次连接并停止播放，已提交的请求仍可能计费。仅供本地调试，勿暴露到公网。
- 首包计时从点击结束或发送到浏览器收到第一段合成音频。语音试听只包含 TTS 链路。

## 扩展和测试

在 server/providers 中实现 ASR.recognize 或 TTS.stream 并注册。通过 ASR_PROVIDER 和 TTS_PROVIDER 选择实现，当前分别为 volc 与 breeze。添加新实现时同步更新 server/app.py 的配置状态。前端每轮新建 /api/turn 连接，先发 JSON（mode 为 voice、text 或 preview，后两者带 text）。语音模式再发二进制 PCM，最后发送字符串 stop。服务端交替发送 JSON 事件与二进制 PCM，tts 事件携带采样率，done 表示传输结束。

`python -m unittest discover -s tests -v` 使用本地模拟服务覆盖三段协议，不需要密钥。Web MVP 直接调用 packages/echo_harness/chat.py 的 ChatReasoner，绕过上游 GPU 服务。上游适配器可以用相同 Reasoner，在 loopback.yaml 的 backend 下添加 `kwargs: {mode: chat}`。这只替换委派后端，上游语音服务未接入这些云端音频适配器。

## Alicization 任务委派

语音协调、TWS 和 TTS 保留在上游 [Alicization](https://github.com/kkcc-1/Alicization/tree/d6af9bbaea96e81268ebee0514ecef401beebae0)。Git 子模块固定版本，升级时先运行回归测试。上游代码和模型授权分别见该仓库的 LICENSE、NOTICE 和 THIRD_PARTY_NOTICES.md。

- `packages/echo_harness/` 定义独立的文本 Reasoner 接口。默认 LoopbackReasoner 仅返回带标记的原文，不调用模型或工具。
- `integrations/alicization/` 把上游后台委派接口映射到 Reasoner。每个会话允许一个运行中的任务，忙时拒绝新任务。取消按会话和任务编号匹配。任务只驻留内存。
- `loopback.yaml` 是供测试使用的配置片段。上游通过 backend.factory 加载适配器。当前使用会话级 run_handoff，未启用独立 AgentTaskHost。Web 语音和上游后台委派仍是两条独立的测试链路。

在项目根目录使用 Python 3.12。Git 克隆版先执行 `git submodule update --init vendor/Alicization`。ZIP 版不包含上游文件，请改用以下两条命令获取对应源码。

```sh
git clone https://github.com/kkcc-1/Alicization.git vendor/Alicization
git -C vendor/Alicization checkout --detach d6af9bbaea96e81268ebee0514ecef401beebae0
```

在 Linux 或 macOS 上运行离线委派测试，无需 GPU 或模型密钥。这里安装的依赖仅供测试，完整语音服务请参考上游文档。

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r integrations/alicization/requirements-test.txt
PYTHONPATH=vendor/Alicization/src python -m unittest integrations.alicization.test_backend -v
```
