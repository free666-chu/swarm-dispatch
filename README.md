<p align="center">
  <img src="https://cdn.jsdelivr.net/gh/free666-chu/swarm-dispatch@main/assets/branding/logo.png" width="150" alt="swarm-dispatch">
</p>

<h1 align="center">swarm-dispatch</h1>

<h3 align="center">把复杂任务拆给一群 Agent：分工、互评、汇总，或者直接干完</h3>

<p align="center">
  <a href="https://github.com/free666-chu/swarm-dispatch/releases/latest"><img src="https://img.shields.io/badge/release-v1.2.0-D4AF37?style=for-the-badge" alt="release"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB?style=for-the-badge&amp;logo=python&amp;logoColor=white" alt="python">
  <img src="https://img.shields.io/badge/platform-Windows-0078D4?style=for-the-badge" alt="platform">
  <img src="https://img.shields.io/badge/agents-4%20roles-D4AF37?style=for-the-badge" alt="agents">
  <img src="https://img.shields.io/badge/console-127.0.0.1%3A8848-1f1f1f?style=for-the-badge" alt="console">
  <img src="https://img.shields.io/badge/License-MIT-0f9c3c?style=for-the-badge" alt="license">
</p>

<p align="center">
  <a href="README.en.md"><img src="https://img.shields.io/badge/English-1f1f1f?style=for-the-badge" alt="English"></a>
  <a href="README.zh-CN.md"><img src="https://img.shields.io/badge/%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-D4AF37?style=for-the-badge" alt="简体中文"></a>
  <a href="README.zh-TW.md"><img src="https://img.shields.io/badge/%E7%B9%81%E9%AB%94%E4%B8%AD%E6%96%87-1f1f1f?style=for-the-badge" alt="繁體中文"></a>
  <a href="README.ja.md"><img src="https://img.shields.io/badge/%E6%97%A5%E6%9C%AC%E8%AA%9E-1f1f1f?style=for-the-badge" alt="日本語"></a>
</p>

<p align="center">
  <a href="#这是什么">这是什么</a> ·
  <a href="#核心能力">核心能力</a> ·
  <a href="#执行模式">执行模式</a> ·
  <a href="#工作原理">工作原理</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#配置项">配置项</a> ·
  <a href="#安全设计">安全设计</a> ·
  <a href="https://github.com/free666-chu/swarm-dispatch/releases">发行版</a>
</p>

---

## 这是什么

swarm-dispatch 是一个跑在 Windows 本机的多智能体编排系统，构建在 [swarms](https://github.com/kyegomez/swarms) 18.0.1 之上，默认接 DeepSeek，也可以换成任何 OpenAI 兼容服务，或直接加载本地 GGUF 模型。

它解决的不是「问一句答一句」，而是两类真实的长任务：

1. **需要分工与互评的长文档**。需求被拆成带依赖的任务图，多个 Builder 并发写作，Critic 交叉评审并投票挑出更好的版本，Recorder 汇总成一份可以直接交出去的成稿。这是 v1.0–v1.1 的架构，现在仍作为 `standard` 模式保留。
2. **需要真的把活干完的工程任务**。任务被拆成若干模块，每个模块交给一个独立运行、带工具的 Agent 去写、去跑、去修，最后由集成任务把模块拼成能跑的东西，产出是工作区里真实存在的文件。这是 v1.2 起的新架构（`harness` 模式）。

全部在本机运行，配一个只监听 `127.0.0.1` 的网页控制台：任务状态、事件流、产出文件都在一处可见。会话数据与密钥存放在程序目录之外，代码可以独立公开发布。

> 本仓库同时承载蜂群编排系统与 `agent_sdk` Agent 框架，两者同版本发布；`agent_sdk/` 既是 Harness 模式的运行时依赖，也可以单独 `pip install -e agent_sdk` 使用。

当前版本 **v1.2.1**：仓库同时包含 `swarm/`、`ui/`、启动部署脚本与 `agent_sdk/` 框架源码，Harness 模式基于 agent_sdk 引擎做原生工具调用；agent_sdk 自本版起并入主仓库，不再单独发版本。

---

## 核心能力

| 能力 | 说明 |
|:--|:--|
| 任务图调度 | 依赖未满足的任务不进入队列，同一任务不会被重复领取 |
| 多任务并行 | 无依赖的任务同时开工，并发数可配置 |
| 架构师拆解 | 主模型充当架构师，把一句话需求拆成 2-5 个模块任务，写清交付文件与接口签名 |
| 交叉评审与投票 | 候选产出由 Critic 打分，多候选走投票与裁判挑选 |
| 质量闸门 | 过短、重复、空话套话的产出被退回重排，反偷懒质检阈值可配置 |
| 断点续跑 | 任务图、事件与产物持久化，进程中断后从上次进度继续 |
| 任务追加 | 在现有任务图后追加新需求，旧结果保留，新任务可依赖旧任务 |
| 多模型混用 | 按角色或按 Agent 指定模型，主模型失败时按备用链降级 |
| 权限隔离 | 读文件、写文件、联网三类能力分别授权 |
| 工具调用 | 文件读写、代码执行、联网检索、网页抓取与截图、Excel / PPT / 图片生成 |
| 本地控制台 | 单文件页面 + 标准库 HTTP 服务，仅监听 `127.0.0.1:8848` |
| 数据与代码分离 | 会话数据、密钥默认位于程序目录之外 |

---

## 角色分工

| 角色 | 职责 |
|:--|:--|
| **Queen** | 把需求拆成任务图，写清每一步的交付标准 |
| **Builder** | 并行执行各自任务，可调用联网检索、代码执行、文档与图表生成 |
| **Critic** | 检查产出是否达标、是否重复，多候选走投票 |
| **Recorder** | 把通过评审的结果合并成一份可直接使用的文档 |

Harness 模式下还多一个隐式角色：**架构师**（`swarm/planner.py`）。它只在开工前出现一次，负责把需求拆成互不重叠、可并行的模块任务，并指定一个集成任务负责收尾。

## 执行模式

| 模式 | 做什么 | 产出 |
|:--|:--|:--|
| `standard`（默认） | Queen 拆图 → Builder 并行写 → Critic 评审投票 → Recorder 汇总 | 一份 Markdown 成稿 |
| `harness` | 架构师拆模块 → 每个模块一个独立 Agent 循环并行执行 → 集成任务拼成品 | 工作目录里真实存在的文件与可验证的运行结果 |

### standard 模式

适合技术方案、需求文档、产品设计、调研报告、培训材料、白皮书一类「能拆成 4~8 章、每章几千字、要成体系」的长文档。产出是 Markdown，不执行代码、不联网查实时资料、不产出 PPT 或 Excel。

### harness 模式（v1.2 重做）

把「写一份文档」换成「把活干完」。流程：

1. **拆解**：主模型按固定规则把需求拆成 2-5 个任务，任务之间文件不重叠、非集成任务写死接口签名，其中恰好一个是集成任务，负责接线与冒烟测试。拆不动就退回单任务，不阻塞运行。
2. **并行执行**：每个任务获得一个独立的 Agent 引擎实例，拥有自己的循环、工具集、会话记录与系统提示词，互不干扰；模型通过原生工具调用（Read / Write / Edit / Bash / Glob / Grep / WebSearch / WebFetch）完成工作。
3. **判定标准**：任务是否完成，看工作区里有没有真实文件、能不能跑出结果，最终回答只做简短汇报。
4. **收尾**：集成任务把各模块拼起来，补入口与冒烟测试，产出可运行的整体。

循环步数上限由 `SWARM_HARNESS_STEPS` 控制（默认 30）；同一工具、同一参数连续调用到第 3 次会被拦下，要求换做法。

> harness 模式依赖本仓库自带的 `agent_sdk/`（仿 Claude Agent SDK 的多模型 Agent 框架，v1.2.1 起并入主仓库，不再单独发版本）。桥接层按以下顺序查找：已 `pip install` 的 agent_sdk → 环境变量 `SWARM_AGENT_SDK_PATH` → 程序目录的 `agent_sdk/` → 程序目录同级的 `agent_sdk/`。缺失时 `standard` 模式不受影响。

---

## 架构演进：两套架构，一条时间线

项目在 v1.2 换过一次内核，所以你会看到两种完全不同的描述。看版本号就知道在说哪一套。

| 版本 | 日期 | 主架构 | 默认模式 | 仓库里有源码 |
|:--|:--|:--|:--|:--|
| v1.0.0 | 2026-12-24 | 四角色：Queen → Builder → Critic 投票 → Recorder | `standard` | 否，随发行包分发 |
| v1.0.1 | 2026-12-24 | 同上（修发布包缺源码、补部署依赖检测） | `standard` | 否 |
| v1.1.0 | 2026-12-25 | 四角色为默认，另增 Harness 自研工具循环（雏形） | `standard` | 否 |
| v1.2.0 | 2026-12-27 | **Harness 重做**：架构师拆模块 → 独立引擎并行 → 集成任务收尾；四角色保留为 `standard` | `standard`（可切 `harness`） | 是，`swarm/` 与 `ui/` 入库 |
| v1.2.1 | 2026-12-27 | 同上，`agent_sdk` 并入仓库、桥接四级查找 | 同上 | 是，含 `agent_sdk/` |

### v1.0 – v1.1：四角色协作

需求 → **Queen** 拆成带依赖的任务图 → **Builder** 并发认领、各自写 → **Critic** 交叉评审打分、多候选走投票 → **Recorder** 合并成稿。

四个角色之间主要靠「交稿 + 被评」联系，差别在提示词与职责；产出是一份 Markdown 成稿，不执行代码、不产出可运行文件。适合技术方案、需求文档、调研报告、白皮书这类能拆成 4–8 章、要成体系的长文档。

v1.0.x 与 v1.1.0 的代码当时通过发行包分发，仓库里只放了文档与视觉素材，这也解释了为什么早期 README 通篇在讲 Queen / Builder / Critic / Recorder。

### v1.2 起：架构师 + 独立引擎并行

需求 → **架构师**（`swarm/planner.py`）拆成 2–5 个文件不重叠的模块任务，非集成任务写死接口签名，指定恰好一个集成任务 → 每个任务拿到自己的 **AgentEngine**（独立循环、工具集、会话记录、系统提示词），并行读、写、跑、修 → **集成任务**接线并冒烟测试，产出工作区里真实存在的文件。

成员之间不再互相打分：它们是各自独立干活的执行单元，判完成的标准是「工作区里有真实文件 + 能跑出结果」，最终回答只做简短汇报。

### 两套架构对照

| 维度 | v1.0 – v1.1 四角色 | v1.2 起 Harness |
|:--|:--|:--|
| 拆解者 | Queen，一次性出任务图 | 架构师，拆 2–5 个模块任务并写死接口 |
| 执行单元 | Builder，共用一套提示词风格 | 每个任务一个独立 AgentEngine，循环/工具/会话各一份 |
| 协作方式 | 交稿 → 交叉评审 → 多候选投票 → 汇总 | 各干各的，文件不重叠，最后集成任务接线 |
| 产出 | 一份 Markdown 成稿 | 工作区里的真实文件与可运行结果 |
| 完成判定 | 评审分数 + 反偷懒质检 | 有真实文件、能跑出结果 |
| 典型任务 | 方案、报告、白皮书 | 小型工程任务、脚本、可运行原型 |
| 主要代码 | `swarm/queen.py`、`workers.py`、`judge.py` | `swarm/planner.py`、`agent_sdk_bridge.py`、`agent_sdk/` |

### 为什么要换

- 旧架构把「判断对错」当成协作方式：成员多次互评与投票，但每个成员本身没有独立的执行闭环，写出来的东西不能跑。
- 评审与投票串行发生在写作之后，任务越长，等待与 token 开销越大。
- 新架构里每个成员是独立 Harness：自己读、自己写、自己跑、自己修，只对「产物能不能用」负责，不再对「别人写得对不对」负责。

### 现在跑的是哪套

- 默认 `SWARM_MODE=standard`，即四角色流程；长文档类任务用它最省事。
- 切到 `harness` 才走新架构；工程类任务用这个。
- v1.2.1 两套并存，共用同一份配置、会话目录与本地控制台。

一句话分辨：看到「任务图、Critics 投票、Recorder 汇总」是 v1.0–v1.1 的描述；看到「架构师拆模块、每个任务一个引擎、集成任务收尾」是 v1.2 起的描述。

---

## 工作原理

**standard**

```
需求
  │
  ▼
Queen 拆解 ──► 任务图（带依赖，可续跑、可追加）
  │
  ├─► Builder A ─┐
  ├─► Builder B ─┼─► Critic 交叉评审 / 投票 ─► Recorder 汇总成稿
  └─► Builder C ─┘
```

**harness**

```
需求
  │
  ▼
架构师拆解 ──► 模块任务若干（文件不重叠，接口写死）
  │
  ├─► Agent 1（独立引擎：读 → 写 → 跑 → 修）
  ├─► Agent 2（独立引擎）
  └─► Agent 3（独立引擎）
        │
        ▼
   集成任务：接线 + 入口 + 冒烟测试 ──► 可运行的整体
```

## 适用场景

- 多步骤、彼此依赖的长任务：调研报告、方案对比、资料整理、技术选型
- 需要「写—评—改」多轮打磨的文稿
- 需要真正产出可运行代码或文件的小型工程任务（harness 模式）
- 希望不同环节使用不同模型：强模型负责拆解与裁决，快模型负责批量执行
- 要求数据只留在本机的场景

不适合：一句话即可回答的问题，以及对响应时延极敏感的任务。

## 视觉

项目概念视觉，AI 生成，黑金科幻风格，从四个角度表达「蜂群协作」。

| | |
|:--:|:--:|
| ![蜂群网络](https://cdn.jsdelivr.net/gh/free666-chu/swarm-dispatch@main/assets/sci-fi/01-swarm-network.jpg) | ![指挥中心](https://cdn.jsdelivr.net/gh/free666-chu/swarm-dispatch@main/assets/sci-fi/02-command-center.jpg) |
| **蜂群网络**：中心节点向四周发散，执行节点由能量线连成拓扑 | **指挥中心**：任务图、代码与数据流、进度卡片三块屏 |
| ![蜂巢装甲](https://cdn.jsdelivr.net/gh/free666-chu/swarm-dispatch@main/assets/sci-fi/03-hive-armor.jpg) | ![机械蜂后](https://cdn.jsdelivr.net/gh/free666-chu/swarm-dispatch@main/assets/sci-fi/04-mecha-queen.jpg) |
| **蜂巢装甲**：六边形格栅中的电路与光纤，表达权限与资源的硬边界 | **机械蜂后**：负责拆解与裁决的调度者形象 |

---

## 快速开始

### 方式一：发行包（Windows 推荐）

从 [Releases](https://github.com/free666-chu/swarm-dispatch/releases/latest) 下载最新包，解压后双击 `deploy.bat`（中文名 `一键部署.bat`）。脚本会自动检测并补齐 Python、创建虚拟环境、安装依赖、生成配置文件，最后询问是否直接启动控制台。

| 步骤 | 脚本做的事 |
|:--|:--|
| 1 | 检测 Python 3.11+，缺则用 winget 或官方安装包静默装到当前用户 |
| 2 | 建立 `swarms\.venv` 虚拟环境 |
| 3 | 按 `swarms\requirements.txt` 装依赖（默认清华镜像，失败回退官方），再 `pip install -e swarms` |
| 4 | 在程序目录同级生成 `swarm_data\.env`，提示填入 `DEEPSEEK_API_KEY` |
| 5 | 自检入口脚本、`swarm` 包导入与端口占用，然后询问是否启动控制台 |

### 方式二：从源码运行

```powershell
git clone https://github.com/free666-chu/swarm-dispatch.git
cd swarm-dispatch

# swarms 框架源码不随仓库分发，单独拉取到 swarms/ 目录
git clone https://github.com/kyegomez/swarms.git swarms

# Harness 模式用的 agent_sdk 已在仓库内（agent_sdk/ 目录），无需额外克隆

python -m venv swarms/.venv
swarms\.venv\Scripts\activate

pip install -r swarms/requirements.txt
pip install -e swarms/

# 密钥与数据放在程序目录之外
mkdir ..\swarm_data
copy .env.example ..\swarm_data\.env
# 编辑 ..\swarm_data\.env，填入 DEEPSEEK_API_KEY

python run_swarm.py --goal "在这里写需求"
```

控制台：双击 `start_swarm.bat` 选 2，或运行 `ui\start_ui.bat`，浏览器打开 `http://127.0.0.1:8848`。

### 方式三：手动安装（macOS / Linux 或想逐步控制）

```bash
cd swarm-dispatch

python -m venv swarms/.venv
source swarms/.venv/bin/activate          # Windows 用 swarms\.venv\Scripts\activate
pip install -r swarms/requirements.txt
pip install -e swarms/

mkdir ../swarm_data && cp .env.example ../swarm_data/.env
# 编辑 ../swarm_data/.env，填入 DEEPSEEK_API_KEY

python run_swarm.py --goal "在这里写需求"
```

---

## 命令行入口

| 命令 | 作用 |
|:--|:--|
| `python run_swarm.py` | 用默认需求跑一轮 |
| `python run_swarm.py --goal "需求"` | 指定需求 |
| `python run_swarm.py --resume` | 接着上次中断的进度继续 |
| `python run_swarm.py --append --goal "新需求"` | 在当前会话的任务图后追加任务，旧结果保留 |

模式与并发通过环境变量控制：`SWARM_MODE=harness` 切到 Harness 模式，`SWARM_CONCURRENCY` 调整并发。

## 配置项

配置文件默认位于程序目录同级的 `swarm_data\.env`，可用 `SWARM_ENV_FILE` 指定其它路径。

| 变量 | 作用 | 默认 |
|:--|:--|:--|
| `DEEPSEEK_API_KEY` | 模型服务密钥 | 必填（用其它供应商时填对应 Key） |
| `SWARM_MODEL` | 默认模型 | `deepseek/deepseek-flash` |
| `SWARM_MODEL_MAP` | 角色 / Agent 到模型的映射（JSON） | 空，全部用默认模型 |
| `SWARM_MODEL_FALLBACK` | 备用模型链，逗号分隔 | 空 |
| `SWARM_MODE` | 执行模式：`standard` / `harness` | `standard` |
| `SWARM_CONCURRENCY` | 同时工作的 Agent 数 | 3 |
| `SWARM_TIMEOUT` | 单任务超时（秒） | 300 |
| `SWARM_MAX_RETRIES` | 失败或偷懒后的最大重试次数 | 2 |
| `SWARM_VOTE_ROUNDS` | 需要表决的任务投几票 | 3 |
| `SWARM_MIN_CHARS` | 低于此字数视为偷懒 | 80 |
| `SWARM_TOOL_STEPS` | 单个任务的工具调用步数上限 | 8 |
| `SWARM_HARNESS_STEPS` | Harness 模式的循环步数上限 | 30 |
| `SWARM_TOOLS` | 关闭真实工具（1/0） | 1 |
| `SWARM_ALLOW_ALL` | 放开全部文件与网络权限（1/0） | 0 |
| `SWARM_AGENT_SDK_PATH` | agent_sdk 框架所在目录 | 程序目录同级 |
| `SWARM_TOOL_PYTHON` | 工具类任务使用的解释器 | 当前解释器 |
| `SWARM_DATA_DIR` | 数据目录 | 程序目录同级 `swarm_data` |

## 目录结构

```
swarm/               编排核心（任务池、权限、投票、质量检查、会话、工具、Office 产出）
  planner.py           架构师拆任务（v1.2）
  agent_sdk_bridge.py  agent_sdk 引擎桥接（v1.2）
  harness.py           Harness 模式的 Agent 循环
ui/                  本地 Web 控制台（server.py / index.html / watch_ui.py）
docs/                界面预览与运行截图
assets/sci-fi/       概念视觉图
assets/branding/     项目标识
run_swarm.py         命令行入口（--goal / --resume / --append）
deploy.bat           一键部署（Windows）
start_swarm.bat      启动脚本与菜单（Windows）
agent_sdk/           Harness 模式用的多模型 Agent 框架（包本体 + 示例 + 21 个单测）
swarms/              swarms 库源码（不随仓库分发，需自行拉取）
```

数据目录（程序目录同级，不进版本库）：

```
swarm_data/
├─ .env            密钥与配置
├─ sessions/       每个会话一个目录：任务状态、事件、草稿、交付
└─ swarm_run/      命令行模式的运行目录
```

## 安全设计

- 仓库与发行包中不含任何密钥、会话数据或运行产物
- 密钥与数据目录默认位于程序目录之外，代码可独立公开
- 控制台只监听 `127.0.0.1`，不对外暴露端口
- 删除会话时，该会话的任务状态、事件日志、临时草稿与交付文件一并移除
- 提供 `check_before_push.ps1`，提交前扫描密钥与数据残留

## 依赖

| 依赖 | 说明 |
|:--|:--|
| Python 3.11+ | 开发环境为 3.14 |
| swarms 18.0.1 | 框架本体，需 `pip install -e swarms`，不随仓库分发 |
| Microsoft Edge | 控制台用它打开页面与截图 |
| agent_sdk | 仅 Harness 模式需要；本仓库 `agent_sdk/` 目录，v1.2.1 起并入主仓库 |
| llama.cpp + GGUF 权重 | 可选，用于完全本地推理（放在 `models/` 目录） |
| python-pptx / openpyxl | 可选，用于 PPT / Excel 产出 |

## 已知限制

- 优先支持 Windows；macOS / Linux 需自行准备虚拟环境与依赖
- standard 模式不联网、不执行代码，内容依赖模型自身知识；需求写得过虚会跑偏
- `--resume` 复用旧任务图，需求变化后不会自动重规划，需要新开一轮或改用 `--append`
- Harness 模式的上限取决于模型的原生工具调用能力，小模型容易反复试错
- 控制台为单机自用设计，没有账号体系与多用户隔离

## 更新日志

版本变更见 [CHANGELOG.md](CHANGELOG.md)，当前为 v1.2.0。早期版本的重点是任务图、投票与 Harness 雏形；v1.2 把 Harness 重做成「架构师拆解 + 独立引擎并行 + 集成收尾」，并把源码一并放进仓库。

## 许可

MIT，见 [LICENSE](LICENSE)。

<p align="center"><sub>English · 简体中文 · 繁體中文 · 日本語 &nbsp;|&nbsp; <a href="README.en.md">English</a> · <a href="README.zh-TW.md">繁體中文</a> · <a href="README.ja.md">日本語</a></sub></p>
