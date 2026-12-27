# 打包 swarm-dispatch v1.2.0 发布包
$ErrorActionPreference = 'Stop'
$src = Split-Path -Parent $MyInvocation.MyCommand.Path
$stage = Join-Path $env:TEMP 'swarm-v120-stage'
$dist  = Join-Path $src 'dist'
if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory -Path $stage -Force | Out-Null
if (-not (Test-Path $dist)) { New-Item -ItemType Directory -Path $dist -Force | Out-Null }

$rootFiles = @('.env.example','.gitignore','安装说明.md','蜂群系统说明.md','一键部署.bat','check_before_push.ps1',
  'demo_swarm.py','deploy.bat','deploy.ps1','README.md','run_swarm.py',
  'start_swarm.bat','start_swarm.ps1','start.ps1','test_swarm.py','CHANGELOG.md')
foreach ($f in $rootFiles) {
  $p = Join-Path $src $f
  if (Test-Path $p) { Copy-Item $p -Destination $stage } else { Write-Host "skip missing $f" }
}

New-Item -ItemType Directory -Path (Join-Path $stage 'swarm') | Out-Null
Copy-Item (Join-Path $src 'swarm\*.py') -Destination (Join-Path $stage 'swarm')

New-Item -ItemType Directory -Path (Join-Path $stage 'ui') | Out-Null
foreach ($f in 'index.html','server.py','start_ui.bat','watch_ui.py') {
  Copy-Item (Join-Path $src "ui\$f") -Destination (Join-Path $stage 'ui')
}

New-Item -ItemType Directory -Path (Join-Path $stage 'docs') | Out-Null
foreach ($f in 'preview.png','check_after_run.png') {
  Copy-Item (Join-Path $src "docs\$f") -Destination (Join-Path $stage 'docs')
}

# ---- swarms 库源码：只带 python 包 + 配置，不打包 .git / .venv / examples ----
$swDst = Join-Path $stage 'swarms'
New-Item -ItemType Directory -Path $swDst | Out-Null
$swKeep = @('swarms','scripts','images','tests','.github','pyproject.toml','requirements.txt','README.md','README_zh.md',
  'LICENSE','Dockerfile','.gitignore','.dockerignore','.env.example','CITATION.cff','example.py','SKILL.md',
  'AGENTS.md','CLAUDE.md','CODE_OF_CONDUCT.md','CONTRIBUTING.md','RULES.md','SECURITY.md')
foreach ($item in $swKeep) {
  $p = Join-Path $src "swarms\$item"
  if (-not (Test-Path $p)) { Write-Host "skip swarms/$item"; continue }
  Copy-Item $p -Destination $swDst -Recurse -Force
}

# 清掉不该发布的产物
Get-ChildItem $stage -Recurse -Directory -Filter '__pycache__' -Force | Remove-Item -Recurse -Force
Get-ChildItem $stage -Recurse -Include '*.pyc','*.pyo' -File -Force | Remove-Item -Force
Get-ChildItem $stage -Recurse -Include '*.log','*.pid','_p2.err','_p2.out','_probe.out' -File -Force | Remove-Item -Force

$zip = Join-Path $dist 'swarm-dispatch-v1.2.0.zip'
if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path (Join-Path $stage '*') -DestinationPath $zip -CompressionLevel Optimal
$z = Get-Item $zip
"zip: $($z.FullName)  $([math]::Round($z.Length/1MB,2)) MB"
"files: " + (Get-ChildItem $stage -Recurse -File).Count
