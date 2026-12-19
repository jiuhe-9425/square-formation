#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一键启动本地网页应用。

    python run.py

不需要安装任何东西：脚本会把 src/ 加进 sys.path 再启动。

两个 Windows 上的坑，这里一并挡掉：

1. **控制台代码页**。中文 Windows 是 936（GBK），英文 Windows 是 437，
   而 Python 3.7+ 在「输出被重定向」时用的是系统默认编码。
   一旦要打印中文，遇到 GBK/437 编不了的字符就直接 UnicodeEncodeError，
   进程当场退出 —— 表现就是「工作台打不开」。
   所以这里先把 stdout/stderr 强制成 UTF-8，并且用 errors="replace" 兜底。
2. **输出看不见**。向导是在一个隐藏的控制台里启动它的，输出进黑洞；
   设了环境变量 SF_LOG_FILE 时，输出改写进那个文件，出问题可以直接看。
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

# --- 编码加固（必须在任何输出之前做） ---
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# --- 输出落盘（可选，由向导通过 SF_LOG_FILE 指定） ---
_log = os.environ.get("SF_LOG_FILE", "")
if _log:
    try:
        _fh = open(_log, "a", encoding="utf-8", buffering=1)
        sys.stdout = _fh
        sys.stderr = _fh
    except Exception:
        pass

from squareformation.web.server import serve  # noqa: E402

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    serve(port=port)
