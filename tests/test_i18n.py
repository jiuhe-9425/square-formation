"""国际化相关测试：文案对齐、双语输出、条件键编号。

运行：
    python tests/test_i18n.py
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from squareformation import i18n
from squareformation.assign import check_conditions
from squareformation.geometry import segments_of
from squareformation.models import Student
from squareformation.pipeline import solve_scenario
from squareformation.scenarios import two_formation_scenario


def _roster(n=8):
    out = []
    for i in range(n // 2):
        out.append(Student(name="F%d" % i, height=160 + i, gender="女"))
    for i in range(n - n // 2):
        out.append(Student(name="M%d" % i, height=172 + i, gender="男"))
    return out


# --------------------------------------------------------------------------- #
# 文案表对齐
# --------------------------------------------------------------------------- #
def test_tables_aligned():
    """中英两套文案表的 key 必须完全一致。"""
    for name, zh, en in (("UI", i18n._UI, i18n._UI),
                         ("DOMAIN", i18n._DOMAIN, i18n._DOMAIN),
                         ("CLI", i18n._CLI, i18n._CLI)):
        assert set(zh["zh"]) == set(zh["en"]), "%s 表中英文 key 不对齐" % name


def test_no_blank_text():
    """文案不能是空串（英文的单位后缀是有意留空，单独排除）。"""
    allowed = {"unit_people", "unit_segments"}
    for lang in ("zh", "en"):
        for table in (i18n._UI, i18n._DOMAIN, i18n._CLI):
            for k, v in table[lang].items():
                if k in allowed:
                    continue
                assert v and str(v).strip(), "%s/%s 文案为空" % (lang, k)


# --------------------------------------------------------------------------- #
# 路线格式
# --------------------------------------------------------------------------- #
def test_format_route_both_languages():
    cells = [(5, 18), (5, 19), (4, 19), (3, 19)]
    assert i18n.format_route(cells, "zh") == "下1格 / 左2格"
    assert i18n.format_route(cells, "en") == "down 1 / left 2"


def test_direction_table_covers_all_directions():
    """geometry 用到的方向字必须在两套语言里都有。"""
    for d in ("右", "左", "下", "上"):
        assert d in i18n.DIRECTION_TEXT["zh"]
        assert d in i18n.DIRECTION_TEXT["en"]


# --------------------------------------------------------------------------- #
# 条件键：语言无关的编号
# --------------------------------------------------------------------------- #
def test_condition_keys_are_neutral():
    """条件键必须是 cond1..cond4，不能含中文。"""
    grid = [[0] * 3 for _ in range(3)]
    for r in range(3):
        for c in range(3):
            grid[r][c] = r * 3 + c
    cond = check_conditions(grid, 3, 3, 0)
    assert set(cond) == {"cond1", "cond2", "cond3", "cond4"}
    for k in cond:
        assert k.isascii(), "条件键不应包含非 ASCII 字符: %s" % k


# --------------------------------------------------------------------------- #
# 双语求解
# --------------------------------------------------------------------------- #
def test_scenario_names_localised():
    for lang, expect in (("zh", "双队形互换"), ("en", "Swap two formations")):
        sc = two_formation_scenario(_roster(), 4, 2, 8, 1, lang=lang)
        assert sc.name == expect
        assert sc.target.name == i18n.domain("formation_2", lang)


def test_notes_are_structured():
    """notes 存 key + 参数，展示层再翻译。"""
    sc = two_formation_scenario(_roster(), 4, 2, 8, 1, lang="en", seed=0)
    sol = solve_scenario(sc)
    for n in sol.metrics.notes:
        assert "key" in n and "args" in n
        assert n["key"] in i18n._DOMAIN["en"]


def test_all_strings_has_dirs():
    """前端需要方向表来自己拼路线。"""
    s = i18n.all_strings("en")
    assert s["lang"] == "en"
    assert s["dirs"]["下"] == "down"
    assert s["dir_unit"] == ""
    assert i18n.all_strings("zh")["dir_unit"] == "格"


def test_normalize_lang():
    assert i18n.normalize("EN") == "en"
    assert i18n.normalize("en-US") == "en"
    assert i18n.normalize("zh-CN") == "zh"
    assert i18n.normalize("zh_TW") == "zh"
    assert i18n.normalize(None) == "zh"
    assert i18n.normalize("fr") == "zh"



def _run_all():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for fn in fns:
        try:
            fn()
            print(f"  [OK] {fn.__name__}")
        except Exception as exc:                       # noqa: BLE001
            failed += 1
            print(f"  [FAIL] {fn.__name__}: {type(exc).__name__}: {exc}")
    print(f"\n{len(fns) - failed}/{len(fns)} 通过")
    return failed


if __name__ == "__main__":
    raise SystemExit(1 if _run_all() else 0)