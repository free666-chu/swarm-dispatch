# CHANGELOG

## v1.2.1 — 2026-12-27

补齐 Harness 模式的运行前提，发行包改为开箱可跑。

### 变更
- `agent_sdk/` 并入本仓库，与 v1.2.1 同属一个版本，不再单独建仓库、不再单独发版本号。
- 桥接层查找顺序固定为四级：已 `pip install` 的 agent_sdk → 环境变量 `SWARM_AGENT_SDK_PATH` → 程序目录下的 `agent_sdk/` → 程序目录同级的 `agent_sdk/`，命中条件是目录内存在 `agent_sdk/__init__.py`。
- 发行包与源码树结构统一：解压后 `agent_sdk/` 位于顶层，与 `swarm/`、`ui/` 并列，Harness 模式开箱可跑。
- README（中/英/繁/日）与 `安装说明.md` 去掉外链仓库与克隆步骤，改为「仓库自带、无需额外获取」。
- 代码侧不变，`standard` 模式与旧会话目录继续兼容。

## v1.2.0 — 2026-12-27

Harness 模式重做：从自研的工具循环换成「架构师拆任务 → 每任务一个独立 Agent 引擎并行 → 集成任务拼成品」。

### 新增
- **`swarm/planner.py`**：架构师角色。把一句话需求拆成 2-5 个可并行的模块任务，规则是任务之间文件不重叠、非集成任务写死接口签名、恰好一个集成任务负责接线与冒烟测试；拆不动就退回单任务，不阻塞运行。
- **`swarm/agent_sdk_bridge.py`**：把 agent_sdk（仿 Claude Agent SDK 的多模型框架）接进蜂群。一次性调用走它的 Provider 层，Harness 循环走它的 AgentEngine；模型前缀自动翻译（`local/` → `openai/`、`lm_studio/` → `lmstudio/`、`dashscope/` → `qwen/`）。
- Harness 模式下每个任务拥有独立 AgentEngine：自己的循环、工具集、会话记录与系统提示词，原生工具调用（Read / Write / Edit / Bash / Glob / Grep / WebSearch / WebFetch），互不干扰。
- 重复调用保护：同一工具、同一参数连续调用到第 3 次直接拦下，要求换做法。

### 改进
- Harness 的判定标准改成「工作区里有真实文件 + 能跑出结果」，最终回答只做简短汇报，不再产出一篇方案文档。
- 控制台事件流新增工具调用明细（工具名、参数摘要、执行结果）。
- 网页控制台补充 Harness 模式的说明与任务面板跳转。
- GitHub 仓库补齐源码：`swarm/`、`ui/`、启动与部署脚本本次一并入库，不再只放文档与发行包。

### 兼容性
- `standard` 模式行为不变，旧配置、旧会话目录、`--resume` / `--append` 均可用。
- Harness 模式依赖 agent_sdk（未随本仓库分发，需放在程序目录同级或设 `SWARM_AGENT_SDK_PATH`）；没有它时 `standard` 模式照常工作。
- `SWARM_HARNESS_STEPS` 仍是循环上限（默认 30）。

## v1.1.0 — 2026-12-25

新增「Harness 执行模式」：从「分工写文档」升级为「真的把活干完」。

### 新增
- **Harness 模式**（`swarm/harness.py`）：真正的 Agent 循环 —— 思考 → 调工具 → 观察结果 → 继续，直到任务完成。产出是工作目录里真实存在的文件，而不是一段回答。
  - 文件类工具：`list_dir` / `read_file` / `write_file` / `edit_file`
  - 执行类工具：`run_python` / `run_python_file` / `run_shell`
  - 网络类工具：`web_search` / `web_fetch` / `browser_dom` / `browser_screenshot`
  - 交付类工具：`make_pptx` / `make_xlsx` / `make_image`
  - 循环上限 `SWARM_HARNESS_STEPS`（默认 30 步），一次一个工具调用，控制上下文膨胀
- `run_swarm.py` 在 `SWARM_MODE=harness` 时直接走 harness 循环，不再拆任务图、不再走投票与汇总

### 改进
- **工具解析更宽容**：`[[TOOL]]` / `[TOOL]` / `【TOOL】` / `<TOOL>` / `[[工具]]` 都能识别，小模型写错格式不会直接断掉
- **工具路径统一沙箱化**：相对路径一律落在 `agent_workspace/workspace/`，绝对路径原样使用；`ls` / `cat` / `read` / `write` / `edit` 作为别名
- **`run_python_file` 用带 Office 依赖的本机 Python 执行**，直接跑工作区里的 `.py`，返回 exit code + stdout/stderr
- **本地模型不再被系统代理劫持**：为 `127.0.0.1` / `localhost` / `::1` 自动写入 `NO_PROXY`，修掉 Windows 上 Clash 等代理导致的 `502 litellm.APIError`
- 控制台模式下拉新增 **Harness**，切换模式时保留用户选择；事件流新增「调用工具」类型

### 兼容性
- 默认模式不变（standard），旧配置、旧运行目录、`--resume` 行为保持兼容
- Python 3.11+，Windows 优先，控制台仍只监听 `127.0.0.1:8848`

## v1.0.1 — 2026-12-24
- 修复发布包内缺少 `swarms` 源码导致 `pip install -e` 失败的问题
- 补齐一键部署脚本的依赖检测

## v1.0.0 — 2026-12-24
- 首个发行版：Queen / Builder / Critic / Recorder 四角色协作，任务 DAG、并发抢单、交叉投票、反偷懒质检、五级权限隔离、断点续跑，自带本地网页控制台
