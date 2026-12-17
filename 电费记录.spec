# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：生成 dist/电费记录/电费记录.exe（onedir 模式）。

用法：uv run pyinstaller 电费记录.spec --noconfirm --clean
说明：
- 界面为 pywebview 桌面窗口 + 本地网页（web/），入口 main.py
- web 前端文件（index.html/style.css/app.js）随包打入 _internal/web/
- pywebview 包自带 PyInstaller hook（收集 WebView2 加载器与注入 JS），
  pythonnet/clr_loader 的 hook 由 pyinstaller-hooks-contrib 提供，无需手动 collect_all
- 旧 Qt 界面依赖（PySide6/qfluentwidgets/shiboken6）全部排除，显著减小体积
- 数据文件（data/electricity.db）由 core/db.py 在 exe 同级 data/ 目录运行时创建，不打包
"""

from pathlib import Path

# 只打包网页资源，不包含 web/bridge.py 等 Python 源码（它们进入 PYZ）
web_datas = [
    (str(Path("web") / name), "web")
    for name in ("index.html", "style.css", "app.js")
]

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    datas=web_datas,
    hiddenimports=[
        # 动态选择后端时静态分析可能漏掉，显式声明保险
        "webview.platforms.winforms",
        "webview.platforms.edgechromium",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "PySide6",
        "shiboken6",
        "qfluentwidgets",
        "tkinter",
        "unittest",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="电费记录",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon="assets/icon.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="电费记录",
)
