# -*- coding: utf-8 -*-
"""UI 验证辅助：启动窗口后执行一段 JS（切页/开弹窗），便于逐页截图。

用法: uv run python tools/_ui_test.py "App.switchPage('records')" [等待秒数]
"""
from __future__ import annotations

import faulthandler
import os
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import webview

from core.db import Database
from web.bridge import Api


def main():
    faulthandler.dump_traceback_later(20, repeat=True)
    script = sys.argv[1] if len(sys.argv) > 1 else ""
    if script.startswith("@"):
        script = Path(script[1:]).read_text(encoding="utf-8-sig")
    delay = float(sys.argv[2]) if len(sys.argv) > 2 else 1.2
    web_dir = Path(__file__).resolve().parent.parent / "web"

    db = Database(os.environ.get("UI_TEST_DB") or None)
    api = Api(db)
    window = webview.create_window(
        "电费管家",
        url=(web_dir / "index.html").as_uri(),
        js_api=api,
        width=1380,
        height=880,
        min_size=(1080, 680),
    )
    api._window = window

    def on_loaded():
        time.sleep(delay)
        if script:
            try:
                window.evaluate_js(script)
            except Exception as exc:  # noqa: BLE001
                print("evaluate_js failed:", exc, flush=True)

    window.events.loaded += lambda: threading.Thread(target=on_loaded, daemon=True).start()
    webview.start()


if __name__ == "__main__":
    main()
