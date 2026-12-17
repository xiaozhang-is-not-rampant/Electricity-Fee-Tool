# -*- coding: utf-8 -*-
"""电费管家入口：pywebview 桌面窗口 + 网页风格界面。"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

import webview

from core.db import Database
from web.bridge import Api


def get_web_dir() -> Path:
    """web 资源目录：打包后位于 _internal/web，开发时为项目 web/。"""
    if getattr(sys, "frozen", False):  # PyInstaller
        return Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "web"
    return Path(__file__).resolve().parent / "web"


def _log_error(text: str) -> None:
    """windowed 模式无控制台，启动异常写入 data/error.log 便于排查。"""
    try:
        if getattr(sys, "frozen", False):
            base = Path(sys.executable).resolve().parent
        else:
            base = Path(__file__).resolve().parent
        log = base / "data" / "error.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "a", encoding="utf-8") as f:
            f.write(text + "\n")
    except Exception:
        pass


def main():
    try:
        db = Database()
        api = Api(db)
        index = get_web_dir() / "index.html"

        window = webview.create_window(
            "电费管家",
            url=index.as_uri(),
            js_api=api,
            width=1380,
            height=880,
            min_size=(1080, 680),
        )
        api._window = window
        webview.start()
    except Exception:
        _log_error(traceback.format_exc())
        raise


if __name__ == "__main__":
    main()
