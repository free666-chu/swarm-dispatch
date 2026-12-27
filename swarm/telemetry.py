"""可观测性：事件流（JSONL）+ 运行时统计。"""
from __future__ import annotations

import json
import threading
import time
from collections import Counter
from typing import Any, Dict


class EventLog:
    """把每一步都写进 events.jsonl，出问题可以逐行复盘。"""

    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()
        self.events = []
        self.counter = Counter()

    def write(self, kind: str, **fields: Any) -> None:
        evt = {"ts": round(time.time(), 3), "kind": kind, **fields}
        with self._lock:
            self.events.append(evt)
            self.counter[kind] += 1
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(evt, ensure_ascii=False) + "\n")

    def of(self, kind: str):
        with self._lock:
            return [e for e in self.events if e["kind"] == kind]

    def summary(self) -> Dict[str, int]:
        with self._lock:
            return dict(self.counter)
