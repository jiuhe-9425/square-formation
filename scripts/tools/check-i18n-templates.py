#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检查 Bootstrap.ps1 的 i18n 模板与调用点是否对得上。

真机事故（0.3.10）：模板写成

    found_h = "找到了 Python {0}（版本 {1}）。"

调用点又传了一个字面量

    Format-Text "found_h" $script:Lang @("Python", $Version)

拼出来就是「找到了 Python Python（版本 3.13.1）。」
语法完全合法、CI 也绿，只有用户看得见。所以这里不能只查语法，
必须把「模板 + 调用点」当成一个整体来查。

规则：
    TPL-001  模板的占位符个数 != 调用点的实参数个数
    TPL-002  调用了不存在的模板 key（Get-Text 拼错会静默回退成中文）
    TPL-003  模板字面量里出现了与常量实参相同的词（重复词，如 Python Python）
    TPL-004  模板内部相邻同词重复（字面量级重复）
    TPL-005  同一个 key 在中英文表里的占位符个数不一致
    TPL-006  Get-Text 取了带占位符的模板（会原样露出 {0}）

用法：
    python scripts/tools/check-i18n-templates.py
    python scripts/tools/check-i18n-templates.py --file launcher/Bootstrap.ps1
    python scripts/tools/check-i18n-templates.py --self-test

退出码：0 = 干净；1 = 发现问题；2 = 用法错误
"""

from __future__ import annotations

import argparse
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_FILE = os.path.join(ROOT, "launcher", "Bootstrap.ps1")

DEF_RE = re.compile(r'^\s*([A-Za-z][A-Za-z0-9_]*)\s*=\s*"(.*)"\s*$')
PH_RE = re.compile(r"\{(\d+)\}")
FMT_RE = re.compile(r'Format-Text\s+"([^"]+)"')
GET_RE = re.compile(r'Get-Text\s+"([^"]+)"')
LANG_RE = re.compile(r"\$[A-Za-z:.]+")
WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]*")


def split_args(inner):
    """把 @(...) 里面的实参按顶层逗号切开（认得引号和括号）。"""
    parts, buf = [], []
    depth = 0
    quote = False
    for c in inner:
        if quote:
            if c == '"':
                quote = False
            buf.append(c)
            continue
        if c == '"':
            quote = True
            buf.append(c)
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        if c == "," and depth == 0:
            parts.append("".join(buf).strip())
            buf = []
            continue
        buf.append(c)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return [p for p in parts if p]


def parse_defs(lines):
    """收集所有模板定义：key -> [定义列表]。同一个 key 可能中英文各一份。"""
    defs = {}
    for i, raw in enumerate(lines, 1):
        m = DEF_RE.match(raw.rstrip("\r\n"))
        if not m:
            continue
        key, val = m.group(1), m.group(2)
        idxs = [int(x) for x in PH_RE.findall(val)]
        nph = (max(idxs) + 1) if idxs else 0
        defs.setdefault(key, []).append({"line": i, "val": val, "nph": nph})
    return defs


def parse_calls(lines):
    """收集 Format-Text / Get-Text 的调用点。"""
    calls = []
    for i, raw in enumerate(lines, 1):
        line = raw.strip()
        if line.startswith("#") or line.startswith("rem "):
            continue
        for m in FMT_RE.finditer(line):
            key = m.group(1)
            rest = line[m.end():].lstrip()
            lm = LANG_RE.match(rest)
            args = None
            if lm:
                after = rest[lm.end():]
                am = re.match(r"\s*@\(", after)
                if am:
                    start = am.end()
                    depth = 1
                    j = start
                    while j < len(after):
                        if after[j] == "(":
                            depth += 1
                        elif after[j] == ")":
                            depth -= 1
                            if depth == 0:
                                break
                        j += 1
                    args = split_args(after[start:j]) if depth == 0 else []
                else:
                    args = []
            calls.append({"line": i, "key": key, "args": args,
                         "text": line, "fn": "Format-Text"})
        for m in GET_RE.finditer(line):
            calls.append({"line": i, "key": m.group(1), "args": [],
                         "text": line, "fn": "Get-Text"})
    return calls


def literal_of(arg):
    """实参是双引号字面量时返回它的内容，否则返回 None。"""
    a = arg.strip()
    if len(a) >= 2 and a[0] == '"' and a[-1] == '"':
        return a[1:-1]
    return None


def has_word(text, word):
    """text 里是否出现了一个完整的 word（按词边界判断，忽略大小写）。"""
    if not word or " " in word:
        return False
    if WORD_RE.fullmatch(word):
        pat = r"(?<![A-Za-z0-9_])" + re.escape(word) + r"(?![A-Za-z0-9_])"
    else:
        pat = re.escape(word)
    return re.search(pat, text, re.IGNORECASE) is not None


def check_content(text):
    """检查一份脚本文本，返回 (问题列表, 模板定义数, 调用点数)。"""
    lines = text.split("\n")
    defs = parse_defs(lines)
    calls = parse_calls(lines)
    problems = []

    # TPL-005：同一个 key 的各语言版本，占位符个数必须一样
    for key, ds in sorted(defs.items()):
        counts = set(d["nph"] for d in ds)
        if len(counts) > 1:
            detail = "、".join("第 %d 行 %d 个" % (d["line"], d["nph"]) for d in ds)
            problems.append(("TPL-005", ds[0]["line"], key,
                             "同一个 key 的占位符个数不一致：" + detail))

    for c in calls:
        key = c["key"]
        if key not in defs:
            problems.append(("TPL-002", c["line"], key, "模板里没有这个 key"))
            continue
        if c["fn"] == "Get-Text":
            for d in defs[key]:
                if d["nph"] > 0:
                    problems.append((
                        "TPL-006", c["line"], key,
                        "Get-Text 不能取带占位符的模板（会原样露出 {0}），"
                        "要用 Format-Text（模板在第 %d 行）" % d["line"]))
            continue
        if c["args"] is None:
            problems.append(("TPL-002", c["line"], key, "调用点没有语言参数"))
            continue
        nargs = len(c["args"])
        for d in defs[key]:
            if d["nph"] != nargs:
                problems.append((
                    "TPL-001", c["line"], key,
                    "模板要 %d 个参数，实传 %d 个（模板在第 %d 行）"
                    % (d["nph"], nargs, d["line"]),
                ))
            # TPL-003：模板字面量里已经写了某个词，实参又传了同一个词 -> 重复
            literal_text = PH_RE.sub("", d["val"])
            for a in c["args"]:
                lit = literal_of(a)
                if lit and has_word(literal_text, lit):
                    problems.append((
                        "TPL-003", c["line"], key,
                        "模板里已经有 %s，调用点又传了 %s -> 会拼出重复词"
                        % (lit, lit),
                    ))

    # TPL-004：模板内部相邻同词重复
    for key, ds in sorted(defs.items()):
        for d in ds:
            for m in re.finditer(r"(?<![A-Za-z\u4e00-\u9fff])([A-Za-z\u4e00-\u9fff]{2,})[ \u3000]+\1(?![A-Za-z\u4e00-\u9fff])", d["val"]):
                problems.append((
                    "TPL-004", d["line"], key,
                    "模板里有相邻重复词：%s" % m.group(0),
                ))

    return problems, sum(len(v) for v in defs.values()), len(calls)


def read_file(path):
    with io.open(path, "r", encoding="utf-8-sig", newline="") as fh:
        return fh.read()


SELF_TEST_BAD = """\
$zh = @{
    found_h = "找到了 Python {0}（版本 {1}）。"
    cnt_h   = "一共有 {0} 个，共 {1} 排"
    ok_h    = "一切正常"
}
$en = @{
    found_h = "Found Python {0} (version {1})."
    ok_h    = "All good"
}
Set-Card $a (Format-Text "found_h" $Lang @("Python", $Version))
Set-Card $b (Format-Text "cnt_h" $Lang @("a"))
Set-Card $c (Format-Text "nope_h" $Lang @())
Set-Card $d (Get-Text "no_such_key" $Lang)
Set-Card $e (Get-Text "found_h" $Lang)
"""

SELF_TEST_GOOD = """\
$zh = @{
    found_h = "找到了 {0}（版本 {1}）。"
    cnt_h   = "一共有 {0} 个，共 {1} 排"
    ok_h    = "一切正常"
}
$en = @{
    found_h = "Found {0} (version {1})."
    ok_h    = "All good"
}
Set-Card $a (Format-Text "found_h" $Lang @("Python", $Version))
Set-Card $b (Format-Text "cnt_h" $Lang @("a", "b"))
Set-Card $d (Get-Text "ok_h" $Lang)
"""


def self_test():
    ok = True
    bad, _, _ = check_content(SELF_TEST_BAD)
    ids_bad = set(p[0] for p in bad)
    for rule in ("TPL-001", "TPL-002", "TPL-003", "TPL-006"):
        if rule not in ids_bad:
            print("FAIL: 坏样本没有命中 " + rule)
            ok = False

    good, _, _ = check_content(SELF_TEST_GOOD)
    if good:
        print("FAIL: 好样本被误报了：")
        for p in good:
            print("   " + str(p))
        ok = False

    # 反向测试的另一半：只把重复词修好，TPL-003 必须消失
    fixed = SELF_TEST_BAD.replace("找到了 Python {0}", "找到了 {0}").replace(
        "Found Python {0}", "Found {0}")
    after, _, _ = check_content(fixed)
    if "TPL-003" in set(p[0] for p in after):
        print("FAIL: 修好重复词之后 TPL-003 还在")
        ok = False

    # 中英文占位符个数不一致必须被抓出来
    mixed = SELF_TEST_GOOD.replace('found_h = "Found {0} (version {1})."',
                                   'found_h = "Found {0} (version {1}) {2}."')
    mm, _, _ = check_content(mixed)
    if "TPL-005" not in set(p[0] for p in mm):
        print("FAIL: 中英文占位符个数不一致没有命中 TPL-005")
        ok = False

    if ok:
        print("i18n 模板检查自测通过"
              "（坏样本命中 TPL-001/002/003/006；好样本干净；"
              "修好重复词后 TPL-003 消失；中英文不一致命中 TPL-005）")
        return 0
    return 1


def main(argv=None):
    p = argparse.ArgumentParser(
        description="检查 Bootstrap.ps1 的 i18n 模板与调用点是否一致")
    p.add_argument("--file", default=DEFAULT_FILE, help="要检查的 ps1 文件")
    p.add_argument("--self-test", action="store_true", help="跑反向自测")
    args = p.parse_args(argv)

    if args.self_test:
        return self_test()

    path = args.file
    if not os.path.isabs(path):
        path = os.path.join(ROOT, path)
    if not os.path.exists(path):
        print("找不到文件: " + path, file=sys.stderr)
        return 2

    problems, n_def, n_call = check_content(read_file(path))
    print("模板定义 %d 个，调用点 %d 个：%s" % (n_def, n_call, path))
    if not problems:
        print("i18n 模板检查通过：没有占位符数量错配，也没有重复词。")
        return 0
    print("!! 发现 %d 处问题：" % len(problems))
    for rule, line, key, why in problems:
        print("   [%s] 第 %d 行  %s  -> %s" % (rule, line, key, why))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
