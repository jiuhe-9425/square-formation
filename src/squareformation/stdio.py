"""输出流口径：重定向出去的输出必须是 UTF-8，别让中文把进程打崩。

真机事故（0.3.12 / 0.3.13）：
    Windows 上 stdout 被重定向到管道或文件时，Python 用的不是 UTF-8，
    而是系统 ANSI 代码页：中文机器 cp936，**英文机器 cp1252**。
    只要 print 一句中文就抛 UnicodeEncodeError，进程退出码 1 ——
    GitHub 的 Windows runner 就是英文版（cp1252）。

    0.3.12 修了命令行（squareformation.cli），0.3.13 把同一套规矩
    铺到独立工具脚本上（scripts/tools/ 下那几个 print 中文的地方）。

规矩就三条：
    - 终端（isatty）：一个字都不动。Windows 控制台自己转码，改了反而显示成乱码；
    - 重定向出去（管道、文件）：改成 UTF-8。跟本项目写 JSON / CSV 的口径一致
      （那边本来就显式写了 encoding="utf-8"），下游读文件不用再猜编码；
    - 用户用 PYTHONIOENCODING 明确指定过编码：尊重它，但把错误处理改成 replace，
      免得又变成「一打印中文就崩」。
"""

from __future__ import annotations

import os
import sys


def force_utf8(stream) -> bool:
    """把一个「重定向出去的」输出流改成 UTF-8。返回是否改成功。"""
    try:
        if stream is None:
            return False
        enc = (getattr(stream, "encoding", "") or "").lower().replace("-", "").replace("_", "")
        if "utf" in enc:
            return False
        if os.environ.get("PYTHONIOENCODING"):
            stream.reconfigure(errors="replace")
        else:
            stream.reconfigure(encoding="utf-8", errors="replace")
        return True
    except Exception:
        # 换了环境（pytest 捕获流、已关闭的管道）就放弃，不影响主流程
        return False


def configure_stdio() -> None:
    """程序启动时统一把输出流的口径定下来。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is None:
                continue
            if stream.isatty():
                continue
            force_utf8(stream)
        except Exception:
            pass
