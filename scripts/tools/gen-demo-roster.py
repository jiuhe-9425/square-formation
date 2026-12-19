#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把包里的演示名册导出成 examples/roster_demo.csv。

唯一事实源是 src/squareformation/scenarios/demo_roster.py，
这个脚本只负责导出，**不要手改 CSV** —— 改了会被测试拦下。

用法：
    python scripts/tools/gen-demo-roster.py          # 写出 CSV
    python scripts/tools/gen-demo-roster.py --check  # 只检查是否一致
"""

from __future__ import annotations

import argparse
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "src"))

from squareformation.scenarios.demo_roster import DEMO_ROSTER  # noqa: E402
from squareformation.stdio import configure_stdio  # noqa: E402

OUT = os.path.join(ROOT, "examples", "roster_demo.csv")


def render() -> str:
    lines = ["姓名,身高,性别"]
    for r in DEMO_ROSTER:
        lines.append("%s,%d,%s" % (r["name"], int(r["height"]), r["gender"]))
    return "\ufeff" + "\r\n".join(lines) + "\r\n"


def _same_text(a, b) -> bool:
    """只比内容，不比行尾。

    仓库里的 CSV 存的是 CRLF（Excel 打开最稳），而 git 检出时也可能按
    .gitattributes 转成 LF。两边内容一样就算同步 —— 行尾不同不该让人
    误以为「代码和 CSV 对不上了」。
    """
    if a is None or b is None:
        return a == b
    return (a.replace("\r\n", "\n").replace("\r", "\n")
            == b.replace("\r\n", "\n").replace("\r", "\n"))


def main(argv=None):
    # Windows 上 stdout 被重定向到管道时用的不是 UTF-8（英文版是 cp1252），
    # print 一句中文就抛 UnicodeEncodeError —— 退出码 1，CI 直接挂。
    configure_stdio()

    p = argparse.ArgumentParser(description="导出示例名册 CSV")
    p.add_argument("--check", action="store_true", help="只检查，不写文件")
    args = p.parse_args(argv)

    want = render()
    have = None
    if os.path.exists(OUT):
        with io.open(OUT, "r", encoding="utf-8", newline="") as fh:
            have = fh.read()
    if args.check:
        if not _same_text(have, want):
            print("示例名册 CSV 与代码不一致，请跑 scripts/tools/gen-demo-roster.py")
            return 1
        print("示例名册 CSV 与代码一致。")
        return 0
    with io.open(OUT, "w", encoding="utf-8", newline="") as fh:
        fh.write(want)
    print("已写出 %s（%d 人）" % (OUT, len(DEMO_ROSTER)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
