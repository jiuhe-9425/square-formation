#Requires -Version 5.1
<#
.SYNOPSIS
    方阵变阵工作台 · 启动向导 (Formation Planner setup wizard)

.DESCRIPTION
    第一次运行时做这几件事：
      1) 在后台检测本机的 Python 环境（不卡界面）；
      2) 前台弹出一个可视化引导窗，用大白话告诉你检测结果；
      3) 没装 Python 或版本太旧时，可以一键让它帮你装一个：
         便携版（解压即用，零副作用）或官方安装版；
      4) 顺手问一句要不要在桌面放个快捷方式；
      5) 一切就绪后启动网页工作台，并自动打开浏览器。

    普通用户只需要双击 Start.cmd（中文用户双击 启动.cmd）。
    整个向导只用 Windows 自带的 PowerShell，不需要装任何额外软件。
#>
[CmdletBinding()]
param(
    [ValidateSet("zh", "en", "")]
    [string]$Lang = "",
    [switch]$NoGui,
    # 指定用哪个 python.exe（留空 = 自动挑；也可以用环境变量 SF_PYTHON）
    [string]$PythonExe = "",
    # 强制只用软件自己目录里的便携版，不碰系统里已有的 Python
    [switch]$ForcePortable,
    # 仅供自测：让图形界面这一段故意失败一次，用来验证「自动改用 5.1」的回退逻辑
    [switch]$SelfTestGuiFail
)

$ErrorActionPreference = "Stop"

# 图形界面这一段起不来时要改用 Windows PowerShell 5.1 重来一次。
# 这两个变量由 trap 读取，所以必须在 trap 之前就存在。
$script:GuiPhase = $false
$script:LegacyHost = ""

# --------------------------------------------------------------------- #
# 预加载 GUI 程序集（必须排在 trap 之前）
# --------------------------------------------------------------------- #
# Windows PowerShell 5.1（.NET Framework）里 System.Windows.Forms / System.Drawing
# 躺在 GAC 里，**不会自动加载**：不先 Add-Type，后面第一次出现
# [System.Drawing.Color] 或 [System.Windows.Forms.MessageBox] 的地方会直接抛
# "Unable to find type" —— 向导在加载期就崩，窗口一闪而过，什么都看不到。
# PS 7（.NET Core）里 System.Drawing.Primitives 本来就在运行时里，
# 显式 Add-Type 可能找不到程序集，所以两种都试，失败也不致命。
try { Add-Type -AssemblyName System.Windows.Forms -ErrorAction Stop } catch { }
try { Add-Type -AssemblyName System.Drawing -ErrorAction Stop } catch { }
try { $null = [System.Reflection.Assembly]::LoadWithPartialName("System.Drawing") } catch { }

# --------------------------------------------------------------------- #
# 阶段日志：把向导走到了哪一步写进 wizard.log
# --------------------------------------------------------------------- #
# 用途：真机上「还是打不开」时，光看 startup.log 只能知道「崩了」，
# 不知道「崩在哪一步」。有了这份日志，一眼就能分清是加载期、检测期、
# 弹窗期，还是拉工作台那一步出的问题。
function Write-Stage {
    param([string]$Message)
    try {
        $root = $script:AppRoot
        if ([string]::IsNullOrWhiteSpace($root)) { $root = Split-Path -Parent $PSScriptRoot }
        $stamp = (Get-Date -Format "HH:mm:ss")
        Add-Content -LiteralPath (Join-Path $root "wizard.log") -Encoding UTF8 -Value ($stamp + "  " + $Message)
    } catch { }
}

# --------------------------------------------------------------------- #
# 回退：图形界面在当前宿主上起不来时，改用 Windows PowerShell 5.1 再来一次
# --------------------------------------------------------------------- #
# 为什么要有这个：向导的图形界面这段代码只在 Windows PowerShell 5.1 上验过
# （5.1 每台 Windows 都自带，WinForms 在 GAC 里，稳）。
# 换一个宿主（PowerShell 7，或者被裁剪过的运行环境）就可能起不来，
# 现象是「双击后窗口一闪就没了，用户屏幕上什么都不剩」。
# 所以在失败的那一刻换 5.1 再来一次，而不是直接把错误甩给用户。
function Invoke-LegacyHostRestart {
    param([string]$ExePath, [string]$Lang)
    if ([string]::IsNullOrWhiteSpace($ExePath)) { return $false }
    # 子进程已经回退过一次，别再套娃
    if ($env:SF_HOST_FALLBACK) { return $false }
    try {
        $self = Join-Path $PSScriptRoot "Bootstrap.ps1"
        $env:SF_HOST_FALLBACK = "1"
        $argLine = "-NoProfile -ExecutionPolicy Bypass -STA -File """ + $self + """"
        if (-not [string]::IsNullOrWhiteSpace($Lang)) {
            $argLine = $argLine + " -Lang " + $Lang
        }
        if ($script:ForcedPython) {
            $argLine = $argLine + " -PythonExe """ + $script:ForcedPython + """"
        }
        if ($script:ForcePortable) {
            $argLine = $argLine + " -ForcePortable"
        }
        Start-Process -FilePath $ExePath -ArgumentList $argLine -WindowStyle Hidden | Out-Null
        return $true
    } catch {
        return $false
    }
}

# 每次启动重新写一份阶段日志（后面 trap 里的失败行也会追加进来）
try { Remove-Item -LiteralPath (Join-Path (Split-Path -Parent $PSScriptRoot) "wizard.log") -Force -ErrorAction SilentlyContinue } catch { }

# 任何没被接住的错误，都必须留下痕迹。
# 之前脚本在启动阶段一出错就直接终止，窗口「闪一下就没了」，
# 用户既看不到报错、也没有日志可查，只剩一句「打不开」。
# 现在：写 startup.log + 弹窗告诉用户第几行出了什么。
trap {
    $errMsg = ""
    $errLine = 0
    try { $errMsg = $_.Exception.Message } catch { $errMsg = "未知错误" }
    try { $errLine = $_.InvocationInfo.ScriptLineNumber } catch { $errLine = 0 }
    $logPath = Join-Path (Split-Path -Parent $PSScriptRoot) "startup.log"
    try {
        $stamp = (Get-Date -Format "yyyy-MM-dd HH:mm:ss")
        Add-Content -LiteralPath $logPath -Encoding UTF8 -Value ($stamp + "  第 " + $errLine + " 行: " + $errMsg)
    } catch { }
    # 图形界面这一段起不来时，换用系统自带的 Windows PowerShell 5.1 再来一次。
    # 必须排在写失败标记之前：不然 5.1 那个子进程写出来的「成功」标记
    # 会跟这里的「失败」标记抢跑，Start.cmd 读到哪一个全看运气。
    if ($script:GuiPhase -and $script:LegacyHost) {
        Write-Stage ("GUI failed at line " + $errLine + ": " + $errMsg + " -- retry with Windows PowerShell 5.1")
        if (Invoke-LegacyHostRestart -ExePath $script:LegacyHost -Lang $script:Lang) {
            exit 0
        }
    }
    # 再写一个失败标记：Start.cmd 看到它才会把错误显示出来
    # （否则窗口一闪而过，用户屏幕上什么都不剩）
    try {
        Set-Content -LiteralPath (Join-Path (Split-Path -Parent $PSScriptRoot) "wizard-err.flag") -Value ("line " + $errLine + ": " + $errMsg) -Encoding UTF8
    } catch { }
    Write-Stage ("FAILED at line " + $errLine + ": " + $errMsg)
    Write-Host ("启动失败（第 " + $errLine + " 行）：" + $errMsg) -ForegroundColor Red
    Write-Host ("详情见: " + $logPath) -ForegroundColor DarkGray
    try {
        Add-Type -AssemblyName System.Windows.Forms -ErrorAction Stop
        [void][System.Windows.Forms.MessageBox]::Show(
            ("启动失败（第 " + $errLine + " 行）：" + $errMsg + [Environment]::NewLine +
             "详情见 startup.log（就在软件文件夹里）"),
            "方阵变阵工作台")
    } catch { }
    exit 1
}

# 控制台按 UTF-8 输出，否则中文在 GBK 控制台里是乱码（手册 B2）
# 注意：必须写完整类型名，裸词 UTF8 在 pwsh 7 上会报错（手册 A10）
try {
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    $OutputEncoding = [System.Text.Encoding]::UTF8
}
catch { }

$script:OnWindows = ([System.Environment]::OSVersion.Platform -eq [System.PlatformID]::Win32NT)

# 非 Windows（只在本地测试时会走到）给几个环境变量兜底，避免 Join-Path 收到空值
if (-not $script:OnWindows) {
    $fallback = Join-Path ([System.IO.Path]::GetTempPath()) "sq-fallback"
    if ([string]::IsNullOrWhiteSpace($env:LOCALAPPDATA)) { $env:LOCALAPPDATA = Join-Path $fallback "localappdata" }
    if ([string]::IsNullOrWhiteSpace($env:APPDATA)) { $env:APPDATA = Join-Path $fallback "appdata" }
    if ([string]::IsNullOrWhiteSpace($env:USERPROFILE)) { $env:USERPROFILE = Join-Path $fallback "home" }
    if ([string]::IsNullOrWhiteSpace($env:WINDIR)) { $env:WINDIR = Join-Path $fallback "windows" }
    if ([string]::IsNullOrWhiteSpace($env:ProgramFiles)) { $env:ProgramFiles = Join-Path $fallback "programfiles" }
}

# --------------------------------------------------------------------- #
# 常量
# --------------------------------------------------------------------- #
$script:AppRoot      = Split-Path -Parent $PSScriptRoot
$script:SettingsDir  = Join-Path $env:LOCALAPPDATA "squareformation"
$script:SettingsFile = Join-Path $script:SettingsDir "settings.json"
$script:InstallLog   = Join-Path $PSScriptRoot ".install.log"
$script:MinVersion   = [version]"3.8"
$script:TargetVersion = "3.13.17"

# 下载源：国内镜像优先，官网兜底（2026-12 实测均可用）
$script:InstallerUrls = @(
    "https://mirrors.huaweicloud.com/python/3.13.17/python-3.13.17-amd64.exe",
    "https://mirrors.tuna.tsinghua.edu.cn/python/3.13.17/python-3.13.17-amd64.exe",
    "https://www.python.org/ftp/python/3.13.17/python-3.13.17-amd64.exe",
    "https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe"
)
$script:EmbedUrls = @(
    "https://mirrors.huaweicloud.com/python/3.13.17/python-3.13.17-embed-amd64.zip",
    "https://mirrors.tuna.tsinghua.edu.cn/python/3.13.17/python-3.13.17-embed-amd64.zip",
    "https://www.python.org/ftp/python/3.13.17/python-3.13.17-embed-amd64.zip"
)

# 纯 Python 的 xlsx 支持（openpyxl + et_xmlfile），便携版可选安装
# 纯 Python 的 xlsx 支持（openpyxl + et_xmlfile），便携版可选安装。
# 下载链接在运行时从 PyPI API 解析，拿不到就用这里的兜底链接。
$script:ExtraWheels = @(
    @{ Name = "openpyxl";  Sha256 = "5282c12b107bffeef825f4617dc029afaf41d0ea60823bbb665ef3079dc79de2"; Fallback = "https://files.pythonhosted.org/packages/c0/da/977ded879c29cbd04de313843e76868e6e13408a94ed6b987245dc7c8506/openpyxl-3.1.5-py2.py3-none-any.whl" },
    @{ Name = "et_xmlfile"; Sha256 = "7a91720bc756843502c3b7504c77b8fe44217c85c537d85037f0f536151b2caa"; Fallback = "https://files.pythonhosted.org/packages/c1/8b/5fe2cc11fee489817272089c4203e679c63b570a5aaeb18d852ae3cbba6a/et_xmlfile-2.0.0-py3-none-any.whl" }
)

function Get-WheelUrl {
    param([hashtable]$Wheel)
    $urls = New-Object System.Collections.ArrayList
    $hash = ""
    try {
        $meta = Invoke-RestMethod -Uri ("https://pypi.org/pypi/" + $Wheel.Name + "/json") -TimeoutSec 25 -UseBasicParsing
        $ver = $meta.info.version
        $file = $meta.releases.$ver | Where-Object { $_.filename -like "*none-any.whl" } | Select-Object -First 1
        if ($file -and $file.url) {
            $null = $urls.Add($file.url)
            # PyPI 的 JSON 里带每个文件的 sha256 —— 拿来做下载后的校验
            if ($file.digests -and $file.digests.sha256) { $hash = [string]$file.digests.sha256 }
        }
    } catch { }
    if (-not $hash) { $hash = [string]$Wheel.Sha256 }
    if ($Wheel.Fallback) { $null = $urls.Add($Wheel.Fallback) }
    # 不用 $urls.ToArray()：ArrayList 有这个方法，普通数组没有（PS 5.1 直接报
    # 「does not contain a method named ToArray」）。@($urls) 在哪种集合上都成立。
    $out = [string[]]@($urls)
    return @{ Urls = $out; Sha256 = $hash }
}

$script:Ui = @{
    zh = @{
        title       = "方阵变阵工作台 · 启动向导"
        subtitle    = "帮你把运行环境准备好，然后打开排方阵的网页"
        lang_label  = "界面语言"
        step1       = "第 1 步 · 检查运行环境"
        step2       = "第 2 步 · 准备 Python"
        step3       = "第 3 步 · 打开工作台"
        detecting   = "正在检查这台电脑上的 Python…"
        detecting_h = "这一步在后台跑，不会卡住界面，通常两三秒就好。"
        found_title = "环境没问题，可以直接用了"
        found_h     = "找到了 {0}（版本 {1}）。"
        found_path  = "位置：{0}"
        miss_title  = "没有找到 Python"
        miss_h      = "这个软件是用 Python 写的，电脑上还没有 Python 的话它跑不起来。"
        miss_why    = "常见原因：还没装；或者装了，但没有把它加入系统 PATH。"
        block_title = "找到了 Python，但它跑不起来"
        miss_offer  = "要不要我帮你装一个？便携版大约 1-3 分钟，装在软件自己的文件夹里（不占 C 盘），装完直接能用。"
        old_title   = "找到的 Python 版本太旧了"
        old_h       = "这个软件需要 Python 3.8 或更新的版本，现在找到的是 {0}。"
        old_offer   = "我可以再装一个新版本，不会动你原来那个旧的。"
        btn_help    = "帮我装一个"
        btn_self    = "我自己装"
        btn_try     = "先试试看"
        btn_launch  = "创建快捷方式并打开"
        btn_plain   = "直接打开"
        btn_back    = "返回"
        btn_retry   = "再试一次"
        btn_exit    = "退出"
        btn_install = "开始安装"
        choice_h    = "两种装法，选一个就行，都有中文说明："
        choice_p1   = "便携版（推荐）"
        choice_p1d  = "解压到软件自己的文件夹里（跟软件同一个盘，不占 C 盘）。不写注册表、不要管理员权限，卸载就是删文件夹。"
        choice_o1   = "官方安装版"
        choice_o1d  = "装进 Windows（要几分钟），会落在 C 盘的 %LOCALAPPDATA% 里（约 25 MB），以后你在命令行里也能直接用 python。"
        dl_title    = "正在下载 Python"
        dl_h        = "正在从 {0} 下载，大约 11-25 MB。"
        inst_title  = "正在安装 Python"
        inst_h      = "这一步在后台进行，请耐心等一下（1-3 分钟）。"
        verify_h    = "装完了，正在检查能不能正常用…"
        done_title  = "准备好了"
        done_h      = "Python {0} 已经可以用了。"
        done_path   = "位置：{0}"
        fail_title  = "没能装成功"
        fail_h      = "出错了：{0}"
        fail_hint   = "你也可以自己到 python.org 下载安装，装完再点一次「再试一次」。"
        block_hint  = "这通常是安全软件拦住了。装一个新的可能同样被拦，"
        shortcut    = "在桌面创建一个快捷方式（以后双击就能打开）"
        shortcut_ok = "快捷方式已经放到桌面：{0}"
        shortcut_no = "快捷方式没建成（不影响使用）：{0}"
        shortcut_reason_missing = "文件没有生成"
        shortcut_reason_nohost = "找不到 PowerShell 宿主"
        pref_save_failed = "语言偏好没能保存（下次启动会回到系统语言）：{0}"
        launching   = "正在打开工作台…"
        launching_h = "浏览器会自动打开 http://127.0.0.1:{0}"
        footer      = "方阵变阵工作台 v0.3.13 · 除安装 Python 外，全程不需要联网"
        log_title   = "详细过程"
        pick_manual = "自己装的话：到 https://www.python.org/downloads/ 下载 Windows 版本，"
        pick_manual2= "安装时记得勾上「Add Python to PATH」，装完回到这里点「再试一次」。"
    }
    en = @{
        title       = "Formation Planner - Setup Wizard"
        subtitle    = "We prepare the runtime for you, then open the planner"
        lang_label  = "Language"
        step1       = "Step 1 - Check the environment"
        step2       = "Step 2 - Prepare Python"
        step3       = "Step 3 - Open the planner"
        detecting   = "Checking Python on this computer..."
        detecting_h = "This runs in the background, it will not freeze the window. A couple of seconds."
        found_title = "All good, you are ready"
        found_h     = "Found {0} (version {1})."
        found_path  = "Location: {0}"
        miss_title  = "No Python found on this computer"
        miss_h      = "This tool is written in Python, so it needs Python installed to run."
        miss_why    = "Usual reasons: it was never installed, or it is installed but not on the system PATH."
        block_title = "Python is there, but it will not run"
        miss_offer  = "Want me to install one for you? The portable version takes 1-3 minutes, lives in the tool own folder (so it does not eat into C:), and just works."
        old_title   = "The Python we found is too old"
        old_h       = "This tool needs Python 3.8 or newer, but we found {0}."
        old_offer   = "I can install a newer one for you. Your existing one stays untouched."
        btn_help    = "Install one for me"
        btn_self    = "I will do it myself"
        btn_try     = "Try anyway"
        btn_launch  = "Add shortcut and open"
        btn_plain   = "Just open it"
        btn_back    = "Back"
        btn_retry   = "Try again"
        btn_exit    = "Exit"
        btn_install = "Start installing"
        choice_h    = "Two ways to install. Pick one - both are explained in plain words:"
        choice_p1   = "Portable version (recommended)"
        choice_p1d  = "Unpacked into the tool's own folder (same drive as the tool, so it does not eat into C:). No registry, no admin rights, uninstall = delete the folder."
        choice_o1   = "Official installer"
        choice_o1d  = "Installed into Windows (takes a few minutes). It lands in %LOCALAPPDATA% on C: (about 25 MB). After that you can also run python from the command line."
        dl_title    = "Downloading Python"
        dl_h        = "Downloading from {0}, about 11-25 MB."
        inst_title  = "Installing Python"
        inst_h      = "This runs in the background, please wait (1-3 minutes)."
        verify_h    = "Installed. Checking that it actually works..."
        done_title  = "All set"
        done_h      = "Python {0} is ready to use."
        done_path   = "Location: {0}"
        fail_title  = "That did not work"
        fail_h      = "Error: {0}"
        fail_hint   = "You can also download and install it yourself from python.org, then press Try again."
        block_hint  = "Usually antivirus or SmartScreen is blocking it. Installing a second copy may be blocked too, "
        shortcut    = "Create a desktop shortcut (double-click it next time)"
        shortcut_ok = "Shortcut created on your desktop: {0}"
        shortcut_no = "Could not create the shortcut (this does not affect anything): {0}"
        shortcut_reason_missing = "the file was not created"
        shortcut_reason_nohost = "no PowerShell host was found"
        pref_save_failed = "Could not save the language preference (it will fall back to the system language next time): {0}"
        launching   = "Opening the planner..."
        launching_h = "Your browser will open http://127.0.0.1:{0}"
        footer      = "Formation Planner v0.3.13 - no internet needed apart from installing Python"
        log_title   = "Details"
        pick_manual = "To do it yourself: download the Windows version from https://www.python.org/downloads/,"
        pick_manual2= "tick ""Add Python to PATH"" during setup, then come back and press Try again."
    }
}

# --------------------------------------------------------------------- #
# 小工具
# --------------------------------------------------------------------- #
function Get-Text {
    param([string]$Key, [string]$Lang)
    $table = $script:Ui[$Lang]
    if ($null -eq $table) { $table = $script:Ui["zh"] }
    if ($table.ContainsKey($Key)) { return $table[$Key] }
    return $Key
}

function Format-Text {
    param([string]$Key, [string]$Lang, [object[]]$Values)
    $text = Get-Text -Key $Key -Lang $Lang
    if ($null -eq $Values) { return $text }
    for ($i = 0; $i -lt $Values.Count; $i++) {
        $text = $text.Replace("{" + $i + "}", [string]$Values[$i])
    }
    return $text
}

function Get-PrefLang {
    param([string]$Requested)
    if ($Requested -eq "zh" -or $Requested -eq "en") { return $Requested }
    if (Test-Path -LiteralPath $script:SettingsFile) {
        try {
            $saved = (Get-Content -LiteralPath $script:SettingsFile -Raw -Encoding UTF8 | ConvertFrom-Json)
            if ($saved.lang -eq "zh" -or $saved.lang -eq "en") { return $saved.lang }
        } catch { }
    }
    $sys = [System.Globalization.CultureInfo]::CurrentUICulture.Name
    if ($sys -like "zh*") { return "zh" }
    return "en"
}

function Save-PrefLang {
    param([string]$Lang)
    try {
        if (-not (Test-Path -LiteralPath $script:SettingsDir)) {
            New-Item -ItemType Directory -Path $script:SettingsDir -Force | Out-Null
        }
        $obj = [pscustomobject]@{ lang = $Lang }
        $obj | ConvertTo-Json | Set-Content -LiteralPath $script:SettingsFile -Encoding UTF8
        return $true
    } catch {
        # 保存失败不能默默吞掉：用户会以为语言记住了，其实下次又变回去
        $script:PrefSaveError = $_.Exception.Message
        return $false
    }
}

function Get-FreePort {
    param([int]$Start = 8765, [int]$Tries = 30)
    for ($p = $Start; $p -lt ($Start + $Tries); $p++) {
        $busy = $false
        try {
            $listener = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Loopback, $p)
            $listener.Start()
            $listener.Stop()
        } catch {
            $busy = $true
        }
        if (-not $busy) { return $p }
    }
    return $Start
}

function Get-PyVersionString {
    param([string]$Exe)
    try {
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = $Exe
        $psi.Arguments = "-c ""import sys;print(sys.version.split()[0])"""
        $psi.RedirectStandardOutput = $true
        $psi.RedirectStandardError = $true
        $psi.UseShellExecute = $false
        $psi.CreateNoWindow = $true
        $proc = [System.Diagnostics.Process]::Start($psi)
        if (-not $proc.WaitForExit(8000)) {
            try { $proc.Kill() } catch { }
            return $null
        }
        $txt = $proc.StandardOutput.ReadToEnd().Trim()
        if ($txt -match "^\d+\.\d+") { return $txt }
    } catch { }
    return $null
}

# --------------------------------------------------------------------- #
# 后台检测 Python
# --------------------------------------------------------------------- #
function Start-BackgroundDetect {
    # 上一次检测的 runspace 必须先释放：直接覆盖会漏掉句柄，
    # 而且后台探测会跑两遍（每个候选 python.exe 最多等 8 秒）。
    if ($script:DetectJob) {
        try { $script:DetectJob.Shell.Dispose() } catch { }
        $script:DetectJob = $null
    }
    # 在后台线程里跑，界面不卡。返回一个 PSObject：
    #   FoundAny  是否找到任何 Python
    #   Path      可用的解释器路径（没有则为空）
    #   Version   版本号字符串
    #   VerOk     版本是否满足 3.8+
    #   Oldest    找到的最高版本（用于提示太旧）
    $ps = [powershell]::Create()
    $null = $ps.AddScript({
        param($root, $minMajor, $minMinor, $forcedExe, $onlyPortable)

        $res = [pscustomobject]@{
            FoundAny = $false; Path = ""; Version = ""; VerOk = $false;
            Oldest = ""; OldPath = ""; StoreAlias = $false; Checked = @()
            Blocked = @()          # 存在但跑不起来的 python（多半被安全软件拦了）
        }

        $cands = New-Object System.Collections.ArrayList
        function Add-Cand {
            param($p, $src)
            if ([string]::IsNullOrWhiteSpace($p)) { return }
            try { $full = [System.IO.Path]::GetFullPath($p) } catch { return }
            if (-not (Test-Path -LiteralPath $full)) { return }
            # 微软商店的「应用执行别名」不是真的 Python，跑起来会弹商店
            if ($full -match "WindowsApps") { $res.StoreAlias = $true; return }
            $null = $cands.Add([pscustomobject]@{ Path = $full; Source = $src })
        }

        if ($onlyPortable) {
            # 强制便携版：只看软件自己目录里的那个，不碰系统里已有的 Python
            Add-Cand (Join-Path $root "runtime\python.exe") "portable"
        }
        elseif ($forcedExe) {
            # 用户指定了解释器：只看这一个，不自动挑
            Add-Cand $forcedExe "specified"
        }
        else {
            # 1) py 启动器
            foreach ($p in @(
                    (Join-Path $env:WINDIR "py.exe"),
                    (Join-Path $env:LOCALAPPDATA "Programs\Python\Launcher\py.exe"))) {
                Add-Cand $p "launcher"
            }

            # 2) PATH
            foreach ($n in @("python.exe", "python3.exe", "python", "python3",
                             "python3.13.exe", "python3.12.exe",
                             "python3.11.exe", "python3.10.exe")) {
                $cmd = Get-Command $n -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
                if ($cmd) { Add-Cand $cmd.Source "PATH" }
            }

            # 3) 注册表
            foreach ($base in @("HKCU:\Software\Python\PythonCore",
                                "HKLM:\Software\Python\PythonCore",
                                "HKLM:\Software\Wow6432Node\Python\PythonCore")) {
                if (-not (Test-Path -LiteralPath $base)) { continue }
                foreach ($k in (Get-ChildItem -LiteralPath $base -ErrorAction SilentlyContinue)) {
                    $ip = Join-Path $k.PSPath "InstallPath"
                    if (-not (Test-Path -LiteralPath $ip)) { continue }
                    $props = Get-ItemProperty -LiteralPath $ip -ErrorAction SilentlyContinue
                    if ($null -eq $props) { continue }
                    if ($props.ExecutablePath) {
                        Add-Cand $props.ExecutablePath "registry"
                    } elseif ($props."(default)") {
                        Add-Cand (Join-Path $props."(default)" "python.exe") "registry"
                    }
                }
            }

            # 4) 常见安装目录
            $bases = New-Object System.Collections.ArrayList
            if (-not [string]::IsNullOrWhiteSpace($env:LOCALAPPDATA)) {
                $null = $bases.Add((Join-Path $env:LOCALAPPDATA "Programs\Python"))
            }
            if (-not [string]::IsNullOrWhiteSpace($env:ProgramFiles)) {
                $null = $bases.Add((Join-Path $env:ProgramFiles "Python3*"))
            }
            $pf86 = [System.Environment]::GetEnvironmentVariable("ProgramFiles(x86)")
            if (-not [string]::IsNullOrWhiteSpace($pf86)) {
                $null = $bases.Add((Join-Path $pf86 "Python3*"))
            }
            foreach ($base in $bases) {
                if ([string]::IsNullOrWhiteSpace($base)) { continue }
                foreach ($d in (Get-ChildItem -Path $base -Directory -ErrorAction SilentlyContinue)) {
                    Add-Cand (Join-Path $d.FullName "python.exe") "standard"
                }
            }
            foreach ($p in @("C:\Python313\python.exe", "C:\Python312\python.exe",
                             "C:\Python311\python.exe", "C:\Python310\python.exe")) {
                Add-Cand $p "standard"
            }

            # 5) conda / anaconda
            foreach ($p in @((Join-Path $env:USERPROFILE "anaconda3\python.exe"),
                             (Join-Path $env:USERPROFILE "miniconda3\python.exe"))) {
                Add-Cand $p "conda"
            }

            # 6) 我们自己放的便携版
            Add-Cand (Join-Path $root "runtime\python.exe") "portable"
        }

        # 逐个试，看谁真的能跑
        $seen = @{}
        $bestNum = -1; $bestPath = ""; $bestVer = ""
        foreach ($c in $cands) {
            if ($seen.ContainsKey($c.Path)) { continue }
            $seen[$c.Path] = $true
            $num = -1
            try {
                $psi = New-Object System.Diagnostics.ProcessStartInfo
                $psi.FileName = $c.Path
                $psi.Arguments = "-c ""import sys;print(sys.version_info[0]*100+sys.version_info[1])"""
                $psi.RedirectStandardOutput = $true
                $psi.RedirectStandardError = $true
                $psi.UseShellExecute = $false
                $psi.CreateNoWindow = $true
                $proc = [System.Diagnostics.Process]::Start($psi)
                if ($proc.WaitForExit(8000)) {
                    $txt = $proc.StandardOutput.ReadToEnd().Trim()
                    if ($txt -match "^\d+$") { $num = [int]$txt }
                } else {
                    try { $proc.Kill() } catch { }
                    $res.Blocked += ($c.Path + " (" + $c.Source + ")：启动超时（8 秒无响应）")
                }
            } catch {
                # 起不来：可能是被 Defender / SAC 拦了，也可能是文件损坏
                $res.Blocked += ($c.Path + " (" + $c.Source + ")：" + $_.Exception.Message)
                $num = -1
            }
            if ($num -lt 0) { continue }

            $res.Checked += ($c.Path + " (" + $c.Source + ")")
            $res.FoundAny = $true
            $ver = [string]([math]::Floor($num / 100)) + "." + [string]($num % 100)
            if ($num -gt $bestNum) {
                $bestNum = $num; $bestPath = $c.Path; $bestVer = $ver
            }
        }

        $res.Oldest = $bestVer
        # 就算版本太旧也要记住它在哪：「先试试看」按钮要用这个路径
        $res.OldPath = $bestPath
        if ($bestNum -ge ($minMajor * 100 + $minMinor)) {
            $res.VerOk = $true; $res.Path = $bestPath; $res.Version = $bestVer
        }
        return $res
    })
    $null = $ps.AddArgument($script:AppRoot)
    $null = $ps.AddArgument($script:MinVersion.Major)
    $null = $ps.AddArgument($script:MinVersion.Minor)
    $null = $ps.AddArgument($script:ForcedPython)
    $null = $ps.AddArgument($script:ForcePortable)
    $handle = $ps.BeginInvoke()
    return [pscustomobject]@{ Shell = $ps; Handle = $handle }
}

function Get-DetectResult {
    param($Job)
    if (-not $Job.Handle.IsCompleted) { return $null }
    try {
        $out = $Job.Shell.EndInvoke($Job.Handle)
        $Job.Shell.Dispose()
        if ($out.Count -gt 0) { return $out[0] }
    } catch {
        return $null
    }
    return $null
}

# --------------------------------------------------------------------- #
# 后台安装 Python
# --------------------------------------------------------------------- #
function Start-BackgroundInstall {
    param([string]$Mode)   # portable | official

    if (Test-Path -LiteralPath $script:InstallLog) {
        Remove-Item -LiteralPath $script:InstallLog -Force -ErrorAction SilentlyContinue
    }
    $ps = [powershell]::Create()
    $null = $ps.AddScript({
        param($root, $mode, $logFile, $instUrls, $embedUrls, $wheels, $targetVersion)

        function Say {
            param([string]$t)
            try { Add-Content -LiteralPath $logFile -Value $t -Encoding UTF8 } catch { }
        }
        function Progress {
            param([int]$p)
            Say ("##PROGRESS##" + $p)
        }

        try {
            [System.Net.ServicePointManager]::SecurityProtocol = [System.Net.SecurityProtocolType]::Tls12
        } catch { }

        # 临时文件放在软件自己的目录里（跟软件同一个盘，通常是空间大的那个），
        # 不要用系统 TEMP —— C 盘空间紧的时候，下载 + 解压会把它撑爆
        $tmpRoot = Join-Path $root ".tmp"
        $tmp = Join-Path $tmpRoot ("sq-py-" + [System.Guid]::NewGuid().ToString("N").Substring(0, 8))
        New-Item -ItemType Directory -Path $tmp -Force | Out-Null

        function Fetch-File {
            param([string[]]$Urls, [string]$Dest, [int]$BasePct, [int]$SpanPct)
            $wc = New-Object System.Net.WebClient
            foreach ($u in $Urls) {
                Say ("尝试下载: " + $u)
                $total = 0
                try {
                    $req = [System.Net.HttpWebRequest]::Create($u)
                    $req.Method = "HEAD"; $req.Timeout = 20000
                    $resp = $req.GetResponse(); $total = [int64]$resp.ContentLength; $resp.Close()
                } catch { $total = 0 }
                try {
                    $task = $wc.DownloadFileTaskAsync($u, $Dest)
                    $sw = [System.Diagnostics.Stopwatch]::StartNew()
                    $lastLen = -1
                    $stalled = 0
                    while (-not $task.IsCompleted) {
                        Start-Sleep -Milliseconds 600
                        $len = 0
                        if (Test-Path -LiteralPath $Dest) {
                            $len = (Get-Item -LiteralPath $Dest).Length
                        }
                        if ($total -gt 0 -and $len -gt 0) {
                            $pct = $BasePct + [int]($SpanPct * $len / $total)
                            Progress ([Math]::Min($BasePct + $SpanPct - 1, $pct))
                        }
                        # 卡住不动也要算失败：宁可换下一个源，也不要让用户对着
                        # 一个不动的进度条干等（手册 A11/G7：慢和不通都是问题）
                        if ($len -eq $lastLen) {
                            $stalled++
                            if ($stalled -ge 50 -or $sw.Elapsed.TotalSeconds -gt 300) {
                                throw ("下载超时（" + [int]$sw.Elapsed.TotalSeconds + " 秒没有进展）")
                            }
                        }
                        else {
                            $stalled = 0
                        }
                        $lastLen = $len
                    }
                    if ($task.IsFaulted) { throw $task.Exception.GetBaseException().Message }
                    Say ("下载完成: " + $u + "（用时 " + [int]$sw.Elapsed.TotalSeconds + " 秒）")
                    return $true
                } catch {
                    Say ("这个下载源失败: " + $_.Exception.Message)
                    try { $wc.CancelAsync() } catch { }
                    if (Test-Path -LiteralPath $Dest) {
                        Remove-Item -LiteralPath $Dest -Force -ErrorAction SilentlyContinue
                    }
                }
            }
            return $false
        }

        # 验证下载到的东西是不是官方签发的（手册 D7 的思路：不信任下载来的二进制）
        function Assert-PythonSigner {
            param([string]$File, [string]$What)
            $sig = $null
            try { $sig = Get-AuthenticodeSignature -FilePath $File } catch { $sig = $null }
            $status = "None"
            $who = ""
            if ($null -ne $sig) {
                $status = [string]$sig.Status
                if ($sig.SignerCertificate) { $who = $sig.SignerCertificate.Subject }
            }
            if ($who -match "Python") {
                Say ("签名校验通过: " + $who + "（状态 " + $status + "）")
                return $true
            }
            # 拿不到 Python 的签名 = 默认不放行（fail-closed）。
            # 镜像被劫持时，签名方查不到是最危险的情况，不能悄悄放行。
            # 万一是离线导致签名链查不到，可以显式放行：
            #     $env:SF_ALLOW_UNVERIFIED = "1"
            if ($env:SF_ALLOW_UNVERIFIED -eq "1") {
                Say ("!! 签名无法验证（状态=" + $status + "），但已设置 SF_ALLOW_UNVERIFIED=1，继续")
                return $true
            }
            Say ("!! 签名异常: 状态=" + $status + " 签名方=" + $who)
            throw ($What + " 的数字签名不是 Python 官方签发的，已拒绝执行。" +
                   "请到 https://www.python.org/downloads/ 手动下载；" +
                   "如果确信来源可靠，可以先设置环境变量 SF_ALLOW_UNVERIFIED=1 再试。")
        }

        try {
            if ($mode -eq "portable") {
                Say "准备下载便携版 Python"
                Progress 2
                $zip = Join-Path $tmp "python-embed.zip"
                if (-not (Fetch-File -Urls $embedUrls -Dest $zip -BasePct 2 -SpanPct 58)) {
                    throw "所有下载源都失败了，请检查网络后重试。"
                }
                Progress 62
                Say "正在解压到软件目录 runtime\"
                $rt = Join-Path $root "runtime"
                if (Test-Path -LiteralPath $rt) {
                    Remove-Item -LiteralPath $rt -Recurse -Force -ErrorAction SilentlyContinue
                }
                Expand-Archive -LiteralPath $zip -DestinationPath $rt -Force

                # 让 site-packages 生效（不改系统 PATH）
                $pth = Get-ChildItem -LiteralPath $rt -Filter "python*._pth" -ErrorAction SilentlyContinue | Select-Object -First 1
                if ($pth) {
                    $lines = @(Get-Content -LiteralPath $pth.FullName -Encoding UTF8)
                    if ($lines -notcontains "site-packages") {
                        $lines = @($lines | Where-Object { $_ -notmatch "^\s*site-packages\s*$" })
                        $lines += "site-packages"
                    }
                    Set-Content -LiteralPath $pth.FullName -Value $lines -Encoding ASCII
                    Say "已配置 runtime\site-packages"
                }

                # 可选：装 openpyxl，让 xlsx 名册也能读
                $sp = Join-Path $rt "site-packages"
                if (-not (Test-Path -LiteralPath $sp)) {
                    New-Item -ItemType Directory -Path $sp -Force | Out-Null
                }
                foreach ($w in $wheels) {
                    try {
                        $whl = Join-Path $tmp ($w.Name + ".whl")
                        $wurls = Get-WheelUrl -Wheel $w
                        if (Fetch-File -Urls $wurls.Urls -Dest $whl -BasePct 62 -SpanPct 6) {
                            # 哈希必须对上：镜像被投毒时，光靠 TLS 不够
                            if ($wurls.Sha256) {
                                $got = (Get-FileHash -LiteralPath $whl -Algorithm SHA256).Hash.ToLower()
                                if ($got -ne ([string]$wurls.Sha256).ToLower()) {
                                    Remove-Item -LiteralPath $whl -Force -ErrorAction SilentlyContinue
                                    throw ("可选组件 " + $w.Name + " 的 sha256 对不上，已丢弃")
                                }
                                Say ("可选组件 " + $w.Name + " 哈希校验通过")
                            } else {
                                Say ("可选组件 " + $w.Name + " 没有可校验的哈希，跳过校验")
                            }
                            $tmpw = Join-Path $tmp ("x_" + $w.Name)
                            # .whl is a zip, but Expand-Archive only accepts .zip, so use ZipFile directly
                            try {
                                Add-Type -AssemblyName System.IO.Compression.FileSystem -ErrorAction SilentlyContinue
                                [System.IO.Compression.ZipFile]::ExtractToDirectory($whl, $tmpw)
                            } catch {
                                Copy-Item -LiteralPath $whl -Destination ($whl + ".zip") -Force
                                Expand-Archive -LiteralPath ($whl + ".zip") -DestinationPath $tmpw -Force
                            }
                            # copy everything under the wheel root (package dir + dist-info) into site-packages
                            Copy-Item -Path (Join-Path $tmpw "*") -Destination $sp -Recurse -Force -ErrorAction SilentlyContinue
                            Say ("已安装可选组件 " + $w.Name)
                        }
                    } catch {
                        Say ("可选组件 " + $w.Name + " 装不上，不影响使用: " + $_.Exception.Message)
                    }
                }

                Progress 92
                Say "正在验证…"
                $exe = Join-Path $rt "python.exe"
                if (-not (Test-Path -LiteralPath $exe)) { throw "解压后没有找到 python.exe" }
                $null = Assert-PythonSigner -File $exe -What "便携版 Python"
                $v = & $exe -c "import sys;print(sys.version.split()[0])" 2>$null
                if (-not $v) { throw "便携版 Python 无法启动" }
                Say ("验证通过: Python " + $v)
                Progress 100
                Say ("##DONE##" + $exe)
                return
            }

            # ---- 官方安装版 ----
            Say "准备下载官方安装包"
            Progress 2
            $exe = Join-Path $tmp "python-installer.exe"
            if (-not (Fetch-File -Urls $instUrls -Dest $exe -BasePct 2 -SpanPct 58)) {
                throw "所有下载源都失败了，请检查网络后重试。"
            }
            Progress 62
            Say "正在校验安装包的数字签名…"
            $null = Assert-PythonSigner -File $exe -What "官方安装包"
            Say "正在静默安装（这一步要几分钟）…"
            $instArgs = "/quiet InstallAllUsers=0 PrependPath=1 Include_test=0 " +
                    "Include_pip=1 Include_launcher=1 Shortcuts=0 AssociateFiles=0"
            $proc = Start-Process -FilePath $exe -ArgumentList $instArgs -PassThru -Wait
            $code = $proc.ExitCode
            Say ("安装程序退出码: " + $code)
            if ($code -ne 0 -and $code -ne 3010) {
                throw "官方安装程序返回错误码 " + $code
            }
            Progress 92
            Say "正在验证…"
            $found = ""
            foreach ($p in @((Join-Path $env:LOCALAPPDATA "Programs\Python\Python313\python.exe"),
                             (Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"))) {
                if (Test-Path -LiteralPath $p) { $found = $p; break }
            }
            if (-not $found) {
                foreach ($k in (Get-ChildItem "HKCU:\Software\Python\PythonCore" -ErrorAction SilentlyContinue)) {
                    $ip = Join-Path $k.PSPath "InstallPath"
                    if (Test-Path -LiteralPath $ip) {
                        $props = Get-ItemProperty -LiteralPath $ip -ErrorAction SilentlyContinue
                        if ($props.ExecutablePath -and (Test-Path -LiteralPath $props.ExecutablePath)) {
                            $found = $props.ExecutablePath; break
                        }
                    }
                }
            }
            if (-not $found) { throw "安装结束，但没找到 python.exe" }
            $v = & $found -c "import sys;print(sys.version.split()[0])" 2>$null
            if (-not $v) { throw "装好的 Python 无法启动" }
            Say ("验证通过: Python " + $v)
            Progress 100
            Say ("##DONE##" + $found)
        } catch {
            Say ("##ERROR##" + $_.Exception.Message)
        } finally {
            try { Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue } catch { }
        }
    })
    $null = $ps.AddArgument($script:AppRoot)
    $null = $ps.AddArgument($Mode)
    $null = $ps.AddArgument($script:InstallLog)
    $null = $ps.AddArgument($script:InstallerUrls)
    $null = $ps.AddArgument($script:EmbedUrls)
    $null = $ps.AddArgument($script:ExtraWheels)
    $null = $ps.AddArgument($script:TargetVersion)
    $handle = $ps.BeginInvoke()
    return [pscustomobject]@{ Shell = $ps; Handle = $handle }
}

function Get-InstallResult {
    param($Job)
    if (-not $Job.Handle.IsCompleted) { return $null }
    try { $Job.Shell.EndInvoke($Job.Handle) } catch { }
    try { $Job.Shell.Dispose() } catch { }
    $ok = $false; $msg = ""; $exe = ""
    if (Test-Path -LiteralPath $script:InstallLog) {
        foreach ($line in (Get-Content -LiteralPath $script:InstallLog -Encoding UTF8)) {
            if ($line -like "##DONE##*") { $ok = $true; $exe = $line.Substring(8).Trim() }
            elseif ($line -like "##ERROR##*") { $msg = $line.Substring(9).Trim() }
        }
    }
    if ($ok) { return [pscustomobject]@{ Ok = $true; Path = $exe; Error = "" } }
    if (-not $msg) { $msg = "未知错误" }
    return [pscustomobject]@{ Ok = $false; Path = ""; Error = $msg }
}

function Read-InstallLog {
    param([int]$LastLine)
    if (-not (Test-Path -LiteralPath $script:InstallLog)) { return @() }
    $lines = @(Get-Content -LiteralPath $script:InstallLog -Encoding UTF8)
    if ($LastLine -ge $lines.Count) { return @() }
    $new = $lines[$LastLine..($lines.Count - 1)]
    $out = [string[]]$new
    return ,$out
}
# --------------------------------------------------------------------- #
# 界面
# --------------------------------------------------------------------- #
# 颜色不能在顶层求值：脚本一加载就会执行 [System.Drawing.Color]，
# 程序集没就绪的环境里会当场抛 "Unable to find type" 把整个脚本带崩。
# 改成函数：等 New-WizardForm 确认程序集加载好了再求值。
function Get-UiPalette {
    return [pscustomobject]@{
        Navy   = [System.Drawing.Color]::FromArgb(31, 56, 100)
        Accent = [System.Drawing.Color]::FromArgb(46, 125, 79)
        Warn   = [System.Drawing.Color]::FromArgb(192, 122, 20)
        Bad    = [System.Drawing.Color]::FromArgb(176, 48, 48)
        Line   = [System.Drawing.Color]::FromArgb(214, 221, 232)
        Muted  = [System.Drawing.Color]::FromArgb(92, 102, 118)
        Ink    = [System.Drawing.Color]::FromArgb(28, 33, 43)
        Grey   = [System.Drawing.Color]::FromArgb(236, 239, 244)
    }
}

function New-WizardForm {
    param([string]$Lang)

    # 程序集可能已经预加载过，这里再确认一次；颜色要等程序集就绪才能求值
    try { Add-Type -AssemblyName System.Windows.Forms -ErrorAction Stop } catch { }
    try { Add-Type -AssemblyName System.Drawing -ErrorAction Stop } catch { }
    $pal = Get-UiPalette
    $script:clrNavy   = $pal.Navy
    $script:clrAccent = $pal.Accent
    $script:clrWarn   = $pal.Warn
    $script:clrBad    = $pal.Bad
    $script:clrLine   = $pal.Line
    $script:clrMuted  = $pal.Muted
    $script:clrInk    = $pal.Ink
    $script:clrGrey   = $pal.Grey
    [System.Windows.Forms.Application]::EnableVisualStyles()
    [System.Windows.Forms.Application]::SetCompatibleTextRenderingDefault($false)

    $navy   = $script:clrNavy
    $muted  = $script:clrMuted
    $ink    = $script:clrInk
    $line   = $script:clrLine

    $fntBase  = New-Object System.Drawing.Font("Microsoft YaHei UI", 9.5)
    $fntBold  = New-Object System.Drawing.Font("Microsoft YaHei UI", 11.5, [System.Drawing.FontStyle]::Bold)
    $fntTitle = New-Object System.Drawing.Font("Microsoft YaHei UI", 15, [System.Drawing.FontStyle]::Bold)
    $fntSub   = New-Object System.Drawing.Font("Microsoft YaHei UI", 9)
    $fntIcon  = New-Object System.Drawing.Font("Segoe UI Symbol", 22, [System.Drawing.FontStyle]::Bold)
    $fntMono  = New-Object System.Drawing.Font("Consolas", 9)

    $form = New-Object System.Windows.Forms.Form
    $form.Text = (Get-Text "title" $Lang)
    $form.ClientSize = New-Object System.Drawing.Size(640, 448)
    $form.FormBorderStyle = [System.Windows.Forms.FormBorderStyle]::FixedSingle
    $form.MaximizeBox = $false
    $form.StartPosition = [System.Windows.Forms.FormStartPosition]::CenterScreen
    $form.BackColor = [System.Drawing.Color]::FromArgb(244, 246, 250)
    $form.Font = $fntBase

    $header = New-Object System.Windows.Forms.Panel
    $header.Dock = "Top"; $header.Height = 84; $header.BackColor = $navy
    $lblTitle = New-Object System.Windows.Forms.Label
    $lblTitle.Text = (Get-Text "title" $Lang)
    $lblTitle.ForeColor = [System.Drawing.Color]::White
    $lblTitle.Font = $fntTitle
    $lblTitle.AutoSize = $false
    $lblTitle.Bounds = New-Object System.Drawing.Rectangle(24, 16, 420, 30)
    $header.Controls.Add($lblTitle)
    $lblSub = New-Object System.Windows.Forms.Label
    $lblSub.Text = (Get-Text "subtitle" $Lang)
    $lblSub.ForeColor = [System.Drawing.Color]::FromArgb(186, 200, 224)
    $lblSub.Font = $fntSub
    $lblSub.AutoSize = $false
    $lblSub.Bounds = New-Object System.Drawing.Rectangle(26, 50, 420, 20)
    $header.Controls.Add($lblSub)
    $form.Controls.Add($header)

    $footer = New-Object System.Windows.Forms.Panel
    $footer.Dock = "Bottom"; $footer.Height = 28; $footer.BackColor = [System.Drawing.Color]::FromArgb(238, 241, 246)
    $lblFoot = New-Object System.Windows.Forms.Label
    $lblFoot.Text = (Get-Text "footer" $Lang)
    $lblFoot.ForeColor = $muted; $lblFoot.Font = $fntSub
    $lblFoot.AutoSize = $false
    $lblFoot.Bounds = New-Object System.Drawing.Rectangle(24, 5, 590, 18)
    $footer.Controls.Add($lblFoot)
    $form.Controls.Add($footer)

    $lblStep = New-Object System.Windows.Forms.Label
    $lblStep.Text = (Get-Text "step1" $Lang)
    $lblStep.ForeColor = $navy; $lblStep.Font = $fntBold
    $lblStep.AutoSize = $false
    $lblStep.Bounds = New-Object System.Drawing.Rectangle(24, 14, 360, 22)
    $form.Controls.Add($lblStep)

    $lblLang = New-Object System.Windows.Forms.Label
    $lblLang.Text = (Get-Text "lang_label" $Lang)
    $lblLang.ForeColor = $muted; $lblLang.Font = $fntSub
    $lblLang.AutoSize = $false
    $lblLang.Bounds = New-Object System.Drawing.Rectangle(444, 17, 72, 18)
    $form.Controls.Add($lblLang)
    $cmbLang = New-Object System.Windows.Forms.ComboBox
    $cmbLang.DropDownStyle = [System.Windows.Forms.ComboBoxStyle]::DropDownList
    $cmbLang.Font = $fntBase
    $cmbLang.Bounds = New-Object System.Drawing.Rectangle(518, 13, 98, 24)
    $null = $cmbLang.Items.Add("中文")
    $null = $cmbLang.Items.Add("English")
    if ($Lang -eq "zh") { $cmbLang.SelectedIndex = 0 } else { $cmbLang.SelectedIndex = 1 }
    $form.Controls.Add($cmbLang)

    $card = New-Object System.Windows.Forms.Panel
    $card.Bounds = New-Object System.Drawing.Rectangle(24, 42, 592, 140)
    $card.BackColor = [System.Drawing.Color]::White
    $lblIcon = New-Object System.Windows.Forms.Label
    $lblIcon.Text = "..."
    $lblIcon.Font = $fntIcon
    $lblIcon.ForeColor = $muted
    $lblIcon.TextAlign = [System.Drawing.ContentAlignment]::MiddleCenter
    $lblIcon.AutoSize = $false
    $lblIcon.Bounds = New-Object System.Drawing.Rectangle(14, 16, 46, 46)
    $card.Controls.Add($lblIcon)
    $lblHead = New-Object System.Windows.Forms.Label
    $lblHead.Text = ""
    $lblHead.Font = $fntBold
    $lblHead.ForeColor = $ink
    $lblHead.AutoSize = $false
    $lblHead.Bounds = New-Object System.Drawing.Rectangle(70, 16, 500, 26)
    $card.Controls.Add($lblHead)
    $lblDetail = New-Object System.Windows.Forms.Label
    $lblDetail.Text = ""
    $lblDetail.ForeColor = $muted
    $lblDetail.AutoSize = $false
    $lblDetail.Bounds = New-Object System.Drawing.Rectangle(70, 46, 504, 84)
    $card.Controls.Add($lblDetail)
    $form.Controls.Add($card)

    $bar = New-Object System.Windows.Forms.ProgressBar
    $bar.Bounds = New-Object System.Drawing.Rectangle(24, 192, 592, 18)
    $bar.Style = [System.Windows.Forms.ProgressBarStyle]::Marquee
    $form.Controls.Add($bar)

    $lblLog = New-Object System.Windows.Forms.Label
    $lblLog.Text = (Get-Text "log_title" $Lang)
    $lblLog.ForeColor = $muted; $lblLog.Font = $fntSub
    $lblLog.AutoSize = $false
    $lblLog.Bounds = New-Object System.Drawing.Rectangle(24, 216, 300, 16)
    $form.Controls.Add($lblLog)
    $txtLog = New-Object System.Windows.Forms.TextBox
    $txtLog.Multiline = $true
    $txtLog.ReadOnly = $true
    $txtLog.ScrollBars = "Vertical"
    $txtLog.Font = $fntMono
    $txtLog.BackColor = [System.Drawing.Color]::FromArgb(250, 251, 253)
    $txtLog.ForeColor = $ink
    $txtLog.Bounds = New-Object System.Drawing.Rectangle(24, 236, 592, 104)
    $form.Controls.Add($txtLog)

    $panelChoice = New-Object System.Windows.Forms.Panel
    $panelChoice.Bounds = New-Object System.Drawing.Rectangle(24, 236, 592, 104)
    $panelChoice.BackColor = [System.Drawing.Color]::White
    $panelChoice.Visible = $false
    $lblChoice = New-Object System.Windows.Forms.Label
    $lblChoice.Text = (Get-Text "choice_h" $Lang)
    $lblChoice.ForeColor = $ink
    $lblChoice.Font = $fntSub
    $lblChoice.AutoSize = $false
    $lblChoice.Bounds = New-Object System.Drawing.Rectangle(14, 8, 560, 18)
    $panelChoice.Controls.Add($lblChoice)
    $radPortable = New-Object System.Windows.Forms.RadioButton
    $radPortable.Text = (Get-Text "choice_p1" $Lang)
    $radPortable.Checked = $true
    $radPortable.ForeColor = $ink
    $radPortable.Font = $fntBase
    $radPortable.AutoSize = $false
    $radPortable.Bounds = New-Object System.Drawing.Rectangle(14, 30, 300, 20)
    $panelChoice.Controls.Add($radPortable)
    $lblPortableDesc = New-Object System.Windows.Forms.Label
    $lblPortableDesc.Text = (Get-Text "choice_p1d" $Lang)
    $lblPortableDesc.ForeColor = $muted
    $lblPortableDesc.Font = $fntSub
    $lblPortableDesc.AutoSize = $false
    $lblPortableDesc.Bounds = New-Object System.Drawing.Rectangle(34, 50, 544, 18)
    $panelChoice.Controls.Add($lblPortableDesc)
    $radOfficial = New-Object System.Windows.Forms.RadioButton
    $radOfficial.Text = (Get-Text "choice_o1" $Lang)
    $radOfficial.ForeColor = $ink
    $radOfficial.Font = $fntBase
    $radOfficial.AutoSize = $false
    $radOfficial.Bounds = New-Object System.Drawing.Rectangle(14, 70, 300, 20)
    $panelChoice.Controls.Add($radOfficial)
    $lblOfficialDesc = New-Object System.Windows.Forms.Label
    $lblOfficialDesc.Text = (Get-Text "choice_o1d" $Lang)
    $lblOfficialDesc.ForeColor = $muted
    $lblOfficialDesc.Font = $fntSub
    $lblOfficialDesc.AutoSize = $false
    $lblOfficialDesc.Bounds = New-Object System.Drawing.Rectangle(34, 90, 544, 18)
    $panelChoice.Controls.Add($lblOfficialDesc)
    $form.Controls.Add($panelChoice)

    $chkShortcut = New-Object System.Windows.Forms.CheckBox
    $chkShortcut.Text = (Get-Text "shortcut" $Lang)
    $chkShortcut.Checked = $true
    $chkShortcut.ForeColor = $ink
    $chkShortcut.Font = $fntBase
    $chkShortcut.AutoSize = $false
    $chkShortcut.Bounds = New-Object System.Drawing.Rectangle(24, 350, 592, 22)
    $form.Controls.Add($chkShortcut)

    $btnExit = New-Object System.Windows.Forms.Button
    $btnExit.Name = "btnExit"
    $btnExit.Text = (Get-Text "btn_exit" $Lang)
    Style-Button $btnExit 24 90 $script:clrGrey $muted $line
    $btnTertiary = New-Object System.Windows.Forms.Button
    $btnTertiary.Name = "btnTertiary"
    $btnTertiary.Text = ""
    Style-Button $btnTertiary 268 104 $script:clrGrey $ink $line
    $btnSecondary = New-Object System.Windows.Forms.Button
    $btnSecondary.Name = "btnSecondary"
    $btnSecondary.Text = ""
    Style-Button $btnSecondary 372 104 $script:clrGrey $ink $line
    $btnPrimary = New-Object System.Windows.Forms.Button
    $btnPrimary.Name = "btnPrimary"
    $btnPrimary.Text = ""
    Style-Button $btnPrimary 484 132 $navy ([System.Drawing.Color]::White) $navy
    $form.Controls.Add($btnExit)
    $form.Controls.Add($btnTertiary)
    $form.Controls.Add($btnSecondary)
    $form.Controls.Add($btnPrimary)

    $script:ctl = @{
        Form = $form; Step = $lblStep; Lang = $cmbLang;
        Card = $card; Icon = $lblIcon; Head = $lblHead; Detail = $lblDetail;
        Bar = $bar; LogLabel = $lblLog; Log = $txtLog;
        Choice = $panelChoice; RadPortable = $radPortable; RadOfficial = $radOfficial;
        Shortcut = $chkShortcut;
        Exit = $btnExit; Tertiary = $btnTertiary; Secondary = $btnSecondary; Primary = $btnPrimary
    }
    return $form
}

function Style-Button {
    param($Button, [int]$X, [int]$W, [System.Drawing.Color]$Bg, [System.Drawing.Color]$Fg, [System.Drawing.Color]$Border)
    $Button.FlatStyle = [System.Windows.Forms.FlatStyle]::Flat
    $Button.FlatAppearance.BorderSize = 1
    $Button.FlatAppearance.BorderColor = $Border
    $Button.BackColor = $Bg
    $Button.ForeColor = $Fg
    $Button.Cursor = [System.Windows.Forms.Cursors]::Hand
    $Button.Bounds = New-Object System.Drawing.Rectangle($X, 394, $W, 34)
}

function Set-Card {
    param([string]$Icon, [System.Drawing.Color]$Color, [string]$Head, [string]$Detail)
    $c = $script:ctl
    $c.Icon.Text = $Icon
    $c.Icon.ForeColor = $Color
    $c.Head.Text = $Head
    $c.Detail.Text = $Detail
}

function Add-Log {
    param([string]$Line)
    $c = $script:ctl
    $c.Log.AppendText($Line + [Environment]::NewLine)
    $c.Log.SelectionStart = $c.Log.TextLength
    $c.Log.ScrollToCaret()
}

function Set-Buttons {
    param([hashtable]$Spec)
    $c = $script:ctl
    foreach ($key in @("Primary", "Secondary", "Tertiary")) {
        $btn = $c[$key]
        if ($Spec.ContainsKey($key)) {
            $s = $Spec[$key]
            $btn.Visible = $true
            $btn.Text = $s["Text"]
            $btn.Tag = $s["Action"]
            if ($s.ContainsKey("Main")) {
                $btn.BackColor = $script:clrNavy
                $btn.ForeColor = [System.Drawing.Color]::White
                $btn.FlatAppearance.BorderColor = $script:clrNavy
            } else {
                $btn.BackColor = $script:clrGrey
                $btn.ForeColor = $script:clrInk
                $btn.FlatAppearance.BorderColor = $script:clrLine
            }
        } else {
            $btn.Visible = $false
            $btn.Tag = ""
        }
    }
}

function Show-ChoiceVisible {
    param([bool]$On)
    $c = $script:ctl
    $c.Choice.Visible = $On
    $c.Log.Visible = -not $On
    $c.LogLabel.Visible = -not $On
}

# --------------------------------------------------------------------- #
# 各个状态
# --------------------------------------------------------------------- #
function Show-Detecting {
    $script:State = "detect"
    $c = $script:ctl
    $c.Step.Text = (Get-Text "step1" $script:Lang)
    $c.Bar.Style = [System.Windows.Forms.ProgressBarStyle]::Marquee
    $c.Bar.Visible = $true
    Set-Card "..." $script:clrMuted (Get-Text "detecting" $script:Lang) (Get-Text "detecting_h" $script:Lang)
    Show-ChoiceVisible $false
    $c.Shortcut.Visible = $false
    Set-Buttons @{}
}

function Show-Found {
    param([string]$Path, [string]$Version)
    $script:State = "found"
    $script:PyExe = $Path
    $script:PyVersion = $Version
    $c = $script:ctl
    $c.Step.Text = (Get-Text "step3" $script:Lang)
    $c.Bar.Style = [System.Windows.Forms.ProgressBarStyle]::Continuous
    $c.Bar.Value = 100
    $c.Bar.Visible = $true
    Set-Card ([char]0x2713) $script:clrAccent (Get-Text "found_title" $script:Lang) ((Format-Text "found_h" $script:Lang @("Python", $Version)) + [Environment]::NewLine + (Format-Text "found_path" $script:Lang @($Path)))
    Show-ChoiceVisible $false
    $c.Shortcut.Visible = $true
    Set-Buttons @{
        Primary = @{ Text = (Get-Text "btn_launch" $script:Lang); Action = "launch"; Main = $true }
        Secondary = @{ Text = (Get-Text "btn_plain" $script:Lang); Action = "plain" }
    }
}

function Show-Missing {
    $script:State = "missing"
    $c = $script:ctl
    $c.Step.Text = (Get-Text "step2" $script:Lang)
    $c.Bar.Visible = $false
    Set-Card ([char]0x00D7) $script:clrBad (Get-Text "miss_title" $script:Lang) ((Get-Text "miss_h" $script:Lang) + [Environment]::NewLine + (Get-Text "miss_why" $script:Lang) + [Environment]::NewLine + (Get-Text "miss_offer" $script:Lang))
    Show-ChoiceVisible $false
    $c.Shortcut.Visible = $false
    Set-Buttons @{
        Primary = @{ Text = (Get-Text "btn_help" $script:Lang); Action = "help"; Main = $true }
        Secondary = @{ Text = (Get-Text "btn_self" $script:Lang); Action = "self" }
    }
}

function Show-Blocked {
    param([string[]]$Items)
    $script:State = "blocked"
    $c = $script:ctl
    $c.Step.Text = (Get-Text "step2" $script:Lang)
    $c.Bar.Visible = $false
    $detail = (Get-Text "block_hint" $script:Lang)
    foreach ($it in $Items) { $detail = $detail + [Environment]::NewLine + $it }
    Set-Card "!" $script:clrWarn (Get-Text "block_title" $script:Lang) $detail
    Show-ChoiceVisible $false
    $c.Shortcut.Visible = $false
    Set-Buttons @{
        Primary = @{ Text = (Get-Text "btn_retry" $script:Lang); Action = "retry"; Main = $true }
        Secondary = @{ Text = (Get-Text "btn_self" $script:Lang); Action = "self" }
    }
}

function Show-TooOld {
    param([string]$FoundVersion, [string]$FoundPath = "")
    $script:State = "tooold"
    $c = $script:ctl
    $c.Step.Text = (Get-Text "step2" $script:Lang)
    $c.Bar.Visible = $false
    $detail = (Format-Text "old_h" $script:Lang @($FoundVersion))
    if ($FoundPath) { $detail = $detail + [Environment]::NewLine + (Format-Text "found_path" $script:Lang @($FoundPath)) }
    Set-Card "!" $script:clrWarn (Get-Text "old_title" $script:Lang) ($detail + [Environment]::NewLine + (Get-Text "old_offer" $script:Lang))
    Show-ChoiceVisible $false
    $c.Shortcut.Visible = $false
    Set-Buttons @{
        Primary = @{ Text = (Get-Text "btn_help" $script:Lang); Action = "help"; Main = $true }
        Secondary = @{ Text = (Get-Text "btn_try" $script:Lang); Action = "try" }
    }
}

function Show-Choice {
    $script:State = "choice"
    $c = $script:ctl
    $c.Bar.Visible = $false
    Set-Card "?" $script:clrWarn (Get-Text "step2" $script:Lang) (Get-Text "choice_h" $script:Lang)
    Show-ChoiceVisible $true
    $c.Shortcut.Visible = $false
    Set-Buttons @{
        Primary = @{ Text = (Get-Text "btn_install" $script:Lang); Action = "install"; Main = $true }
        Secondary = @{ Text = (Get-Text "btn_back" $script:Lang); Action = "back" }
    }
}

function Show-Installing {
    $script:State = "installing"
    $c = $script:ctl
    $c.Bar.Style = [System.Windows.Forms.ProgressBarStyle]::Continuous
    $c.Bar.Value = 0
    $c.Bar.Visible = $true
    Set-Card "..." $script:clrNavy (Get-Text "inst_title" $script:Lang) (Get-Text "inst_h" $script:Lang)
    Show-ChoiceVisible $false
    $c.Shortcut.Visible = $false
    Set-Buttons @{}
}

function Show-Installed {
    param([string]$Path)
    $ver = Get-PyVersionString -Exe $Path
    if (-not $ver) { $ver = $script:TargetVersion }
    $script:State = "installed"
    $c = $script:ctl
    $c.Step.Text = (Get-Text "step3" $script:Lang)
    $c.Bar.Value = 100
    Set-Card ([char]0x2713) $script:clrAccent (Get-Text "done_title" $script:Lang) ((Format-Text "done_h" $script:Lang @($ver)) + [Environment]::NewLine + (Format-Text "done_path" $script:Lang @($Path)))
    Show-ChoiceVisible $false
    $c.Shortcut.Visible = $true
    Set-Buttons @{
        Primary = @{ Text = (Get-Text "btn_launch" $script:Lang); Action = "launch"; Main = $true }
        Secondary = @{ Text = (Get-Text "btn_plain" $script:Lang); Action = "plain" }
    }
}

function Show-Error {
    param([string]$Message)
    $script:State = "error"
    $c = $script:ctl
    $c.Bar.Visible = $false
    Set-Card ([char]0x00D7) $script:clrBad (Get-Text "fail_title" $script:Lang) ((Format-Text "fail_h" $script:Lang @($Message)) + [Environment]::NewLine + (Get-Text "fail_hint" $script:Lang))
    Show-ChoiceVisible $false
    $c.Shortcut.Visible = $false
    Set-Buttons @{
        Primary = @{ Text = (Get-Text "btn_retry" $script:Lang); Action = "retry"; Main = $true }
        Secondary = @{ Text = (Get-Text "btn_self" $script:Lang); Action = "self" }
    }
}

function Show-Manual {
    $script:State = "manual"
    $c = $script:ctl
    $c.Bar.Visible = $false
    Set-Card "i" $script:clrNavy (Get-Text "btn_self" $script:Lang) ((Get-Text "pick_manual" $script:Lang) + " " + (Get-Text "pick_manual2" $script:Lang))
    Show-ChoiceVisible $false
    $c.Shortcut.Visible = $false
    Set-Buttons @{
        Primary = @{ Text = (Get-Text "btn_retry" $script:Lang); Action = "retry"; Main = $true }
    }
}

function Show-Launching {
    param([int]$Port = 0)
    $script:State = "launching"
    $c = $script:ctl
    $c.Bar.Style = [System.Windows.Forms.ProgressBarStyle]::Marquee
    $c.Bar.Visible = $true
    # 端口是实际挑出来的那个（8765 被占用时会自动换一个），别写死
    Set-Card "..." $script:clrNavy (Get-Text "launching" $script:Lang) (Format-Text "launching_h" $script:Lang @($Port))
    Show-ChoiceVisible $false
    $c.Shortcut.Visible = $false
    Set-Buttons @{}
}

# --------------------------------------------------------------------- #
# 桌面快捷方式
# --------------------------------------------------------------------- #
function Resolve-PowerShellHost {
    param([switch]$PreferLegacy)
    # 找出"能重新拉起自己"的 PowerShell 宿主。
    #
    # 微软在逐步用 PowerShell 7 替换系统内置的 Windows PowerShell 5.1，
    # 所以这里优先找 pwsh 7，找不到才回落到 5.1。
    # 不能把 5.1 的路径写死在别处 —— 将来系统里只剩 7 的时候，
    # 写死的地方会直接起不来（快捷方式点不开、语言切换后闪退）。
    # 只认系统自带的那一个（Windows PowerShell 5.1）：
    # 图形界面在它上面是验过的，别的宿主起不来时用它兜底。
    if ($PreferLegacy) {
        $legacy = Join-Path $env:WINDIR "System32\WindowsPowerShell\v1.0\powershell.exe"
        if (Test-Path -LiteralPath $legacy) { return $legacy }
        return ""
    }

    $paths = @()

    # 1) PATH 里的 pwsh（MSI 版和 Microsoft Store 版都在这里）
    foreach ($n in @("pwsh.exe", "pwsh")) {
        $c = Get-Command $n -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($c -and $c.Source -and (Test-Path -LiteralPath $c.Source)) {
            $paths += $c.Source
            break
        }
    }

    # 2) 没进 PATH 时的常见安装位置
    if ($paths.Count -eq 0) {
        foreach ($q in @(
                (Join-Path $env:ProgramFiles "PowerShell\7\pwsh.exe"),
                (Join-Path $env:ProgramFiles "PowerShell\7-preview\pwsh.exe"))) {
            if (Test-Path -LiteralPath $q) { $paths += $q; break }
        }
    }

    # 3) 当前正在跑的这个宿主（万一它就是 7）
    if ($paths.Count -eq 0 -and $PSVersionTable.PSEdition -eq "Core") {
        try {
            $me = [System.Diagnostics.Process]::GetCurrentProcess().MainModule.FileName
            if ($me -and (Test-Path -LiteralPath $me)) { $paths += $me }
        } catch { }
    }

    # 4) 最后回落到系统内置的 Windows PowerShell 5.1
    if ($paths.Count -eq 0) {
        $q = Join-Path $env:WINDIR "System32\WindowsPowerShell\v1.0\powershell.exe"
        if (Test-Path -LiteralPath $q) { $paths += $q }
    }

    if ($paths.Count -eq 0) { return "" }
    return $paths[0]
}

function New-DesktopShortcut {
    param([string]$PyExe)
    $desktop = [Environment]::GetFolderPath("Desktop")
    if ([string]::IsNullOrWhiteSpace($desktop)) { return "" }
    $name = "方阵变阵工作台"
    if ($script:Lang -eq "en") { $name = "Formation Planner" }
    $lnk = Join-Path $desktop ($name + ".lnk")
    try {
        if (-not $script:HostExe) {
            $script:ShortcutError = Get-Text "shortcut_reason_nohost" $script:Lang
            return ""
        }
        $ws = New-Object -ComObject WScript.Shell
        $sc = $ws.CreateShortcut($lnk)
        $sc.TargetPath = $script:HostExe
        $sc.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ + $script:BootstrapPath + """"
        $sc.WorkingDirectory = $script:AppRoot
        if ($PyExe -and (Test-Path -LiteralPath $PyExe)) {
            $sc.IconLocation = $PyExe + ",0"
        }
        $sc.Description = "方阵变阵工作台 / Formation Planner"
        $sc.Save()
        # 写后自检：文件真的生成了才算成功（COM 的 Save 有时会悄悄失败）
        if (-not (Test-Path -LiteralPath $lnk)) {
            $script:ShortcutError = Get-Text "shortcut_reason_missing" $script:Lang
            return ""
        }
        # 顺便在开始菜单也放一个（失败无所谓）
        try {
            $programs = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
            if (Test-Path -LiteralPath $programs) {
                $sc2 = $ws.CreateShortcut((Join-Path $programs ($name + ".lnk")))
                $sc2.TargetPath = $sc.TargetPath
                $sc2.Arguments = $sc.Arguments
                $sc2.WorkingDirectory = $sc.WorkingDirectory
                $sc2.IconLocation = $sc.IconLocation
                $sc2.Save()
            }
        } catch { }
        return $lnk
    } catch {
        $script:ShortcutError = $_.Exception.Message
        return ""
    }
}

# --------------------------------------------------------------------- #
# 启动工作台
# --------------------------------------------------------------------- #
function Start-App {
    param([string]$PyExe, [int]$Port = 0)
    $port = $Port
    if ($port -le 0) { $port = Get-FreePort }
    $runPy = Join-Path $script:AppRoot "run.py"
    if (-not (Test-Path -LiteralPath $runPy)) {
        throw "找不到 run.py，软件文件不完整"
    }
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $PyExe
    $psi.Arguments = '"' + $runPy + '" ' + $port
    $psi.WorkingDirectory = $script:AppRoot
    # UseShellExecute = $false 才有 EnvironmentVariables 可用（顺带省掉一个控制台窗口）
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    # 英文版 Windows 的控制台代码页是 437，Python 往 stdout 打中文会直接
    # UnicodeEncodeError 当场崩掉 —— 表现就是「工作台打不开」。这里锁死 UTF-8。
    $psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8"
    # 输出落到软件目录下的 workbench.log（向导自己那个窗口是隐藏的，看不见输出）
    $psi.EnvironmentVariables["SF_LOG_FILE"] = (Join-Path $script:AppRoot "workbench.log")
    $null = [System.Diagnostics.Process]::Start($psi)
    Write-Stage ("workbench started: " + $runPy + " port " + $port)
    return $port
}

function Open-Browser {
    param([int]$Port)
    for ($i = 0; $i -lt 80; $i++) {
        Start-Sleep -Milliseconds 400
        try {
            $c = New-Object System.Net.Sockets.TcpClient
            $c.Connect("127.0.0.1", $Port)
            $c.Close()
            Start-Process ("http://127.0.0.1:" + $Port)
            return $true
        } catch { }
    }
    return $false
}

# --------------------------------------------------------------------- #
# 动作处理
# --------------------------------------------------------------------- #
function Invoke-Action {
    param([string]$Action)
    switch ($Action) {
        "help" { Show-Choice }
        "self" { Show-Manual }
        "back" {
            if ($script:OldPython) { Show-TooOld $script:OldPython $script:OldPyExe } else { Show-Missing }
        }
        "try" {
            if ($script:OldPyExe) {
                $script:PyExe = $script:OldPyExe
                Show-Found -Path $script:OldPyExe -Version $script:OldPython
            } else {
                Show-Missing
            }
        }
        "install" {
            $mode = "portable"
            if ($script:ctl.RadOfficial.Checked) { $mode = "official" }
            $script:LogSeen = 0
            $script:InstallJob = Start-BackgroundInstall -Mode $mode
            Show-Installing
        }
        "retry" {
            $script:DetectJob = Start-BackgroundDetect
            Show-Detecting
        }
        "launch" {
            if ($script:ctl.Shortcut.Checked) {
                $lnk = New-DesktopShortcut -PyExe $script:PyExe
                if ($lnk) {
                    Add-Log (Format-Text "shortcut_ok" $script:Lang @($lnk))
                } else {
                    if (-not $script:ShortcutError) {
                        $script:ShortcutError = Get-Text "shortcut_reason_missing" $script:Lang
                    }
                    Add-Log (Format-Text "shortcut_no" $script:Lang @($script:ShortcutError))
                }
            }
            $port = Get-FreePort
            Show-Launching -Port $port
            Start-Sleep -Milliseconds 600
            $null = Start-App -PyExe $script:PyExe -Port $port
            Add-Log ("工作台已启动: http://127.0.0.1:" + $port)
            $null = Open-Browser -Port $port
            $script:ctl.Form.Close()
        }
        "plain" {
            $port = Get-FreePort
            Show-Launching -Port $port
            Start-Sleep -Milliseconds 600
            $null = Start-App -PyExe $script:PyExe -Port $port
            Add-Log ("工作台已启动: http://127.0.0.1:" + $port)
            $null = Open-Browser -Port $port
            $script:ctl.Form.Close()
        }
        "exit" { $script:ctl.Form.Close() }
    }
}

# --------------------------------------------------------------------- #
# 定时器：轮询后台任务
# --------------------------------------------------------------------- #
function On-Tick {
    if ($script:State -eq "detect" -and $script:DetectJob) {
        $res = Get-DetectResult -Job $script:DetectJob
        if ($null -ne $res) {
            $script:DetectJob = $null
            Write-Stage ("detect done: VerOk=" + $res.VerOk + " Path=" + $res.Path + " Old=" + $res.Oldest)
            if ($res.VerOk) {
                Add-Log ("找到可用的 Python: " + $res.Path + "  (版本 " + $res.Version + ")")
                Show-Found -Path $res.Path -Version $res.Version
            } elseif ($res.FoundAny) {
                $script:OldPython = $res.Oldest
                # 记住这个旧版解释器的路径：「先试试看」要靠它硬着头皮启动
                $script:OldPyExe = $res.OldPath
                Add-Log ("只找到版本 " + $res.Oldest + "，太旧了")
                Show-TooOld $res.Oldest $res.OldPath
            } else {
                if ($res.Blocked -and $res.Blocked.Count -gt 0) {
                    # [D1/G1] 存在但跑不起来 ≠ 不存在：不能一律报「没装」
                    Add-Log "找到了 Python，但它启动不了（可能被安全软件拦了）："
                    foreach ($b in $res.Blocked) { Add-Log ("  " + $b) }
                    Show-Blocked $res.Blocked
                } else {
                    Add-Log "没有找到可用的 Python"
                    if ($res.StoreAlias) {
                        Add-Log "（系统里有个微软商店的占位 python，不是真的 Python）"
                    }
                    Show-Missing
                }
            }
        }
        return
    }

    if ($script:State -eq "installing" -and $script:InstallJob) {
        $new = Read-InstallLog -LastLine $script:LogSeen
        if ($new.Count -gt 0) {
            $script:LogSeen = $script:LogSeen + $new.Count
            foreach ($line in $new) {
                if ($line -like "##PROGRESS##*") {
                    $n = 0
                    if ([int]::TryParse($line.Substring(12), [ref]$n)) {
                        $script:ctl.Bar.Value = [Math]::Max(0, [Math]::Min(100, $n))
                    }
                } elseif ($line -like "##DONE##*" -or $line -like "##ERROR##*") {
                    continue
                } else {
                    Add-Log $line
                }
            }
        }
        if ($script:InstallJob.Handle.IsCompleted) {
            $r = Get-InstallResult -Job $script:InstallJob
            $script:InstallJob = $null
            if ($r.Ok) {
                Add-Log ("安装完成: " + $r.Path)
                Show-Installed -Path $r.Path
            } else {
                Add-Log ("安装失败: " + $r.Error)
                Show-Error $r.Error
            }
        }
    }
}

# --------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------- #
$script:BootstrapPath = Join-Path $PSScriptRoot "Bootstrap.ps1"
$script:ForcePortable = $ForcePortable.IsPresent
$script:ForcedPython = $PythonExe
if ([string]::IsNullOrWhiteSpace($script:ForcedPython) -and $env:SF_PYTHON) {
    $script:ForcedPython = $env:SF_PYTHON
}
$script:ShortcutError = ""
$script:PrefSaveError = ""
$script:HostExe = Resolve-PowerShellHost
$script:Lang = Get-PrefLang -Requested $Lang
$null = Save-PrefLang -Lang $script:Lang
Write-Stage ("wizard start, lang=" + $script:Lang + ", host=" + $script:HostExe)

$script:State = "detect"
$script:DetectJob = $null
$script:InstallJob = $null
$script:LogSeen = 0
$script:PyExe = ""
$script:PyVersion = ""
$script:OldPython = ""
$script:OldPyExe = ""
# 清掉上一轮留下的失败标记（成功启动时用）
try { Remove-Item -LiteralPath (Join-Path $script:AppRoot "wizard-err.flag") -Force -ErrorAction SilentlyContinue } catch { }

if ($NoGui) {
    Write-Stage "no-gui mode: detecting"
    Write-Host ("检测 Python 环境（lang=" + $script:Lang + ")...")
    $job = Start-BackgroundDetect
    while (-not $job.Handle.IsCompleted) { Start-Sleep -Milliseconds 300 }
    $res = Get-DetectResult -Job $job
    if ($null -eq $res) {
        Write-Host "检测失败"
        exit 1
    }
    Write-Stage ("detect done: VerOk=" + $res.VerOk + " Path=" + $res.Path + " Old=" + $res.Oldest)
    Write-Host ("FoundAny=" + $res.FoundAny + " VerOk=" + $res.VerOk + " Version=" + $res.Version + " Path=" + $res.Path)
    foreach ($c in $res.Checked) { Write-Host ("  可用: " + $c) }
    foreach ($b in $res.Blocked) { Write-Host ("  不可用: " + $b) }
    exit ($(if ($res.VerOk) { 0 } else { 2 }))
}

# 图形界面这段只在 5.1 上验过。换个宿主起不来时，trap 会自动换回 5.1
# 再来一次，所以先把「现在是不是图形界面阶段」和「5.1 在哪儿」记下来。
$script:GuiPhase = $true
$script:LegacyHost = Resolve-PowerShellHost -PreferLegacy
if ($SelfTestGuiFail) {
    throw "self-test: 模拟图形界面起不来"
}

$form = New-WizardForm -Lang $script:Lang
if ($script:PrefSaveError) {
    Add-Log (Format-Text "pref_save_failed" $script:Lang @($script:PrefSaveError))
    $script:PrefSaveError = ""
}
# 记一笔当前跑在哪个 PowerShell 上：5.1 和 7 的行为不完全一样，
# 出问题时先看这一行。
Add-Log ("PowerShell " + $PSVersionTable.PSVersion + " (" + $PSVersionTable.PSEdition + ")" + "  host=" + $script:HostExe + "  apartment=" + [System.Threading.Thread]::CurrentThread.ApartmentState)

$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 350

$timer.Add_Tick({ On-Tick })

$script:ctl.Exit.Add_Click({ Invoke-Action "exit" })
foreach ($k in @("Primary", "Secondary", "Tertiary")) {
    $btn = $script:ctl[$k]
    $btn.Add_Click({
        $tag = $this.Tag
        if ($tag) { Invoke-Action $tag }
    })
}

$script:ctl.Lang.Add_SelectedIndexChanged({
    $idx = $script:ctl.Lang.SelectedIndex
    $new = "zh"
    if ($idx -eq 1) { $new = "en" }
    if ($new -eq $script:Lang) { return }
    if (-not (Save-PrefLang -Lang $new)) {
        Add-Log (Format-Text "pref_save_failed" $script:Lang @($script:PrefSaveError))
    }
    try {
        if (-not $script:HostExe) {
            Add-Log (Get-Text "shortcut_reason_nohost" $script:Lang)
            return
        }
        $null = Start-Process -FilePath $script:HostExe -ArgumentList ("-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ + $script:BootstrapPath + """ -Lang " + $new)
    } catch { }
    $script:ctl.Form.Close()
})

$form.Add_Shown({
    # 检测已经在下面的主流程里启动过了，这里绝不能再启动一次：
    # 那会让每个候选 python.exe 被探测两遍（每个最多等 8 秒）。
    Show-Detecting
    # 窗口起来了：写个标记给 Start.cmd 看（失败时它会显示 startup.log）
    try { Set-Content -LiteralPath (Join-Path $script:AppRoot "wizard-ok.flag") -Value "started" -Encoding UTF8 } catch { }
    Write-Stage "form shown (the GUI is up)"
})

$form.Add_FormClosing({ $timer.Stop() })

Show-Detecting
$script:DetectJob = Start-BackgroundDetect
# 定时器必须 Start 才会触发 On-Tick：不启动的话 On-Tick 永远不跑，
# 向导会一直停在「正在检测 Python…」上，看起来就是卡死了。
$timer.Start()
[void]$form.ShowDialog()
$timer.Stop()
