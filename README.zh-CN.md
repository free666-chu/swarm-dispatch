# swarm-dispatch

**选择语言 · Choose your language：**
[English](README.en.md) · [简体中文](README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md)

> 基于 **swarms + DeepSeek** 的蜂群式多智能体协作系统：一句需求 → 任务 DAG → 并行 Worker → 交叉投票 → 汇总成稿，自带本地 Web 控制台。

## 下载

最新发行版：**[v1.0.0 源码包](https://github.com/free666-chu/swarm-dispatch/releases/latest)** —— 约 2 MB、428 个文件，解压后按下面的「快速开始」装即可。包里**不含**虚拟环境、本地模型、任何密钥与会话数据。

## 视觉预览

下面这组图是给本项目做的**概念视觉**（AI 生成，黑金科幻风）：把“蜂群协作”拆成网络拓扑、指挥中心、蜂巢硬件、蜂后本体四种意象。

| | |
|---|---|
| ![蜂群网络](assets/sci-fi/01-swarm-network.jpg) | ![指挥中心](assets/sci-fi/02-command-center.jpg) |
| **蜂群网络**：中心 Queen 节点向四周发散，几十个执行节点由金色能量线连成拓扑——对应任务 DAG 的调度结构 | **指挥中心**：三面全息屏分别是任务图、代码与数据流、进度卡片——对应本地 Web 控制台的三栏布局 |
| ![蜂巢装甲](assets/sci-fi/03-hive-armor.jpg) | ![机械蜂后](assets/sci-fi/04-mecha-queen.jpg) |
| **蜂巢装甲**：六边形格子里嵌着电路与光纤——对应权限隔离与资源治理的“硬边界” | **机械蜂后**：金色合金躯体、腹部能量核心、电弧振翅——对应负责拆解与裁决的 Queen |

## 它怎么跑

```
一句需求
   │
   ▼
 Queen 拆解 ──► 任务 DAG（带依赖关系，可断点续跑、可持续追加）
   │
   ├─► Builder A ─┐
   ├─► Builder B ─┼─► Critic 交叉评审 / 多票表决 ─► Recorder 汇总成稿
   └─► Builder C ─┘
```

- **Queen**：把需求拆成带依赖的任务图，写清每步的具体要求
- **Builder**：并行执行，可真正调用联网检索、跑代码、生成 Excel/PPT/图片
- **Critic**：挑漏洞、算共识度，多方案走投票
- **Recorder**：把结论汇总成可直接交付的文档

## 核心特性

| 特性 | 说明 |
|---|---|
| 任务 DAG 调度 | 依赖不满足不出队，同一任务不会被两个 Worker 抢走 |
| 三道闸门 | 权限隔离（读/写/联网分权）、反偷懒（太短/复读/套话打回重排）、投票表决 |
| 长期任务 | `--append` 在已有任务图后追新需求，旧结果保留、新任务可依赖旧任务 |
| 多模型混用 | 按角色/Agent 指定不同模型，主模型报错按备用模型降级 |
| 断点续跑 | 进程被杀后 `--resume` 从上次进度继续 |
| 数据分离 | 会话数据与密钥存放在程序目录之外，代码可直接公开 |
| 本地控制台 | 单文件页面 + stdlib HTTP 服务，只监听 127.0.0.1 |

## 快速开始

```bash
git clone https://github.com/free666-chu/swarm-dispatch.git
cd swarm-dispatch

python -m venv swarms/.venv
swarms/.venv/Scripts/activate          # Windows；macOS/Linux 用 source swarms/.venv/bin/activate
pip install -r swarms/requirements.txt
pip install -e swarms/

# 密钥放在程序目录之外，不会随代码提交
mkdir ../swarm_data && cp .env.example ../swarm_data/.env
# 编辑 ../swarm_data/.env，填入 DEEPSEEK_API_KEY

python run_swarm.py --goal "给出你的需求"
```

Windows 用户可直接双击 `start_swarm.bat`，按菜单打开本地控制台（默认 http://127.0.0.1:8848）。

## 目录结构

```
swarm/            编排核心（任务池、权限、投票、反偷懒、会话、工具）
ui/               本地 Web 控制台（server.py / index.html / watch_ui.py）
swarms/           swarms 库源码
assets/sci-fi/    概念视觉图
run_swarm.py      命令行入口（--goal / --resume / --append）
start_swarm.bat   一键启动（Windows）
```

## 安全

- 仓库内**不含**任何 API Key、会话数据或运行产物；`.env` 与数据目录均在程序目录之外
- 密钥只写在 `<程序目录同级>/swarm_data/.env`，公开代码不会造成泄露
- 删除会话 = 彻底删除该会话的任务状态、事件日志、沙箱草稿与交付文件

## 状态

个人项目，v1.0 开发中。问题与建议欢迎开 issue。
