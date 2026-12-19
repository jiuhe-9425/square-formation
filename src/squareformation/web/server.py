"""本地 Web 应用：浏览器里点点鼠标就能排方阵、算路线、排出发时刻。

只用标准库（http.server），不装任何第三方包：
    python -m squareformation web        # 然后浏览器打开 http://127.0.0.1:8765

API
---
POST /api/solve    提交名册与参数，返回站位表 / 路线 / 出发时刻
GET  /api/example  取一份示例名册
GET  /api/health   健康检查
"""

from __future__ import annotations

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from ..i18n import all_strings, cli as T, domain, format_route, normalize
from ..io.roster import parse_gender
from ..models import Formation, Student
from ..pipeline import Scenario, solve_scenario
from ..scenarios import single_formation_scenario, two_formation_scenario
from ..scenarios.demo_roster import DEMO_ROSTER

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765

EXAMPLE_ROSTER = DEMO_ROSTER  # 唯一事实源：scenarios/demo_roster.py（示例名册必须是虚构数据）


def _formation_payload(layout, name_key: Optional[str] = None) -> Dict[str, Any]:
    f = layout.formation
    grid: List[List[str]] = [["" for _ in range(f.cols)] for _ in range(f.rows)]
    genders: List[List[str]] = [["" for _ in range(f.cols)] for _ in range(f.rows)]
    for lc, st in layout.assign.items():
        grid[lc[0]][lc[1]] = st.name
        genders[lc[0]][lc[1]] = st.gender
    return {
        "name": f.name,
        "name_key": name_key,          # 供前端在切换语言时重新翻译队形名
        "rows": f.rows,
        "cols": f.cols,
        "step_x": f.step_x,
        "step_y": f.step_y,
        "grid": grid,
        "genders": genders,
    }


def solve_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """把前端传来的参数跑成一份完整结果。"""
    people = payload.get("roster") or []
    students = [Student(name=str(p.get("name", "")).strip(),
                        height=int(p.get("height", 0)),
                        gender=parse_gender(str(p.get("gender", ""))))
                for p in people if str(p.get("name", "")).strip()]
    if not students:
        raise ValueError("名册是空的：请先填写或粘贴名册")

    lang = normalize(payload.get("lang", "zh"))
    mode = payload.get("mode", "two")
    tol = int(payload.get("tol", 2))
    seed = int(payload.get("seed", 0))
    objective = payload.get("objective", "moves")

    if mode == "two":
        sc = two_formation_scenario(
            students,
            int(payload.get("src_rows", 10)), int(payload.get("src_cols", 8)),
            int(payload.get("dst_rows", 20)), int(payload.get("dst_cols", 4)),
            src_step=(int(payload.get("src_step_x", 1)), int(payload.get("src_step_y", 2))),
            dst_step=(int(payload.get("dst_step_x", 2)), int(payload.get("dst_step_y", 1))),
            name=payload.get("name") or None,
            tol=tol, seed=seed,
            optimize_source=bool(payload.get("optimize_source", True)),
            lang=lang)
    else:
        sc = single_formation_scenario(
            students,
            int(payload.get("dst_rows", 10)), int(payload.get("dst_cols", 8)),
            name=payload.get("name") or None,
            gender_split=payload.get("gender_split", "none"),
            girls_first=bool(payload.get("girls_first", True)),
            split=payload.get("split") or None,
            tol=tol, seed=seed, lang=lang)

    sol = solve_scenario(sc)
    m = sol.metrics

    moves = []
    for st in sol.roster:
        if not st.is_mover:
            continue
        moves.append({
            "name": st.name,
            "gender": st.gender,
            "height": st.height,
            "start": list(st.start) if st.start else None,
            "goal": list(st.goal) if st.goal else None,
            "steps": st.steps,
            "route": format_route(st.cells, lang),
            "route_segments": [list(sg) for sg in _segments(st.cells)],
            "segments": len(_segments(st.cells)),
            "depart": st.depart,
            "arrive": st.arrive,
        })
    moves.sort(key=lambda r: (r["depart"] if r["depart"] is not None else 0,
                              r["name"]))

    formations = []
    if sol.source is not None:
        formations.append(_formation_payload(sol.source, "formation_1"))
    formations.append(_formation_payload(sol.target, "formation_2" if sol.source else "scenario_single"))

    return {
        "lang": lang,
        "scenario": sol.scenario_name,
        "metrics": {
            "total": m.total, "girls": m.girls, "boys": m.boys,
            "stay": m.stay, "move": m.move, "distance": m.distance,
            "max_segments": m.max_segments, "detour": m.detour,
            "serial_seconds": m.serial_seconds, "makespan": m.makespan,
            "violations": m.violations,
        },
        "conditions": m.conditions,
        "required_conditions": list(m.required_conditions),
        "notes": [{"key": n["key"], "args": list(n.get("args", []))}
                  for n in m.notes],
        "formations": formations,
        "moves": moves,
    }


def _segments(cells) -> List[Any]:
    from ..geometry import segments_of
    return segments_of(cells)


class Handler(BaseHTTPRequestHandler):
    server_version = "squareformation"

    def log_message(self, fmt, *args):        # 静音访问日志
        pass

    # ---- 工具 --------------------------------------------------------- #
    def _send_json(self, obj: Any, code: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: str, ctype: str) -> None:
        with open(path, "rb") as fh:
            body = fh.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    # ---- 路由 --------------------------------------------------------- #
    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/health":
            self._send_json({"ok": True})
        elif path == "/api/i18n":
            query = urlparse(self.path).query
            lang = "zh"
            for part in query.split("&"):
                if part.startswith("lang="):
                    lang = part[5:]
            self._send_json(all_strings(lang))
        elif path == "/api/example":
            self._send_json({"roster": EXAMPLE_ROSTER})
        elif path in ("/", "/index.html"):
            self._send_file(os.path.join(STATIC_DIR, "index.html"),
                            "text/html; charset=utf-8")
        elif path == "/app.js":
            self._send_file(os.path.join(STATIC_DIR, "app.js"),
                            "application/javascript; charset=utf-8")
        elif path == "/style.css":
            self._send_file(os.path.join(STATIC_DIR, "style.css"),
                            "text/css; charset=utf-8")
        else:
            self._send_json({"error": "not found"}, 404)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path != "/api/solve":
            self._send_json({"error": "not found"}, 404)
            return
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8") or "{}")
            result = solve_payload(payload)
            self._send_json(result)
        except Exception as exc:                       # noqa: BLE001
            self._send_json({"error": f"{type(exc).__name__}: {exc}"}, 400)


def serve(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT,
          open_browser: bool = True, lang: str = "zh") -> None:
    """启动本地 Web 应用。"""
    import webbrowser
    lang = normalize(lang)
    srv = ThreadingHTTPServer((host, port), Handler)
    url = f"http://{host}:{port}"
    print(T("server_up", lang, url))
    print(T("server_hint", lang))
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n" + T("server_bye", lang))
    finally:
        srv.server_close()
