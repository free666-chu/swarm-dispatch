# 打包 swarm-dispatch v1.2.1 发布包
# 在仓库根目录执行；需要 swarms 库源码、agent_sdk 框架已在同级目录（缺失则跳过对应部分）
$ErrorActionPreference = 'Stop'
$src = Split-Path -Parent $MyInvocation.MyCommand.Path
$stage = Join-Path $env:TEMP 'swarm-dispatch-v1.2.1-stage'
$dist  = Join-Path $src 'dist'
if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory -Path $stage -Force | Out-Null
if (-not (Test-Path $dist)) { New-Item -ItemType Directory -Path $dist -Force | Out-Null }

$rootFiles = @('.env.example','.gitignore','安装说明.md','蜂群系统说明.md','一键部署.bat','check_before_push.ps1',
  'demo_swarm.py','deploy.bat','deploy.ps1','README.md','README.en.md','README.zh-CN.md','README.zh-TW.md','README.ja.md',
  'run_swarm.py','start_swarm.bat','start_swarm.ps1','start.ps1','test_swarm.py','CHANGELOG.md','LICENSE')
foreach ($f in $rootFiles) {
  $p = Join-Path $src $f
  if (Test-Path $p) { Copy-Item -LiteralPath $p -Destination $stage } else { Write-Host "skip missing $f" }
}

New-Item -ItemType Directory -Path (Join-Path $stage 'swarm') | Out-Null
Copy-Item -Path (Join-Path $src 'swarm\*.py') -Destination (Join-Path $stage 'swarm')

New-Item -ItemType Directory -Path (Join-Path $stage 'ui') | Out-Null
foreach ($f in 'index.html','server.py','start_ui.bat','watch_ui.py') {
  Copy-Item -LiteralPath (Join-Path $src "ui\$f") -Destination (Join-Path $stage 'ui')
}

New-Item -ItemType Directory -Path (Join-Path $stage 'docs') | Out-Null
foreach ($f in 'preview.png','check_after_run.png') {
  Copy-Item -LiteralPath (Join-Path $src "docs\$f") -Destination (Join-Path $stage 'docs')
}

foreach ($d in 'assets') {
  $p = Join-Path $src $d
  if (Test-Path -LiteralPath $p) { Copy-Item -LiteralPath $p -Destination $stage -Recurse -Force } else { Write-Host "skip missing $d" }
}

# ---- agent_sdk 框架：Harness 模式依赖，随本版本一起分发 ----
$asSrc = Join-Path $src 'agent_sdk'
if (Test-Path -LiteralPath $asSrc) {
  Copy-Item -LiteralPath $asSrc -Destination $stage -Recurse -Force
} else {
  Write-Host 'skip missing agent_sdk'
}

# ---- swarms 库源码：只带 python 包 + 配置，不打包 .git / .venv / examples ----
$swSrc = Join-Path $src 'swarms'
if (-not (Test-Path -LiteralPath $swSrc) -and $env:SWARM_SWARMS_SRC) { $swSrc = $env:SWARM_SWARMS_SRC }
if (-not (Test-Path -LiteralPath $swSrc)) { $swSrc = Join-Path (Split-Path -Parent $src) 'swarms' }
if (Test-Path -LiteralPath $swSrc) {
  $swDst = Join-Path $stage 'swarms'
  New-Item -ItemType Directory -Path $swDst | Out-Null
  $swKeep = @('swarms','scripts','images','tests','.github','pyproject.toml','requirements.txt','README.md','README_zh.md',
    'LICENSE','Dockerfile','.gitignore','.dockerignore','.env.example','CITATION.cff','example.py','SKILL.md',
    'AGENTS.md','CLAUDE.md','CODE_OF_CONDUCT.md','CONTRIBUTING.md','RULES.md','SECURITY.md')
  foreach ($item in $swKeep) {
    $p = Join-Path $swSrc $item
    if (-not (Test-Path -LiteralPath $p)) { Write-Host "skip swarms/$item"; continue }
    Copy-Item -LiteralPath $p -Destination $swDst -Recurse -Force
  }
} else {
  Write-Host 'skip swarms (源码目录未找到)'
}

# 清掉不该发布的产物
Get-ChildItem $stage -Recurse -Directory -Filter '__pycache__' -Force | Remove-Item -Recurse -Force
Get-ChildItem $stage -Recurse -Include '*.pyc','*.pyo' -File -Force | Remove-Item -Force
Get-ChildItem $stage -Recurse -Include '*.log','*.pid','_p2.err','_p2.out','_probe.out' -File -Force | Remove-Item -Force

$zip = Join-Path $dist 'swarm-dispatch-v1.2.1.zip'
if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path (Join-Path $stage '*') -DestinationPath $zip -CompressionLevel Optimal
$z = Get-Item $zip
"zip: $($z.FullName)  $([math]::Round($z.Length/1MB,2)) MB"
"files: " + (Get-ChildItem $stage -Recurse -File).Count