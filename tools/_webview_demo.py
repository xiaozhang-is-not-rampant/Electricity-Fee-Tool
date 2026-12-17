# -*- coding: utf-8 -*-
"""pywebview 可行性验证：把 HTML 原型装进桌面窗口（仅测试用）。"""

import sys
import traceback
from pathlib import Path

import webview

html = Path(__file__).resolve().parent.parent / "docs" / "preview_web.html"

print("html:", html, "exists:", html.exists(), flush=True)
if not html.exists():
    sys.exit(1)

try:
    window = webview.create_window("Preview", url=html.as_uri(), width=1360, height=860)
    print("window created, starting event loop...", flush=True)
    webview.start()
    print("window closed normally", flush=True)
except Exception:
    traceback.print_exc()
    sys.exit(1)