<#
.SYNOPSIS
    本机一键体检：回答「为什么工作台打不开」。

.DESCRIPTION
    依次检查：运行环境、文件是否齐全、脚本语法、Python 解释器、
    网页工作台能不能起来、端口能不能连上。
    每个检查项都单独给结论，最后给一句总结。

.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File scripts/diagnose/check-local.ps1
#>

[CmdletBinding()]
param(
    [string]$PythonExe = "",
    [switch]$NoServer
)

$ErrorActionPreference = "Continue"
try {
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    $OutputEncoding = [System.Text.Encoding]::UTF8
} catch { }

$repoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$problems = @()

function Say-Ok {
    param([string]$Text)
    Write-Host ("  [OK]   " + $Text)
}

function Say-Bad {
    param([string]$Text)
    Write-Host ("  [!!]   " + $Text) -ForegroundColor Red
    $script:problems += $Text
}

function Say-Info {
    param([string]$Text)
    Write-Host ("  [..]   " + $Text) -ForegroundColor DarkGray
}

Write-Host ""
Write-Host "方阵变阵工作台 · 本机体检" -ForegroundColor Cyan
Write-Host ("仓库目录: " + $repoRoot)
Write-Host ""

Write-Host "1) 运行环境" -ForegroundColor Cyan
Say-Info ("PowerShell " + $PSVersionTable.PSVersion + " (" + $PSVersionTable.PSEdition + ")")
Say-Info ("宿主: " + $PSHOME)
Say-Info ("当前目录: " + (Get-Location).Path)
Say-Info ("线程公寓: " + [System.Threading.Thread]::CurrentThread.ApartmentState)

Write-Host ""
Write-Host "2) 文件是否齐全" -ForegroundColor Cyan
$mustHave = @(
    (Join-Path $repoRoot "run.py"),
    (Join-Path $repoRoot "launcher\Bootstrap.ps1"),
    (Join-Path $repoRoot "src\squareformation\web\server.py"),
    (Join-Path $repoRoot "src\squareformation\web\static\index.html")
)
foreach ($f in $mustHave) {
    if (Test-Path -LiteralPath $f) {
        Say-Ok ("找到 " + $f)
    } else {
        Say-Bad ("缺少文件: " + $f)
    }
}

Write-Host ""
Write-Host "3) 脚本语法" -ForegroundColor Cyan
foreach ($f in @((Join-Path $repoRoot "launcher\Bootstrap.ps1"), $PSCommandPath)) {
    $errors = $null
    $tokens = $null
    $null = [System.Management.Automation.Language.Parser]::ParseFile($f, [ref]$tokens, [ref]$errors)
    if ($errors -and $errors.Count -gt 0) {
        foreach ($e in $errors) {
            Say-Bad ($f + " 第 " + $e.Extent.StartLineNumber + " 行: " + $e.Message)
        }
    } else {
        Say-Ok ("语法通过: " + $f)
    }
}

Write-Host ""
Write-Host "4) Python 解释器" -ForegroundColor Cyan
$cands = @()
if ($PythonExe) { $cands += $PythonExe }
$cands += (Join-Path $repoRoot "runtime\python.exe")
foreach ($n in @("python.exe", "python3.exe", "python", "python3")) {
    $c = Get-Command $n -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($c) { $cands += $c.Source }
}
$seen = @{}
$good = ""
foreach ($c in $cands) {
    if ([string]::IsNullOrWhiteSpace($c)) { continue }
    if ($seen.ContainsKey($c)) { continue }
    $seen[$c] = $true
    if (-not (Test-Path -LiteralPath $c)) {
        Say-Info ("不存在，跳过: " + $c)
        continue
    }
    $ver = ""
    try {
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = $c
        $psi.Arguments = "-c ""import sys;print(sys.version.split()[0])"""
        $psi.RedirectStandardOutput = $true
        $psi.RedirectStandardError = $true
        $psi.UseShellExecute = $false
        $psi.CreateNoWindow = $true
        $proc = [System.Diagnostics.Process]::Start($psi)
        if ($proc.WaitForExit(8000)) {
            $ver = $proc.StandardOutput.ReadToEnd().Trim()
        } else {
            try { $proc.Kill() } catch { }
            Say-Bad ("启动超时（8 秒无响应），多半被安全软件拦了: " + $c)
            continue
        }
    } catch {
        Say-Bad ("起不来: " + $c + " -> " + $_.Exception.Message)
        continue
    }
    if ($ver) {
        Say-Ok ("可用: " + $c + "  (版本 " + $ver + ")")
        if (-not $good) { $good = $c }
    }
}
if (-not $good) {
    Say-Bad "没有可用的 Python。向导里选「便携版」装一个，或用 -PythonExe 指定一个。"
}

if ($NoServer) {
    Write-Host ""
    Write-Host ("体检结束，问题 " + $problems.Count + " 项。")
    exit 0
}

Write-Host ""
Write-Host "5) 网页工作台能不能起来" -ForegroundColor Cyan
$port = 8765
for ($i = 0; $i -lt 40; $i++) {
    try {
        $lis = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Loopback, $port)
        $lis.Start()
        $lis.Stop()
        break
    } catch {
        $port = $port + 1
    }
}
if ($good) {
    $runPy = Join-Path $repoRoot "run.py"
    $psi2 = New-Object System.Diagnostics.ProcessStartInfo
    $psi2.FileName = $good
    $psi2.Arguments = """" + $runPy + """ " + $port
    $psi2.WorkingDirectory = $repoRoot
    $psi2.RedirectStandardOutput = $true
    $psi2.RedirectStandardError = $true
    $psi2.UseShellExecute = $false
    $psi2.CreateNoWindow = $true
    $proc2 = $null
    try {
        $proc2 = [System.Diagnostics.Process]::Start($psi2)
    } catch {
        Say-Bad ("起不来: " + $_.Exception.Message)
    }
    if ($proc2) {
        Start-Sleep -Seconds 3
        if ($proc2.HasExited) {
            $err = $proc2.StandardError.ReadToEnd()
            $outp = $proc2.StandardOutput.ReadToEnd()
            Say-Bad ("工作台进程立刻退出，退出码 " + $proc2.ExitCode)
            if ($err) { Say-Info ("stderr: " + $err.Trim()) }
            if ($outp) { Say-Info ("stdout: " + $outp.Trim()) }
        } else {
            Say-Ok ("工作台进程已启动 (pid " + $proc2.Id + ")，端口 " + $port)
            try {
                $client = New-Object System.Net.Sockets.TcpClient
                $client.Connect("127.0.0.1", $port)
                $client.Close()
                Say-Ok ("端口 " + $port + " 能连上")
                $resp = Invoke-WebRequest -Uri ("http://127.0.0.1:" + $port + "/api/health") -UseBasicParsing -TimeoutSec 8
                Say-Ok ("健康检查通过: " + $resp.Content)
            } catch {
                Say-Bad ("端口 " + $port + " 连不上: " + $_.Exception.Message)
            }
            try { $proc2.Kill() } catch { }
        }
    }
} else {
    Say-Info "没有可用的 Python，跳过这一步"
}

Write-Host ""
Write-Host "6) 最近有没有启动报错" -ForegroundColor Cyan
$startupLog = Join-Path $repoRoot "startup.log"
if (Test-Path -LiteralPath $startupLog) {
    $recent = @(Get-Content -LiteralPath $startupLog -Encoding UTF8 | Select-Object -Last 5)
    foreach ($l in $recent) {
        Say-Bad ("startup.log: " + $l)
    }
} else {
    Say-Info "没有 startup.log —— 说明向导没在启动阶段崩过"
}

# 阶段日志：向导走到了哪一步（卡在哪一步一眼就能看出来）
$wizardLog = Join-Path $repoRoot "wizard.log"
if (Test-Path -LiteralPath $wizardLog) {
    Write-Host "   向导阶段日志（最后 12 行）:" -ForegroundColor Cyan
    $stages = @(Get-Content -LiteralPath $wizardLog -Encoding UTF8 | Select-Object -Last 12)
    foreach ($l in $stages) {
        Write-Host ("     " + $l)
    }
} else {
    Say-Info "没有 wizard.log —— 向导连启动都没开始：多半是双击被安全策略拦了，或者文件还带着「来自互联网」标记"
}

Write-Host ""
Write-Host ("体检结束，问题 " + $problems.Count + " 项。")
if ($problems.Count -gt 0) {
    Write-Host "把上面带 [!!] 的几行发给开发者，就能定位了。" -ForegroundColor Yellow
}
