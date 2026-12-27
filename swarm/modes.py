"""运行模式：给蜂群不同的工作侧重点（界面「模式」下拉）。"""

MODES = {
    "harness": {
        "label": "Harness",
        "desc": "真正的智能体循环：读文件 / 写文件 / 跑代码 / 看结果，直到完成",
        "queen_extra": "",
        "worker_extra": "",
        "vote_rounds": None,
    },
    "standard": {
        "label": "标准",
        "desc": "均衡：规划 → 并行执行 → 评审 → 汇总",
        "queen_extra": "",
        "worker_extra": "",
        "vote_rounds": None,
    },
    "fast": {
        "label": "快速",
        "desc": "更少的任务、只投 1 票，尽快出结果",
        "queen_extra": "【模式：快速】只拆 4-5 个任务，避免表决（needs_vote 全为 false），一个 builder 直接产出最终内容即可，重点尽快给出可用结果。",
        "worker_extra": "【模式：快速】直接给结论，条目化，不必长篇大论。",
        "vote_rounds": 1,
    },
    "deep": {
        "label": "深度",
        "desc": "更多任务、builder 表决、双评审",
        "queen_extra": "【模式：深度】拆 6-8 个任务；所有 builder 任务的 needs_vote 设为 true；安排两个 critic 任务（一个技术评审、一个交叉复核）后再 recorder。",
        "worker_extra": "【模式：深度】尽量完整严谨，给出论证、边界条件与验证方式。",
        "vote_rounds": None,
    },
    "coding": {
        "label": "编程",
        "desc": "写代码并实际运行验证、给测试",
        "queen_extra": "【模式：编程】任务要包含：写可运行代码 → 用 run_python/run_shell 实际运行并测试 → 修复 → 汇总。要求最终给出可运行代码与运行结果。",
        "worker_extra": "【模式：编程】必须调用 run_python 实际运行/测试你写的代码，并把代码与运行结果写出来（代码块）。",
        "vote_rounds": None,
    },
    "office": {
        "label": "办公",
        "desc": "产出 PPT / Excel / 图片等真实文件",
        "queen_extra": "【模式：办公】必须安排产出文档的任务：调用 make_pptx / make_xlsx / make_image 生成真实文件（写到 published/）；recorder 汇总时列出生成的文件名与路径。",
        "worker_extra": "【模式：办公】要产出可下载的真实文件：使用 make_pptx / make_xlsx / make_image 生成到 published/，并在回答里写出文件名与路径。",
        "vote_rounds": None,
    },
    "research": {
        "label": "调研",
        "desc": "联网检索、引用来源 URL",
        "queen_extra": "【模式：调研】必须先联网检索：任务要求用 web_search / web_fetch 收集多来源信息并附上 URL 引用，再汇总成调研报告。",
        "worker_extra": "【模式：调研】所有事实性内容必须用 web_search / web_fetch 查证，并写出参考来源 URL。",
        "vote_rounds": None,
    },
}


def get(mode: str) -> dict:
    return MODES.get((mode or "").strip().lower()) or MODES["standard"]


def labels() -> list:
    return [{"id": k, "label": v["label"], "desc": v["desc"]} for k, v in MODES.items()]
