# 三段式语音 MVP 交接

当前采用 Think-First 双流。先运行 git submodule update --init vendor/Alicization。方舟 Harness 使用 Seed 2.2 Turbo，Talker 默认使用 Seed 2.1 Lite（可由 TALKER_MODEL 覆盖）。两次云端复测均通过，合成输入“请问中国的首都是哪里？”，均回答“中国的首都是北京。”。从发送 stop 到收到首包 PCM 分别为 4.84 秒和 2.57 秒，均包含 ASR 收尾、两路模型和 Breeze。短问题均在 harness.done 后进入 talker.final。

## 通话级 ASR

浏览器默认在麦克风授权后请求 `/api/turn?persistent=1&continuous=1`。Silero 默认在静音 512 ms 提交，支持切换 Smart Turn V3.2，服务端 end_window_size=500 和二遍识别控制分句定稿。全量结果按本轮音频起点过滤，使用分句结束时间去重。播放时打断只取消回复，录音时取消则重置 ASR。静音和播放期间由 Echo 发送零值 PCM，可能持续计费。设置 ASR_CONTINUOUS=0 重启并刷新可回退。未验证数小时通话的服务时限和账单。

在云环境执行 `WSS_PROXY="$HTTPS_PROXY" python -m scripts.compare_asr`。脚本调用 Breeze 合成两段语音，再分别使用独立连接和提前 2.5 秒启动的长连接重放，会计费。一次样本如下，单位为毫秒。

| 输入 | 逐轮首字 | 持续首字 | 逐轮 stop 到定稿 | 持续 stop 到定稿 |
| --- | ---: | ---: | ---: | ---: |
| 你好 | 2034 | 578 | 1105 | 290 |
| 中国的首都是哪里 | 2418 | 806 | 296 | 369 |

两个模式的识别配置不同，差值包含预热、分句方式和网络波动。另用本地 WebSocket 测试客户端通过完整双模型链路连续发送上述两个问题，只有一次 ASR 握手，两轮均收到独立转写、PCM 和 done。未覆盖真实浏览器的声学回声及播放体验。

## Breeze 双向输入

同一条回复只使用一个合成轮次，最终回复按可朗读文本增量追加。思考期间仍需等待引擎确认。取消会关闭未完成的合成连接。

真实接口单测中，首包 PCM 在 turn.started 后 0.71 秒到达，turn.end 在 2.53 秒发出。通过持久连接连续发送两个文字问题，长答共 64 次文本更新，第 32 次更新后已收到音频（3.672 秒），最后一次文本更新在 3.905 秒。短答首包约 3.13 秒，晚于最后一次更新。两轮均收到 done。此处从发送文字问题计时，不含 VAD 和 ASR，未做改动前后的同条件延迟对照。

## 在云环境复测

使用 Python 3.12，安装 requirements.txt 并确保 ffmpeg 在 PATH 中。三项凭据由环境注入，无需写入仓库。先确认没有遗留的本地 Qwen 地址、模型或通用密钥覆盖云端配置。

| 阶段 | 当前变量 | 已验证配置 |
| --- | --- | --- |
| 字节流式 ASR 2.0 | BYTE_PLUS | bigmodel_async，volc.seedasr.sauc.duration，16 kHz 单声道 PCM16LE |
| 火山方舟 | byte_llm（小写） | https://ark.cn-beijing.volces.com/api/v3，Harness 用 doubao-seed-2-2-turbo-261215，Talker 用 doubao-seed-2-1-lite-260915 |
| Breeze TTS 2 | TTS | breeze-tts-2.6，24 kHz 单声道 PCM16LE |

ASR 优先读取 VOLC_API_KEY，再读取 BYTE_PLUS，最后尝试旧版 APP ID 和 Access Token。LLM_API_KEY 优先于 byte_llm。只有默认方舟地址会使用 byte_llm。切换供应商前请核对通用密钥与地址是否匹配。/api/config 只反映配置是否存在，无法验证鉴权与额度。

```sh
python -m unittest discover -s tests -v
export WSS_PROXY="$HTTPS_PROXY"
python -m scripts.smoke_voice
```

第一条命令离线运行，25 项通过。最后一条会实际调用一次 ASR、多次 LLM 和 Breeze，可能计费。脚本在本机临时端口启动应用，先通过 preview 合成固定问题，再用 ffmpeg 重采样，每 200 ms 通过 /api/turn 的 voice 模式发送一包，最后发送 stop。脚本检查事件顺序、采样率和非空 PCM，语义需对照输出确认。音频只保留在内存中。

## 历史实测结果与边界（89855ec）

方舟直接调用返回“方舟测试成功”。第二轮整链最终转写为“请问中国的首都是哪里？”，回答为“中国的首都是北京。”。两轮从发送 stop 到测试客户端收到首包分别为 4.25 秒、3.73 秒，回答音频分别为 2.48 秒、2.40 秒。两次均收到 done。耗时仅为当次观测。

尚未用真实麦克风和扬声器验收。下一步在本机启动 python -m server，用 Chrome 打开 http://127.0.0.1:8000 ，检查录音授权、中间转写、结束发送、连续播放与取消。云端若卡在 ASR，先确认启动服务的进程已继承 WSS_PROXY，再检查资源 ID。方舟鉴权失败时检查独立的方舟密钥，不要复用 BYTE_PLUS 或打印凭据。

## 等待期补充与播放中插话

浏览器在持久 WebSocket 发送 `{"type":"overlap"}`、PCM、`stop`。服务端独立识别任务用会话锁复用连续 ASR，返回 `overlap.partial` 和 `overlap.final`。不会从中间文本启动模型。浏览器按起话时是否已有首包区分等待和播放，保留 ASR 定稿等待期间的后续帧。旧回复可在后台继续生成。确认新内容后，浏览器走现有取消协议并通过 text 模式提交已定稿文字，合并时排除重复历史。TWS 的 Thinker First 和 Talker First 调度不变。

分类在 `integrations/alicization/overlap.py`，默认加载一次内置 V3EN。纯 ASCII 且带字母的转写使用英文权重，其他使用中文。明确叫停、整句附和、短纠正和疑问等优先走规则，其余结合 OverlapJudge 与中文附和过滤。部分文本用 sustained=True，只有定稿能触发换轮。发送 overlap 时可指定 judge=rules。模型不读取前文或音调。使用 `PYTHONPATH=. python scripts/compare_overlap.py` 复测文本分类。回归运行 `python -m unittest discover -s tests`。装有 Playwright 和 Chromium 时运行 `PYTHONPATH=. python tests/overlap_browser.py`，浏览器测试注入 VAD 帧与模拟上游，覆盖等待补充时旧音频到达、两次附和、改口、叫停。真实字节 ASR 另测通过同一连接上“你好”后等待期间识别“请查一下现在北京几点”。仍需真机外放和回声测试。

## Smart Turn V3.2

Docker 重建会安装 ONNX Runtime 和校验过的模型。直接运行时重新安装 requirements.txt，执行 `python scripts/fetch_vad.py` 并重启。模型加载状态见 `/api/config` 的 `smart_turn`。服务端 CPU 双线程推理，使用 NumPy 提取 Whisper 特征，无需 PyTorch。输入取自原有 WebSocket 的本轮 PCM，不额外上传音频。首轮检查和复查都不结束 ASR。客户端用递增 id 忽略过期评分，仅在提交时发送 `endpoint.stop` 和实际静音毫秒数。旧客户端的 stop 仍按 512 ms 处理。首检超时在静音 512 ms 提交，复查超时在 896 ms 提交。网页显示的往返耗时包括排队和通信。

回归执行 `python -m unittest discover -s tests`、`node tests/endpoint.mjs` 和 `PYTHONPATH=. python tests/overlap_browser.py`。在需要自定义证书的代理环境构建时可传 `docker build --secret id=build_ca,src=/etc/ssl/certs/ca-certificates.crt -t echo-agent-web .`，证书只挂载到构建步骤。
