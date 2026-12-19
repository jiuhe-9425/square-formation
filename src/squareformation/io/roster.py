"""名册读取：把各种格式的名册读成统一的 Student 列表。

支持
----
* CSV / TXT：每行「姓名, 身高, 性别」或「姓名 身高 性别」，可带表头；
* DOCX：读取文档里的表格（姓名 / 身高 / 性别三列）；
* Excel：可选依赖 openpyxl。

性别列接受 男/女/m/f/male/female 等写法，也接受「男左女右」这类备注之外的空值。
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from collections import Counter
from typing import Dict, List, Optional, Sequence, Tuple

from ..models import FEMALE_KEYS, MALE_KEYS, Student


def parse_gender(token: str) -> str:
    """把各种性别写法归一成 "男" / "女" / ""。"""
    t = (token or "").strip().lower()
    if t in MALE_KEYS:
        return "男"
    if t in FEMALE_KEYS:
        return "女"
    return ""


def mode_value(values: Sequence[int]) -> int:
    """众数；并列时取离平均数更近的那个（再并列取较小值）。"""
    if not values:
        return 0
    cnt = Counter(values)
    best = max(cnt.values())
    cands = sorted(v for v, c in cnt.items() if c == best)
    avg = sum(values) / len(values)
    return min(cands, key=lambda v: (abs(v - avg), v))


def fill_missing_males(boys: List[Tuple[str, int]], need: int) -> List[Tuple[str, int]]:
    """按男生身高的众数补齐缺失记录（名册人数不足时用）。"""
    m = mode_value([h for _, h in boys])
    added = []
    tags = "甲乙丙丁戊己庚辛壬癸"
    for i in range(need):
        added.append((f"补录男{tags[i] if i < len(tags) else i + 1}", m))
    return added


def _rows_to_students(rows: Sequence[Sequence[str]]) -> List[Student]:
    out: List[Student] = []
    for cells in rows:
        if len(cells) < 2:
            continue
        name = (cells[0] or "").strip()
        htxt = (cells[1] or "").strip()
        sex = parse_gender(cells[2] if len(cells) > 2 else "")
        if not name or not htxt.isdigit():
            continue
        out.append(Student(name=name, height=int(htxt), gender=sex))
    return out


def parse_csv(path: str) -> List[Student]:
    """读取 CSV（逗号/制表符分隔，自动跳过表头）。"""
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        sample = fh.read(4096)
        fh.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        rows = [r for r in csv.reader(fh, dialect)]
    return _rows_to_students(rows)


def parse_txt(path: str) -> List[Student]:
    """读取纯文本：每行「姓名 身高 性别」，空白与 # 开头的行忽略。"""
    rows = []
    with open(path, "r", encoding="utf-8-sig") as fh:   # utf-8-sig: 带 BOM 也不把 BOM 当名字
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = re.split(r"[,\s\t]+", line)
            rows.append(parts)
    return _rows_to_students(rows)


def parse_docx(path: str) -> List[Student]:
    """
    读取 docx 里的表格，取「姓名 / 身高 / 性别」三列。

    直接解 XML，不依赖 python-docx（少一个依赖）。
    """
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    # 用 <w:t(?: [^>]*)?> 精确匹配文本标签, 避免误匹配 <w:tcPr>/<w:tblPr> 等
    text_re = re.compile(r"<w:t(?: [^>]*)?>(.*?)</w:t>", re.S)
    rows: List[List[str]] = []
    for tbl in re.findall(r"<w:tbl[ >].*?</w:tbl>", xml, re.S):
        for tr in re.findall(r"<w:tr[ >].*?</w:tr>", tbl, re.S):
            cells = []
            for tc in re.findall(r"<w:tc[ >].*?</w:tc>", tr, re.S):
                cells.append("".join(text_re.findall(tc)).strip())
            if len(cells) >= 2:
                rows.append(cells)
    return _rows_to_students(rows)


def parse_excel(path: str, sheet: Optional[str] = None) -> List[Student]:
    """读取 Excel（需要 openpyxl）。"""
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True)
    ws = wb[sheet] if sheet else wb.worksheets[0]
    rows = [["" if c.value is None else str(c.value) for c in row]
            for row in ws.iter_rows()]
    return _rows_to_students(rows)


def parse_text_blob(text: str) -> List[Student]:
    """直接解析一段文本（Web 前端粘贴名册用）。"""
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        rows.append(re.split(r"[,\s\t]+", line))
    return _rows_to_students(rows)


def load_roster(path: str) -> List[Student]:
    """按扩展名自动选择解析器。"""
    low = path.lower()
    if low.endswith(".csv"):
        return parse_csv(path)
    if low.endswith((".txt", ".tsv")):
        return parse_txt(path)
    if low.endswith(".docx"):
        return parse_docx(path)
    if low.endswith((".xlsx", ".xlsm")):
        return parse_excel(path)
    raise ValueError(f"暂不支持的名册格式: {path}（支持 csv/txt/docx/xlsx）")
