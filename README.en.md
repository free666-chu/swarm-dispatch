# swarm-dispatch

**Choose your language · 选择语言 · 言語を選択：**
[English](README.en.md) · [简体中文](README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md)

> A swarm-style multi-agent collaboration system built on **swarms + DeepSeek**:
> one request → task DAG → parallel workers → cross-review & voting → a single finished deliverable — with a local web console.

## Download

Latest release: **[v1.0.0 source bundle](https://github.com/free666-chu/swarm-dispatch/releases/latest)** — about 2 MB, 428 files. Unzip, then follow *Quick start* below. It ships **without** a virtualenv, local models, any API key, or session data.

## Visuals

Concept art for this project (AI-generated, black-gold sci-fi): swarm collaboration split into four images — network topology, command center, hive hardware, and the Queen herself.

| | |
|---|---|
| ![Swarm network](assets/sci-fi/01-swarm-network.jpg) | ![Command center](assets/sci-fi/02-command-center.jpg) |
| **Swarm network** — a central Queen node fanning out to dozens of worker nodes, joined by golden energy lines: the shape of the task DAG | **Command center** — three holographic panels for the task graph, the code/data stream, and progress cards: the three-column local console |
| ![Hive armor](assets/sci-fi/03-hive-armor.jpg) | ![Mecha queen](assets/sci-fi/04-mecha-queen.jpg) |
| **Hive armor** — circuits and fiber woven into hexagonal cells: the hard boundary of permission isolation and resource governance | **Mecha queen** — gold alloy body, an energy core in the abdomen, arcing wings: the Queen that decomposes and adjudicates |

## How it runs

```
one request
   │
   ▼
 Queen ──► task DAG (dependencies kept, resumable, appendable)
   │
   ├─► Builder A ─┐
   ├─► Builder B ─┼─► Critic cross-review / multi-vote ─► Recorder consolidates
   └─► Builder C ─┘
```

- **Queen** — turns the request into a dependency-aware task graph with explicit requirements per step
- **Builder** — runs in parallel and can actually search the web, execute code, and produce Excel / PPT / images
- **Critic** — hunts for holes, scores consensus, and votes when several drafts compete
- **Recorder** — consolidates everything into one deliverable-ready document

## Features

| Feature | What it does |
|---|---|
| Task DAG scheduling | A task never leaves the queue while its dependencies are open, and never gets claimed twice |
| Three gates | Permission isolation (read / write / network split), anti-laziness (too short, duplicated, or boilerplate answers get requeued), and voting |
| Long-running work | `--append` adds new requirements after an existing task graph; old results are kept and new tasks may depend on them |
| Mixed models | Assign a different model per role or per agent, with automatic fallback when the primary fails |
| Resume | `--resume` continues from the last checkpoint after the process is killed |
| Data separation | Session data and keys live outside the program directory, so the code can be public |
| Local console | Single-file page plus a stdlib HTTP server, bound to 127.0.0.1 only |

## Quick start

```bash
git clone https://github.com/free666-chu/swarm-dispatch.git
cd swarm-dispatch

python -m venv swarms/.venv
swarms/.venv/Scripts/activate          # Windows; macOS/Linux: source swarms/.venv/bin/activate
pip install -r swarms/requirements.txt
pip install -e swarms/

# keys live outside the program directory and are never committed
mkdir ../swarm_data && cp .env.example ../swarm_data/.env
# edit ../swarm_data/.env and set DEEPSEEK_API_KEY

python run_swarm.py --goal "describe what you want"
```

On Windows you can just double-click `start_swarm.bat` and open the local console from its menu (default http://127.0.0.1:8848).

## Layout

```
swarm/            orchestration core (task pool, permissions, voting, anti-laziness, sessions, tools)
ui/               local web console (server.py / index.html / watch_ui.py)
swarms/           swarms library source
assets/sci-fi/    concept visuals
run_swarm.py      CLI entry (--goal / --resume / --append)
start_swarm.bat   one-click launcher (Windows)
```

## Security

- The repo contains **no** API key, session data, or run output; `.env` and the data directory both live outside the program directory
- Keys go only into `<parent-of-program>/swarm_data/.env`, so publishing the code leaks nothing
- Deleting a session deletes that session's task state, event log, sandbox drafts, and deliverables — for good

## Status

A personal project, v1.0 in progress. Issues and suggestions are welcome.
