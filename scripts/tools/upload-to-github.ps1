#Requires -Version 5.1
<#
.SYNOPSIS
    一键把 square-formation 发到 GitHub。

.DESCRIPTION
    token 的处理：
      * 已经设了 GITHUB_TOKEN / GH_TOKEN 就直接复用，不再问一遍；
      * 否则交互式读取（不回显、不写进任何文件、不进 PowerShell 历史）；
      * 只在**本次子进程**的环境里存在，跑完把用户原有的值还原回去。

    上传前先做一次 token 体检（GET /user）：
      打出账号名和 token 的权限范围（classic token 才有 X-OAuth-Scopes 头），
      权限不够当场就提醒 —— 别等 66 个文件都传完了，最后一步推
      .github/workflows 被拒才发现。

    上传本身由 scripts/tools/upload-to-github.py 完成
    （纯标准库，不需要装 Git，也不需要装 Node）。

.PARAMETER Repo
    仓库名，默认 square-formation

.PARAMETER Public
    建公开库。不加这个开关就是私有库（GitHub 上随时能改）。

.PARAMETER Protect
    给主分支开保护：禁强推、禁删分支、要求线性历史。

.PARAMETER Tag
    附注标签，例如 v0.3.11

.PARAMETER Release
    额外发一个 Release（配合 -Tag 使用）

.PARAMETER Asset
    作为 Release 附件上传的文件，可重复指定

.PARAMETER Root
    仓库根目录。默认找本脚本上两级，找不到就退回 F:\square-formation。

.PARAMETER SkipPreflight
    跳过上传前的 token 体检

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File upload-to-github.ps1 -Public -Protect -Tag v0.3.11 -Release
#>
[CmdletBinding()]
param(
    [string]$Repo = 'square-formation',
    [switch]$Public,
    [switch]$Protect,
    [string]$Tag = '',
    [switch]$Release,
    [string[]]$Asset = @(),
    [string]$Root = '',
    [switch]$SkipPreflight
)

$ErrorActionPreference = 'Stop'

# ---- 找仓库根目录 -------------------------------------------------------
if (-not $Root) {
    if ($PSScriptRoot) {
        try {
            $probe = Join-Path (Join-Path $PSScriptRoot '..') '..'
            $Root = (Resolve-Path -LiteralPath $probe -ErrorAction Stop).Path
        } catch {
            $Root = ''
        }
    }
}
$uploader = ''
if ($Root) {
    $uploader = Join-Path (Join-Path (Join-Path $Root 'scripts') 'tools') 'upload-to-github.py'
}
if (-not $uploader -or -not (Test-Path -LiteralPath $uploader)) {
    $Root = 'F:\square-formation'
    $uploader = Join-Path (Join-Path (Join-Path $Root 'scripts') 'tools') 'upload-to-github.py'
}
if (-not (Test-Path -LiteralPath $uploader)) {
    Write-Host "找不到上传器: $uploader" -ForegroundColor Red
    exit 1
}

# ---- 拿 token: 不回显, 不落盘 ---------------------------------------------
# 已经设好了 GITHUB_TOKEN 就直接用（不用再贴一遍）；
# 没设才交互式问 —— 贴进来的内容不回显、不进历史、不写进任何文件。
$token = $env:GITHUB_TOKEN
$sec = $null
$cred = $null
if ([string]::IsNullOrWhiteSpace($token)) {
    $sec = Read-Host -Prompt '粘贴 GitHub token（输入内容不显示，回车即可）' -AsSecureString
    try {
        $cred = New-Object System.Net.NetworkCredential('', $sec)
        $token = $cred.Password
    } catch {
        Write-Host '读取 token 失败。' -ForegroundColor Red
        exit 2
    }
    if ([string]::IsNullOrWhiteSpace($token)) {
        Write-Host '没有拿到 token，退出。' -ForegroundColor Red
        exit 2
    }
}

# ---- token 体检 -----------------------------------------------------------
# 401 = token 无效/已撤销/复制时带上了空格或换行；
# 403 = 权限不够。权限不够最常见的两种：
#   少了 repo      -> 连私有库都读写不了
#   少了 workflow  -> 前面都传完了，最后推 .github/workflows/ci.yml 被拒
if (-not $SkipPreflight) {
    $apiBase = $env:GITHUB_API_BASE
    if (-not $apiBase) { $apiBase = 'https://api.github.com' }
    Write-Host ''
    Write-Host '体检 token ...'
    try {
        $headers = @{
            'Authorization'        = "Bearer $token"
            'Accept'               = 'application/vnd.github+json'
            'X-GitHub-Api-Version' = '2022-11-28'
            'User-Agent'           = 'squareformation-uploader'
        }
        $resp = Invoke-WebRequest -Uri (($apiBase.TrimEnd('/')) + '/user') `
            -Headers $headers -UseBasicParsing -TimeoutSec 30
        $login = ''
        try { $login = [string](($resp.Content | ConvertFrom-Json).login) } catch { }
        Write-Host ("  账号: " + $login) -ForegroundColor Green
        $scopes = ''
        try { $scopes = [string]$resp.Headers['X-OAuth-Scopes'] } catch { }
        if ($scopes) {
            Write-Host ("  权限: " + $scopes)
            $missing = @()
            if ($scopes -notmatch '(^|,\s*)(repo|public_repo)(\s*,|$)') { $missing += 'repo' }
            if ((Test-Path -LiteralPath (Join-Path $Root '.github\workflows')) -and
                    ($scopes -notmatch '(^|,\s*)workflow(\s*,|$)')) { $missing += 'workflow' }
            if ($missing.Count -gt 0) {
                Write-Host ("  缺少权限: " + ($missing -join ', ') +
                            " —— classic token 要重新生成时勾上，否则这一步会被 GitHub 拒掉。") -ForegroundColor Yellow
            } else {
                Write-Host '  权限够用。' -ForegroundColor Green
            }
        } else {
            Write-Host '  权限: 取不到 X-OAuth-Scopes（细粒度 token 没有这个头，正常）' -ForegroundColor DarkGray
        }
    } catch {
        $code = 0
        try {
            if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode }
        } catch { }
        Write-Host ("  token 不被接受: HTTP {0}" -f $code) -ForegroundColor Red
        if ($code -eq 401) {
            Write-Host '  401 = token 无效 / 已撤销 / 复制时带上了空格或换行。' -ForegroundColor Yellow
        } elseif ($code -eq 403) {
            Write-Host '  403 = token 权限不够，或者网络/区域把它拦了。' -ForegroundColor Yellow
        }
        Write-Host '  先别上传，先把 token 检查清楚。' -ForegroundColor Yellow
        exit 3
    }
}

# ---- 找 python（要真的能跑起来，别挑中 Microsoft Store 那个假的）--------
$py = ''
foreach ($c in @('python', 'py')) {
    $cmd = Get-Command $c -ErrorAction SilentlyContinue
    if (-not $cmd) { continue }
    $cand = $cmd.Source
    if (-not $cand) { continue }
    $ok = $false
    try {
        & $cand -c 'import sys' 2>$null | Out-Null
        $ok = ($LASTEXITCODE -eq 0)
    } catch {
        $ok = $false
    }
    if ($ok) { $py = $cand; break }
}
if (-not $py) { $py = 'E:\Anaconda3\python.exe' }
if (-not (Test-Path -LiteralPath $py)) {
    Write-Host "找不到 python: $py" -ForegroundColor Red
    exit 1
}

$pyArgs = @($uploader, '--repo', $Repo, '--create-repo', '--verify')
if ($Public) { $pyArgs += '--public' }
if ($Protect) { $pyArgs += '--protect' }
if ($Tag) { $pyArgs += @('--tag', $Tag) }
if ($Release) { $pyArgs += '--release' }
foreach ($a in $Asset) { if ($a) { $pyArgs += @('--asset', $a) } }

Write-Host ''
Write-Host '即将执行:'
Write-Host ('  ' + $py + ' ' + ($pyArgs -join ' '))
Write-Host '（token 不会出现在上面的命令里）'
Write-Host ''

# token 只放进本进程环境，子进程继承它；跑完立刻抹掉（原来读进来却没用，白白失败）
$prevToken = $env:GITHUB_TOKEN
$env:GITHUB_TOKEN = $token   # 子进程靠它拿到 token

$rc = 1
try {
    & $py @pyArgs
    $rc = $LASTEXITCODE
    if ($null -eq $rc) { $rc = 1 }
} finally {
    if ($null -eq $prevToken) {
        Remove-Item Env:\GITHUB_TOKEN -ErrorAction SilentlyContinue
    } else {
        $env:GITHUB_TOKEN = $prevToken
    }
    $token = ''
    $sec = $null
    $cred = $null
}

Write-Host ''
if ($rc -eq 0) {
    Write-Host '上传完成。' -ForegroundColor Green
} else {
    Write-Host "上传失败，退出码 $rc" -ForegroundColor Red
    Write-Host '常见原因：'
    Write-Host '  401 -> token 无效 / 已撤销 / 复制时带上了空格或换行'
    Write-Host '  403 -> 权限不够（classic token 要勾 repo；要推 .github/workflows 还要勾 workflow）'
    Write-Host '  404 -> 仓库名或归属不对，或者 token 看不见这个仓库'
    Write-Host '  网络错误 -> api.github.com 不通，先跑 scripts\diagnose\check-github-access.ps1 看看'
}
exit $rc
