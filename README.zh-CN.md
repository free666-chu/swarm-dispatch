<p align="center">
  <img src="assets/branding/logo.png" width="150" alt="swarm-dispatch">
</p>

<h1 align="center">swarm-dispatch</h1>

<h3 align="center">把复杂任务拆给一群 Agent：分工、互评、汇总成稿</h3>

<p align="center">
  <a href="https://github.com/free666-chu/swarm-dispatch/releases/latest"><img src="https://img.shields.io/badge/release-v1.1.0-D4AF37?style=for-the-badge" alt="release"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB?style=for-the-badge&amp;logo=python&amp;logoColor=white" alt="python">
  <img src="https://img.shields.io/badge/platform-Windows-0078D4?style=for-the-badge" alt="platform">
  <img src="https://img.shields.io/badge/agents-4%20roles-D4AF37?style=for-the-badge" alt="agents">
  <img src="https://img.shields.io/badge/console-127.0.0.1%3A8848-1f1f1f?style=for-the-badge" alt="console">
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
  <a href="#工作原理">工作原理</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#配置项">配置项</a> ·
  <a href="#安全设计">安全设计</a> ·
  <a href="https://github.com/free666-chu/swarm-dispatch/releases">发行版</a>
</p>

---

## 这是什么

常见做法是把需求丢给一个模型，等它一次给出答案。swarm-dispatch 换了条路：先把需求拆成一张带依赖的任务图，交给多个 Agent 分工完成，再由评审环节互相挑错，最后汇总成一份成稿。

全部在本机运行，配一个只监听 `127.0.0.1` 的网页控制台：任务状态、事件流、产出文件都在一处可见。

## 角色分工

| 角色 | 职责 |
|:--|:--|
| **Queen** | 把需求拆成任务图，写清每一步的交付标准 |
| **Builder** | 并行执行各自任务，可调用联网检索、代码执行、文档与图表生成 |
| **Critic** | 检查产出是否达标、是否重复，多候选走投票 |
| **Recorder** | 把通过评审的结果合并成一份可直接使用的文档 |

## 适用场景

- 多步骤、彼此依赖的长任务：调研报告、方案对比、资料整理、技术选型
- 需要“写—评—改”多轮打磨的文稿
- 希望不同环节使用不同模型：强模型负责拆解与裁决，快模型负责批量执行
- 要求数据只留在本机的场景

不适合：一句话即可回答的问题，以及对响应时延极敏感的任务。

## 核心能力

| 能力 | 说明 |
|:--|:--|
| 任务图调度 | 依赖未满足的任务不进入执行队列，同一任务不会被重复领取 |
| 断点续跑 | 任务图与结果持久化，进程中断后可从上次进度继续 |
| 任务追加 | 在已有任务图后追加新需求，旧结果保留，新任务可依赖旧任务 |
| 多模型路由 | 按角色或按 Agent 指定不同模型，主模型失败时按备用链降级 |
| 质量闸门 | 过短、重复或空话套话的产出会被退回重排；多候选走投票与裁判挑选 |
| 权限隔离 | 读文件、写文件、联网三类能力分别授权 |
| 工具调用 | 联网检索、代码执行、Excel / PPT / 图片生成 |
| 本地控制台 | 单文件页面 + 标准库 HTTP 服务，仅监听 127.0.0.1 |
| 数据与代码分离 | 会话数据与密钥存放在程序目录之外，代码可独立发布 |

## 工作原理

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

## 视觉

项目概念视觉，AI 生成，黑金科幻风格，从四个角度表达“蜂群协作”。

| | |
|:--:|:--:|
| ![蜂群网络](assets/sci-fi/01-swarm-network.jpg) | ![指挥中心](assets/sci-fi/02-command-center.jpg) |
| **蜂群网络**：中心节点向四周发散，执行节点由能量线连成拓扑 | **指挥中心**：任务图、代码与数据流、进度卡片三块屏 |
| ![蜂巢装甲](assets/sci-fi/03-hive-armor.jpg) | ![机械蜂后](assets/sci-fi/04-mecha-queen.jpg) |
| **蜂巢装甲**：六边形格栅中的电路与光纤，表达权限与资源的硬边界 | **机械蜂后**：负责拆解与裁决的调度者形象 |

## 执行模式

| 模式 | 做什么 | 产出 |
|:--|:--|:--|
| `standard`（默认） | Queen 拆图 → Builder 并行写 → Critic 评审 → Recorder 汇总 | 一份 Markdown 成稿 |
| `harness` | 真正的 Agent 循环：思考 → 调工具 → 看结果 → 继续，直到任务完成 | 工作目录里真实存在的文件 |

Harness 模式可用工具：`list_dir` / `read_file` / `write_file` / `edit_file` / `run_python` / `run_python_file` / `run_shell` / `web_search` / `web_fetch` / `browser_dom` / `browser_screenshot` / `make_pptx` / `make_xlsx` / `make_image`；循环步数上限由 `SWARM_HARNESS_STEPS` 控制（默认 30）。最终回答只是简洁汇报，成果必须落到文件里。

## 快速开始

最新发行版：**[v1.1.0 源码包](https://github.com/free666-chu/swarm-dispatch/releases/latest)**（约 1.7 MB），解压后：
**Windows 用户不用敲命令**：解压后双击 `deploy.bat`（中文名 `一键部署.bat`），它会自动检测并安装 Python、创建虚拟环境、装依赖、生成配置文件，最后询问是否直接启动控制台。

以下为手动安装（macOS / Linux，或想自己控制每一步）：

```bash
cd swarm-dispatch

python -m venv swarms/.venv
swarms/.venv/Scripts/activate          # Windows；macOS/Linux 用 source swarms/.venv/bin/activate
pip install -r swarms/requirements.txt
pip install -e swarms/

# 密钥与数据放在程序目录之外
mkdir ../swarm_data && cp .env.example ../swarm_data/.env
# 编辑 ../swarm_data/.env，填入 DEEPSEEK_API_KEY

python run_swarm.py --goal "在这里写需求"
```

Windows 也可直接双击 `start_swarm.bat`，从菜单启动本地控制台（默认 http://127.0.0.1:8848）。

## 配置项

| 变量 | 作用 | 默认 |
|:--|:--|:--|
| `DEEPSEEK_API_KEY` | 模型服务密钥 | 必填 |
| `SWARM_MODEL_MAP` | 角色 / Agent 到模型的映射（JSON） | 空，全部用默认模型 |
| `SWARM_MODEL_FALLBACK` | 备用模型链，逗号分隔 | 空 |
| `SWARM_ENV_FILE` | 指定配置文件路径 | 自动查找 |
| `SWARM_DATA_DIR` | 数据目录 | 程序目录同级的 `swarm_data` |
| `SWARM_TOOL_STEPS` | 单个任务的工具调用步数上限 | 8 |
| `SWARM_HARNESS_STEPS` | Harness 模式的循环步数上限 | 30 |

## 目录结构

```
swarm/            编排核心（任务池、权限、投票、质量检查、会话、工具）
ui/               本地 Web 控制台（server.py / index.html / watch_ui.py）
swarms/           swarms 库源码
assets/sci-fi/    概念视觉图
assets/branding/  项目标识
run_swarm.py      命令行入口（--goal / --resume / --append）
start_swarm.bat   启动脚本（Windows）
```

## 安全设计

- 仓库与发行包中不含任何密钥、会话数据或运行产物
- 密钥与数据目录默认位于程序目录之外，代码可独立公开
- 控制台只监听 `127.0.0.1`，不对外暴露端口
- 删除会话时，该会话的任务状态、事件日志、临时草稿与交付文件一并移除
- 提供 `check_before_push.ps1`，提交前扫描密钥与数据残留

## 状态

v1.1.0，早期版本，优先支持 Windows，Python 3.11+。问题与建议请开 [issue](https://github.com/free666-chu/swarm-dispatch/issues)。

<p align="center"><sub>English · 简体中文 · 繁體中文 · 日本語 &nbsp;|&nbsp; <a href="README.en.md">English</a> · <a href="README.zh-TW.md">繁體中文</a> · <a href="README.ja.md">日本語</a></sub></p>
