"""PowerShell 交付门禁：把踩过的坑变成自动检查。

覆盖的坑（编号对应《踩坑手册》）：
  A1  数字在左的 + 拼接
  A3  数组没有 .ToArray() 实例方法
  A4  参数模式下 + 不是拼接（单参数函数会静默丢掉后面的内容）
  A8  PowerShell 7 才有的语法（目标机是 5.1）
  A10 裸词 UTF8（5.1 能跑、pwsh 7 报错）
  A13 二维数组下标里带 +
  B2  .ps1 必须 UTF-8 with BOM
  G8  代码生成的文件必须回读校验（反斜杠被吃掉）
  DEF-ORDER  函数必须先定义后调用（先调用后定义会报 CommandNotFoundException）
  CMD  .cmd 必须是 CRLF，且内容纯 ASCII（cmd.exe 按控制台代码页读）
  CMD-PAREN  括号块里的裸括号会提前闭合代码块（真机事故：向导一次都没启动）  CMD-SET  set "名=值" 的值里带引号会留下孤引号字符
  A14  续行不能以 + / - 开头（运算符要留在上一行行尾）
  HOST  powershell.exe / pwsh.exe 只能出现在 Resolve-PowerShellHost 里；
       .cmd 入口必须同时支持 pwsh 7 与 5.1

引号一律用 \x22 / \x27 表示，避免 Python 字符串里的引号转义地狱。

用法：
    python scripts/tools/check-ps1.py             # 门禁，有问题退出码 1
    python scripts/tools/check-ps1.py --self-test # 反向测试：造坏样本，确认能被拦下
"""

import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# 扫全仓库，而不是写死一份文件清单：写死的话，以后新增的 .ps1 / .cmd
# 会悄悄漏检 —— 这是最隐蔽的一类漏网。
SCAN_SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", "node_modules",
                   ".venv", "venv", "runtime", "docs", "examples", "tests"}


def discover_targets():
    """扫出仓库里所有 .ps1 / .cmd（按相对路径排序）。"""
    found = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SCAN_SKIP_DIRS]
        for name in sorted(filenames):
            low = name.lower()
            if low.endswith(".ps1") or low.endswith(".cmd"):
                full = os.path.join(dirpath, name)
                found.append(os.path.relpath(full, ROOT))
    return sorted(found)

Q = "[\\x22\\x27]"   # 字符串字面量的首字符：引号

RULES = [
    ("A1", "数字在左的 + 拼接",
     r"(?<![\w\)\]\d])(\d+\s*\+\s*" + Q + ")"),
    ("A8-??", "PS7 独有: ??", r"\?\?"),
    ("A8-?.", "PS7 独有: ?.", r"\?\."),
    ("A8-&&", "PS7 独有: &&", r"&&"),
    ("A8-||", "PS7 独有: ||", r"\|\|"),
    ("A8-ternary", "PS7 独有: 三元运算符 ?:", r"(?:\$[\w.]+|\))\s*\?\s*[^\s?:]+\s*:"),
    ("A8-Parallel", "PS7 独有: -Parallel", r"-Parallel"),
    ("A8-AsByteStream", "PS7 独有: -AsByteStream", r"-AsByteStream"),
    ("A8-AsHashtable", "PS7 独有: -AsHashtable", r"-AsHashtable"),
    ("A8-JoinString", "PS7 独有: Join-String", r"Join-String"),
    ("A8-TestJson", "PS7 独有: Test-Json", r"Test-Json"),
    ("A8-IsWindows", "PS7 独有: $IsWindows", r"\$IsWindows"),
    ("A10", "裸词 UTF8", r"=\s*UTF8\b"),
    ("A3", "数组没有 .ToArray() 实例方法", r"\.ToArray\(\)"),
    ("A13", "下标里带 +", r"\[[^\]]*\$\w+\s*\+"),
]

# G8：反斜杠被 JS/Python 转义规则吃掉时会长成这样
LOST_BACKSLASH = [
    "HKCU:Software", "HKLM:Software", "C:Users", "C:Program Files",
    "System32WindowsPowerShell", "MicrosoftWindowsStart Menu",
    "ProgramsPython", "AppDataLocalPrograms",
]


def _paren_depth_map(line):
    """每个字符位置的括号深度（忽略字符串字面量里的括号）。"""
    depths = []
    depth = 0
    quote = ""
    for ch in line:
        if quote:
            if ch == quote:
                quote = ""
            depths.append(depth)
            continue
        if ch == chr(34) or ch == chr(39):
            quote = ch
            depths.append(depth)
            continue
        if ch == "(":
            depth += 1
        elif ch == ")" and depth > 0:
            depth -= 1
        depths.append(depth)
    return depths


def find_a4(line):
    """A4：参数模式下 + 不是拼接。

    Say "done" + $x 里，"+ $x" 会被当成多余的位置参数丢掉（单参数函数直接
    静默吞掉）；而 Say ("done" + $x) 是安全的 —— 括号包起来的就是一个表达式。

    所以判据是：**顶层**（括号深度 0）出现的 + $var 才算问题。
    这段刻意不用正则：括号深度和空白都按字符扫，少一层转义风险。
    """
    stripped = line.lstrip()
    first = stripped.split(None, 1)[0] if stripped else ""
    is_cmd = (first == "Say" or first.startswith("Write-")
              or first in ("Add-Log", "Set-Content", "Add-Content"))
    if not is_cmd:
        return []
    depths = _paren_depth_map(line)
    hits = []
    for i, ch in enumerate(line):
        if ch != "+" or depths[i] != 0:
            continue
        j = i + 1
        while j < len(line) and line[j].isspace():
            j += 1
        if j < len(line) and line[j] == "$":
            hits.append(i)
    return hits



def scan_text(text):
    """返回 [(规则, 名称, 行号, 行内容)]"""
    hits = []
    for code, name, pat in RULES:
        for i, line in enumerate(text.split("\n")):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if code == "A10" and "Encoding]::" in line:
                continue
            if re.search(pat, line):
                hits.append((code, name, i + 1, stripped))
    for i, line in enumerate(text.split(chr(10))):
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if find_a4(line):
            hits.append(("A4", "参数后裸 + 拼接（值要用括号包起来）", i + 1, stripped))
    return hits


def check_cmd_bytes(raw):
    """cmd.exe 有两个坑：裸 LF 会让 if(...) 报「命令语法不正确」；
    内容里有非 ASCII 字节时按控制台代码页读，中文注释会乱码。"""
    problems = []
    if raw.count(b"\n") != raw.count(b"\r\n"):
        problems.append(("CMD-LF", "存在裸 LF：cmd.exe 解析 if(...) 代码块时会报「命令语法不正确」", 0, ""))
    try:
        raw.decode("ascii")
    except UnicodeDecodeError:
        problems.append(("CMD-ASCII", "内容含非 ASCII 字节：cmd.exe 按控制台代码页读，中文会乱码", 0, ""))
    problems.extend(check_cmd_host(raw))
    problems.extend(check_cmd_parens(raw))
    problems.extend(check_cmd_set_quotes(raw))
    return problems


def check_cmd_file(path):
    full = os.path.join(ROOT, path)
    if not os.path.exists(full):
        return [("G8", "文件不存在", 0, full)]
    return check_cmd_bytes(open(full, "rb").read())


def _mask_strings(line):
    """挖掉字符串字面量与行注释，避免在引号里误判函数名。"""
    out = []
    quote = ""
    for ch in line:
        if quote:
            if ch == quote:
                quote = ""
            out.append(" ")
            continue
        if ch == '"' or ch == "'":
            quote = ch
            out.append(" ")
            continue
        if ch == "#":
            break
        out.append(ch)
    return "".join(out)


def _word_boundary(text, i, length):
    before = text[i - 1] if i > 0 else " "
    after = text[i + length] if i + length < len(text) else " "
    if before.isalnum() or before in "-_$":
        return False
    if after.isalnum() or after in "-_":
        return False
    return True


def find_calls(lines, name):
    """name 作为命令被调用的行号（排除字符串内、属性访问、定义行）。"""
    hits = []
    for i, line in enumerate(lines, 1):
        stripped = _mask_strings(line)
        if stripped.strip().startswith("function "):
            continue
        start = 0
        while True:
            j = stripped.find(name, start)
            if j < 0:
                break
            start = j + 1
            if not _word_boundary(stripped, j, len(name)):
                continue
            rest = stripped[j + len(name):].lstrip()
            if rest == "" or rest.startswith("(") or rest.startswith("-"):
                hits.append(i)
                break
    return hits


def _body_range(lines, start):
    for j in range(start, len(lines)):
        if lines[j].rstrip() == "}":
            return start, j + 1
    return start, len(lines)


def function_ranges(lines):
    """返回 {函数名: (起始行, 结束行)}：函数体从定义行到下一个顶格花括号。"""
    defs = {}
    for i, line in enumerate(lines, 1):
        s = line.strip()
        if not s.startswith("function "):
            continue
        name = ""
        for ch in s[len("function "):].strip():
            if ch.isalnum() or ch in "-_":
                name += ch
            else:
                break
        if name and name not in defs:
            defs[name] = i
    ranges = {}
    for name, start in defs.items():
        end = len(lines)
        for j in range(start, len(lines)):
            if lines[j].rstrip() == "}":
                end = j + 1
                break
        ranges[name] = (start, end)
    return ranges


HOST_EXE_NAMES = ("powershell.exe", "pwsh.exe")


def _strip_noncode(lines):
    """标出哪些行是真正的代码（排除块注释 <# #> 和 here-string 的内容）。"""
    code = [True] * len(lines)
    i = 0
    n = len(lines)
    while i < n:
        s = lines[i].strip()
        if s.startswith("<#"):
            code[i] = False
            j = i + 1
            while j < n and "#>" not in lines[j]:
                code[j] = False
                j += 1
            if j < n:
                code[j] = False
            i = j + 1
            continue
        if s.startswith('@"') or s.startswith("@'"):
            quote = s[1]
            code[i] = True
            j = i + 1
            while j < n:
                if lines[j].rstrip().endswith(quote + "@"):
                    break
                code[j] = False
                j += 1
            i = j + 1
            continue
        i += 1
    return code


def check_continuation(text):
    """PowerShell 的续行：括号里换行时，上一行必须以运算符结尾。

    写成
        Add-Log ("a" + "b"
            + "c")
    会直接解析失败（Missing closing ')'）：括号里的换行只在
    「上一行还没写完」时才继续，行首的 + 会被当成新语句。
    正确写法是把 + 留在上一行行尾，或者整个表达式写在一行。
    """
    lines = text.split(chr(10))
    is_code = _strip_noncode(lines)
    problems = []
    for i, line in enumerate(lines, 1):
        if not is_code[i - 1]:
            continue
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s[0] not in "+-":
            continue
        prev = lines[i - 2].rstrip() if i >= 2 else ""
        if prev.endswith(chr(96)):
            continue
        problems.append(("A14",
                         "行首是 " + s[0] + "：PowerShell 续行必须把运算符留在上一行行尾，否则解析失败",
                         i, s[:90]))
    return problems


def check_host_paths(text):
    """powershell.exe / pwsh.exe 只能出现在 Resolve-PowerShellHost 里。

    微软在逐步用 PowerShell 7 替换系统内置的 5.1。把 5.1 的路径写死在
    其它地方（快捷方式、语言切换后重启自己），将来系统里只剩 7 的时候
    就会直接起不来，所以这类字面量只允许出现在统一解析函数内部。
    """
    lines = text.split(chr(10))
    target = function_ranges(lines).get("Resolve-PowerShellHost")
    problems = []
    for i, line in enumerate(lines, 1):
        s = line.strip()
        if s.startswith("#"):
            continue
        if not any(n in line for n in HOST_EXE_NAMES):
            continue
        if target and target[0] < i <= target[1]:
            continue
        problems.append(("HOST-001",
                         "powershell.exe / pwsh.exe 只能出现在 Resolve-PowerShellHost 里（系统会逐步用 7 替换 5.1，路径不能写死）",
                         i, s[:90]))
    return problems


def check_cmd_host(raw):
    """入口脚本要同时照顾两个版本：优先 pwsh 7，回退 5.1。"""
    problems = []
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        return problems
    if "pwsh.exe" not in text:
        problems.append(("HOST-CMD", "入口脚本要先找 PowerShell 7（pwsh.exe），再回退 5.1", 0, ""))
    if "powershell.exe" not in text:
        problems.append(("HOST-CMD", "入口脚本要保留 Windows PowerShell 5.1 的回退路径", 0, ""))
    return problems


def check_def_order(text):
    """函数必须先定义后调用。

    PowerShell 脚本自上而下执行，定义在后面的函数被提前调用会报
    CommandNotFoundException；而 $ErrorActionPreference='Continue' 会把
    这个错误变成「继续往下跑」，结果就是判定结论悄悄错掉。
    函数体里的调用要等该函数被激活时才求值，所以按激活时刻判断。
    """
    lines = text.split(chr(10))
    defs = {}
    for i, line in enumerate(lines, 1):
        s = line.strip()
        if not s.startswith("function "):
            continue
        name = ""
        for ch in s[len("function "):].strip():
            if ch.isalnum() or ch in "-_":
                name += ch
            else:
                break
        if name and name not in defs:
            defs[name] = i
    if not defs:
        return []

    ranges = {}
    for name, start in defs.items():
        ranges[name] = _body_range(lines, start)

    def owner_of(line_no):
        for name, pair in ranges.items():
            if pair[0] < line_no <= pair[1]:
                return name
        return None

    edges = {}
    top_calls = []
    for name in defs:
        for ln in find_calls(lines, name):
            owner = owner_of(ln)
            if owner is None:
                top_calls.append((name, ln))
            elif owner != name:
                edges.setdefault(owner, []).append(name)

    activation = {}
    big = 10 ** 9
    for callee, ln in top_calls:
        activation[callee] = min(activation.get(callee, big), ln)
    changed = True
    while changed:
        changed = False
        for caller, callees in edges.items():
            if caller not in activation:
                continue
            for callee in callees:
                if activation.get(callee, big) > activation[caller]:
                    activation[callee] = activation[caller]
                    changed = True

    problems = []
    for callee, ln in top_calls:
        if defs[callee] > ln:
            problems.append(("DEF-ORDER",
                             "函数 " + callee + " 在第 " + str(defs[callee]) + " 行才定义，却在第 " + str(ln) + " 行被调用",
                             ln, lines[ln - 1].strip()[:90]))
    for caller, callees in edges.items():
        if caller not in activation:
            continue
        for callee in callees:
            if defs[callee] > activation[caller]:
                problems.append(("DEF-ORDER",
                                 "函数 " + caller + " 在第 " + str(activation[caller]) + " 行就被激活，但它调用的 "
                                 + callee + " 到第 " + str(defs[callee]) + " 行才定义",
                                 defs[callee], ""))
    return problems


# --------------------------------------------------------------------- #
# 0.3.7 新增规则：把 7 条真机问题变成自动检查
# --------------------------------------------------------------------- #

GUI_ASSEMBLIES = ("System.Drawing", "System.Windows.Forms")


def check_gui_assembly_order(text):
    """GUI 程序集必须先加载，再引用它的类型。

    PS 5.1（.NET Framework）里 System.Drawing / System.Windows.Forms 躺在 GAC，
    不会自动加载：不先 Add-Type，顶层第一句 [System.Drawing.Color] 就报
    "Unable to find type"，向导在加载期就崩（窗口一闪而过）。
    PS 7 里 System.Drawing.Primitives 本来就在运行时里，所以这条规则在 CI 上
    永远是绿的 —— 但目标机是 5.1，只能静态挡住。
    """
    problems = []
    lines = text.split(chr(10))
    for asm in GUI_ASSEMBLIES:
        add_line = None
        use_line = None
        for i, line in enumerate(lines, 1):
            s = line.strip()
            if s.startswith("#"):
                continue
            if add_line is None and ("Add-Type -AssemblyName " + asm) in line:
                add_line = i
            if use_line is None and ("[" + asm) in line:
                use_line = i
        if use_line is None:
            continue
        if add_line is None:
            problems.append(("ASM-001",
                             "用了 " + asm + " 的类型，却没有先 Add-Type -AssemblyName " + asm
                             + "（PS 5.1 会报 Unable to find type，脚本在加载期就崩）",
                             use_line, lines[use_line - 1].strip()[:90]))
        elif add_line > use_line:
            problems.append(("ASM-002",
                             "第 " + str(use_line) + " 行已经用了 " + asm + " 的类型，"
                             + "Add-Type -AssemblyName " + asm + " 却排在第 " + str(add_line) + " 行",
                             use_line, lines[use_line - 1].strip()[:90]))
    return problems


def _double_quoted_literals(expr):
    """取出表达式里所有双引号字符串字面量，并按 PowerShell 的 "" 转义解码。"""
    out = []
    i = 0
    n = len(expr)
    while i < n:
        if expr[i] != chr(34):
            i += 1
            continue
        j = i + 1
        buf = []
        while j < n:
            if expr[j] == chr(34):
                if j + 1 < n and expr[j + 1] == chr(34):
                    buf.append(chr(34))
                    j += 2
                    continue
                j += 1
                break
            buf.append(expr[j])
            j += 1
        out.append("".join(buf))
        i = j
    return out


def check_arguments_quotes(text):
    """Arguments 里路径只能被 1 个引号包住。

    6 个双引号在 PowerShell 里是 2 个引号字符，4 个是 1 个：
        $psi.Arguments = <6 double quotes> + $runPy + <4 double quotes> + " " + $port
    实际拼出来是「两个引号 + 路径 + 一个引号 + 空格 + 端口」，
    Python 会把路径和端口粘成一个文件名，直接 exit 2。
    """
    problems = []
    q = chr(34)
    for i, line in enumerate(text.split(chr(10)), 1):
        s = line.strip()
        if s.startswith("#"):
            continue
        if ".Arguments" not in line or "=" not in line:
            continue
        expr = line.split("=", 1)[1]
        lits = _double_quoted_literals(expr)
        if not lits:
            continue
        first = lits[0]
        if len(first) >= 2 and first.replace(q, "") == "":
            problems.append(("ARGQ-001",
                             "Arguments 的第一个字符串是 " + str(len(first)) + " 个引号字符："
                             + "路径只该被 1 个引号包住，多了会被粘成文件名",
                             i, s[:90]))
    return problems


def _gather_call(lines, masked, i, j):
    """从 (i, j) 起收集一个调用的参数文本（跨行直到括号回到基线）。"""
    base = 0
    for ch in masked[i][:j]:
        if ch == "(":
            base += 1
        elif ch == ")":
            base -= 1
    depth = base
    parts = []
    li = i
    jj = j
    while li < len(lines):
        seg = masked[li][jj:] if li == i else masked[li]
        for ch in seg:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
        parts.append(lines[li][jj:] if li == i else lines[li])
        if depth <= base:
            break
        li += 1
        jj = 0
    return "".join(parts)


def check_i18n_calls(text):
    """Get-Text / Format-Text 必须显式传语言。

    漏传 -Lang 时 Get-Text 会回退到中文表：英文界面标题是英文、正文是中文。
    """
    problems = []
    lines = text.split(chr(10))
    masked = [_mask_strings(l) for l in lines]
    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith("#") or s.startswith("function "):
            continue
        m = masked[i]
        for name in ("Get-Text", "Format-Text"):
            start = 0
            while True:
                j = m.find(name, start)
                if j < 0:
                    break
                start = j + 1
                if not _word_boundary(m, j, len(name)):
                    continue
                call = _gather_call(lines, masked, i, j)
                if "Lang" not in call:
                    problems.append(("I18N-001",
                                     name + " 没传语言（-Lang）：漏传会回退到中文表，"
                                     + "英文界面就会混进中文",
                                     i + 1, s[:90]))
    return problems


def check_event_handler_calls(text, forbidden):
    """事件处理器里不能又启动一遍后台任务。

    $form.Add_Shown({ ... Start-BackgroundDetect }) 叠加主流程里的一次调用，
    等于每个候选 python.exe 被探测两遍（每个最多等 8 秒），
    而且第一个 runspace 没 Dispose 就被覆盖（句柄泄漏）。
    """
    lines = text.split(chr(10))
    problems = []
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if s.startswith("$form.Add_Shown") or s.startswith("$form.Add_Load"):
            depth = 0
            j = i
            while j < len(lines):
                for ch in lines[j]:
                    if ch == "{":
                        depth += 1
                    elif ch == "}":
                        depth -= 1
                if depth <= 0 and j > i:
                    break
                j += 1
            block = chr(10).join(lines[i:j + 1])
            if forbidden in block:
                problems.append(("DETECT-001",
                                 "事件处理器里又启动了一次 " + forbidden
                                 + "（会重复探测，启动时间翻倍）",
                                 i + 1, s[:90]))
            i = j + 1
            continue
        i += 1
    return problems


def self_test_new_rules():
    q = chr(34)
    nl = chr(10)
    groups = [
        ("ASM", check_gui_assembly_order, [
            ("程序集先加载、再引用类型",
             "Add-Type -AssemblyName System.Drawing" + nl + "[System.Drawing.Color]::Red" + nl, False),
            ("类型先用、程序集后加载",
             "[System.Drawing.Color]::Red" + nl + "Add-Type -AssemblyName System.Drawing" + nl, True),
            ("引用了类型却没加载程序集",
             "[System.Drawing.Color]::Red" + nl, True),
            ("注释里出现不算",
             "# [System.Drawing.Color]::Red" + nl + "Add-Type -AssemblyName System.Drawing" + nl, False),
        ]),
        ("ARGQ", check_arguments_quotes, [
            ("路径被两个引号包住",
             "$psi.Arguments = " + q * 6 + " + $runPy + " + q * 4 + " + " + q + " " + q + " + $port" + nl, True),
            ("正确写法",
             "$psi.Arguments = " + chr(39) + q + chr(39) + " + $runPy + " + chr(39) + q + " " + chr(39) + " + $port" + nl, False),
            ("快捷方式那种拼接是合法的",
             "$sc.Arguments = " + q + "-NoProfile -File " + q * 3 + " + $p + " + q * 4 + nl, False),
        ]),
        ("I18N", check_i18n_calls, [
            ("带了 Lang", "Get-Text " + q + "x" + q + " $script:Lang" + nl, False),
            ("漏了 Lang", "Get-Text " + q + "x" + q + nl, True),
            ("函数定义不算", "function Get-Text {" + nl + "}" + nl, False),
            ("Format-Text 同样要传", "Format-Text " + q + "x" + q + nl, True),
        ]),
        ("DETECT", lambda t: check_event_handler_calls(t, "Start-BackgroundDetect"), [
            ("事件里又调一次",
             "$form.Add_Shown({" + nl + "    $script:DetectJob = Start-BackgroundDetect" + nl + "})" + nl, True),
            ("只调一次", "$script:DetectJob = Start-BackgroundDetect" + nl, False),
        ]),
    ]
    bad = 0
    for code, fn, cases in groups:
        for name, sample, should_hit in cases:
            hit = len(fn(sample)) > 0
            ok = (hit == should_hit)
            if not ok:
                bad += 1
            print("  [%s] %-6s %-38s 期望命中=%s 实际=%s" %
                  ("OK" if ok else "X", code, name[:38], should_hit, hit))
    print()
    if bad:
        print("反向测试失败：%d 条新规则抓不住" % bad)
        return 1
    print("新规则反向测试通过")
    return 0


def self_test_crlf():
    cases = [
        ("CRLF", b"a" + bytes([13, 10]) + b"b", False),
        ("裸 LF", b"a" + bytes([10]) + b"b", True),
        ("混合", b"a" + bytes([13, 10]) + b"b" + bytes([10]) + b"c", True),
    ]
    bad = 0
    for name, raw, should_hit in cases:
        hit = (raw.count(b"\n") != raw.count(b"\r\n"))
        ok = (hit == should_hit)
        if not ok:
            bad += 1
        print("  [%s] %-6s %-38s 期望命中=%s 实际=%s" %
              ("OK" if ok else "X", "CRLF", name[:38], should_hit, hit))
    print()
    if bad:
        print("反向测试失败：%d 条 CRLF 规则抓不住" % bad)
        return 1
    print("CRLF 反向测试通过")
    return 0


# --------------------------------------------------------------------- #
# 0.3.8 新增规则：cmd.exe 自己的两个坑（真机事故）
# --------------------------------------------------------------------- #

def check_cmd_parens(raw):
    """括号块里的裸括号会提前闭合代码块。

    真机事故（Start.cmd 第 24 行）：
        if not defined PSEXE (
          echo [ERROR] Neither PowerShell 7 (pwsh) nor Windows PowerShell 5.1 was found.
        )
    这一行里的 (pwsh) 让 cmd 在**解析阶段**就把代码块闭合了，
    后面的 "nor" 被当成命令去执行：
        nor was unexpected at this time.
        exit = 255
    后果：PowerShell 根本没被启动，向导一次都没跑起来，
    而这些全都在 PowerShell 里面，所以 trap / startup.log / wizard-err.flag
    一个都用不上 —— 屏幕上只会「一闪而过」。

    规则：处在括号块内时，行里出现未转义（^）且不在双引号里的 ( 或 ) 就报错。
    宁可误报也不放过真错：宁可改文案，也不要在块里写括号。
    """
    problems = []
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        return problems
    inside = False
    for i, line in enumerate(text.split(chr(10)), 1):
        st = line.strip()
        if not st or st.lower().startswith("rem "):
            continue
        if st.startswith(")"):
            # 块的结束行（可能同时开下一个块）：结构性的括号，不算
            inside = st.endswith("(")
            continue
        if inside:
            quote = False
            j = 0
            found = []
            while j < len(line):
                ch = line[j]
                if ch == "^":
                    j += 2
                    continue
                if ch == chr(34):
                    quote = not quote
                elif not quote and ch in "()":
                    found.append(ch)
                j += 1
            if found:
                problems.append(("CMD-PAREN",
                                 "括号块里的裸 " + "".join(found) + " 会提前闭合代码块："
                                 + "块里的文案不要写括号（要写就用 ^( ^) 转义）",
                                 i, st[:90]))
        if st.endswith("(") and ("if " in st or "for " in st or "else" in st):
            inside = True
    return problems


def check_cmd_set_quotes(raw):
    """set "名=值" 的值里不能再带引号。

    cmd 的 set "名=值" 写法会剥掉最外层的一对引号，
    所以 set "PSEXE="" 得到的不是空值，而是一个孤零零的引号字符 "：
    于是 if not defined PSEXE 恒为假，5.1 的回退分支永远不执行，
    最后 start 去找一个叫 " 的程序：
        The system cannot find the file  -NoProfile -ExecutionPolicy Bypass ...
    """
    problems = []
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        return problems
    for i, line in enumerate(text.split(chr(10)), 1):
        st = line.strip()
        if not st.lower().startswith("set "):
            continue
        if "&" in st:
            continue                       # 一行里多条命令，不判
        m = re.match(r'set\s+"(.*)"\s*$', st, re.IGNORECASE)
        if not m:
            continue
        if chr(34) in m.group(1):
            problems.append(("CMD-SET",
                             "set \"名=值\" 的值里带了引号：cmd 剥掉最外层引号后会剩一个孤引号字符",
                             i, st[:90]))
    return problems


def self_test_cmd_rules():
    q = chr(34)
    nl = chr(10)
    groups = [
        ("CMD-PAREN", check_cmd_parens, [
            ("块里的裸括号（真机事故原样）",
             "if not defined PSEXE (" + nl
             + "  echo [ERROR] Neither PowerShell 7 (pwsh) nor Windows PowerShell 5.1 was found." + nl
             + ")" + nl, True),
            ("转义过的括号",
             "if not defined PSEXE (" + nl
             + "  echo Neither PowerShell 7 ^(pwsh^) nor Windows." + nl
             + ")" + nl, False),
            ("引号里的括号",
             "if not defined PSEXE (" + nl
             + "  echo " + q + "Neither (pwsh) nor Windows" + q + nl
             + ")" + nl, False),
            ("块外的括号没事",
             "for %%%%I in (pwsh.exe) do echo %%%%I" + nl, False),
        ]),
        ("CMD-SET", check_cmd_set_quotes, [
            ("值里塞了一个引号", 'set "PSEXE=""' + nl, True),
            ("正常写法", 'set "PSEXE="' + nl, False),
            ("路径里没有引号", 'set "BOOT=%HERE%launcher\\Bootstrap.ps1"' + nl, False),
            ("不是 set 行", 'echo "PSEXE="' + nl, False),
        ]),
    ]
    bad = 0
    for code, fn, cases in groups:
        for name, sample, should_hit in cases:
            hit = len(fn(sample.encode("ascii"))) > 0
            ok = (hit == should_hit)
            if not ok:
                bad += 1
            print("  [%s] %-10s %-38s 期望命中=%s 实际=%s" %
                  ("OK" if ok else "X", code, name[:38], should_hit, hit))
    print()
    if bad:
        print("反向测试失败：%d 条 cmd 规则抓不住" % bad)
        return 1
    print("cmd 规则反向测试通过")
    return 0


# --------------------------------------------------------------------- #
# 0.3.9 新增规则：定时器必须启动（真机事故：向导卡在「正在检测…」）
# --------------------------------------------------------------------- #

def check_timer_started(text):
    """WinForms 定时器必须 Start（或 Enabled = $true）才会触发 Tick。

    真机事故（Bootstrap.ps1）：
        $timer = New-Object System.Windows.Forms.Timer
        $timer.Interval = 350
        $timer.Add_Tick({ On-Tick })
        $form.Add_FormClosing({ $timer.Stop() })
        $timer.Stop()
    定时器只创建、只挂事件、只被 Stop —— 从没 Start 过。
    于是 On-Tick 永远不触发，向导一直停在「正在检查这台电脑上的 Python…」，
    看上去就是卡死；全文搜索 $timer.Start() 命中 0 次。
    """
    problems = []
    lines = text.split(chr(10))
    for i, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        m = re.search(r"\$(\w+)\s*=\s*(?:New-Object\s+System\.Windows\.Forms\.Timer|"
                      r"\[System\.Windows\.Forms\.Timer\]::new\(\))", s)
        if not m:
            continue
        var = m.group(1)
        started = False
        for ln in lines:
            t = ln.strip()
            if not t or t.startswith("#"):
                continue
            if re.search(r"\$" + var + r"\.Start\(\)", t):
                started = True
            if re.search(r"\$" + var + r"\.Enabled\s*=\s*\$?true", t, re.IGNORECASE):
                started = True
        if not started:
            problems.append(("TIMER-001",
                             "$" + var + " 是个 WinForms 定时器，却从没 Start 过："
                             + "Tick 不会触发，向导会一直停在「正在检测…」上",
                             i, s[:90]))
    return problems


def self_test_timer_rule():
    nl = chr(10)
    cases = [
        ("定时器从没启动（真机事故原样）",
         "$timer = New-Object System.Windows.Forms.Timer" + nl
         + "$timer.Interval = 350" + nl
         + "$timer.Add_Tick({ On-Tick })" + nl
         + "$form.Add_FormClosing({ $timer.Stop() })" + nl
         + "$timer.Stop()" + nl, True),
        ("Start 过了",
         "$timer = New-Object System.Windows.Forms.Timer" + nl
         + "$timer.Start()" + nl, False),
        ("用 Enabled 打开也算",
         "$timer = New-Object System.Windows.Forms.Timer" + nl
         + "$timer.Enabled = $true" + nl, False),
        ("不是 WinForms 的定时器不管",
         "$other = New-Object System.Timers.Timer" + nl, False),
    ]
    bad = 0
    for name, sample, should_hit in cases:
        hit = len(check_timer_started(sample)) > 0
        ok = (hit == should_hit)
        if not ok:
            bad += 1
        print("  [%s] %-6s %-38s 期望命中=%s 实际=%s" %
              ("OK" if ok else "X", "TIMER", name[:38], should_hit, hit))
    print()
    if bad:
        print("反向测试失败：%d 条定时器规则抓不住" % bad)
        return 1
    print("定时器规则反向测试通过")
    return 0


def check_file(path):
    if path.lower().endswith(".cmd"):
        return check_cmd_file(path)
    full = os.path.join(ROOT, path)
    if not os.path.exists(full):
        return [("G8", "文件不存在", 0, full)]
    raw = open(full, "rb").read()
    problems = []
    if not raw.startswith(b"\xef\xbb\xbf"):
        problems.append(("B2", "缺少 UTF-8 BOM（PS 5.1 按 ANSI 936 读，中文全乱码）", 0, ""))
    if raw.count(b"\n") != raw.count(b"\r\n"):
        problems.append(("B2-CR", "存在裸 LF：.ps1 统一用 CRLF（跟仓库其它脚本一致）", 0, ""))
    text = raw.decode("utf-8-sig", errors="replace")
    problems.extend(scan_text(text))
    problems.extend(check_def_order(text))
    problems.extend(check_host_paths(text))
    problems.extend(check_continuation(text))
    problems.extend(check_timer_started(text))
    problems.extend(check_gui_assembly_order(text))
    problems.extend(check_arguments_quotes(text))
    problems.extend(check_i18n_calls(text))
    problems.extend(check_event_handler_calls(text, "Start-BackgroundDetect"))
    for bad in LOST_BACKSLASH:
        if bad in text:
            problems.append(("G8", "反斜杠被吃掉: " + bad, 0, ""))
    return problems


def run():
    bad = 0
    for path in discover_targets():
        print("=== " + path + " ===")
        hits = check_file(path)
        if hits:
            bad += len(hits)
            for code, name, line, text in hits:
                print("  [X] %-8s %s" % (code, name))
                if line:
                    print("         行 %d: %s" % (line, text[:100]))
        else:
            print("  [OK] 全部通过")
    print()
    if bad:
        print("门禁未通过：%d 个问题" % bad)
        return 1
    print("门禁通过")
    return 0


def self_test_continuation():
    cases = [
        ('续行以 + 开头', 'Add-Log ("a" + "b"' + chr(10) + '    + "c")' + chr(10), True),
        ('运算符在上一行行尾', 'Add-Log ("a" +' + chr(10) + '    "c")' + chr(10), False),
        ('反引号续行', 'Write-Host "a" ' + chr(96) + chr(10) + '    + "b"' + chr(10), False),
        ('注释不算', '# - 注释' + chr(10), False),
        ('块注释不算', '<#' + chr(10) + '- 里面' + chr(10) + '#>' + chr(10), False),
    ]
    bad = 0
    for name, sample, should_hit in cases:
        hit = len(check_continuation(sample)) > 0
        ok = (hit == should_hit)
        if not ok:
            bad += 1
        print("  [%s] %-6s %-38s 期望命中=%s 实际=%s" %
              ("OK" if ok else "X", "A14", name[:38], should_hit, hit))
    print()
    if bad:
        print("反向测试失败：%d 条续行规则抓不住" % bad)
        return 1
    print("续行反向测试通过")
    return 0


def self_test_host():
    cases_cmd = [
        ("cmd 同时写了 pwsh 和 5.1", b"set PSEXE=pwsh.exe" + bytes([13, 10]) + b"set PSEXE2=powershell.exe" + bytes([13, 10]), False),
        ("cmd 只写了 5.1", b"set PSEXE=powershell.exe" + bytes([13, 10]), True),
        ("cmd 只写了 pwsh", b"set PSEXE=pwsh.exe" + bytes([13, 10]), True),
    ]
    cases_ps = [
        ("字面量在解析函数里", "function Resolve-PowerShellHost {" + chr(10) + "  $q = 'powershell.exe'" + chr(10) + "}" + chr(10), False),
        ("字面量在函数外", "$exe = 'powershell.exe'" + chr(10), True),
    ]
    bad = 0
    for name, raw, should_hit in cases_cmd:
        hit = len(check_cmd_host(raw)) > 0
        ok = (hit == should_hit)
        if not ok:
            bad += 1
        print("  [%s] %-6s %-38s 期望命中=%s 实际=%s" %
              ("OK" if ok else "X", "HOST", name[:38], should_hit, hit))
    for name, sample, should_hit in cases_ps:
        hit = len(check_host_paths(sample)) > 0
        ok = (hit == should_hit)
        if not ok:
            bad += 1
        print("  [%s] %-6s %-38s 期望命中=%s 实际=%s" %
              ("OK" if ok else "X", "HOST", name[:38], should_hit, hit))
    print()
    if bad:
        print("反向测试失败：%d 条宿主兼容规则抓不住" % bad)
        return 1
    print("宿主兼容反向测试通过")
    return 0


def self_test_order():
    cases = [
        ("先定义后调用", "function A { }" + chr(10) + "A" + chr(10), False),
        ("先调用后定义", "A" + chr(10) + "function A { }" + chr(10), True),
        ("函数体内调用（运行时安全）", "function A { B }" + chr(10) + "function B { }" + chr(10) + "A" + chr(10), False),
        ("顶层先激活、函数体用后定义的函数", "A" + chr(10) + "function A { B }" + chr(10) + "function B { }" + chr(10), True),
    ]
    bad = 0
    for name, sample, should_hit in cases:
        hit = len(check_def_order(sample)) > 0
        ok = (hit == should_hit)
        if not ok:
            bad += 1
        print("  [%s] %-6s %-38s 期望命中=%s 实际=%s" %
              ("OK" if ok else "X", "ORDER", name[:38], should_hit, hit))
    print()
    if bad:
        print("反向测试失败：%d 条定义顺序规则抓不住" % bad)
        return 1
    print("定义顺序反向测试通过")
    return 0


def self_test_cmd():
    cases = [
        ("cmd 里有裸 LF", b"set PSEXE=pwsh.exe" + bytes([10]) + b"set PSEXE2=powershell.exe" + bytes([10]) + b"exit", True),
        ("cmd 用 CRLF", b"set PSEXE=pwsh.exe" + bytes([13, 10]) + b"set PSEXE2=powershell.exe" + bytes([13, 10]) + b"exit", False),
        ("cmd 含中文", b"set PSEXE=pwsh.exe" + bytes([13, 10]) + b"set PSEXE2=powershell.exe" + bytes([13, 10]) + "中".encode("utf-8"), True),
        ("cmd 纯 ASCII", b"set PSEXE=pwsh.exe" + bytes([13, 10]) + b"set PSEXE2=powershell.exe" + bytes([13, 10]) + b"exit", False),
    ]
    bad = 0
    for name, raw, should_hit in cases:
        hit = len(check_cmd_bytes(raw)) > 0
        ok = (hit == should_hit)
        if not ok:
            bad += 1
        print("  [%s] %-6s %-38s 期望命中=%s 实际=%s" %
              ("OK" if ok else "X", "CMD", name[:38], should_hit, hit))
    print()
    if bad:
        print("反向测试失败：%d 条 cmd 规则抓不住" % bad)
        return 1
    print("cmd 反向测试通过")
    return 0


def self_test():
    """反向测试：故意造坏样本，确认规则能抓住（手册 G8：门禁本身也要反向测试）。"""
    cases = [
        ("A4", 'Say "done" + $x', True),
        ("A4", 'Say ("done" + $x)', False),
        ("A4", 'Write-Host "a" + $b', True),
        ("A8", "$x = $a ?? $b", True),
        ("A8", "$x = $a ? $b : $c", True),
        ("A10", "$OutputEncoding = UTF8", True),
        ("A10", "$OutputEncoding = [System.Text.Encoding]::UTF8", False),
        ("A1", "1 + \"abc\"", True),
        ("A1", "\"abc\" + 1", False),
        ("A1", "Write-Host ''", False),
        ("A1", "if ($tier -eq 'ok') {", False),
        ("A3", "$out = [string[]]$urls.ToArray()", True),
        ("A3", "$out = [string[]]@($urls)", False),
    ]
    bad = 0
    for code, sample, should_hit in cases:
        hits = [h for h in scan_text(sample) if h[0].startswith(code)]
        hit = len(hits) > 0
        ok = (hit == should_hit)
        if not ok:
            bad += 1
        mark = "OK" if ok else "X"
        print("  [%s] %-6s %-38s 期望命中=%s 实际=%s" %
              (mark, code, sample[:38], should_hit, hit))
    print()
    if bad:
        print("反向测试失败：%d 条规则抓不住" % bad)
        return 1
    print("反向测试通过：规则既能放行好代码，也能拦住坏代码")
    return 0


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        rc = self_test()
        rc2 = self_test_cmd()
        rc3 = self_test_order()
        rc4 = self_test_host()
        rc5 = self_test_continuation()
        rc6 = self_test_new_rules()
        rc7 = self_test_crlf()
        rc8 = self_test_cmd_rules()
        rc9 = self_test_timer_rule()
        raise SystemExit(rc or rc2 or rc3 or rc4 or rc5 or rc6 or rc7 or rc8 or rc9)
    raise SystemExit(run())
