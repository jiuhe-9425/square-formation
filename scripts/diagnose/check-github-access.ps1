<#
.SYNOPSIS
    发布到 GitHub 前的连通性诊断。

.DESCRIPTION
    实测 github.com 首页要 20 多秒、api.github.com 只要 1 秒 —— 所以
    「网页打不开」往往不是网络断了，而是前端超时。
    本脚本对每个地址重试 2 遍，避免单次失败就误判。

    判定分三档，看耗时而不是只看失败次数：
      通   -> 响应快（少于 5 秒）
      慢   -> 能通但超过 5 秒；慢和不通一样，都算网络问题
      不通 -> 重试 2 遍都失败

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts/diagnose/check-github-access.ps1
#>

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$SLOW_MS = 5000

$targets = @(
    @{ Name = 'GitHub 首页';        Url = 'https://github.com' },
    @{ Name = 'GitHub 新建仓库页';  Url = 'https://github.com/new' },
    @{ Name = 'GitHub Token 页面';  Url = 'https://github.com/settings/tokens/new' },
    @{ Name = 'GitHub API';         Url = 'https://api.github.com/rate_limit' },
    @{ Name = 'GitHub 状态页';      Url = 'https://www.githubstatus.com/api/v2/status.json' }
)

function Get-Tier {
    param($R)
    if ($null -eq $R -or -not $R.Ok) { return 'down' }
    if ($R.Millis -ge $SLOW_MS) { return 'slow' }
    return 'ok'
}

function Test-Url {
    param([string]$Url)

    # 重试 2 遍：单次失败不能作为判定依据
    for ($i = 1; $i -le 2; $i++) {
        try {
            $sw = [System.Diagnostics.Stopwatch]::StartNew()
            $resp = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 25
            $sw.Stop()
            return [pscustomobject]@{
                Ok      = $true
                Status  = [int]$resp.StatusCode
                Millis  = [int]$sw.ElapsedMilliseconds
                Attempt = $i
            }
        }
        catch {
            if ($i -eq 2) {
                $msg = $_.Exception.Message
                if ($msg.Length -gt 80) { $msg = $msg.Substring(0, 80) }
                return [pscustomobject]@{
                    Ok      = $false
                    Status  = 0
                    Millis  = 0
                    Attempt = $i
                    Error   = $msg
                }
            }
        }
    }
}

Write-Host ''
Write-Host 'GitHub 连通性诊断' -ForegroundColor Cyan
Write-Host ('（每个地址最多试 2 遍；超过 {0} 毫秒算「慢」，慢和不通一样都是网络问题）' -f $SLOW_MS) -ForegroundColor DarkGray
Write-Host ''

$results = @{}
foreach ($t in $targets) {
    $r = Test-Url -Url $t.Url
    $results[$t.Name] = $r
    $tier = Get-Tier -R $r
    if ($tier -eq 'ok') {
        Write-Host ('  [OK]   {0,-22} {1} ms (第 {2} 次)' -f $t.Name, $r.Millis, $r.Attempt) -ForegroundColor Green
    }
    elseif ($tier -eq 'slow') {
        Write-Host ('  [SLOW] {0,-22} {1} ms (第 {2} 次)  <- 慢，也算网络问题' -f $t.Name, $r.Millis, $r.Attempt) -ForegroundColor Yellow
    }
    else {
        Write-Host ('  [FAIL] {0,-22} {1}' -f $t.Name, $r.Error) -ForegroundColor Red
    }
}

Write-Host ''
$status = $results['GitHub 状态页']

Write-Host '判定：' -ForegroundColor Cyan
if ($status.Ok) {
    try {
        $j = Invoke-RestMethod -Uri 'https://www.githubstatus.com/api/v2/status.json' -TimeoutSec 20
        $indicator = $j.status.indicator
        Write-Host ('  GitHub 官方状态: ' + $indicator)
        if ($indicator -ne 'none') {
            Write-Host '  -> 是 GitHub 自己挂了，等一会儿再试。' -ForegroundColor Yellow
        }
    }
    catch {
        Write-Host '  GitHub 官方状态: 读取失败' -ForegroundColor DarkGray
    }
}

$webTier = Get-Tier -R $results['GitHub 首页']
$apiTier = Get-Tier -R $results['GitHub API']
$webUp  = ($webTier -eq 'ok' -or $webTier -eq 'slow')
$apiUp  = ($apiTier -eq 'ok' -or $apiTier -eq 'slow')

if ($webUp -and $apiUp) {
    if ($webTier -eq 'ok' -and $apiTier -eq 'ok') {
        Write-Host '  网页通 + API 通 -> 不是网络问题。建议直接用 API 路线：' -ForegroundColor Green
    }
    else {
        Write-Host ('  能通，但很慢（网页 ' + $webTier + ' / API ' + $apiTier + '）-> 这也是网络问题。') -ForegroundColor Yellow
        Write-Host '  表现就是「Something went wrong!」这类通用错误页：网页前端超过 5 秒就超时。' -ForegroundColor Yellow
        Write-Host '  API 路线仍然可用，只是要多等一会儿：' -ForegroundColor Yellow
    }
    Write-Host '    node scripts/tools/upload-to-github.mjs --repo <名字> --create-repo --verify'
}
elseif ($apiUp) {
    Write-Host '  网页不通 + API 通 -> 网页被拦或前端超时；脚本路线仍然可用。' -ForegroundColor Yellow
    Write-Host '    直接用 API 路线上传：'
    Write-Host '    node scripts/tools/upload-to-github.mjs --repo <名字> --create-repo --verify'
}
elseif ($webUp) {
    Write-Host '  网页通 + API 不通 -> 只能走网页拖拽：' -ForegroundColor Yellow
    Write-Host '    进到仓库页面，点 Add file -> Upload files，把文件拖进去。'
    Write-Host '    注意：嵌套目录可能整个丢失，隐藏文件（.gitignore/.gitattributes）要先按 Ctrl+H。' -ForegroundColor DarkGray
}
else {
    Write-Host '  两边都不通 -> 网络层问题，先解决网络（换网络 / 换 DNS）。' -ForegroundColor Red
}

Write-Host ''
Write-Host 'Token 只从环境变量读，不要写进文件：' -ForegroundColor DarkGray
Write-Host '  $env:GITHUB_TOKEN = "ghp_xxx"'
Write-Host ''
