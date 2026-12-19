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

OUT = os.path.join(ROOT, "examples", "roster_demo.csv")


def render() -> str:
    lines = ["姓名,身高,性别"]
    for r in DEMO_ROSTER:
        lines.append("%s,%d,%s" % (r["name"], int(r["height"]), r["gender"]))
    return "\ufeff" + "\r\n".join(lines) + "\r\n"


def main(argv=None):
    p = argparse.ArgumentParser(description="导出示例名册 CSV")
    p.add_argument("--check", action="store_true", help="只检查，不写文件")
    args = p.parse_args(argv)

    want = render()
    have = None
    if os.path.exists(OUT):
        with io.open(OUT, "r", encoding="utf-8", newline="") as fh:
            have = fh.read()
    if args.check:
        if have != want:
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
