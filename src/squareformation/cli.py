"""命令行入口。

    python -m squareformation web                 启动本地网页应用
    python -m squareformation demo                跑一个内置示例
    python -m squareformation solve 名册.csv --mode two --src 10x8 --dst 20x4
    python -m squareformation solve 名册.docx --json 结果.json --csv 路线.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from typing import List, Optional

from .i18n import cli as T, csv_header, domain, format_route, normalize
from .io.roster import load_roster
from .models import Student
from .pipeline import Scenario, solve_scenario
from .scenarios import single_formation_scenario, two_formation_scenario
from .web.server import serve


def _force_utf8(stream) -> bool:
    """把一个「重定向出去的」输出流改成 UTF-8。返回是否改成功。

    Windows 上 stdout 被重定向到管道或文件时，Python 用的是系统 ANSI 代码页，
    不是 UTF-8：中文机器是 cp936，**英文机器是 cp1252**。内置示例的姓名是中文，
    直接 print 就会抛 UnicodeEncodeError —— 整条命令直接挂掉，退出码 1。

    规矩就三条：
      - 终端（isatty）：不动。Windows 控制台自己转码，改了反而会显示成乱码；
      - 重定向出去：改成 UTF-8。跟本项目写 JSON / CSV 的口径一致（那边本来就显式
        写了 encoding="utf-8"），下游读文件不用再猜编码；
      - 用户用 PYTHONIOENCODING 明确指定过编码：尊重它，但把错误处理改成 replace，
        免得又变成「一打印中文就崩」。
    """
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


def _configure_stdio() -> None:
    """命令行启动时统一把输出流的口径定下来。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is None:
                continue
            if stream.isatty():
                continue
            _force_utf8(stream)
        except Exception:
            pass


def _dims(text: str):
    """解析 "10x8" -> (10, 8)。"""
    t = text.lower().replace("×", "x").replace("*", "x").replace(",", "x")
    parts = [p for p in t.split("x") if p]
    if len(parts) != 2:
        raise argparse.ArgumentTypeError(f"尺寸格式应为 排x列，例如 10x8（得到 {text}）")
    return int(parts[0]), int(parts[1])


def build_scenario(args, roster: List[Student]) -> Scenario:
    lang = normalize(getattr(args, "lang", "zh"))
    if args.mode == "two":
        sr, sc = _dims(args.src)
        dr, dc = _dims(args.dst)
        return two_formation_scenario(
            roster, sr, sc, dr, dc,
            src_step=(args.src_step_x, args.src_step_y),
            dst_step=(args.dst_step_x, args.dst_step_y),
            tol=args.tol, seed=args.seed, optimize_source=not args.fix_source,
            lang=lang)
    rows, cols = _dims(args.src)
    return single_formation_scenario(
        roster, rows, cols, gender_split=args.gender_split,
        girls_first=args.girls_first, tol=args.tol, seed=args.seed, lang=lang)


def _gender_label(gender: str, lang: str) -> str:
    """性别列按语言显示（内部永远是 男/女）。"""
    if gender == "男":
        return domain("gender_male", lang)
    if gender == "女":
        return domain("gender_female", lang)
    return ""


def cmd_solve(args) -> int:
    lang = normalize(getattr(args, "lang", "zh"))
    roster = load_roster(args.roster)
    if not roster:
        print(T("roster_empty", lang), file=sys.stderr)
        return 2
    sc = build_scenario(args, roster)
    sol = solve_scenario(sc)
    m = sol.metrics
    print(T("summary", lang, sol.scenario_name, m.total, m.girls, m.boys))
    print(T("move_line", lang, m.stay, m.move, m.distance))
    print(T("seg_line", lang, m.max_segments, m.makespan, m.serial_seconds))
    # 只显示这个队形真的要求的条件，不适用的条件别摆出来吓人
    req = set(m.required_conditions) if m.required_conditions else None
    print(T("conditions", lang) + " " + ", ".join(
        f"{domain(k, lang)}={T('mark_ok', lang) if v else T('mark_bad', lang)}"
        for k, v in m.conditions.items() if req is None or k in req))
    for note in m.notes:
        print(domain(note["key"], lang, *note.get("args", [])))

    if args.json:
        payload = {
            "lang": lang,
            "metrics": {
                "total": m.total, "girls": m.girls, "boys": m.boys,
                "stay": m.stay, "move": m.move, "distance": m.distance,
                "max_segments": m.max_segments, "detour": m.detour,
                "serial_seconds": m.serial_seconds, "makespan": m.makespan,
                "violations": m.violations,
            },
            "conditions": m.conditions,
            "required_conditions": list(m.required_conditions),
            "formations": [
                {
                    "name": lay.formation.name,
                    "rows": lay.formation.rows, "cols": lay.formation.cols,
                    "grid": sol.standing(lay),
                } for lay in ([sol.source] if sol.source else []) + [sol.target]
            ],
            "moves": [
                {
                    "name": s.name, "gender": s.gender, "height": s.height,
                    "start": list(s.start) if s.start else None,
                    "goal": list(s.goal) if s.goal else None,
                    "steps": s.steps,
                    "route": format_route(s.cells, lang),
                    "depart": s.depart, "arrive": s.arrive,
                } for s in sorted(sol.roster, key=lambda z: (z.depart or 0, z.name))
                if s.is_mover
            ],
        }
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=1)
        print(T("written", lang, args.json))

    if args.csv:
        with open(args.csv, "w", encoding="utf-8-sig", newline="") as fh:
            wcsv = csv.writer(fh)
            wcsv.writerow(csv_header(lang))
            for s in sorted(sol.roster, key=lambda z: (z.depart or 0, z.name)):
                if not s.is_mover:
                    continue
                wcsv.writerow([s.name, _gender_label(s.gender, lang), s.height,
                               " ".join(map(str, s.start)), " ".join(map(str, s.goal)),
                               s.steps, s.depart, s.arrive,
                               format_route(s.cells, lang)])
        print(T("written", lang, args.csv))
    return 0


def _segs(cells):
    from .geometry import segments_of
    return segments_of(cells)


def _fit_dims(n: int):
    # 给 n 个人挑一个尽量方正的 排x列；n 是质数时退化为 1 排 n 列
    best = None
    for rows in range(1, n + 1):
        if n % rows:
            continue
        cols = n // rows
        score = abs(rows - cols)
        if best is None or score < best[0]:
            best = (score, rows, cols)
    return (best[1], best[2]) if best else (1, n)


def cmd_demo(args) -> int:
    from .web.server import EXAMPLE_ROSTER
    lang = normalize(getattr(args, "lang", "zh"))
    roster = [Student(name=p["name"], height=p["height"], gender=p["gender"])
              for p in EXAMPLE_ROSTER]
    rows, cols = _dims(args.src)
    if rows * cols != len(roster):
        rows, cols = _fit_dims(len(roster))
    # 经典场景：两个队形摆在同一块场地上互换（10 排 8 列 -> 20 排 4 列 的缩小版）
    src_rows, src_cols = (rows, cols) if rows * cols == len(roster) else _fit_dims(len(roster))
    dst_rows = src_rows * 2
    dst_cols = max(1, (src_rows * src_cols) // dst_rows)
    sc = two_formation_scenario(roster, src_rows, src_cols, dst_rows, dst_cols,
                                 src_step=(1, 2), dst_step=(2, 1),
                                 name=domain("scenario_two", lang), seed=args.seed,
                                 lang=lang)
    sol = solve_scenario(sc)
    m = sol.metrics
    print(T("demo_first", lang, m.total, sol.scenario_name))
    print(T("demo_move", lang, m.stay, m.move, m.distance, m.makespan))
    for lay in ([sol.source] if sol.source else []) + [sol.target]:
        print()
        print(lay.formation.name)
        for r, row in enumerate(sol.standing(lay)):
            print("  " + " | ".join(x.ljust(8) for x in row))
    return 0


def cmd_web(args) -> int:
    serve(host=args.host, port=args.port, open_browser=not args.no_browser,
          lang=getattr(args, "lang", "zh"))
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    _configure_stdio()
    ap = argparse.ArgumentParser(
        prog="squareformation",
        description="方阵变阵与错峰调度引擎")
    sub = ap.add_subparsers(dest="cmd")

    p_web = sub.add_parser("web", help="启动本地网页应用")
    p_web.add_argument("--host", default="127.0.0.1")
    p_web.add_argument("--port", type=int, default=8765)
    p_web.add_argument("--no-browser", action="store_true")
    p_web.add_argument("--lang", choices=["zh", "en"], default="zh",
                       help="界面默认语言 / default UI language")
    p_web.set_defaults(func=cmd_web)

    p_demo = sub.add_parser("demo", help="跑一个内置示例")
    p_demo.add_argument("--src", default="6x8")
    p_demo.add_argument("--seed", type=int, default=0)
    p_demo.add_argument("--lang", choices=["zh", "en"], default="zh",
                         help="输出语言 / output language")
    p_demo.set_defaults(func=cmd_demo)

    p_solve = sub.add_parser("solve", help="读名册并求解")
    p_solve.add_argument("roster", help="名册文件（csv/txt/docx/xlsx）")
    p_solve.add_argument("--mode", choices=["two", "single"], default="two")
    p_solve.add_argument("--src", default="10x8", help="源队形 排x列")
    p_solve.add_argument("--dst", default="20x4", help="目标队形 排x列")
    p_solve.add_argument("--src-step-x", type=int, default=1)
    p_solve.add_argument("--src-step-y", type=int, default=2)
    p_solve.add_argument("--dst-step-x", type=int, default=2)
    p_solve.add_argument("--dst-step-y", type=int, default=1)
    p_solve.add_argument("--gender-split", choices=["none", "row", "col"], default="row")
    p_solve.add_argument("--girls-first", action="store_true", default=True)
    p_solve.add_argument("--fix-source", action="store_true",
                         help="不优化源队形")
    p_solve.add_argument("--tol", type=int, default=2)
    p_solve.add_argument("--objective", choices=["moves", "steps"], default="moves")
    p_solve.add_argument("--seed", type=int, default=0)
    p_solve.add_argument("--json", help="结果写到这个 json")
    p_solve.add_argument("--csv", help="路线写到这个 csv")
    p_solve.add_argument("--lang", choices=["zh", "en"], default="zh",
                         help="输出语言 / output language")
    p_solve.set_defaults(func=cmd_solve)

    args = ap.parse_args(argv)
    if not getattr(args, "func", None):
        ap.print_help()
        return 1
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
