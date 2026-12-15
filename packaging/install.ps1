<#
.SYNOPSIS
  mpv-Emo 交互式安装器（Windows）
.DESCRIPTION
  在解包出的 mpv-emo-config-<版本>/ 目录里运行（右键 -> 使用 PowerShell 运行，或：
  powershell -ExecutionPolicy Bypass -File install.bat）
  行为：复制配置到目标目录（默认 %APPDATA%\mpv 或 portable_config，已存在的文件
  先备份），再跑 deploy.py 检测并按需重建 online-media venv。
#>
param(
    [string]$Dir = "",
    [switch]$Check,
    [switch]$SkipVenv,
    [switch]$All,          # 全部默认项直装，不询问
    [switch]$SkipAssociate, # 跳过文件关联注册
    [switch]$HelpSelftest  # 仅做 syntax/环境校验（CI 用），不做任何安装动作
)

$ErrorActionPreference = "Stop"

# --help-selftest / -HelpSelftest: 仅做语法/环境校验后退出（CI 用）
if ($HelpSelftest -or ($args -contains "--help-selftest")) {
    Write-Output "install.ps1 syntax OK; PSVersion=$($PSVersionTable.PSVersion)"
    exit 0
}

$Src = Split-Path -Parent $MyInvocation.MyCommand.Path
$System = "Windows"

function Show-Hr { Write-Host ("-" * 60) }

# ---- 目标目录：portable_config 优先（mpv 便携模式），否则 %APPDATA%\mpv ----
if (-not $Dir) {
    $portable = Join-Path (Split-Path -Parent $Src) "portable_config"
    if (Test-Path $portable) { $Dir = $portable } else { $Dir = Join-Path $env:APPDATA "mpv" }
    if (-not $All) {
        Show-Hr
        Write-Host "mpv-Emo 安装器（$System）"
        Write-Host "源目录: $Src"
        Write-Host "默认安装到: $Dir"
        Show-Hr
        $answer = Read-Host "安装目录回车确认，或输入其它路径"
        if ($answer) { $Dir = $answer }
    }
}
$Dir = [System.IO.Path]::GetFullPath($Dir)

# ---- check 模式 ------------------------------------------------------------
if ($Check) {
    & python (Join-Path $Src "deploy.py") --check
    exit $LASTEXITCODE
}

# ---- 依赖检测 --------------------------------------------------------------
Show-Hr
Write-Host "[1/4] 依赖检测"
$mpv = Get-Command mpv -ErrorAction SilentlyContinue
if ($mpv) {
    Write-Host ("  mpv: " + ((& mpv --version 2>$null | Select-Object -First 1)))
} else {
    Write-Host "  ⚠ mpv 不在 PATH。建议把官方构建的 mpv.exe 放进 PATH 或本目录旁："
    Write-Host "    winget install mpv.mpv   或   scoop install mpv"
}
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { Write-Host "  ✗ 需要 Python 3.9+（deploy.py 依赖它）: winget install Python.Python.3.12"; exit 2 }
Write-Host ("  python: " + (& python --version))

# ---- 备份并复制 ------------------------------------------------------------
Show-Hr
Write-Host "[2/4] 复制配置到 $Dir"
$sameDir = $false
if (Test-Path $Dir) {
    try {
        $sameDir = ((Resolve-Path -LiteralPath $Dir).Path.TrimEnd('\') -ieq (Resolve-Path -LiteralPath $Src).Path.TrimEnd('\'))
    } catch { $sameDir = $false }
}
if ($sameDir) {
    Write-Host "  源目录与目标目录相同（便携包 portable_config），跳过复制。"
} elseif ((Test-Path $Dir) -and (Get-ChildItem $Dir -Force | Select-Object -First 1)) {
    $backup = Join-Path $Dir ("install-backup-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
    New-Item -ItemType Directory -Path $backup -Force | Out-Null
    Write-Host "  目标目录非空，先备份既有文件 → $backup"
    Get-ChildItem $Dir -Force | Where-Object {
        $_.Name -notin @("install.bat", "install.sh", "install.ps1") -and $_.Name -notlike "install-backup-*"
    } | Copy-Item -Destination $backup -Recurse -Force -ErrorAction SilentlyContinue
}
if (-not $sameDir) {
    New-Item -ItemType Directory -Path $Dir -Force | Out-Null
    $exclude = @("install.bat", "install.sh", "install.ps1")
    Get-ChildItem $Src -Force | Where-Object { $_.Name -notin $exclude } | ForEach-Object {
        Copy-Item $_.FullName -Destination $Dir -Recurse -Force
    }
}
Write-Host "  完成。"

# ---- 运行时准备 ------------------------------------------------------------
Show-Hr
Write-Host "[3/4] 运行时准备（目录补建 + 字体检查）"
& python (Join-Path $Dir "deploy.py") --prepare --skip-fonts

# ---- venv -----------------------------------------------------------------
Show-Hr
$doVenv = $true
if (-not $SkipVenv) {
    if (-not $All) {
        $answer = Read-Host "是否重建在线媒体 venv（streamlink/yt-dlp 弹幕与解析依赖）? [Y/n]"
        if ($answer -match '^[nN]') { $doVenv = $false }
    }
    if ($doVenv) {
        Write-Host "[4/4] 重建 online-media venv"
        & python (Join-Path $Dir "deploy.py") --prepare --rebuild-venv --skip-fonts
    } else {
        Write-Host "[4/4] 跳过（后续可手动: python $Dir\deploy.py --rebuild-venv）"
    }
} else {
    Write-Host "[4/4] 跳过（--SkipVenv）"
}

Show-Hr
if (-not $SkipAssociate) {
    $assocScript = Join-Path $Src "associate.ps1"
    $bundleMpv = Join-Path (Split-Path -Parent $Src) "mpv.exe"
    if (Test-Path -LiteralPath $assocScript) {
        $doAssoc = $true
        if (-not $All) {
            $answer = Read-Host "是否注册 Windows 文件关联（把 mpv-Emo 加入打开方式/默认应用）? [Y/n]"
            if ($answer -match '^[nN]') { $doAssoc = $false }
        }
        if ($doAssoc) {
            if (Test-Path -LiteralPath $bundleMpv) {
                & powershell -NoProfile -ExecutionPolicy Bypass -File $assocScript -MpvExe $bundleMpv
            } else {
                & powershell -NoProfile -ExecutionPolicy Bypass -File $assocScript
            }
        } else {
            Write-Host "跳过文件关联（后续可双击 associate.bat 或运行 associate.ps1）"
        }
    }
}
Show-Hr
Write-Host "完成。最终自检："
& python (Join-Path $Dir "deploy.py") --check
Show-Hr
Write-Host "启动: mpv --force-window=yes"
if (-not $SkipAssociate) {
    Write-Host "文件关联: 双击 associate.bat（撤销: associate.bat -Uninstall）"
}
