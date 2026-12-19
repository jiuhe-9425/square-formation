#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""重新生成 docs/images/ 里的界面截图。

这是**文档维护工具**，不是运行时依赖：

    pip install playwright && playwright install chromium
    python scripts/tools/make-screenshots.py

它自己起一个本地服务、用 Chromium 打开网页、载入示例名册、算一遍，
然后把整页和三个局部各截一张（中文 + 英文）。

产物：
    docs/images/web-ui.png        整页（中文）
    docs/images/cards.png        关键指标
    docs/images/standing.png     站位表
    docs/images/moves-table.png  移动路线与出发时刻
    docs/images/*-en.png         上面三个的英文版 + web-ui-en.png

注意：示例名册现在是**虚构数据**（见 src/squareformation/scenarios/demo_roster.py），
所以截图里不会泄露任何真实个人信息。
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "docs", "images")
PORT = int(os.environ.get("SHOT_PORT", "8765"))
VIEWPORT = {"width": 1440, "height": 900}
DPR = 2

TARGETS = [
    ("#cards", "cards"),
    ("#standings", "standing"),
    ("#movesTable", "moves-table"),
]


def start_server():
    env = dict(os.environ)
    env["PYTHONPATH"] = os.path.join(ROOT, "src")
    proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "run.py"), str(PORT)],
                            cwd=ROOT, env=env, stdout=subprocess.DEVNULL,
                            stderr=subprocess.STDOUT)
    url = "http://127.0.0.1:%d/api/health" % PORT
    for _ in range(60):
        try:
            with urllib.request.urlopen(url, timeout=1) as resp:
                if resp.status == 200:
                    return proc
        except Exception:
            time.sleep(0.5)
    proc.terminate()
    raise SystemExit("本地服务没起来")


def shoot(page, suffix):
    page.screenshot(path=os.path.join(OUT, "web-ui%s.png" % suffix), full_page=True)
    for sel, stem in TARGETS:
        page.locator(sel).screenshot(path=os.path.join(OUT, "%s%s.png" % (stem, suffix)))
    print("  已保存 %s 系列的截图" % (suffix or "（中文）"))


# 状态栏：计算中是「计算中…」/「Working...」（都以省略号结尾），
# 完成后换成别的文案。所以等「变了、而且不是计算中」就是终态。
WAIT_DONE = (
    "prev => {"
    "  const t = document.querySelector('#status').textContent.trim();"
    "  if (t === prev) return false;"
    "  if (t.endsWith('\\u2026')) return false;"
    "  if (t.endsWith('...')) return false;"
    "  return true;"
    "}")


def solve(page):
    page.click("#loadExample")
    page.wait_for_function("document.querySelector('#roster').value.split('\\n').length > 5")
    before = page.locator("#status").inner_text().strip()
    page.click("#solveBtn")
    page.wait_for_selector("#standings table tbody tr")
    page.wait_for_function(WAIT_DONE, arg=before)
    page.wait_for_timeout(300)


def main():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise SystemExit("需要 playwright：pip install playwright && playwright install chromium")

    proc = start_server()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport=VIEWPORT, device_scale_factor=DPR)
            page.goto("http://127.0.0.1:%d/" % PORT, wait_until="networkidle")

            solve(page)
            shoot(page, "")

            page.click("#langSeg .lang-btn[data-lang='en']")
            page.wait_for_timeout(400)
            # 重新载入页面：语言偏好存在本地，刷新后仍是英文；
            # 顺便清掉上一次的结果，避免抓到旧表格
            page.reload(wait_until="networkidle")
            page.wait_for_timeout(400)
            active = page.locator("#langSeg .lang-btn.active").inner_text().strip()
            if "EN" not in active:
                page.click("#langSeg .lang-btn[data-lang='en']")
                page.wait_for_timeout(400)
            solve(page)
            shoot(page, "-en")

            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
    print("截图已更新到 " + OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
