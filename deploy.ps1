# -*- coding: utf-8 -*-
<#
swarm-dispatch 一键部署
双击 deploy.bat（或 一键部署.bat）即可运行；也可以在 PowerShell 里直接跑：

    .\deploy.ps1              # 检测 → 缺什么装什么 → 询问是否启动
    .\deploy.ps1 -Check       # 只体检，不安装
    .\deploy.ps1 -Yes         # 全程不问，缺什么装什么
    .\deploy.ps1 -NoStart     # 装完不启动
    .\deploy.ps1 -Force       # 重建虚拟环境（依赖重装）
    .\deploy.ps1 -Mirror ""   # 不用国内镜像，走官方 PyPI

脚本只做四件事：补齐 Python、建虚拟环境、装依赖、准备配置文件。
不改动程序源码，不删除任何已有数据。
#>
param(
    [switch]$Check,
    [switch]$Yes,
    [switch]$NoStart,
    [switch]$Force,
    [string]$Mirror = "https://pypi.tuna.tsinghua.edu.cn/simple",
    [string]$PythonVersion = "3.12.10"
)

$ErrorActionPreference = "Stop"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch { }

# ---------- 路径（全部相对脚本所在目录） ----------
$Root    = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvDir = Join-Path $Root "swarms\.venv"
$VenvPy  = Join-Path $VenvDir "Scripts\python.exe"
$Reqs    = Join-Path $Root "swarms\requirements.txt"
$PkgDir  = Join-Path $Root "swarms"
$Entry   = Join-Path $Root "run_swarm.py"
$DataDir = Join-Path (Split-Path -Parent $Root) "swarm_data"
$EnvFile = Join-Path $DataDir ".env"
$EnvTpl  = Join-Path $Root ".env.example"
$MinVer  = [version]"3.11.0"

# ---------- 输出 ----------
function Line { param([string]$c = "=", [int]$n = 62) Write-Host ($c * $n) -ForegroundColor DarkGray }
function Head {
    Write-Host ""
    Write-Host "  swarm-dispatch  ·  一键部署" -ForegroundColor Yellow
    Line "-"
    Write-Host ("  程序目录 : " + $Root) -ForegroundColor Gray
    Write-Host ("  数据目录 : " + $DataDir) -ForegroundColor Gray
    Write-Host ("  虚拟环境 : " + $VenvDir) -ForegroundColor Gray
    Line "-"
}
function Step { param([int]$n, [int]$total, [string]$t) Write-Host ""; Write-Host ("  [{0}/{1}] {2}" -f $n, $total, $t) -ForegroundColor Cyan }
function Ok   { param([string]$t) Write-Host ("         √ " + $t) -ForegroundColor Green }
function Warn { param([string]$t) Write-Host ("         ! " + $t) -ForegroundColor Yellow }
function Bad  { param([string]$t) Write-Host ("         × " + $t) -ForegroundColor Red }
function Note { param([string]$t) Write-Host ("           " + $t) -ForegroundColor DarkGray }

function Pause-Exit {
    param([string]$msg = "", [int]$code = 0)
    if ($msg) { Write-Host ""; Write-Host "  $msg" -ForegroundColor Yellow }
    if (-not $Yes -and -not $Check) {
        Write-Host ""
        Read-Host "  按回车关闭窗口" | Out-Null
    }
    exit $code
}

# ---------- 工具 ----------
function Refresh-Path {
    $m = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $u = [Environment]::GetEnvironmentVariable("Path", "User")
    if ($m) { $env:Path = $m + ";" + $u }
}

function Get-PythonInfo {
    $tries = @(
        @{ Exe = "py";      Args = @("-3") },
        @{ Exe = "python";  Args = @() },
        @{ Exe = "python3"; Args = @() }
    )
    foreach ($t in $tries) {
        try {
            $probe = @($t.Args) + @("-c", "import sys;print('%d.%d.%d'%sys.version_info[:3])")
            $out = & $t.Exe @probe 2>$null
            if ($LASTEXITCODE -eq 0 -and $out) {
                $s = ($out | Select-Object -Last 1).ToString().Trim()
                if ($s -match '^\d+\.\d+\.\d+$') {
                    $v = [version]$s
                    if ($v.Major -eq 3) {
                        return [pscustomobject]@{ Exe = $t.Exe; Args = @($t.Args); Version = $v }
                    }
                }
            }
        } catch { }
    }
    return $null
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

function Invoke-Py { param($PyInfo, [string[]]$PyArgs)
    if (-not $PyInfo) { throw "没有可用的 Python" }
    & $PyInfo.Exe @(@($PyInfo.Args) + $PyArgs)
}

# ---------- 开始 ----------
Head
Write-Host ("  模式 : " + $(if ($Check) { "只体检，不安装" } else { "检测并自动补齐" })) -ForegroundColor Gray
if ($Mirror) { Write-Host ("  镜像 : " + $Mirror) -ForegroundColor Gray }

$sw = [Diagnostics.Stopwatch]::StartNew()
$needStart = $true
$actions = New-Object System.Collections.ArrayList

# ---------- 1. Python ----------
Step 1 5 "检查 Python 运行环境"
$py = Get-PythonInfo
$pyReady = $false
if ($py -and $py.Version -ge $MinVer) {
    $pyReady = $true
    Ok ("已找到 Python " + $py.Version + "  (" + $py.Exe + ")")
} elseif ($py) {
    Warn ("当前 Python " + $py.Version + " 低于要求的 " + $MinVer + "，需要安装新版")
} else {
    Warn "本机没有检测到可用的 Python 3"
}

if (-not $pyReady) {
    if ($Check) {
        Bad "缺少 Python，运行 deploy.bat（不带 -Check）会自动安装"
        $needStart = $false
    } else {
        Note "尝试自动安装 Python $PythonVersion（免管理员权限，装到当前用户目录）"
        $installed = $false

        if (Get-Command winget -ErrorAction SilentlyContinue) {
            Note "方式一：winget 安装"
            try {
                & winget install --id Python.Python.3.12 -e --silent --accept-package-agreements --accept-source-agreements 2>&1 | ForEach-Object { Note $_ }
                Refresh-Path
                $py = Get-PythonInfo
                if ($py -and $py.Version -ge $MinVer) { $installed = $true; Ok ("winget 安装成功，Python " + $py.Version) }
            } catch { Warn ("winget 安装未成功：" + $_.Exception.Message) }
        } else {
            Note "本机没有 winget，改用官方安装包"
        }

        if (-not $installed) {
            $url = "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-amd64.exe"
            $exe = Join-Path $env:TEMP ("python-" + $PythonVersion + "-amd64.exe")
            Note ("下载 " + $url)
            try {
                $progress = $ProgressPreference; $ProgressPreference = "SilentlyContinue"
                Invoke-WebRequest -Uri $url -OutFile $exe -UseBasicParsing -TimeoutSec 600
                $ProgressPreference = $progress
                Note ("下载完成：" + [math]::Round((Get-Item $exe).Length / 1MB, 1) + " MB")
            } catch {
                Bad ("下载失败：" + $_.Exception.Message)
                Pause-Exit "请手动安装 Python 3.11+（勾选 Add python.exe to PATH）后重新双击本脚本。" 1
            }
            Note "静默安装（当前用户，加入 PATH）"
            try {
                $p = Start-Process -FilePath $exe -ArgumentList "/quiet", "InstallAllUsers=0", "PrependPath=1", "Include_pip=1", "Include_launcher=1" -Wait -PassThru
                Note ("安装程序退出码：" + $p.ExitCode)
            } catch {
                Bad ("安装失败：" + $_.Exception.Message)
                Pause-Exit "请手动安装 Python 3.11+ 后重试。" 1
            }
            Refresh-Path
            $py = Get-PythonInfo
            if ($py -and $py.Version -ge $MinVer) { $installed = $true; Ok ("安装完成，Python " + $py.Version) }
        }

        if (-not $installed) {
            Bad "自动安装没成功"
            Pause-Exit "请手动安装 Python 3.11+（安装时勾选 Add python.exe to PATH），然后重新运行本脚本。" 1
        }
        $null = $actions.Add("安装 Python " + $py.Version)
    }
}

# ---------- 2. 虚拟环境 ----------
Step 2 5 "检查虚拟环境"
$venvOk = $false
if (Test-Path $VenvPy) {
    try {
        $vOut = & $VenvPy -c "import sys;print('%d.%d.%d'%sys.version_info[:3])" 2>$null
        if ($LASTEXITCODE -eq 0 -and $vOut) { $venvOk = $true; Ok ("虚拟环境可用，Python " + ($vOut | Select-Object -Last 1).Trim()) }
    } catch { }
    if (-not $venvOk) { Warn "虚拟环境存在但不可用，将重建" }
} else {
    Warn "还没有虚拟环境"
}

if (-not $venvOk) {
    if ($Check) {
        Bad "需要创建虚拟环境（运行 deploy.bat 自动完成）"
        $needStart = $false
    } else {
        if (Test-Path $VenvDir) { Remove-Item -LiteralPath $VenvDir -Recurse -Force }
        New-Item -ItemType Directory -Force -Path (Join-Path $Root "swarms") | Out-Null
        Note ("创建：" + $VenvDir)
        try {
            Invoke-Py $py @("-m", "venv", $VenvDir) | Out-Null
            if (-not (Test-Path $VenvPy)) { throw "venv 创建后找不到 python.exe" }
            Ok "虚拟环境创建完成"
            $null = $actions.Add("创建虚拟环境")
        } catch {
            Bad ("创建失败：" + $_.Exception.Message)
            Pause-Exit "虚拟环境创建失败，可尝试手动执行：python -m venv `"$VenvDir`"" 1
        }
    }
}

# ---------- 3. 依赖 ----------
Step 3 5 "检查 Python 依赖"
$depsOk = $false
if (Test-Path $VenvPy) {
    $probe = @'
import importlib, sys
need = ["loguru", "pydantic", "tenacity", "rich", "psutil", "dotenv", "yaml", "networkx", "httpx", "requests", "litellm", "schedule", "zstandard"]
missing = []
for m in need:
    try:
        importlib.import_module(m)
    except Exception:
        missing.append(m)
print(",".join(missing))
sys.exit(0 if not missing else 3)
'@
    $tmpProbe = Join-Path $env:TEMP "swarm_dep_probe.py"
    [IO.File]::WriteAllText($tmpProbe, $probe, (New-Object System.Text.UTF8Encoding($false)))
    try {
        $miss = (& $VenvPy $tmpProbe 2>$null) | Select-Object -Last 1
        if ($LASTEXITCODE -eq 0) { $depsOk = $true; Ok "关键依赖齐全" }
        else { Warn ("缺少：" + $miss) }
    } catch { Warn "依赖检测未通过" }
    Remove-Item $tmpProbe -ErrorAction SilentlyContinue
} else {
    Warn "虚拟环境还没就绪，跳过依赖检测"
}

if (-not $depsOk -and (Test-Path $VenvPy)) {
    if ($Check) {
        Bad "需要安装依赖（运行 deploy.bat 自动完成）"
        $needStart = $false
    } else {
        if (-not (Test-Path $Reqs)) {
            Bad ("找不到依赖清单：" + $Reqs)
            Pause-Exit "发布包不完整，请重新解压。" 1
        }
        $pipArgsBase = @("-m", "pip", "install", "--disable-pip-version-check", "--no-input")
        $pipArgsMirror = @()
        if ($Mirror) { $pipArgsMirror = @("-i", $Mirror) }

        Note "升级 pip"
        try { & $VenvPy @($pipArgsBase + @("--upgrade", "pip") + $pipArgsMirror) 2>&1 | Select-Object -Last 3 | ForEach-Object { Note $_ } } catch { Warn "pip 升级失败，继续" }

        Note "安装依赖清单（首次约 1–3 分钟，取决于网速）"
        $done = $false
        try {
            & $VenvPy @($pipArgsBase + @("-r", $Reqs) + $pipArgsMirror) 2>&1 | Select-Object -Last 6 | ForEach-Object { Note $_ }
            if ($LASTEXITCODE -eq 0) { $done = $true }
        } catch { }
        if (-not $done) {
            Warn "镜像安装未成功，改用官方 PyPI 重试"
            try {
                & $VenvPy @($pipArgsBase + @("-r", $Reqs)) 2>&1 | Select-Object -Last 6 | ForEach-Object { Note $_ }
                if ($LASTEXITCODE -eq 0) { $done = $true }
            } catch { }
        }
        if (-not $done) {
            Bad "依赖安装失败"
            Pause-Exit "网络可能不稳定。可换个网络后重试，或手动执行：`"$VenvPy`" -m pip install -r `"$Reqs`"" 1
        }

        Note "以可编辑模式安装 swarms 库"
        $done2 = $false
        try {
            & $VenvPy @($pipArgsBase + @("-e", $PkgDir) + $pipArgsMirror) 2>&1 | Select-Object -Last 4 | ForEach-Object { Note $_ }
            if ($LASTEXITCODE -eq 0) { $done2 = $true }
        } catch { }
        if (-not $done2) {
            try {
                & $VenvPy @($pipArgsBase + @("-e", $PkgDir)) 2>&1 | Select-Object -Last 4 | ForEach-Object { Note $_ }
                if ($LASTEXITCODE -eq 0) { $done2 = $true }
            } catch { }
        }
        if (-not $done2) { Bad "swarms 安装失败，稍后可重跑本脚本"; Pause-Exit "" 1 }

        Ok "依赖安装完成"
        $null = $actions.Add("安装依赖")
    }
}

# ---------- 4. 配置文件 ----------
Step 4 5 "检查配置文件与密钥"
if (-not (Test-Path $DataDir)) {
    if ($Check) { Warn ("数据目录还不存在：" + $DataDir) }
    else { New-Item -ItemType Directory -Force -Path $DataDir | Out-Null; Ok ("已创建数据目录：" + $DataDir) }
}
$hasKey = $false
if (Test-Path $EnvFile) { Ok ("配置文件已存在：" + $EnvFile) }
elseif (Test-Path $EnvTpl) {
    if ($Check) { Warn "还没有配置文件（运行 deploy.bat 会自动从 .env.example 生成）" }
    else {
        Copy-Item -LiteralPath $EnvTpl -Destination $EnvFile -Force
        Ok ("已从模板生成：" + $EnvFile)
        $null = $actions.Add("生成配置文件")
    }
} else {
    Warn "包内缺少 .env.example，跳过"
}

if (Test-Path $EnvFile) {
    $hasKey = Test-ApiKeyValid $EnvFile
    if ($hasKey) { Ok "已配置 DEEPSEEK_API_KEY" }
    else {
        Warn "还没填 DEEPSEEK_API_KEY"
        if (-not $Check -and -not $Yes) {
            Write-Host ""
            Write-Host "  粘贴你的 DeepSeek API Key（sk- 开头，回车跳过）：" -ForegroundColor Yellow
            $k = Read-Host "  Key"
            if ($k -and $k.Trim().StartsWith("sk-")) {
                $k = $k.Trim()
                $lines = [IO.File]::ReadAllLines($EnvFile)
                $found = $false
                for ($i = 0; $i -lt $lines.Count; $i++) {
                    if ($lines[$i] -match '^\s*DEEPSEEK_API_KEY\s*=') {
                        $lines[$i] = 'DEEPSEEK_API_KEY="' + $k + '"'
                        $found = $true
                    }
                }
                if (-not $found) { $lines = @($lines) + @('DEEPSEEK_API_KEY="' + $k + '"') }
                [IO.File]::WriteAllLines($EnvFile, $lines, (New-Object System.Text.UTF8Encoding($false)))
                $hasKey = $true
                Ok "密钥已写入配置文件（其余配置保持不变）"
                $null = $actions.Add("写入密钥")
            } else {
                Warn ("跳过，稍后可在资源管理器里编辑：" + $EnvFile)
            }
        }
    }
}

# ---------- 5. 自检 ----------
Step 5 5 "启动前自检"
$selfOk = $true
if (Test-Path $Entry) { Ok "入口脚本存在：run_swarm.py" } else { Bad "缺少 run_swarm.py"; $selfOk = $false }
if (Test-Path $VenvPy) {
    try {
        Push-Location $Root
        $ver = (& $VenvPy -c "import swarm, sys; print('swarm ok')" 2>&1 | Select-Object -Last 1)
        Pop-Location
        if ($ver -match "swarm ok") { Ok "swarm 包可以正常导入" } else { Warn ("导入检查异常：" + $ver) }
    } catch {
        try { Pop-Location } catch { }
        Warn "导入检查未通过，首次启动时可能自动修正"
    }
}
if (Test-Path $EnvFile) {
    $portBusy = $false
    try {
        $c = New-Object Net.Sockets.TcpClient
        $iar = $c.BeginConnect("127.0.0.1", 8848, $null, $null)
        $portBusy = $iar.AsyncWaitHandle.WaitOne(300) -and $c.Connected
        $c.Close()
    } catch { }
    if ($portBusy) { Warn "8848 端口已被占用：控制台可能已在运行，直接打开 http://127.0.0.1:8848 即可" }
    else { Ok "8848 端口空闲" }
}

# ---------- 汇总 ----------
$sw.Stop()
Write-Host ""
Line "="
if ($Check) {
    Write-Host "  本次只体检，没有做任何安装" -ForegroundColor Gray
} elseif ($actions.Count -eq 0) {
    Write-Host "  环境已就绪，无需安装" -ForegroundColor Green
} else {
    Write-Host ("  本次完成 " + $actions.Count + " 项：" + ($actions -join "、")) -ForegroundColor Green
}
Write-Host ("  用时 " + [math]::Round($sw.Elapsed.TotalSeconds, 1) + " 秒") -ForegroundColor Gray
Line "="

if ($Check) {
    if ($selfOk -and $hasKey -and $depsOk -and $venvOk) { Write-Host "  体检结果：可以运行" -ForegroundColor Green }
    else { Write-Host "  体检结果：有项目待补齐，运行 deploy.bat 自动处理" -ForegroundColor Yellow }
    Pause-Exit "" 0
}

if (-not $hasKey) {
    Write-Host ""
    Write-Host "  还差最后一步：把 DEEPSEEK_API_KEY 填进" -ForegroundColor Yellow
    Write-Host ("  " + $EnvFile) -ForegroundColor Yellow
}

if ($NoStart) { Pause-Exit "部署完成，双击 start_swarm.bat 即可启动。" 0 }

$go = $true
if (-not $Yes) {
    Write-Host ""
    $ans = Read-Host "  现在启动蜂群控制台吗？(Y/n)"
    if ($ans -and $ans.Trim().ToLower().StartsWith("n")) { $go = $false }
}
if ($go) {
    $bat = Join-Path $Root "start_swarm.bat"
    if (Test-Path $bat) {
        Write-Host "  正在启动……" -ForegroundColor Cyan
        Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "`"$bat`"" -WorkingDirectory $Root
        Start-Sleep -Seconds 2
        try { Start-Process "http://127.0.0.1:8848" } catch { }
        Write-Host "  已打开启动器与新窗口；控制台地址 http://127.0.0.1:8848" -ForegroundColor Green
    } else {
        Warn "找不到 start_swarm.bat"
    }
}
Pause-Exit "" 0
