# -*- coding: utf-8 -*-
"""旧版 Qt/Fluent 界面入口（保留以备回退）。

web 版入口为 main.py；如 WebView 方案出现问题，可用 `uv run python main_qt.py` 启动旧版。
"""

import sys

from PySide6.QtWidgets import QApplication
from qfluentwidgets import Theme, setTheme, setThemeColor

from core.db import Database
from ui.main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("电费记录")

    setTheme(Theme.AUTO)
    setThemeColor("#0078d4")

    db = Database()
    window = MainWindow(db)
    window.show()
    code = app.exec()
    db.close()
    sys.exit(code)


if __name__ == "__main__":
    main()