"""国际化：界面文案与输出术语的中英双语文案表。

设计原则
--------
1. **算法内核不翻译**：核心只产出语言无关的数据（条件编号、人数、方向符号）。
2. **展示层翻译**：界面文案、路线方向词、条件名称都在这一层换成对应语言。
3. **单一文案源**：中英文案都放在本文件，网页前端通过 /api/i18n 取同一份，
   避免前后端各写一套导致对不上。

支持的语言：zh（默认）、en。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

DEFAULT_LANG = "zh"
LANGS = ("zh", "en")

# 方向词：内部用单字表示，展示时翻译
DIRECTION_TEXT: Dict[str, Dict[str, str]] = {
    "zh": {"右": "右", "左": "左", "下": "下", "上": "上"},
    "en": {"右": "right", "左": "left", "下": "down", "上": "up"},
}

# 路线里跟在数字后面的单位（中文带「格」，英文留空）
DIRECTION_UNIT: Dict[str, str] = {"zh": "格", "en": ""}

_UI: Dict[str, Dict[str, str]] = {
    "zh": {
        "title": "方阵变阵工作台",
        "subtitle": "男女分区 · 身高容差 · 最少移动 · 错峰出发",
        "ready": "就绪",
        "computing": "计算中…",
        "done": "完成",
        "done_note": "完成 - {0}",
        "failed": "失败",
        "section_scenario": "1 · 场景",
        "section_rules": "2 · 规则",
        "section_roster": "3 · 名册",
        "mode_two": "双队形互换",
        "mode_single": "单方阵",
        "src_dims": "队形一 排 × 列",
        "src_cols": "队形一 列数",
        "src_step_y": "队形一 排间距",
        "src_step_x": "队形一 列间距",
        "dst_dims": "队形二 排 × 列",
        "dst_cols": "队形二 列数",
        "dst_step_y": "队形二 排间距",
        "dst_step_x": "队形二 列间距",
        "pitch_x": "列间距",
        "pitch_y": "排间距",
        "single_rows": "排数",
        "single_cols": "列数",
        "gender_split": "男女分区",
        "split_none": "不分区",
        "split_row": "前 / 后分区（男前女后）",
        "split_col": "左 / 右分区（男左女右）",
        "tol": "身高容差 (cm)",
        "objective": "优化目标",
        "obj_moves": "先最少移动人数",
        "obj_steps": "先最少总步数",
        "seed": "随机种子",
        "girls_first": "女生排在前面",
        "optimize_source": "队形一也一起优化（争取更多原地不动）",
        "roster_hint": "每行一条：姓名 身高 性别（性别可留空）。也可以直接上传 csv / txt / docx。",
        "roster_placeholder": "张三 172 男\n李四 165 女",
        "btn_example": "载入示例名册",
        "btn_upload": "上传文件",
        "btn_solve": "开始计算",
        "empty_title": "填好名册后点「开始计算」",
        "empty_sub": "会给出站位表、移动路线与错峰出发时刻",
        "result_metrics": "关键指标",
        "result_conditions": "条件核验",
        "result_standing": "站位表",
        "result_moves": "移动路线与出发时刻",
        "moves_hint": "按出发时刻排序 —— 这就是现场同时开动的执行顺序。",
        "th_rowcol": "排 \\ 列",
        "th_col": "第{0}列",
        "th_name": "姓名",
        "th_gender": "性别",
        "th_height": "身高",
        "th_from": "起点",
        "th_to": "终点",
        "th_route": "路线",
        "th_segments": "段数",
        "th_depart": "出发(秒)",
        "th_arrive": "到达(秒)",
        "cond_ok": "全部通过",
        "violations": "违规 {0} 处",
        "example_loaded": "已载入示例名册 {0} 人",
        "roster_empty": "名册是空的",
        "dims_adjusted": "已按名册人数调整队形尺寸",
        "ph_rows": "排数",
        "ph_cols": "列数",
    },
    "en": {
        "title": "Formation Planner",
        "subtitle": "Gender split - height tolerance - fewest moves - staggered start",
        "ready": "Ready",
        "computing": "Working...",
        "done": "Done",
        "done_note": "Done - {0}",
        "failed": "Failed",
        "section_scenario": "1 - Scenario",
        "section_rules": "2 - Rules",
        "section_roster": "3 - Roster",
        "mode_two": "Swap two formations",
        "mode_single": "Single formation",
        "src_dims": "Formation 1: rows x cols",
        "src_cols": "Formation 1: columns",
        "src_step_y": "Formation 1: row pitch",
        "src_step_x": "Formation 1: column pitch",
        "dst_dims": "Formation 2: rows x cols",
        "dst_cols": "Formation 2: columns",
        "dst_step_y": "Formation 2: row pitch",
        "dst_step_x": "Formation 2: column pitch",
        "pitch_x": "column pitch",
        "pitch_y": "row pitch",
        "single_rows": "Rows",
        "single_cols": "Columns",
        "gender_split": "Gender split",
        "split_none": "No split",
        "split_row": "Front / back (boys first)",
        "split_col": "Left / right (boys left)",
        "tol": "Height tolerance (cm)",
        "objective": "Optimise for",
        "obj_moves": "Fewest people moving",
        "obj_steps": "Fewest total steps",
        "seed": "Random seed",
        "girls_first": "Girls come first",
        "optimize_source": "Optimise formation 1 too (more people stay put)",
        "roster_hint": "One person per line: name height gender (gender optional). "
                       "You can also upload a csv / txt / docx file.",
        "roster_placeholder": "Alex 172 M\nBlair 165 F",
        "btn_example": "Load sample roster",
        "btn_upload": "Upload file",
        "btn_solve": "Solve",
        "empty_title": "Fill in the roster, then press Solve",
        "empty_sub": "You get standing tables, routes and departure times",
        "result_metrics": "Key figures",
        "result_conditions": "Condition check",
        "result_standing": "Standing tables",
        "result_moves": "Routes and departure times",
        "moves_hint": "Sorted by departure time - this is the order to follow on the ground.",
        "th_rowcol": "Row \\ Col",
        "th_col": "Col {0}",
        "th_name": "Name",
        "th_gender": "Gender",
        "th_height": "Height",
        "th_from": "From",
        "th_to": "To",
        "th_route": "Route",
        "th_segments": "Turns",
        "th_depart": "Start (s)",
        "th_arrive": "Arrive (s)",
        "cond_ok": "All passed",
        "violations": "{0} violations",
        "example_loaded": "Loaded sample roster of {0}",
        "roster_empty": "The roster is empty",
        "dims_adjusted": "Formation size adjusted to the roster size",
        "ph_rows": "rows",
        "ph_cols": "cols",
    },
}

_DOMAIN: Dict[str, Dict[str, str]] = {
    "zh": {
        "metric_total": "总人数",
        "metric_girls": "女生",
        "metric_boys": "男生",
        "metric_stay": "原地不动",
        "metric_move": "需要移动",
        "metric_distance": "总位移",
        "metric_max_segments": "最多段数",
        "metric_detour": "需绕行",
        "metric_serial_seconds": "逐个走需时",
        "metric_makespan": "错峰总用时",
        "cond1": "条件1 列内递增",
        "cond2": "条件2 行内递增",
        "cond3": "条件3 整行递增",
        "cond4": "条件4 整列递增",
        "formation_1": "队形一",
        "formation_2": "队形二",
        "scenario_two": "双队形互换",
        "scenario_single": "单方阵",
        "note_sidesteps": "侧身让行次数：{0}",
        "note_serial_fallback": "注意：存在无法用等待化解的死锁，已退化为逐人通过的保底方案。",
        "unit_people": "人",
        "unit_cells": "格",
        "unit_seconds": "秒",
        "unit_segments": "段",
        "gender_male": "男",
        "gender_female": "女",
    },
    "en": {
        "metric_total": "People",
        "metric_girls": "Girls",
        "metric_boys": "Boys",
        "metric_stay": "Stayed put",
        "metric_move": "Need to move",
        "metric_distance": "Total distance",
        "metric_max_segments": "Most turns",
        "metric_detour": "Need a detour",
        "metric_serial_seconds": "One at a time",
        "metric_makespan": "All in place after",
        "cond1": "Cond 1: increasing down each column",
        "cond2": "Cond 2: increasing along each row",
        "cond3": "Cond 3: every row below the previous",
        "cond4": "Cond 4: every column right of the previous",
        "formation_1": "Formation 1",
        "formation_2": "Formation 2",
        "scenario_two": "Swap two formations",
        "scenario_single": "Single formation",
        "note_sidesteps": "Sidesteps used: {0}",
        "note_serial_fallback": "Note: some deadlocks cannot be timed away, "
                                "falling back to one-at-a-time movement.",
        "unit_people": "",
        "unit_cells": "cells",
        "unit_seconds": "s",
        "unit_segments": "",
        "gender_male": "M",
        "gender_female": "F",
    },
}


_CLI: Dict[str, Dict[str, Any]] = {
    "zh": {
        "summary": "队形：{0}   共 {1} 人（女 {2} / 男 {3}）",
        "move_line": "原地不动 {0} 人，需要移动 {1} 人，总位移 {2} 格",
        "seg_line": "单人最多 {0} 段；错峰并行总用时 {1} 秒（逐个走需 {2} 秒）",
        "conditions": "条件核验（跨男女分界豁免）：",
        "mark_ok": "√",
        "mark_bad": "×",
        "roster_empty": "名册是空的",
        "written": "已写出 {0}",
        "demo_first": "示例：{0} 人，{1}",
        "demo_move": "原地不动 {0}，需要移动 {1}，总位移 {2} 格，错峰用时 {3} 秒",
        "server_up": "方阵变阵工作台已启动: {0}",
        "server_hint": "按 Ctrl+C 退出。",
        "server_bye": "再见。",
        "csv_header": ["姓名", "性别", "身高", "起点", "终点", "步数",
                       "出发(秒)", "到达(秒)", "路线"],
    },
    "en": {
        "summary": "Formation: {0}   {1} people ({2} girls / {3} boys)",
        "move_line": "{0} stayed put, {1} need to move, {2} cells of travel in total",
        "seg_line": "at most {0} turns each; everybody in place after {1} s "
                    "(one at a time would take {2} s)",
        "conditions": "Condition check (the gender boundary is exempt):",
        "mark_ok": "OK",
        "mark_bad": "X",
        "roster_empty": "The roster is empty",
        "written": "Wrote {0}",
        "demo_first": "Example: {0} people, {1}",
        "demo_move": "{0} stayed put, {1} need to move, {2} cells in total, "
                     "in place after {3} s",
        "server_up": "Formation Planner is running: {0}",
        "server_hint": "Press Ctrl+C to stop.",
        "server_bye": "Bye.",
        "csv_header": ["Name", "Gender", "Height", "From", "To", "Steps",
                       "Start (s)", "Arrive (s)", "Route"],
    },
}


def cli(key: str, lang: str = DEFAULT_LANG, *args, **kwargs) -> str:
    """取命令行输出文案。

    既支持位置参数（cli("summary", "en", a, b)），也支持关键字参数。
    """
    lang = normalize(lang)
    table = _CLI.get(lang, _CLI[DEFAULT_LANG])
    text = table.get(key, _CLI[DEFAULT_LANG].get(key, key))
    if args:
        try:
            text = text.format(*args, **kwargs)
        except (KeyError, IndexError):
            pass
    elif kwargs:
        try:
            text = text.format(*kwargs.values())
        except (KeyError, IndexError):
            pass
    return text


def csv_header(lang: str = DEFAULT_LANG):
    """CSV 表头（随语言变化）。"""
    lang = normalize(lang)
    return list(_CLI.get(lang, _CLI[DEFAULT_LANG])["csv_header"])


def normalize(lang: Optional[str]) -> str:
    """把语言标记规整成受支持的语言代码。"""
    if not lang:
        return DEFAULT_LANG
    tag = str(lang).strip().lower().replace("_", "-")
    if tag.startswith("zh"):
        return "zh"
    if tag.startswith("en"):
        return "en"
    return DEFAULT_LANG


def ui(key: str, lang: str = DEFAULT_LANG, **kwargs) -> str:
    """取界面文案。找不到就退回 key 本身（便于暴露缺漏）。"""
    lang = normalize(lang)
    table = _UI.get(lang, _UI[DEFAULT_LANG])
    text = table.get(key, _UI[DEFAULT_LANG].get(key, key))
    if kwargs:
        try:
            text = text.format(*kwargs.values())
        except (KeyError, IndexError):
            pass
    return text


def domain(key: str, lang: str = DEFAULT_LANG, *args, **kwargs) -> str:
    """取领域术语文案（指标名、条件名、队形名……）。

    既支持位置参数（domain("note_sidesteps", "en", 3)），也支持关键字参数。
    """
    lang = normalize(lang)
    table = _DOMAIN.get(lang, _DOMAIN[DEFAULT_LANG])
    text = table.get(key, _DOMAIN[DEFAULT_LANG].get(key, key))
    if args:
        try:
            text = text.format(*args, **kwargs)
        except (KeyError, IndexError):
            pass
    elif kwargs:
        try:
            text = text.format(*kwargs.values())
        except (KeyError, IndexError):
            pass
    return text


def all_strings(lang: str) -> Dict[str, Dict[str, str]]:
    """整份文案表（前端用）。"""
    lang = normalize(lang)
    return {"lang": lang, "ui": _UI.get(lang, _UI[DEFAULT_LANG]),
            "domain": _DOMAIN.get(lang, _DOMAIN[DEFAULT_LANG]),
            "dirs": DIRECTION_TEXT.get(lang, DIRECTION_TEXT[DEFAULT_LANG]),
            "dir_unit": DIRECTION_UNIT.get(lang, DIRECTION_UNIT[DEFAULT_LANG])}


def direction_name(direction: str, lang: str = DEFAULT_LANG) -> str:
    """方向符号 -> 展示用的词。"""
    table = DIRECTION_TEXT.get(normalize(lang), DIRECTION_TEXT[DEFAULT_LANG])
    return table.get(direction, direction)


def format_route(cells: Sequence[Tuple[int, int]], lang: str = DEFAULT_LANG,
                 sep: str = " / ") -> str:
    """路径 -> 「下1格 / 左5格」或「down 1 / left 5」。"""
    from .geometry import segments_of
    segs = segments_of(list(cells))
    if not segs:
        return ""
    parts = []
    unit = DIRECTION_UNIT.get(normalize(lang), DIRECTION_UNIT[DEFAULT_LANG])
    for d, n in segs:
        name = direction_name(d, lang)
        if unit:
            parts.append(name + str(n) + unit)
        else:
            parts.append(name + " " + str(n))
    return sep.join(parts)
