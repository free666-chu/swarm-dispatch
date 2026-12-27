"""蜂群系统全局配置。所有可调参数集中在这里，改这一个文件就能调优。"""
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

HOME = Path(__file__).resolve().parent.parent  # 程序根目录


def _env_candidates() -> list:
    """密钥/配置文件的查找顺序（先找到先生效）。

    1. 环境变量 SWARM_ENV_FILE 指定；
    2. 程序目录旁边的 swarm_data\\.env —— 数据目录，永远不进仓库；
    3. 程序目录内的 swarms\\.env（老位置，仅为兼容旧装机）；
    4. 程序根 .env。
    这样默认装机时密钥不在程序目录里，传到 GitHub 也不会带走上游 Key。
    """
    out = []
    custom = os.getenv("SWARM_ENV_FILE")
    if custom:
        out.append(Path(custom).expanduser())
    out.append(HOME.parent / "swarm_data" / ".env")
    out.append(HOME / "swarms" / ".env")
    out.append(HOME / ".env")
    return out


ENV_FILES = _env_candidates()
for _f in ENV_FILES:
    try:
        if _f.is_file():
            load_dotenv(_f, override=False)
    except Exception:
        pass

# ---------- 模型 ----------
MODEL = os.getenv("SWARM_MODEL", "deepseek/deepseek-flash")


def _json_env(name: str, default):
    try:
        v = json.loads(os.getenv(name, "") or "")
        return v if isinstance(v, type(default)) else default
    except Exception:
        return default


# 多模型混用：角色/Agent 各自指定模型，没指定的跟随主模型 MODEL
# 支持两种键：角色名（planner/builder/critic/recorder/judge）或 Agent 名（Queen/Builder-A/…）
#   例：SWARM_MODEL_MAP={"planner":"deepseek/deepseek-v4-pro","builder":"deepseek/deepseek-flash"}
MODEL_MAP = _json_env("SWARM_MODEL_MAP", {})
# 主模型抛错时的备选模型（逗号分隔），空表示不降级
MODEL_FALLBACK = [m.strip() for m in (os.getenv("SWARM_MODEL_FALLBACK", "") or "").split(",") if m.strip()]


def model_for(spec) -> str:
    """取某个 Agent 该用的模型：Agent 名 > 角色 > 主模型。"""
    name = getattr(spec, "name", None)
    roles = getattr(spec, "roles", None) or []
    own = getattr(spec, "model", None)
    if own:
        return own
    m = MODEL_MAP.get(name) or MODEL_MAP.get(roles[0] if roles else "")
    return m or MODEL


def all_models() -> list:
    """本轮会用到的全部模型（去重），用于启动本地模型服务/打印横幅。"""
    out = [MODEL] + list(MODEL_MAP.values()) + list(MODEL_FALLBACK)
    seen, uniq = set(), []
    for m in out:
        if isinstance(m, str) and m and m not in seen:
            seen.add(m)
            uniq.append(m)
    return uniq

# ---------- 目录 ----------
WORKSPACE = Path(os.getenv("WORKSPACE_DIR", str(HOME / "agent_workspace")))
# 每个会话有自己的运行目录（控制台通过 SWARM_RUN_DIR 传入）；默认仍用 swarm_run
RUN_DIR = Path(os.getenv("SWARM_RUN_DIR") or (WORKSPACE / "swarm_run"))
SANDBOX = RUN_DIR / "sandbox"
STATE_FILE = RUN_DIR / "state.json"
EVENT_FILE = RUN_DIR / "events.jsonl"

# ---------- 调度 ----------
MAX_CONCURRENCY = int(os.getenv("SWARM_CONCURRENCY", "3"))  # 同时干活的 Worker 数
TASK_TIMEOUT = int(os.getenv("SWARM_TIMEOUT", "300"))  # 单任务超时（秒）
MAX_RETRIES = int(os.getenv("SWARM_MAX_RETRIES", "2"))  # 失败/偷懒后的最大重试次数
VOTE_ROUNDS = int(os.getenv("SWARM_VOTE_ROUNDS", "3"))  # 需要表决的任务投几票
MIN_ANSWER_CHARS = int(os.getenv("SWARM_MIN_CHARS", "80"))  # 低于此字数视为偷懒
RETRY_BACKOFF = float(os.getenv("SWARM_BACKOFF", "1.5"))  # 重试退避基数（秒）

for _d in (RUN_DIR, SANDBOX):
    _d.mkdir(parents=True, exist_ok=True)

# ---------- 运行模式（界面「模式」下拉：standard/fast/deep/coding/office/research） ----------
MODE = os.getenv("SWARM_MODE", "standard")

# ---------- 本机插件（界面「插件使用」勾选） ----------
try:
    PLUGINS = json.loads(os.getenv("SWARM_PLUGINS", "[]") or "[]")
except Exception:
    PLUGINS = []
if not isinstance(PLUGINS, list):
    PLUGINS = []


def plugins_hint() -> str:
    """本轮选中的本机插件，拼成提示给模型。"""
    names = [str(p) for p in PLUGINS if p]
    if not names:
        return ""
    return "本轮可参考使用的本机插件：" + "、".join(names) + "。可在方案里结合这些插件给出具体使用方式。"

# ---------- 本机 Skill（界面「技能使用」勾选） ----------
try:
    SKILLS = json.loads(os.getenv("SWARM_SKILLS", "[]") or "[]")
except Exception:
    SKILLS = []
if not isinstance(SKILLS, list):
    SKILLS = []

# run_swarm 会把勾选的 skill 物化到这个目录，再传给 swarms.Agent(skills_dir=...)
SKILLS_DIR = None

# ---------- 权限开关（界面「权限开关」） ----------
ALLOW_ALL = os.getenv("SWARM_ALLOW_ALL", "0") in ("1", "true", "True", "yes")

# ---------- 真实工具（联网 / 代码执行 / 浏览器 / Office 产出） ----------
TOOLS_ENABLED = os.getenv("SWARM_TOOLS", "1") not in ("0", "false", "False")
TOOL_MAX_STEPS = int(os.getenv("SWARM_TOOL_STEPS", "8"))
HARNESS_MAX_STEPS = int(os.getenv("SWARM_HARNESS_STEPS", "30"))  # Harness 模式最多循环步数
# 工具类任务默认用当前解释器；需要用别的解释器（例如装了 Office 依赖的那份）时设 SWARM_TOOL_PYTHON
TOOL_PYTHON = os.getenv("SWARM_TOOL_PYTHON") or sys.executable
