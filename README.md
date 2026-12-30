# Echo Agent

点击一次「开始通话」，授权麦克风后即可连续对话。停顿后，Harness 流式生成回答要点，Alicization 的 TwsTurnEngine 默认按 Thinker First 策略调度独立的 Talker 请求，Breeze 在同一轮内持续接收文本并流式返回音频。浏览器通过 WebSocket 回传已播样本数。短回答也经过 Talker。长回答可在 Harness 完成前开口，具体取决于两路模型速度。支持时钟、搜索、天气、设备计算和个人记忆检索，未接入 VoxTurn 或 Realtime。

云端实测记录与复测步骤见 [HANDOFF.md](HANDOFF.md)。

## 连续通话

浏览器在 Web Worker 中运行 Silero VAD v5，每 32 ms 检测一次人声。「延迟调试 → 语音判停」可选择 Smart Turn V3.2 或固定静音 512 ms，下一轮生效。音量只用于波形显示。Docker 构建时会下载并校验模型和 ONNX Runtime Web，运行时从本机加载。等待回复时连续约 128 ms 人声、播放中连续约 224 ms 较强人声触发插话识别。点击「打断」可直接取消。背景噪声、外放回声和长停顿可能误触发。静音会提交已录入的片段，挂断会关闭麦克风并取消当前请求。

默认沿用 512 ms 固定判停。也可手动选择 [Pipecat Smart Turn V3.2 CPU](https://huggingface.co/pipecat-ai/smart-turn-v3)（INT8，8.68 MB，BSD-2-Clause）。静音 224 ms 后服务端用本轮最近 8 秒音频判断是否说完。完成分数 ≥ 0.5 就提交，低于阈值则在 608 ms 再检查，最长等到 1024 ms 静音。用户继续说话会使之前的判断失效。模型缺失或首次判断超时回退到固定 512 ms。插话仍使用 512 ms。字节连续 ASR 仍须定稿才启动 Thinker 和 Talker。

等待时可以补充，播放时可以插话。两种首句模式都适用。

- 在首包前开始补充“查天气”后的“北京”，先暂缓播放，等补充定稿后取消旧回复，把两句合并为一个用户问题重新请求。合并超过 2000 字时以历史加新问题提交。已执行的工具不会回滚，重新生成可能重复查询。
- 播放中说“好的好的”“嗯嗯”“是”保留原回复，不进历史。说“好的，改成上海”会转入新问题。单独说“停”“别说了”会取消，不再请求回答。空闲时正常处理任何短句。
- 「延迟调试 → 插话判断」默认 V3EN + 规则，可切回纯规则，下一次插话生效。勾选「逐轮提示词」会记录最近 12 次插话原文、模型打断分数、阈值、判断耗时及最终动作，取消勾选清空。模型本地运行，缺失或异常时退回规则。部分识别只用于显示及临时暂停，最终定稿才决定是否换轮。附和与真正回答可能同词，识别误差也会影响判断。

浏览器默认使用 `/api/turn?persistent=1&continuous=1`。麦克风授权后，Echo 为本次通话建立一条字节 ASR 连接。发言时传送 160 ms 音频包。等待、静音及播放期间由服务端发送全零 PCM，不上传这段时间的麦克风原声。**静音也可能计入音频时长**，结束通话请挂断。设置 `ASR_CONTINUOUS=0` 并重启服务、刷新页面可恢复每轮建连。

本地 Silero 判停后，浏览器发送 stop。字节二遍识别使用 500 ms 的分句窗口。Echo 从全量 utterances 中按结束时间排除旧轮，合并本轮 definite 已定稿的分句后调用一次 Harness。两个判停过程同时进行。未定稿的文字只展示，提交后 3 秒仍未定稿会重置识别并提示重说。连接中断后最多重连一次，仅回放本轮暂存在内存中的音频。手动取消录音时丢弃当前识别流，避免串入下一轮。

Breeze 在识别时提前连接，跨轮复用，每条回复使用独立的 turn_id。播放中打断使用 cancel/cancelled 消息隔离旧回复，保留通话和 ASR 连接。挂断时释放连接。仅带 persistent=1 的客户端沿用每轮独立识别。未带 persistent 参数的客户端保持单轮协议。方舟两路请求使用 HTTPS + SSE，读完响应并复用连接池。浏览器向两路模型传递最近最多 6 轮记录（序列化后最多 12000 字节），中断的回复整段不带入。页面最多显示 60 条消息，挂断后可回看，开始新通话时清空。文字对话和语音试听仍按单次请求运行。

本地验证可先说「我叫小林」，等回复后问「我叫什么」，再在朗读时插话。观察对话记录、调度阶段和首包耗时。

## Agent Loop

在「文字对话」或「语音通话」中问「请查一下现在北京几点」。支持 OpenAI 风格流式 function calling 的模型可以选择调用 `current_time`。在网页轨迹中查找「调用 current_time · 完成 current_time」，确认模型实际使用了工具。时间来自服务器系统时钟，按指定 IANA 时区转换。模型不支持工具或需要对比延迟时，在环境中设置 `HARNESS_TOOLS=0` 并重建容器。工具调用会增加模型请求和费用。

- `packages/harness/agent.py` 参考 [Pi Agent Loop](https://github.com/earendil-works/pi/blob/main/packages/agent/src/agent-loop.ts) 用 Python 实现。调用方注入流式模型与工具。一次 run 使用独立消息列表，逐步执行模型请求、工具回填和后续请求，最多 6 步、12 次工具调用。最后一步不再执行新工具。跨轮仍沿用浏览器历史。
- `packages/harness/tools.py` 只执行显式注册的工具，按顺序校验参数、执行并返回结果。每次限时 10 秒。具体工具位于 `packages/tools/`。Android 操作只在测试中模拟，目前未接入设备。
- `packages/llm/agent_model.py` 转换消息协议。OpenAI 兼容适配器按 index 拼接工具参数，收到完整的 tool_calls 结束标识后才交给循环。普通文本保持流式传递，无需额外的模型路由请求。
- `integrations/alicization/tws_backend.py` 将文本增量交给 Alicization。工具轨迹展示名称、阶段、执行位置和耗时。设备端只接收本次工具所需的参数。结果回填给 Harness 模型。Talker 无工具执行权限。模型可以转述结果，工具调用前输出的普通文本也会实时进入要点流。
- 运行 `python -m unittest discover -s tests` 可离线验证多步调用、参数错误、取消、截断处理和语音链路。

## 桌面端与设备工具

在仓库根目录运行以下命令。Python 启动器只使用标准库，PC 端需要 Edge、Chrome 或 Chromium。服务端沿用下文的 Docker 与密钥配置。

```sh
git submodule update --init vendor/Alicization
docker compose up -d --build --wait
python -m clients.desktop
```

Windows 也可在服务启动后双击 `clients/desktop/Echo.cmd`。首次通话需授权麦克风。客户端使用独立应用窗口，共用 Web 界面和音频链路。窗口有焦点时 Alt+Enter 接通或挂断，Alt+M 静音或恢复，Esc 打断当前回复。精简视图只显示通话、波形与状态，窗口尺寸能否自动调整取决于浏览器。关闭窗口会结束通话，Docker 服务继续运行。

| 执行位置 | 工具 | 试用方式 |
| --- | --- | --- |
| 本机 | calculator | “请用计算器算一下 128 乘以 7 再打八五折。” 使用 JS 浮点四则、括号和整数幂，不适合财务精算。 |
| 本机 | memory_search | 展开「工具与本机记忆」，每行保存一条，例如「咖啡不加糖」。再问「查一下记忆，我喝咖啡加糖吗？」 |
| 服务端 | web_search | “搜索 DeepSeek 官网。” 默认使用免密钥 Bing RSS，部分网络可能无结果或相关性差。设置 TAVILY_API_KEY 切换到 Tavily，可能计费。 |
| 服务端 | get_weather | “上海明天会下雨吗？” Open-Meteo 提供当前天气和今明后三天预报，常用城市直接定位，其他城市需访问其地理编码服务，同名城市使用首个结果。 |
| 服务端 | current_time | “北京现在几点？” |

桌面端配置目录为 `~/.echo-agent/desktop`，与普通浏览器隔离。记忆仅检索手动保存的笔记，按关键词匹配，最多返回 3 行，每行前 300 个字符。原文以明文存放在该客户端 localStorage 中，清空后保存即可删除。查询命中的片段会进入服务端和云端模型的上下文，回答可能引用它们。不要保存敏感内容。搜索关键词与天气位置会发往第三方，如需关闭联网工具可设置 `HARNESS_ONLINE=0`。旧配置 `HARNESS_CLOCK=0` 在未指定 HARNESS_TOOLS 时仍关闭全部工具。

每轮起始消息中的 `device_tools` 只声明名称，参数规范固定在服务端。只有客户端声明过的白名单工具会暴露给模型。服务端在原 WebSocket 上发送 `device.call`，客户端按请求 ID 返回 `device.result`。5 秒超时，迟到、重复和跨连接结果不生效。旧客户端仍可只用服务端工具。延迟表中的工具累计包含设备通信往返，可能计入 Harness 要点首字，不能重复相加。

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

- [字节双向流式 ASR](https://www.volcengine.com/docs/6561/1354869) 使用 bigmodel_async。默认 VOLC_RESOURCE_ID 为 volc.seedasr.sauc.duration（2.0 小时版），请按实际开通的资源调整。旧控制台改设 VOLC_APP_ID 和 VOLC_ACCESS_TOKEN。音频按 16 kHz 单声道 PCM16LE 上传，浏览器每包约 160 ms，每轮最长约 60 秒，通话可持续多轮。
- 方舟默认使用 `LLM_BASE_URL=https://ark.cn-beijing.volces.com/api/v3` 和 `LLM_MODEL=doubao-seed-2-2-turbo-261215`。方舟专用变量为小写 `byte_llm`。ASR 的 `BYTE_PLUS` 无法用于方舟。
- **升级注意**：通用 `LLM_API_KEY` 优先，发送到当前配置的地址。旧版用它访问 DeepSeek 的用户请先显式设置 `LLM_BASE_URL=https://api.deepseek.com` 和 `LLM_MODEL=deepseek-flash`。仅设置 `DEEPSEEK_API_KEY` 仍自动使用 DeepSeek。切换本地 Qwen 等兼容服务时请同时指定地址、模型和对应的通用密钥，地址填到 /chat/completions 前一级。
- [Breeze TTS 2.6](https://docs.breezeblue.ai/guides/bidirectional-text-to-speech) 使用环境变量 TTS。默认中文音色浅夏余音，可通过 BREEZE_VOICE_ID 修改。每次最多合成 1000 字，输出为 24 kHz 单声道 PCM16LE。
- 语音对话把录音发到字节、转写发到所选模型、回答发到 Breeze。服务不写入音频或文本文件。取消会关闭本次连接并停止播放，已提交的请求仍可能计费。仅供本地调试，勿暴露到公网。
- 首包计时从自动判停或点击发送到浏览器收到第一段合成音频。语音试听只包含 TTS 链路。

## 扩展和测试

### 目录分工

- `packages/asr/providers/volc/` 实现火山引擎流式识别。
- `packages/llm/providers/` 包含 `volc/`、`deepseek/` 和 `openai_compatible/`。前两者复用后者的流式 HTTP 实现。Harness 和 Talker 可分别选择供应商和模型。
- `packages/tts/providers/breeze/` 通过 `stream_input` 并行发送文本和接收 PCM。一条回复只发一次 turn.start，随后多次 text.append，生成完成后发一次 turn.end，收完 turn.done 再复用连接。试听仍可用 stream(text)。
- Talker 的最终回复通过 Alicization SpokenPipeline 过滤后增量发送，不等句末标点，由 Breeze 决定出声时机。思考期间的临时表达只发送引擎已确认的片段，避免读出撤回内容。网页 reply 事件仍携带累计全文。

- `packages/harness/agent.py` 生成公开要点，`packages/talker/text.py` 负责口语表达。Harness 接收文本与结构化工具调用，Talker 仅接收文本输出。方舟默认由 Harness 使用 Seed 2.2 Turbo，Talker 使用 Seed 2.1 Lite（`doubao-seed-2-1-lite-260915`）。在方舟地址下，LLM_MODEL 不覆盖 Talker，需用 TALKER_MODEL 指定。可分别设置 HARNESS_PROVIDER、TALKER_PROVIDER（volc、deepseek 或 openai_compatible），以及各自的 _MODEL、_BASE_URL 和 _API_KEY。自定义地址需显式提供模型与密钥。不同端点之间不会自动转发原密钥。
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

### 查看每轮模型输入并对照 TWS

在「延迟调试 → 每轮首句」切换策略。语音和文字均在新一轮开始时读取设置，通话中可以切换。串行对照优先，勾选期间暂停并行开场。语音试听不调用模型。

- **Thinker First**（默认，`first_segment=think_first`）等到可用要点后再发起表达。
- **Talker First**（`first_segment=speak_first`）每轮并发发起 Thinker 和一次 Talker 开场。开场只看到历史和当前问题，回答要点为空。Talker 从 `packages/talker/text.py` 的中文候选句中选择，未匹配就跳过。若 Thinker 先完成，开场可能被取消。已采纳开场会传给后续 Talker 的「已说」。这可能增加一次计费请求，首包可能只有应答语。

在「延迟调试」中勾选「逐轮提示词」，再发送文字或开始说话。打开每条请求的「查看完整 messages 和工具定义」。查天气时，先看第二次 Thinker 请求中的 tool 消息，再看 Talker 分段的「回答要点」和「已说」。生成结束后核对「采纳分段」「TTS 读取首段」和服务端首包的顺序。中途打断可能只留下输入。

用同一段文字再测一次，勾选「串行对照（等 Thinker 完成）」后只走收尾表达。提示词与串行对照开关默认关闭，在下一轮生效。调试信息包含历史消息和工具数据，只发给当前连接，页面最多展示 12 轮。取消勾选会清空展示，请勿分享含隐私的截图或 WebSocket 记录。见[天气对照记录](docs/latency/2026-12-29.md#2026-12-30-天气工具与-tws-对照)。
