# ============================================================
#  上传 GitHub 前自查：确认程序目录里没有密钥、没有数据
#  用法：右键「使用 PowerShell 运行」，或在程序目录执行
#        powershell -ExecutionPolicy Bypass -File .\check_before_push.ps1
# ============================================================
$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$bad = @('\.venv\', '\venv\', '\__pycache__\', '\.git\', '\models\', '\llama.cpp\', '\node_modules\')
$fail = 0

function Line($t) { Write-Host $t }

Line "============================================================"
Line " 蜂群系统 · 上传前自查"
Line (" 目录：" + $root)
Line (" 时间：" + (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'))
Line "============================================================"

# 1) 明文 API Key
Line ""
Line "[1/4] 扫描明文 API Key（sk-…）"
$files = Get-ChildItem $root -Recurse -File -ErrorAction SilentlyContinue | Where-Object {
    $p = $_.FullName
    -not ($bad | Where-Object { $p.Contains($_) })
}
$hits = $files | Select-String -Pattern 'sk-[A-Za-z0-9]{16,}' -Encoding UTF8 -ErrorAction SilentlyContinue
if (-not $hits) {
    Line ("      通过：扫描 " + $files.Count + " 个文件，没有明文 Key")
} else {
    $fail++
    foreach ($h in $hits) {
        $m = [regex]::Match($h.Line, 'sk-[A-Za-z0-9]{16,}')
        $v = $m.Value
        $masked = if ($v.Length -gt 12) { $v.Substring(0, 6) + '…' + $v.Substring($v.Length - 4) } else { $v.Substring(0, 3) + '…' }
        Line ("      发现 Key：" + $h.Path + ":" + $h.LineNumber + "  " + $masked)
    }
    Line "      处理：把这一行删掉，密钥只放在 <程序目录同级>\swarm_data\.env"
}

# 2) 程序目录里不应有 .env
Line ""
Line "[2/4] 检查程序目录内是否有 .env"
$envs = Get-ChildItem $root -Recurse -Force -Filter ".env" -ErrorAction SilentlyContinue |
    Where-Object { -not $_.FullName.Contains('venv') }
if ($envs) {
    $fail++
    $envs | ForEach-Object { Line ("      发现：" + $_.FullName) }
    Line "      处理：把 .env 移到 <程序目录同级>\swarm_data\.env（程序会优先读那里）"
} else {
    Line "      通过：程序目录内没有 .env"
}

# 3) 运行数据不应在程序目录里
Line ""
Line "[3/4] 检查运行数据是否混进程序目录"
$junk = @()
foreach ($n in @('agent_workspace', 'swarm_data', 'sessions', 'swarm_run')) {
    $p = Join-Path $root $n
    if (Test-Path $p) {
        $cnt = (Get-ChildItem $p -Recurse -File -ErrorAction SilentlyContinue | Measure-Object).Count
        if ($cnt -gt 0) { $junk += "$n（$cnt 个文件）" }
    }
}
$stray = Get-ChildItem $root -Recurse -File -Filter "state.json" -ErrorAction SilentlyContinue |
    Where-Object { -not $_.FullName.Contains('venv') }
if ($stray) { $junk += ("state.json：" + (($stray | ForEach-Object { $_.FullName }) -join '; ')) }
if ($junk.Count -eq 0) {
    Line "      通过：程序目录里没有会话/任务数据"
} else {
    $fail++
    $junk | ForEach-Object { Line ("      发现：" + $_) }
}

# 4) git 会实际提交哪些文件
Line ""
Line "[4/4] 检查 git 实际会提交的文件"
if (Test-Path (Join-Path $root '.git')) {
    $staged = & git -C $root ls-files 2>$null
    $untracked = & git -C $root ls-files --others --exclude-standard 2>$null
    $all = @($staged) + @($untracked) | Where-Object { $_ }
    Line ("      待提交文件数：" + $all.Count)
    $risk = $all | Where-Object { $_ -match '(^|/)\.env($|\.)|swarm_data|sessions/|state\.json$' -and $_ -notmatch '\.env\.example$' }
    if ($risk) {
        $fail++
        $risk | ForEach-Object { Line ("      风险文件：" + $_) }
        Line "      处理：git rm --cached <文件>，并确认 .gitignore 已包含它们"
    } else {
        Line "      通过：.gitignore 已挡住密钥与数据"
    }
} else {
    Line "      还不是 git 仓库，跳过（git init 之后再跑一次本脚本）"
}

# 结论
Line ""
Line "============================================================"
if ($fail -eq 0) {
    Line " 结论：可以上传 ✅"
} else {
    Line (" 结论：有 " + $fail + " 项需要处理 ❌（按上面提示改完再跑一次）")
}
Line " 别人 clone 后要自己填 Key：复制 .env.example 为 .env 并填入自己的 sk-…"
Line "============================================================"
