# start.ps1
# 一键进入 swarms 开发环境：激活虚拟环境 + 设置项目目录
# 用法（PowerShell 里，注意前面有个点，表示在当前窗口生效）：
#   . .\start.ps1
# 若提示"禁止运行脚本"，先执行：Set-ExecutionPolicy -Scope CurrentUser RemoteSigned

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$venv = Join-Path $Root "swarms\.venv"
$env:VIRTUAL_ENV = $venv
$env:PATH = "$venv\Scripts;$env:PATH"

# 清掉 PowerShell 对 python 的命令缓存，避免指向别的解释器
Remove-Item Alias:python -ErrorAction SilentlyContinue
$env:PATHEXT = $env:PATHEXT

Set-Location (Join-Path $Root "swarms")

$py = Join-Path $venv "Scripts\python.exe"
Write-Host ""
Write-Host "  Swarms 开发环境已激活" -ForegroundColor Green
Write-Host ("  Python : " + (& $py -V 2>&1))
Write-Host ("  包版本 : swarms " + (& $py -c "import swarms;print(swarms.__version__)" 2>&1))
Write-Host ("  解释器 : " + $py)
Write-Host ("  源码   : " + (Join-Path $Root "swarms"))
Write-Host ("  自检   : .\start.ps1 后运行  python " + (Join-Path $Root "test_swarm.py"))
Write-Host "  CLI    : swarms --help    /    swarms setup-check"
Write-Host ""
