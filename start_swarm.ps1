# -*- coding: utf-8 -*-
<#
蜂群系统一键启动器
双击 start_swarm.bat 即可；也可以在 PowerShell 里直接跑：

    .\start_swarm.ps1                 # 打开菜单
    .\start_swarm.ps1 -Action run     # 直接跑默认需求
    .\start_swarm.ps1 -Action resume  # 断点续跑
    .\start_swarm.ps1 -Action show    # 查看上次产出
    .\start_swarm.ps1 -Action clean   # 清理上次运行
#>
param(
    [ValidateSet('menu', 'run', 'resume', 'show', 'clean', 'edit')]
    [string]$Action = 'menu',
    [string]$Goal = "",
    [switch]$NoPause,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

# ---------- 基础路径 ----------
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path   # 脚本所在目录，解压到哪都能跑
$Py = Join-Path $Root "swarms\.venv\Scripts\python.exe"
$Entry = Join-Path $Root "run_swarm.py"
# 运行数据与密钥都在程序目录之外（上传 GitHub 不会带走）
$DataDir = Join-Path (Split-Path -Parent $Root) "swarm_data"
$RunDir = Join-Path $DataDir "swarm_run"
$EnvFile = Join-Path $DataDir ".env"
if (-not (Test-Path $EnvFile)) { $EnvFile = Join-Path $Root "swarms\.env" }
$DocFile = Join-Path $Root "蜂群系统说明.md"

# 让中文正常显示（cmd 里也生效）
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }

function Pause-Any {
    if (-not $NoPause) {
        Write-Host ""
        Read-Host "按回车继续" | Out-Null
    }
}

function Test-ApiKeyValid {
    # 模板里的占位（如 sk-你自己的key、sk-...）不算有效密钥
    param([string]$File)
    if (-not (Test-Path $File)) { return $false }
    $hits = Select-String -Path $File -Pattern '^\s*DEEPSEEK_API_KEY\s*=\s*"?([^"#\r\n]*)'
    foreach ($h in $hits) {
        $v = $h.Matches[0].Groups[1].Value.Trim()
        if ($v.Length -ge 20 -and $v.StartsWith("sk-") -and $v -notmatch '[\u4e00-\u9fa5]' -and $v -notmatch '(?i)your|xxx|placeholder|example|changeme|key') { return $true }
    }
    return $false
}

function Test-Prereq {
    $ok = $true
    if (-not (Test-Path $Py)) {
        Write-Host "[X] 找不到虚拟环境解释器：$Py" -ForegroundColor Red
        Write-Host "    请先确认 swarms\.venv 存在" -ForegroundColor Yellow
        $ok = $false
    }
    if (-not (Test-Path $Entry)) {
        Write-Host "[X] 找不到入口脚本：$Entry" -ForegroundColor Red
        $ok = $false
    }
    $hasKey = Test-ApiKeyValid $EnvFile
    if (-not $hasKey) {
        Write-Host "[!] .env 里没读到有效的 DEEPSEEK_API_KEY" -ForegroundColor Yellow
        Write-Host "    打开 $EnvFile 填一行：DEEPSEEK_API_KEY=`"sk-...`"" -ForegroundColor Yellow
        $ok = $false
    }
    return $ok
}

function Clear-Screen {
    # 在没有真实控制台的宿主里（例如被别的程序调用）清屏会抛异常，直接跳过
    try {
        $null = $Host.UI.RawUI.WindowSize
        Clear-Host
    } catch {
        try { [Console]::Clear() } catch { }
    }
}

function Get-DisplayWidth {
    param([string]$s)
    $w = 0
    foreach ($ch in $s.ToCharArray()) {
        $c = [int]$ch
        if (($c -ge 0x1100 -and $c -le 0x115F) -or ($c -ge 0x2E80 -and $c -le 0xA4CF) -or
            ($c -ge 0xAC00 -and $c -le 0xD7A3) -or ($c -ge 0xF900 -and $c -le 0xFAFF) -or
            ($c -ge 0xFE30 -and $c -le 0xFE6F) -or ($c -ge 0xFF00 -and $c -le 0xFF60) -or
            ($c -ge 0xFFE0 -and $c -le 0xFFE6)) { $w += 2 } else { $w += 1 }
    }
    return $w
}

function Pad-Display {
    param([string]$s, [int]$width)
    $w = Get-DisplayWidth $s
    if ($w -ge $width) { return $s }
    return $s + (' ' * ($width - $w))
}

function Write-InfoRow {
    param([string]$Label, [string]$Value, [string]$Color = "Gray")
    Write-Host ("  " + (Pad-Display $Label 10)) -NoNewline -ForegroundColor DarkGray
    Write-Host $Value -ForegroundColor $Color
}

function Get-SwarmInfo {
    $model = "deepseek-flash"
    if (Test-Path $EnvFile) {
        $m = Select-String -Path $EnvFile -Pattern '^\s*SWARM_MODEL\s*=\s*"?([^"\r\n]+)"?' -ErrorAction SilentlyContinue |
             Select-Object -First 1
        if ($m) { $model = $m.Matches[0].Groups[1].Value.Trim() }
    }
    if ($env:SWARM_MODEL) { $model = $env:SWARM_MODEL }
    $model = $model -replace '^deepseek/', ''

    $conc = 3
    if ($env:SWARM_CONCURRENCY) { $conc = $env:SWARM_CONCURRENCY }

    $browser = "默认浏览器"
    $edge = "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
    if (Test-Path $edge) { $browser = "Microsoft Edge" }

    $hasKey = Test-ApiKeyValid $EnvFile

    $state = "空闲"
    $lockFile = Join-Path $RunDir "run.pid"
    if (Test-Path $lockFile) {
        try {
            $lock = Get-Content $lockFile -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($lock.pid -and (Get-Process -Id $lock.pid -ErrorAction SilentlyContinue)) {
                $state = "运行中（PID $($lock.pid)）"
            }
        } catch { }
    }

    $lastGoal = ""
    $goalFile = Join-Path $RunDir "last_goal.txt"
    if (Test-Path $goalFile) {
        $lastGoal = (Get-Content $goalFile -Raw -Encoding UTF8).Trim()
    }

    return [pscustomobject]@{
        Model    = $model
        Concurrency = $conc
        Browser  = $browser
        HasKey   = $hasKey
        State    = $state
        LastGoal = $lastGoal
    }
}

function Show-Header {
    Clear-Screen
    $info = Get-SwarmInfo

    $title = "蜂群多智能体协作系统   ·   Swarm Agent   v1.0"
    $inner = (Get-DisplayWidth $title) + 4
    $line = "─" * $inner

    Write-Host ""
    Write-Host ("  ┌" + $line + "┐") -ForegroundColor DarkGray
    Write-Host ("  │  " + $title + "  │") -ForegroundColor White
    Write-Host ("  └" + $line + "┘") -ForegroundColor DarkGray

    $keyText = if ($info.HasKey) { "（已配置 Key）" } else { "（未配置 Key）" }
    $keyColor = if ($info.HasKey) { "Gray" } else { "Yellow" }
    Write-InfoRow "控制台" "http://127.0.0.1:8848" "Gray"
    Write-InfoRow "模型" ("deepseek / " + $info.Model + $keyText) $keyColor
    Write-InfoRow "浏览器" $info.Browser "Gray"
    Write-InfoRow "数据目录" $RunDir "Gray"
    Write-InfoRow "并发上限" $info.Concurrency "Gray"
    Write-InfoRow "运行状态" $info.State $(if ($info.State -eq "空闲") { "Gray" } else { "Green" })
    if ($info.LastGoal) {
        $g = $info.LastGoal
        if ((Get-DisplayWidth $g) -gt 52) { $g = $g.Substring(0, [Math]::Min(24, $g.Length)) + "…" }
        Write-InfoRow "最近需求" $g "DarkGray"
    }
    Write-Host ""
}

function Invoke-Swarm {
    param([string[]]$SwarmArgs, [string]$Label)

    if (-not (Test-Prereq)) {
        Pause-Any
        return
    }

    $cmdLine = "python run_swarm.py " + ($SwarmArgs -join " ")
    Write-Host ""
    Write-Host "  ▶ $Label" -ForegroundColor Green
    Write-Host "    $cmdLine" -ForegroundColor DarkGray
    Write-Host "    预计 4-5 分钟，中途 Ctrl+C 可中断（之后可选「断点续跑」）" -ForegroundColor DarkGray
    Write-Host ""

    if ($DryRun) {
        Write-Host "  [DryRun] 仅演示，不真正执行" -ForegroundColor Yellow
        Pause-Any
        return
    }

    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    Push-Location $Root
    try {
        & $Py $Entry @SwarmArgs
        $code = $LASTEXITCODE
    } finally {
        Pop-Location
    }
    $sw.Stop()

    Write-Host ""
    if ($code -eq 0) {
        Write-Host ("  ✅ 跑完了，用时 {0:N0} 秒" -f $sw.Elapsed.TotalSeconds) -ForegroundColor Green
        Show-LastSummary
    } else {
        Write-Host "  ❌ 退出码 $code，看看上面的报错" -ForegroundColor Red
        Write-Host "     事件日志：$RunDir\events.jsonl" -ForegroundColor DarkGray
    }
    Pause-Any
}

function Show-LastSummary {
    $stateFile = Join-Path $RunDir "state.json"
    if (-not (Test-Path $stateFile)) { return }
    try {
        $state = Get-Content $stateFile -Raw -Encoding UTF8 | ConvertFrom-Json
        $tasks = $state.tasks
        $done = @($tasks | Where-Object { $_.status -eq 'done' }).Count
        $failed = @($tasks | Where-Object { $_.status -eq 'failed' }).Count
        $blocked = @($tasks | Where-Object { $_.status -eq 'blocked' }).Count
        Write-Host ""
        Write-Host ("  任务：共 {0} | 完成 {1} | 失败 {2} | 阻塞 {3}" -f $tasks.Count, $done, $failed, $blocked)
        $pub = Get-ChildItem (Join-Path $RunDir "published") -Filter "最终方案_*.md" -ErrorAction SilentlyContinue |
                Sort-Object LastWriteTime | Select-Object -Last 1
        if ($pub) {
            Write-Host ("  交付：{0}  ({1:N1} KB)" -f $pub.Name, ($pub.Length / 1KB)) -ForegroundColor Green
        }
    } catch { }
}

function Show-Outputs {
    Show-Header
    Write-Host "  —— 上次运行的产出 ——" -ForegroundColor Cyan
    Write-Host ""
    if (-not (Test-Path $RunDir)) {
        Write-Host "  还没有运行记录。" -ForegroundColor Yellow
        Pause-Any
        return
    }

    $pubDir = Join-Path $RunDir "published"
    $sbDir = Join-Path $RunDir "sandbox"
    Write-Host "  【正式交付】$pubDir"
    if (Test-Path $pubDir) {
        Get-ChildItem $pubDir -Filter *.md | ForEach-Object {
            Write-Host ("    {0,-32}{1,8:N1} KB" -f $_.Name, ($_.Length / 1KB))
        }
    }
    Write-Host ""
    Write-Host "  【各 Agent 草稿】$sbDir"
    if (Test-Path $sbDir) {
        Get-ChildItem $sbDir -Recurse -Filter *.md | ForEach-Object {
            $rel = $_.FullName.Replace($sbDir + "\", "")
            Write-Host ("    {0,-44}{1,8:N1} KB" -f $rel, ($_.Length / 1KB))
        }
    }
    Write-Host ""
    Show-LastSummary
    Write-Host ""
    Write-Host "  提示：想直接看交付文档，选菜单里的 4。" -ForegroundColor DarkGray
    Pause-Any
}

function Open-LastDeliverable {
    $pub = Get-ChildItem (Join-Path $RunDir "published") -Filter "最终方案_*.md" -ErrorAction SilentlyContinue |
            Sort-Object LastWriteTime | Select-Object -Last 1
    if (-not $pub) {
        Write-Host "  还没有交付文档，先跑一轮（菜单 1）。" -ForegroundColor Yellow
        Pause-Any
        return
    }
    Write-Host "  正在打开：$($pub.FullName)" -ForegroundColor Green
    Start-Process notepad.exe -ArgumentList "`"$($pub.FullName)`""
    Start-Sleep -Seconds 1
}

function Clear-Run {
    Write-Host ""
    $lockFile = Join-Path $RunDir "run.pid"
    if (Test-Path $lockFile) {
        try {
            $lock = Get-Content $lockFile -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($lock.pid -and (Get-Process -Id $lock.pid -ErrorAction SilentlyContinue)) {
                Write-Host "  任务正在运行（PID $($lock.pid)），先中断再清理。" -ForegroundColor Red
                Pause-Any
                return
            }
        } catch { }
    }
    Write-Host "  将删除以下内容（不可恢复）：" -ForegroundColor Yellow
    Write-Host "    - state.json / events.jsonl"
    Write-Host "    - sandbox\ 下所有草稿"
    Write-Host "    - published\ 下所有交付文档"
    Write-Host ""
    $ans = Read-Host "  确认清理？输入 y 继续，其它任意键取消"
    if ($ans -ne 'y') {
        Write-Host "  已取消。" -ForegroundColor DarkGray
        Pause-Any
        return
    }
    if (Test-Path $RunDir) {
        Remove-Item (Join-Path $RunDir "state.json") -Force -ErrorAction SilentlyContinue
        Remove-Item (Join-Path $RunDir "events.jsonl") -Force -ErrorAction SilentlyContinue
        foreach ($d in @("sandbox", "published")) {
            $p = Join-Path $RunDir $d
            if (Test-Path $p) { Remove-Item $p -Recurse -Force -ErrorAction SilentlyContinue }
            New-Item -ItemType Directory -Force -Path $p | Out-Null
        }
        Write-Host "  已清理干净。" -ForegroundColor Green
    } else {
        Write-Host "  本来就没有运行记录。" -ForegroundColor DarkGray
    }
    Pause-Any
}

function Show-Menu {
    while ($true) {
        Show-Header
        Write-Host "  [1] 跑一轮（默认需求：课程表自动化助手）"
        Write-Host "  [2] 跑一轮（自定义需求）"
        Write-Host "  [3] 断点续跑（接上次中断的进度）"
        Write-Host "  [4] 打开上次的交付文档"
        Write-Host "  [5] 查看全部产出清单"
        Write-Host "  [6] 打开架构说明"
        Write-Host "  [7] 清理上次运行"
        Write-Host "  [8] 打开网页控制台（推荐，浏览器里操作）"
        Write-Host "  [0] 退出"
        Write-Host ""
        $choice = Read-Host "  请输入序号"

        switch ($choice) {
            '1' { Invoke-Swarm -SwarmArgs @() -Label "跑默认需求" }
            '2' {
                Write-Host ""
                $g = Read-Host "  输入你的需求（回车用默认）"
                if ([string]::IsNullOrWhiteSpace($g)) {
                    Invoke-Swarm -SwarmArgs @() -Label "跑默认需求"
                } else {
                    Invoke-Swarm -SwarmArgs @("--goal", $g) -Label "跑自定义需求"
                }
            }
            '3' { Invoke-Swarm -SwarmArgs @("--resume") -Label "断点续跑" }
            '4' { Open-LastDeliverable }
            '5' { Show-Outputs }
            '6' {
                if (Test-Path $DocFile) {
                    Start-Process notepad.exe -ArgumentList "`"$DocFile`""
                } else {
                    Write-Host "  找不到 $DocFile" -ForegroundColor Red
                }
                Start-Sleep -Seconds 1
            }
            '7' { Clear-Run }
            '8' {
                $uiBat = Join-Path $Root "ui\start_ui.bat"
                if (Test-Path $uiBat) {
                    Write-Host "  正在启动网页控制台并打开浏览器…" -ForegroundColor Green
                    Start-Process -FilePath $uiBat
                    Start-Sleep -Seconds 2
                    Write-Host "  地址：http://127.0.0.1:8848" -ForegroundColor Cyan
                    Write-Host "  关掉新弹出的黑色窗口即停止服务。" -ForegroundColor DarkGray
                } else {
                    Write-Host "  找不到 $uiBat" -ForegroundColor Red
                }
                Pause-Any
            }
            '0' { Write-Host ""; Write-Host "  再见。" -ForegroundColor Cyan; return }
            default {
                Write-Host "  没有这个序号，重新选。" -ForegroundColor Yellow
                Start-Sleep -Seconds 1
            }
        }
    }
}

# ---------- 非菜单模式 ----------
switch ($Action) {
    'run'    { Invoke-Swarm -SwarmArgs @() -Label "跑默认需求" }
    'resume' { Invoke-Swarm -SwarmArgs @("--resume") -Label "断点续跑" }
    'show'   { Show-Outputs }
    'clean'  { Clear-Run }
    'edit'   {
        if (Test-Path $EnvFile) { Start-Process notepad.exe -ArgumentList "`"$EnvFile`"" }
        else { Write-Host "找不到 $EnvFile" -ForegroundColor Red }
    }
    default  { Show-Menu }
}
