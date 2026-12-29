<p align="center">
  <img src="https://cdn.jsdelivr.net/gh/free666-chu/swarm-dispatch@main/assets/branding/logo.png" width="150" alt="swarm-dispatch">
</p>

<h1 align="center">swarm-dispatch</h1>

<h3 align="center">Effortless Swarm Collaboration for Complex Tasks</h3>

<p align="center">
  <a href="https://github.com/free666-chu/swarm-dispatch/releases/latest"><img src="https://img.shields.io/badge/release-v1.2.0-D4AF37?style=for-the-badge" alt="release"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB?style=for-the-badge&amp;logo=python&amp;logoColor=white" alt="python">
  <img src="https://img.shields.io/badge/platform-Windows-0078D4?style=for-the-badge" alt="platform">
  <img src="https://img.shields.io/badge/agents-4%20roles-D4AF37?style=for-the-badge" alt="agents">
  <img src="https://img.shields.io/badge/console-127.0.0.1%3A8848-1f1f1f?style=for-the-badge" alt="console">
</p>

<p align="center">
  <a href="README.en.md"><img src="https://img.shields.io/badge/English-D4AF37?style=for-the-badge" alt="English"></a>
  <a href="README.zh-CN.md"><img src="https://img.shields.io/badge/%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-1f1f1f?style=for-the-badge" alt="简体中文"></a>
  <a href="README.zh-TW.md"><img src="https://img.shields.io/badge/%E7%B9%81%E9%AB%94%E4%B8%AD%E6%96%87-1f1f1f?style=for-the-badge" alt="繁體中文"></a>
  <a href="README.ja.md"><img src="https://img.shields.io/badge/%E6%97%A5%E6%9C%AC%E8%AA%9E-1f1f1f?style=for-the-badge" alt="日本語"></a>
</p>

<p align="center">
  <a href="#what-it-is">What it is</a> ·
  <a href="#capabilities">Capabilities</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#configuration">Configuration</a> ·
  <a href="#security">Security</a> ·
  <a href="https://github.com/free666-chu/swarm-dispatch/releases">Releases</a>
</p>

---

## What it is

Handing a request to a single model usually gives you one draft and no review. swarm-dispatch takes a different route: it decomposes the request into a dependency-aware task graph, distributes the tasks across multiple agents, has them cross-review each other's output, and consolidates the result into one document.

Everything runs locally, with a web console bound to `127.0.0.1` where task states, event streams, and produced files are visible in one place.

## Roles

| Role | Responsibility |
|:--|:--|
| **Queen** | Decomposes the request into a task graph and states the acceptance criteria of each step |
| **Builder** | Executes tasks in parallel; can call web search, code execution, and document or chart generation |
| **Critic** | Checks whether output meets the bar and whether drafts repeat each other; votes among candidates |
| **Recorder** | Merges the accepted results into one ready-to-use document |

## When to use it

- Long, multi-step tasks with dependencies: research reports, option comparisons, material organization, technology selection
- Writing that benefits from repeated write–review–revise cycles
- Workflows where stages should use different models: a strong model for decomposition and adjudication, fast models for bulk execution
- Situations where data must stay on the local machine

Not a good fit for: questions answerable in a single response, and latency-critical tasks.

## Capabilities

| Capability | Description |
|:--|:--|
| Task graph scheduling | A task with unmet dependencies never enters the queue, and no task is claimed twice |
| Resume | Task graph and results are persisted; after interruption, work continues from the last checkpoint |
| Appended requirements | New requirements can be added onto an existing graph; earlier results stay, and new tasks may depend on them |
| Model routing | A different model per role or per agent, with automatic fallback when the primary fails |
| Quality gates | Overly short, duplicated, or boilerplate output is requeued; candidates go through voting and adjudication |
| Permission isolation | File reads, file writes, and network access are authorized separately |
| Tool use | Web search, code execution, Excel / PPT / image generation |
| Local console | Single-file page plus a stdlib HTTP server, bound to 127.0.0.1 only |
| Data separation | Session data and keys live outside the program directory, so the code can be published independently |

## Architecture history: two designs, one timeline

The core was rebuilt in v1.2, so older write-ups describe a different system. The version number tells you which one you are reading.

| Version | Date | Main architecture | Default mode | Source in repo |
|:--|:--|:--|:--|:--|
| v1.0.0 | 2026-12-24 | Four roles: Queen → Builder → Critic vote → Recorder | `standard` | No, shipped in the release package |
| v1.0.1 | 2026-12-24 | Same (packaging and deploy fixes) | `standard` | No |
| v1.1.0 | 2026-12-25 | Four roles by default, plus an early self-built Harness tool loop | `standard` | No |
| v1.2.0 | 2026-12-27 | **Harness rebuilt**: architect splits modules → independent engines run in parallel → integration task closes out; four roles kept as `standard` | `standard` (switchable to `harness`) | Yes, `swarm/` and `ui/` committed |
| v1.2.1 | 2026-12-27 | Same, with `agent_sdk` merged into the repo and a four-step lookup | Same | Yes, including `agent_sdk/` |

### v1.0 – v1.1: four-role collaboration

Requirement → **Queen** builds a task graph with dependencies → **Builder** instances claim tasks and write → **Critic** cross-reviews and votes across candidates → **Recorder** merges the winners into one document.

The roles differ mainly in prompt and responsibility, and they interact by handing in drafts and reviewing them. The output is a Markdown document: no code is executed and no runnable files are produced. It suits long structured documents that split into 4–8 chapters: proposals, requirements, research reports, white papers.

Code for v1.0.x and v1.1.0 shipped inside the release packages; the repository carried documentation and visuals only, which is why those READMEs talk about Queen / Builder / Critic / Recorder throughout.

### From v1.2: architect plus independent engines

Requirement → the **architect** (`swarm/planner.py`) splits it into 2–5 module tasks with non-overlapping files and fixed interface signatures, and names exactly one integration task → each task gets its own **AgentEngine** (its own loop, tool set, session record and system prompt) and works in parallel: read, write, run, fix → the **integration task** wires the modules together and runs a smoke test, leaving real files in the workspace.

Members no longer score each other. Each is an independent unit of work, and "done" means the workspace contains real files that actually run; the final answer is only a short report.

### Side by side

| Aspect | v1.0 – v1.1 four roles | v1.2+ Harness |
|:--|:--|:--|
| Splitter | Queen, one task graph up front | Architect, 2–5 module tasks with fixed interfaces |
| Execution unit | Builder, one shared prompt style | One AgentEngine per task, own loop / tools / session |
| Collaboration | Drafts → cross-review → vote → merge | Parallel, non-overlapping files, integration at the end |
| Output | One Markdown document | Real files and runnable results in the workspace |
| Done means | Review score plus anti-laziness checks | Real files that run |
| Typical work | Proposals, reports, white papers | Small engineering tasks, scripts, runnable prototypes |
| Key code | `swarm/queen.py`, `workers.py`, `judge.py` | `swarm/planner.py`, `agent_sdk_bridge.py`, `agent_sdk/` |

### Why the change

- The old design used judgement as the collaboration mechanism: members reviewed and voted repeatedly, yet no member had an independent execution loop, and nothing produced could run.
- Review and voting happened serially after writing, so longer tasks meant more waiting and more tokens.
- In the new design each member is its own Harness: it reads, writes, runs and fixes by itself, and answers for whether the artifact works rather than whether someone else's draft is good.

### Which one runs today

- `SWARM_MODE=standard` is the default, i.e. the four-role flow; it is the easiest path for long documents.
- Switch to `harness` for the new architecture; use it for engineering work.
- v1.2.1 ships both, sharing the same configuration, session directory and local console.

Quick tell: "task graph, Critics vote, Recorder merges" belongs to v1.0–v1.1; "architect splits modules, one engine per task, integration task" belongs to v1.2 and later.

---

## How it works

```
request
  │
  ▼
Queen decomposes ──► task graph (dependencies, resumable, appendable)
  │
  ├─► Builder A ─┐
  ├─► Builder B ─┼─► Critic cross-review / voting ─► Recorder consolidates
  └─► Builder C ─┘
```

## Visuals

Concept art (AI-generated, black-and-gold sci-fi), expressing swarm collaboration from four angles.

| | |
|:--:|:--:|
| ![Swarm network](https://cdn.jsdelivr.net/gh/free666-chu/swarm-dispatch@main/assets/sci-fi/01-swarm-network.jpg) | ![Command center](https://cdn.jsdelivr.net/gh/free666-chu/swarm-dispatch@main/assets/sci-fi/02-command-center.jpg) |
| **Swarm network** — a central node fanning out, worker nodes joined by energy lines | **Command center** — three panels: task graph, code and data streams, progress cards |
| ![Hive armor](https://cdn.jsdelivr.net/gh/free666-chu/swarm-dispatch@main/assets/sci-fi/03-hive-armor.jpg) | ![Mecha queen](https://cdn.jsdelivr.net/gh/free666-chu/swarm-dispatch@main/assets/sci-fi/04-mecha-queen.jpg) |
| **Hive armor** — circuits and fiber inside hexagonal cells: the hard boundary of permissions and resources | **Mecha queen** — the scheduler that decomposes and adjudicates |

## Execution modes

| Mode | What it does | Output |
|:--|:--|:--|
| `standard` (default) | Queen builds the task graph → Builders write in parallel → Critics review → Recorder merges | One finished Markdown document |
| `harness` | An architect splits the goal into module tasks → each task runs in its own agent engine, in parallel → an integration task assembles the result | Real files and verifiable runs inside the workspace |

Harness mode, rebuilt in v1.2: the architect (`swarm/planner.py`) splits the goal into 2-5 module tasks with non-overlapping files and fixed interface signatures, one of them an integration task; every task then gets its own agent engine (own loop, tools, session log, system prompt) and works through native tool calls — Read / Write / Edit / Bash / Glob / Grep / WebSearch / WebFetch — before the integration task wires the modules and adds a smoke test. Reaching the same tool with the same arguments three times in a row is blocked. Required: `agent_sdk/`, bundled in this repository since v1.2.1 (no separate repository or version). Lookup order: an already pip-installed `agent_sdk` → `SWARM_AGENT_SDK_PATH` → `agent_sdk/` under the program directory → `agent_sdk/` next to it. Loop cap: `SWARM_HARNESS_STEPS` (default 30). The final answer is only a short report — the work has to land in files.

## Quick start

Latest release: **[v1.2.0 source bundle](https://github.com/free666-chu/swarm-dispatch/releases/latest)** (about 1.7 MB). After unzipping:
The repository now also ships the full source: `swarm/`, `ui/`, `run_swarm.py` and the deploy scripts. The `swarms` framework itself is not vendored in git — clone it into `swarms/` as shown below.
**On Windows, no terminal needed**: after unzipping, double-click `deploy.bat`. It detects and installs Python, creates the virtual environment, installs dependencies, generates the config file, and finally asks whether to launch the console.

Manual setup (macOS / Linux, or if you prefer to control every step):

```bash
cd swarm-dispatch

python -m venv swarms/.venv
swarms/.venv/Scripts/activate          # Windows; macOS/Linux: source swarms/.venv/bin/activate
pip install -r swarms/requirements.txt
pip install -e swarms/

# keys and data live outside the program directory
mkdir ../swarm_data && cp .env.example ../swarm_data/.env
# edit ../swarm_data/.env and set DEEPSEEK_API_KEY

python run_swarm.py --goal "write your request here"
```

On Windows you can also double-click `start_swarm.bat` and launch the local console from its menu (default http://127.0.0.1:8848).

## Configuration

| Variable | Purpose | Default |
|:--|:--|:--|
| `DEEPSEEK_API_KEY` | Model service key | required |
| `SWARM_MODEL_MAP` | Role / agent to model mapping (JSON) | empty, default model everywhere |
| `SWARM_MODEL_FALLBACK` | Fallback model chain, comma separated | empty |
| `SWARM_ENV_FILE` | Explicit config path | auto-discovered |
| `SWARM_DATA_DIR` | Data directory | `swarm_data` next to the program directory |
| `SWARM_TOOL_STEPS` | Tool-call budget per task | 8 |
| `SWARM_HARNESS_STEPS` | Max agent-loop steps in harness mode | 30 |

## Layout

```
swarm/            orchestration core (task pool, permissions, voting, quality checks, sessions, tools)
ui/               local web console (server.py / index.html / watch_ui.py)
swarms/           swarms library source
assets/sci-fi/    concept visuals
assets/branding/  project mark
run_swarm.py      CLI entry (--goal / --resume / --append)
start_swarm.bat   launcher (Windows)
```

## Security

- Neither the repository nor the release bundle contains any key, session data, or run output
- Keys and the data directory default to locations outside the program directory, so the code can be public
- The console binds to `127.0.0.1` only and does not expose a port
- Deleting a session removes that session's task state, event log, temporary drafts, and deliverables
- `check_before_push.ps1` scans for leftover keys and data before a commit

## Status

v1.2.0, early stage, Windows-first, Python 3.11+. Changes are listed in [CHANGELOG.md](CHANGELOG.md). Issues and suggestions are welcome in the [issue tracker](https://github.com/free666-chu/swarm-dispatch/issues).

<p align="center"><sub>English · 简体中文 · 繁體中文 · 日本語 &nbsp;|&nbsp; <a href="README.zh-CN.md">简体中文</a> · <a href="README.zh-TW.md">繁體中文</a> · <a href="README.ja.md">日本語</a></sub></p>
