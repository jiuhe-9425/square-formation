"use strict";
/* 方阵变阵工作台 —— 前端逻辑（支持中英切换，文案来自后端 /api/i18n） */

const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined) n.textContent = text;
  return n;
};

let currentMode = "two";
let lang = "zh";
let STR = { ui: {}, domain: {} };
let lastResult = null;

const t = (key) => (STR.ui && STR.ui[key]) || key;
const d = (key) => {
  if (STR.domain && Object.prototype.hasOwnProperty.call(STR.domain, key)) {
    return STR.domain[key];
  }
  return key;
};
const fmt = (key, arg) => {
  const s = d(key);
  return arg === undefined ? s : s.replace("{0}", arg);
};

/* 用当前语言拼路线：segPairs 是 [[方向符号, 格数], ...] */
function fmtRoute(segPairs) {
  if (!segPairs || !segPairs.length) return "";
  const dirs = STR.dirs || {};
  const unit = STR.dir_unit || "";
  return segPairs
    .map(([dir, n]) => {
      const name = dirs[dir] || dir;
      return unit ? name + n + unit : name + " " + n;
    })
    .join(" / ");
}

/* ---- 状态栏：记下语义，切换语言时重新翻译 ---- */
let statusState = { key: "ready", args: [], err: false };

function paintStatus() {
  const s = $("status");
  let text;
  if (statusState.key) {
    text = t(statusState.key);
    statusState.args.forEach((a, i) => {
      const v = (a && typeof a === "object" && a.key)
        ? t(a.key)
        : a;
      text = text.replace("{" + i + "}", v === undefined ? "" : v);
    });
  } else {
    text = statusState.text || "";
  }
  s.textContent = text;
  const busy = statusState.key === "computing";
  s.className = "status" + (statusState.err ? " err" : busy ? " busy" : "");
}

/* ---- 语言 ---- */
async function loadLang(code) {
  lang = code;
  const res = await fetch("/api/i18n?lang=" + encodeURIComponent(code));
  STR = await res.json();
  document.documentElement.lang = code === "zh" ? "zh-CN" : "en";
  document.title = t("title") + " · squareformation";
  document.querySelectorAll("[data-i18n]").forEach((n) => {
    const key = n.dataset.i18n;
    if (STR.ui[key]) n.textContent = STR.ui[key];
  });
  const ta = $("roster");
  if (!ta.dataset.touched) ta.placeholder = t("roster_placeholder");
  // 队形尺寸默认留空（不替用户预设任何数据）：留空时按名册人数自动定
  ["srcRows", "dstRows", "sRows"].forEach((id) => {
    const n = $(id);
    if (n) n.placeholder = t("ph_rows");
  });
  ["srcCols", "dstCols", "sCols"].forEach((id) => {
    const n = $(id);
    if (n) n.placeholder = t("ph_cols");
  });
  document.querySelectorAll("#langSeg .lang-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.lang === code);
  });
  try {
    const u = new URL(window.location.href);
    u.searchParams.set("lang", code);
    window.history.replaceState({}, "", u.toString());
  } catch (err) {
    /* 老浏览器忽略 */
  }
  if (lastResult) render(lastResult);
  paintStatus();
}

document.querySelectorAll("#langSeg .lang-btn").forEach((btn) => {
  btn.addEventListener("click", () => loadLang(btn.dataset.lang));
});

/* ---- 模式切换 ---- */
document.querySelectorAll("#modeSeg .seg-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#modeSeg .seg-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    currentMode = btn.dataset.mode;
    $("twoFields").classList.toggle("hidden", currentMode !== "two");
    $("singleFields").classList.toggle("hidden", currentMode !== "single");
  });
});

/* ---- 名册解析（与后端格式一致） ---- */
function parseRosterText(text) {
  const out = [];
  text.split(/\r?\n/).forEach((line) => {
    line = line.trim();
    if (!line || line.startsWith("#")) return;
    const parts = line.split(/[,\s\t]+/).filter(Boolean);
    if (parts.length < 2) return;
    const height = parseInt(parts[1], 10);
    if (!height || Number.isNaN(height)) return;
    let gender = "";
    if (parts[2]) {
      const g = parts[2].trim();
      if (/^(男|男生|m|male|boy|boys|1)$/i.test(g)) gender = "男";
      else if (/^(女|女生|f|female|girl|girls|0)$/i.test(g)) gender = "女";
    }
    out.push({ name: parts[0], height: height, gender: gender });
  });
  return out;
}

function rosterToText(roster) {
  return roster.map((r) => [r.name, r.height, r.gender || ""].join(" ")).join("\n");
}

/* ---- 载入示例 ---- */
$("loadExample").addEventListener("click", async () => {
  const res = await fetch("/api/example");
  const data = await res.json();
  $("roster").value = rosterToText(data.roster);
  $("roster").dataset.touched = "1";
  setStatus("example_loaded", false, data.roster.length);
});

/* ---- 上传文件 ---- */
$("fileInput").addEventListener("change", async (ev) => {
  const file = ev.target.files[0];
  if (!file) return;
  const name = file.name.toLowerCase();
  try {
    if (name.endsWith(".csv") || name.endsWith(".txt") || name.endsWith(".tsv")) {
      const text = await file.text();
      const rows = parseRosterText(text);
      $("roster").value = rosterToText(rows);
      $("roster").dataset.touched = "1";
      setStatus("example_loaded", false, rows.length);
    } else {
      setStatus("computing");
      const buf = await file.arrayBuffer();
      let bin = "";
      const bytes = new Uint8Array(buf);
      for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
      const res = await fetch("/api/solve", {
        method: "POST",
        headers: { "Content-Type": "application/octet-stream" },
        body: bin,
      });
      const data = await res.json();
      if (data.error) throw new Error(data.error);
      $("roster").value = rosterToText(data.roster || []);
      $("roster").dataset.touched = "1";
      setStatus("example_loaded", false, (data.roster || []).length);
    }
  } catch (err) {
    setStatusText(t("failed") + ": " + err.message, true);
  }
});

/* ---- 计算 ---- */
function collectParams() {
  const base = {
    mode: currentMode,
    lang: lang,
    tol: parseInt($("tol").value, 10) || 0,
    objective: $("objective").value,
    seed: parseInt($("seed").value, 10) || 0,
    gender_split: $("genderSplit").value,
    girls_first: $("girlsFirst").checked,
    optimize_source: $("optimizeSource").checked,
  };
  if (currentMode === "two") {
    base.src_rows = parseInt($("srcRows").value, 10);
    base.src_cols = parseInt($("srcCols").value, 10);
    base.src_step_x = parseInt($("srcStepX").value, 10);
    base.src_step_y = parseInt($("srcStepY").value, 10);
    base.dst_rows = parseInt($("dstRows").value, 10);
    base.dst_cols = parseInt($("dstCols").value, 10);
    base.dst_step_x = parseInt($("dstStepX").value, 10);
    base.dst_step_y = parseInt($("dstStepY").value, 10);
  } else {
    base.dst_rows = parseInt($("sRows").value, 10);
    base.dst_cols = parseInt($("sCols").value, 10);
  }
  return base;
}

/* 按名册人数自动调整队形尺寸 */
function fitDims(n) {
  let best = null;
  for (let r = 1; r <= n; r++) {
    if (n % r) continue;
    const c = n / r;
    const score = Math.abs(r - c);
    if (!best || score < best.score) best = { score: score, rows: r, cols: c };
  }
  return best ? { rows: best.rows, cols: best.cols } : { rows: 1, cols: n };
}

function syncDims(count) {
  if (currentMode === "single") {
    const rows = parseInt($("sRows").value, 10);
    const cols = parseInt($("sCols").value, 10);
    if (rows * cols !== count) {
      const f = fitDims(count);
      $("sRows").value = f.rows;
      $("sCols").value = f.cols;
      return "dims_adjusted";
    }
    return null;
  }
  const sr = parseInt($("srcRows").value, 10);
  const sc = parseInt($("srcCols").value, 10);
  const dr = parseInt($("dstRows").value, 10);
  const dc = parseInt($("dstCols").value, 10);
  let msg = null;
  if (sr * sc !== count) {
    const f = fitDims(count);
    $("srcRows").value = f.rows;
    $("srcCols").value = f.cols;
    $("dstRows").value = f.rows * 2;
    $("dstCols").value = Math.max(1, Math.floor(count / (f.rows * 2)));
    msg = "dims_adjusted";
  } else if (dr * dc !== count) {
    $("dstRows").value = sr * 2;
    $("dstCols").value = Math.max(1, Math.floor(count / (sr * 2)));
    msg = "dims_adjusted";
  }
  return msg;
}

$("solveBtn").addEventListener("click", async () => {
  const roster = parseRosterText($("roster").value);
  if (!roster.length) {
    setStatus("roster_empty", true);
    return;
  }
  const note = syncDims(roster.length);
  const params = collectParams();
  params.roster = roster;
  setStatus("computing");
  $("solveBtn").disabled = true;
  try {
    const res = await fetch("/api/solve", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    const data = await res.json();
    if (data.error) throw new Error(data.error);
    lastResult = data;
    render(data);
    if (note) {
      setStatus("done_note", false, { key: note });
    } else {
      setStatus("done");
    }
  } catch (err) {
    setStatusText(t("failed") + ": " + err.message, true);
  } finally {
    $("solveBtn").disabled = false;
  }
});

function setStatus(key, isErr, ...args) {
  statusState = { key: key, args: args, err: !!isErr };
  paintStatus();
}

function setStatusText(text, isErr) {
  statusState = { key: null, text: text, err: !!isErr };
  paintStatus();
}

/* ---- 渲染 ---- */
function render(data) {
  $("emptyHint").classList.add("hidden");
  $("result").classList.remove("hidden");

  const m = data.metrics;
  const cards = [
    ["metric_total", m.total, "unit_people"],
    ["metric_stay", m.stay, "unit_people", "good"],
    ["metric_move", m.move, "unit_people"],
    ["metric_distance", m.distance, "unit_cells"],
    ["metric_max_segments", m.max_segments, "unit_segments"],
    ["metric_makespan", m.makespan, "unit_seconds", "good"],
    ["metric_serial_seconds", m.serial_seconds, "unit_seconds"],
  ];
  const box = $("cards");
  box.innerHTML = "";
  cards.forEach(([key, v, unit, cls]) => {
    const c = el("div", "card" + (cls ? " " + cls : ""));
    c.appendChild(el("div", "k", d(key)));
    const val = el("div", "v");
    val.textContent = v;
    const u = d(unit);
    if (u) val.appendChild(el("small", null, " " + u));
    c.appendChild(val);
    box.appendChild(c);
  });

  const cond = $("conditions");
  cond.innerHTML = "";
  // 只显示这个队形真的要求的条件：不适用的条件（比如行优先队形的整列递增）
  // 渲染成一个红叉，会让人以为方案有问题，其实 violations 明明是 0。
  const required = data.required_conditions || null;
  Object.entries(data.conditions || {}).forEach(([key, ok]) => {
    if (required && required.indexOf(key) < 0) { return; }
    cond.appendChild(el("span", "cond " + (ok ? "ok" : "bad"), (ok ? "✓ " : "✗ ") + d(key)));
  });
  if (m.violations) {
    cond.appendChild(el("span", "cond bad", t("violations").replace("{0}", m.violations)));
  }

  const notesBox = $("notes");
  notesBox.innerHTML = "";
  (data.notes || []).forEach((n) => {
    let text = d(n.key);
    (n.args || []).forEach((a, i) => {
      text = text.replace("{" + i + "}", a);
    });
    notesBox.appendChild(el("div", "note", text));
  });

  const st = $("standings");
  st.innerHTML = "";
  (data.formations || []).forEach((f) => {
    const wrap = el("div", "formation");
    const h = el("h3");
    h.textContent = f.name_key ? d(f.name_key) : f.name;
    h.appendChild(el("span", "sub",
      f.rows + " x " + f.cols +
      (f.step_x !== 1 || f.step_y !== 1
        ? " (" + t("pitch_x") + " " + f.step_x + ", " + t("pitch_y") + " " + f.step_y + ")"
        : "")));
    wrap.appendChild(h);
    const table = el("table");
    const thead = el("thead");
    const tr = el("tr");
    tr.appendChild(el("th", null, t("th_rowcol")));
    for (let c = 0; c < f.cols; c++) {
      tr.appendChild(el("th", null, t("th_col").replace("{0}", c + 1)));
    }
    thead.appendChild(tr);
    table.appendChild(thead);
    const tbody = el("tbody");
    for (let r = 0; r < f.rows; r++) {
      const row = el("tr", "rowhdr");
      row.appendChild(el("td", null, "#" + (r + 1)));
      for (let c = 0; c < f.cols; c++) {
        const g = f.genders[r][c];
        const td = el("td", g === "女" ? "girl" : g === "男" ? "boy" : null,
                      f.grid[r][c] || "-");
        row.appendChild(td);
      }
      tbody.appendChild(row);
    }
    table.appendChild(tbody);
    wrap.appendChild(table);
    st.appendChild(wrap);
  });

  const t2 = $("movesTable");
  t2.innerHTML = "";
  const thead = el("thead");
  const tr = el("tr");
  ["th_name", "th_gender", "th_height", "th_from", "th_to", "th_route",
   "th_segments", "th_depart", "th_arrive"].forEach((k) => tr.appendChild(el("th", null, t(k))));
  thead.appendChild(tr);
  t2.appendChild(thead);
  const tbody = el("tbody");
  (data.moves || []).forEach((mv) => {
    const row = el("tr");
    row.appendChild(el("td", null, mv.name));
    const gtd = el("td");
    const gLabel = mv.gender === "女" ? d("gender_female") : mv.gender === "男" ? d("gender_male") : "-";
    gtd.appendChild(el("span", "badge " + (mv.gender === "女" ? "g" : "b"), gLabel));
    row.appendChild(gtd);
    row.appendChild(el("td", "num", mv.height));
    row.appendChild(el("td", "num", mv.start ? "(" + mv.start.join(",") + ")" : "-"));
    row.appendChild(el("td", "num", mv.goal ? "(" + mv.goal.join(",") + ")" : "-"));
    row.appendChild(el("td", null, fmtRoute(mv.route_segments)));
    row.appendChild(el("td", "num", mv.segments));
    row.appendChild(el("td", "num" + (mv.depart ? " wait" : ""),
                       mv.depart === null || mv.depart === undefined ? "-" : mv.depart));
    row.appendChild(el("td", "num", mv.arrive === null || mv.arrive === undefined ? "-" : mv.arrive));
    tbody.appendChild(row);
  });
  t2.appendChild(tbody);
}

/* ---- 启动 ---- */
(function initLang() {
  let code = "zh";
  try {
    const q = new URLSearchParams(window.location.search).get("lang");
    if (q && (q === "en" || q === "zh")) code = q;
  } catch (err) {
    /* 老浏览器忽略 */
  }
  loadLang(code);
})();
