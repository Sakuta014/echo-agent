# Echo Agent

点击一次「开始通话」，授权麦克风后即可连续对话。停顿后，Harness 流式生成回答要点，Alicization 的 TwsTurnEngine 按 Think-First 策略调度独立的 Talker 请求，Breeze 逐段合成。浏览器通过 WebSocket 回传已播样本数。短回答也经过 Talker。长回答可在 Harness 完成前开口，具体取决于两路模型速度。当前未接入 VoxTurn、Realtime 或工具循环。

云端实测记录与复测步骤见 [HANDOFF.md](HANDOFF.md)。

## 连续通话

浏览器在 Web Worker 中运行 Silero VAD v5，每 32 ms 检测一次人声，连续约 736 ms 低于结束阈值后提交。音量只用于波形显示。Docker 构建时会下载并校验模型和 ONNX Runtime Web，运行时从本机加载。提交到首包音频到达期间，麦克风声音不会取消本轮，点「打断」可重新说。播放中持续说话约 224 ms 可打断。背景噪声、外放回声和长停顿可能误触发。静音会提交已录入的片段，挂断会关闭麦克风并取消当前请求。

同一次通话保持麦克风开启，浏览器通过 `/api/turn?persistent=1` 跨轮复用 WebSocket。每轮 ASR 单独建立上游 WebSocket，Breeze 双向 WebSocket 在识别时提前建立，按 turn_id 复用。挂断或打断未完成的请求会关闭连接，避免串音。未带 persistent 参数的客户端保持单轮协议。方舟两路请求使用 HTTPS + SSE，读完响应并复用连接池。浏览器向两路模型传递最近最多 6 轮记录（序列化后最多 12000 字节），中断的回复整段不带入。页面最多显示 60 条消息，挂断后可回看，开始新通话时清空。文字对话和语音试听仍按单次请求运行。

本地验证可先说「我叫小林」，等回复后问「我叫什么」，再在朗读时插话。观察对话记录、调度阶段和首包耗时。

## 快速开始

### Docker Compose 本机部署

在仓库根目录执行以下命令。前端页面、API 和 WebSocket 由同一个容器提供。

```sh
git submodule update --init vendor/Alicization
docker compose up -d --build --wait
```

打开 http://127.0.0.1:8000/ 。无需密钥即可在 http://127.0.0.1:8000/loopback 测试录音回放。
云端通话需要按下表在根目录的 `.env` 中配置密钥，Compose 会在创建容器时读取该文件。修改后运行 `docker compose up -d --force-recreate --wait`。使用 `docker compose down` 停止服务。

### 直接运行 Python

在仓库根目录使用 Python 3.12。不需要 GPU。Web 服务依赖固定版本的 Alicization 子模块。

```sh
git submodule update --init vendor/Alicization  # 已包含子模块源码的解压包可跳过此行
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/fetch_vad.py
python -m server
```

打开 http://127.0.0.1:8000 ，使用新版 Chrome。服务从启动进程的环境读取密钥，调整后重启。变量清单见 [.env.example](.env.example)。不会自动加载 .env。如需文件配置，在本地创建自己信任的 .env，填写实际值，运行 `set -a; . ./.env; set +a` 后再启动。不要用空值覆盖已有密钥。云环境使用 HTTPS 代理时，在启动前执行 `export WSS_PROXY="$HTTPS_PROXY"`。

| 测试 | 操作 | 所需变量 |
| --- | --- | --- |
| 本地回环 | 访问 /loopback，录制后试听原声 | 无 |
| 语音试听 | 输入文字，直接播放 Breeze 语音 | TTS |
| 文字对话 | 输入问题，显示并朗读模型回答 | TTS、byte_llm（或 LLM_API_KEY） |
| 语音对话 | 开始通话，授权麦克风，说完停顿，结束时挂断 | 以上两项、BYTE_PLUS（或 VOLC_API_KEY） |

- [字节双向流式 ASR](https://www.volcengine.com/docs/6561/1354869) 使用 bigmodel_async。默认 VOLC_RESOURCE_ID 为 volc.seedasr.sauc.duration（2.0 小时版），请按实际开通的资源调整。旧控制台改设 VOLC_APP_ID 和 VOLC_ACCESS_TOKEN。音频按 16 kHz 单声道 PCM16LE 上传，每包约 200 ms，每轮最长约 60 秒，通话可持续多轮。
- 方舟默认使用 `LLM_BASE_URL=https://ark.cn-beijing.volces.com/api/v3` 和 `LLM_MODEL=doubao-seed-2-2-turbo-261215`。方舟专用变量为小写 `byte_llm`。ASR 的 `BYTE_PLUS` 无法用于方舟。
- **升级注意**：通用 `LLM_API_KEY` 优先，发送到当前配置的地址。旧版用它访问 DeepSeek 的用户请先显式设置 `LLM_BASE_URL=https://api.deepseek.com` 和 `LLM_MODEL=deepseek-flash`。仅设置 `DEEPSEEK_API_KEY` 仍自动使用 DeepSeek。切换本地 Qwen 等兼容服务时请同时指定地址、模型和对应的通用密钥，地址填到 /chat/completions 前一级。
- [Breeze TTS 2.6](https://docs.breezeblue.ai/guides/bidirectional-text-to-speech) 使用环境变量 TTS。默认中文音色浅夏余音，可通过 BREEZE_VOICE_ID 修改。每次最多合成 1000 字，输出为 24 kHz 单声道 PCM16LE。
- 语音对话把录音发到字节、转写发到所选模型、回答发到 Breeze。服务不写入音频或文本文件。取消会关闭本次连接并停止播放，已提交的请求仍可能计费。仅供本地调试，勿暴露到公网。
- 首包计时从自动判停或点击发送到浏览器收到第一段合成音频。语音试听只包含 TTS 链路。

## 扩展和测试

### 目录分工

- `packages/asr/providers/volc/` 实现火山引擎流式识别。
- `packages/llm/providers/` 包含 `volc/`、`deepseek/` 和 `openai_compatible/`。前两者复用后者的流式 HTTP 实现。Harness 和 Talker 可分别选择供应商和模型。
- `packages/tts/providers/breeze/` 实现 Breeze 流式合成。

- `packages/harness/agent.py` 生成公开要点，`packages/talker/text.py` 负责口语表达。两路分别调用 LLM，只读取可见的 content。默认复用同一个模型部署。可分别设置 HARNESS_PROVIDER、TALKER_PROVIDER（volc、deepseek 或 openai_compatible），以及各自的 _MODEL、_BASE_URL 和 _API_KEY。自定义地址需显式提供模型与密钥。不同端点之间不会自动转发原密钥。
- `packages/runtime/coordinator.py` 编排会话，`runtime/tws/think_first.py` 并发生成和合成，`runtime/playback.py` 维护播放反馈。`integrations/alicization/tws_backend.py` 将两个云端流适配到上游引擎。长回答可能触发多次 Talker 与 TTS 请求，分别计费。
- `server/app.py` 负责 HTTP 和 WebSocket。/api/turn 的 tws 事件提供阶段信息，reply 返回累计文本，tts 提供采样率，二进制为 PCM。浏览器回传 {"type":"playback","samples":已播放的累计采样数}。
- `python -m unittest discover -s tests -v` 运行离线测试。并行测试暂停 Harness，直到客户端收到首包 PCM，再检查续说前缀。真实接口测试见 HANDOFF.md。

新增供应商时，在对应能力的 `providers/<供应商>/` 下实现 `client.py`，并在该能力的 `registry.py` 注册。ASR 和 TTS 的音频协议分别定义在各自的 `base.py`。

## Alicization 任务委派

Web 主链路使用上游 TWS 引擎，独立的后台委派适配器可接入 [Alicization](https://github.com/kkcc-1/Alicization/tree/d6af9bbaea96e81268ebee0514ecef401beebae0)。Git 子模块固定版本，升级时先运行回归测试。上游代码和模型授权分别见该仓库的 LICENSE、NOTICE 和 THIRD_PARTY_NOTICES.md。

- `packages/harness/` 定义独立的文本 Reasoner 接口。默认 LoopbackReasoner 仅返回带标记的原文，不调用模型或工具。
- `integrations/alicization/` 把上游后台委派接口映射到 Reasoner。每个会话允许一个运行中的任务，忙时拒绝新任务。取消按会话和任务编号匹配。任务只驻留内存。
- `loopback.yaml` 是供测试使用的配置片段。上游通过 backend.factory 加载适配器。当前使用会话级 run_handoff，未启用独立 AgentTaskHost。Web 语音和上游后台委派仍是两条独立的测试链路。

在项目根目录使用 Python 3.12。Git 克隆版先执行 `git submodule update --init vendor/Alicization  # 已包含子模块源码的解压包可跳过此行`。ZIP 版不包含上游文件，请改用以下两条命令获取对应源码。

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

## 定位首音延迟

展开「延迟调试」，点击轮次查看服务端时间线。点「导出耗时 JSON」保存本次通话的时间数据，不含转写、回答、音频或密钥。对照测试可先问「一加一等于几」，再问「解释 TCP 三次握手，按顺序说明每一步的作用和失败后果」。长问题也不保证触发提前播报，取决于要点流的内容和速度。

- **仅收尾** 表示本轮只调用了 final Talker。**分段调用** 表示尝试了中途表达，但未观察到 Talker 请求头在 Harness 结束前发出。
- **请求重叠**、**首段提前**、**首包提前** 分别表示 Harness 结束前已经发出 Talker 请求头、得到可合成文本、收到首包 PCM，显示当轮达到的最远一步。首包提前并不等于用户已经听到声音，也不能单独证明相对其他架构的加速幅度。
- 浏览器 metrics.total 从提交计到收到首包，服务端 times 从收到 stop 或文字请求计时。语音的 transcript 是提交后剩余的识别等待。所有字段单位为 ms，未发生的事件不填。首包前被强制断开的轮次可能没有服务端时间线。
- 两路模型分别观察调用到请求头发出、请求头发出到首个非空文本。后者含网络、排队、模型生成等耗时。harness.done 以读取完要点流为准。Breeze 分开记录等待连接、启动一轮、发送文本到收到 PCM。各项只记录首次事件，后续分段不会覆盖。
