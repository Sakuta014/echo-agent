# Echo Agent

个人语音助手。Python 服务端和客户端共用一个仓库，通过网络协议交互。Web 端用于调试，后续 Android 端负责日常语音交互和设备授权。

## 本地测试

安装 Python 3.11+，在仓库根目录运行以下命令，无需 API 密钥或额外依赖。

```sh
python -m server
```

用 Chrome 打开 http://127.0.0.1:8000 ，点击「开始录音」并允许麦克风访问。说几句话，点击「停止并回传」，再用播放器试听。页面显示音频大小和 HTTP 往返时间。

当前只验证录音、上传、回传与播放。服务端仅监听本机，不保存录音。单次录音最多 15 秒，上传上限 2 MiB。请勿将此调试服务直接暴露到公网。

## 模块与计划

- `server/` 提供 Python 服务。下一步接入流式 ASR → 文本 Agent → TTS，独立实现文本工具循环和会话管理。
- `clients/web/` 提供浏览器音频测试页。接入模型后展示转写、文本增量和首音频延迟。
- `tests/` 验证 HTTP 接口，可用 `python -m unittest discover -s tests` 运行。
- 计划在 `clients/android/` 增加 Kotlin 客户端，复用服务端协议。模型密钥仅在服务端配置。

## Alicization 任务委派

语音协调、TWS 和 TTS 保留在上游 [Alicization](https://github.com/kkcc-1/Alicization/tree/d6af9bbaea96e81268ebee0514ecef401beebae0)。Git 子模块固定版本，升级时先运行回归测试。上游代码和模型授权分别见该仓库的 LICENSE、NOTICE 和 THIRD_PARTY_NOTICES.md。

- `packages/echo_harness/` 定义独立的文本 Reasoner 接口。当前 LoopbackReasoner 仅返回带标记的原文，不调用模型或工具。
- `integrations/alicization/` 把上游后台委派接口映射到 Reasoner。每个会话允许一个运行中的任务，忙时拒绝新任务。取消按会话和任务编号匹配。任务只驻留内存。
- `loopback.yaml` 是供测试使用的配置片段。上游通过 backend.factory 加载适配器。当前使用会话级 run_handoff，未启用独立 AgentTaskHost。Web 音频回环和后台委派仍是两条独立的测试链路。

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
