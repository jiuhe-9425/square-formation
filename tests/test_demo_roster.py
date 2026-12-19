# -*- coding: utf-8 -*-
"""演示名册必须是虚构数据，而且代码与 CSV 不能漂移。

三条规矩：
1. examples/roster_demo.csv 必须和包里的事实源一模一样（否则两边会漂移）
2. 姓名必须长得像「学员NN」——公开仓库里不允许出现真实个人信息
3. 人数、性别、身高取值必须合法（算法要靠这些区分）
"""

import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from squareformation.scenarios.demo_roster import DEMO_ROSTER  # noqa: E402

CSV_PATH = os.path.join(ROOT, "examples", "roster_demo.csv")
CSV_EN_PATH = os.path.join(ROOT, "examples", "roster_demo_en.csv")
NAME_RE = re.compile(r"^学员\d{2}$")


def test_csv_matches_source():
    """CSV 与事实源逐行一致。"""
    # 行尾无关：仓库里存的是 CRLF（Excel 打开最稳），git 检出时也可能按
    # .gitattributes 转成 LF —— 两种都算一致，不能误判成「漂移了」。
    with io.open(CSV_PATH, "r", encoding="utf-8-sig") as fh:
        rows = [r for r in fh.read().splitlines() if r.strip()]
    assert rows[0] == "姓名,身高,性别"
    body = rows[1:]
    assert len(body) == len(DEMO_ROSTER)
    for line, item in zip(body, DEMO_ROSTER):
        parts = line.split(",")
        assert len(parts) == 3, line
        assert parts[0] == item["name"], line
        assert int(parts[1]) == int(item["height"]), line
        assert parts[2] == item["gender"], line


def test_names_are_fictional():
    """姓名必须是「学员NN」这种一眼看出是演示数据的写法。"""
    for item in DEMO_ROSTER:
        name = str(item["name"])
        assert NAME_RE.match(name), "演示名册里出现了不像虚构数据的姓名: " + name


def test_no_duplicate_names():
    names = [str(i["name"]) for i in DEMO_ROSTER]
    assert len(set(names)) == len(names)


def test_fields_valid():
    for item in DEMO_ROSTER:
        assert 140 <= int(item["height"]) <= 210, item
        assert item["gender"] in ("男", "女"), item
    assert len(DEMO_ROSTER) >= 16


def test_english_demo_roster_is_fictional():
    """英文示例名册也是虚构数据：姓名唯一、只含字母、行数合法。"""
    import csv
    with io.open(CSV_EN_PATH, "r", encoding="utf-8-sig", newline="") as fh:
        rows = [r for r in csv.reader(fh) if r]
    assert rows[0][0].lower() == "name"
    body = rows[1:]
    assert len(body) >= 16
    names = [r[0] for r in body]
    assert len(set(names)) == len(names)
    for r in body:
        assert re.match(r"^[A-Za-z][A-Za-z .\'-]*$", r[0]), r
        assert 140 <= int(r[1]) <= 210, r
        assert r[2].upper() in ("M", "F"), r


if __name__ == "__main__":
    for fn in (test_csv_matches_source, test_names_are_fictional,
               test_no_duplicate_names, test_fields_valid,
               test_english_demo_roster_is_fictional):
        fn()
        print("[OK] " + fn.__name__)
    print("演示名册检查通过：%d 人，全部虚构，CSV 与代码一致" % len(DEMO_ROSTER))