<#
.SYNOPSIS
  mpv-Emo Windows 文件关联注册脚本。
.DESCRIPTION
  把随包 mpv.exe 注册为视频/音频/播放列表的“打开方式”候选，并登记到
  “设置 -> 默认应用”的 mpv-Emo 条目（默认只写当前用户 HKCU，无需管理员）。
  Windows 10/11 用 UserChoice 哈希保护默认程序，脚本无法静默改默认；
  注册后会打开默认应用设置页，手动把 mpv-Emo 设为默认即可。
.PARAMETER MpvExe
  mpv.exe 或所在目录；省略时按 portable_config 的上一级、脚本同目录、PATH 依次查找。
.PARAMETER Extensions
  覆盖默认扩展名列表，例如 ".mkv",".mp4"。
.PARAMETER Uninstall
  撤销本脚本写入的注册表项（不动其它播放器）。
.PARAMETER NoOpenSettings
  注册后不自动打开默认应用设置页。
.PARAMETER DryRun
  只打印将执行的操作，不写注册表（预览/CI 用）。
.PARAMETER Machine
  写入 HKLM（所有用户），需要管理员权限。
.PARAMETER HelpSelftest
  仅校验脚本可被 PowerShell 解析加载（CI 用）。
#>
param(
    [string]$MpvExe = "",
    [string[]]$Extensions = @(),
    [switch]$Uninstall,
    [switch]$NoOpenSettings,
    [switch]$DryRun,
    [switch]$Machine,
    [switch]$HelpSelftest
)

$ErrorActionPreference = 'Stop'
$AppName = 'mpv-Emo'
$AppRegName = 'mpv-Emo'   # RegisteredApplications 值名

# 默认关联：扩展名|类型描述
$DefaultTypes = @(
    '.mkv|Matroska 视频',
    '.mk3d|Matroska 3D 视频',
    '.mp4|MPEG-4 视频',
    '.m4v|MPEG-4 视频',
    '.mov|QuickTime 视频',
    '.avi|AVI 视频',
    '.webm|WebM 视频',
    '.flv|Flash 视频',
    '.f4v|Flash 视频',
    '.wmv|Windows Media 视频',
    '.asf|Windows Media 视频',
    '.mpg|MPEG 视频',
    '.mpeg|MPEG 视频',
    '.m2v|MPEG 视频',
    '.ts|MPEG 传输流',
    '.m2ts|MPEG 传输流',
    '.mts|MPEG 传输流',
    '.vob|DVD 视频',
    '.rm|RealMedia 视频',
    '.rmvb|RealMedia 视频',
    '.3gp|3GPP 视频',
    '.ogv|Ogg 视频',
    '.ogm|Ogg 视频',
    '.divx|DivX 视频',
    '.mxf|MXF 视频',
    '.wtv|Windows 录制电视',
    '.dv|DV 视频',
    '.mp3|MP3 音频',
    '.flac|FLAC 音频',
    '.wav|Wave 音频',
    '.aac|AAC 音频',
    '.m4a|MPEG-4 音频',
    '.ogg|Ogg 音频',
    '.oga|Ogg 音频',
    '.opus|Opus 音频',
    '.wma|Windows Media 音频',
    '.mka|Matroska 音频',
    '.ac3|AC-3 音频',
    '.eac3|E-AC-3 音频',
    '.dts|DTS 音频',
    '.ape|Monkey 音频',
    '.wv|WavPack 音频',
    '.aiff|AIFF 音频',
    '.aif|AIFF 音频',
    '.m3u|M3U 播放列表',
    '.m3u8|M3U8 播放列表'
)

function Write-Step {
    param([string]$Message)
    Write-Host "[associate] $Message"
}

if ($HelpSelftest -or ($args -contains '--help-selftest')) {
    Write-Output "associate.ps1 syntax OK; PSVersion=$($PSVersionTable.PSVersion)"
    exit 0
}

if ($Machine) {
    $isAdmin = $false
    try {
        $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
        $principal = New-Object Security.Principal.WindowsPrincipal($identity)
        $isAdmin = $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    } catch {
        $isAdmin = $false
    }
    if (-not $isAdmin) {
        Write-Host '[associate] -Machine 需要管理员权限（右键 PowerShell 以管理员身份运行）'
        exit 2
    }
}

if ($Machine) {
    $classesRoot = 'HKLM:\Software\Classes'
    $registeredApps = 'HKLM:\Software\RegisteredApplications'
    $clientsBase = 'HKLM:\Software\Clients\Media\mpv-Emo'
    $appPathsKey = 'HKLM:\Software\Microsoft\Windows\CurrentVersion\App Paths\mpv.exe'
} else {
    $classesRoot = 'HKCU:\Software\Classes'
    $registeredApps = 'HKCU:\Software\RegisteredApplications'
    $clientsBase = 'HKCU:\Software\Clients\Media\mpv-Emo'
    $appPathsKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\App Paths\mpv.exe'
}
$capabilitiesKey = $clientsBase + '\Capabilities'
$capabilitiesRegPath = 'Software\Clients\Media\mpv-Emo\Capabilities'

function Set-KeyDefault {
    param([string]$Path, [string]$Value)
    if ($DryRun) {
        Write-Host "[dry-run] default $Path = $Value"
        return
    }
    if (-not (Test-Path -LiteralPath $Path)) {
        New-Item -Path $Path -Force | Out-Null
    }
    Set-Item -LiteralPath $Path -Value $Value
}

function Set-KeyValue {
    param([string]$Path, [string]$Name, $Value, [string]$Type = 'String')
    if ($DryRun) {
        Write-Host "[dry-run] $Path : $Name = $Value ($Type)"
        return
    }
    if (-not (Test-Path -LiteralPath $Path)) {
        New-Item -Path $Path -Force | Out-Null
    }
    New-ItemProperty -LiteralPath $Path -Name $Name -Value $Value -PropertyType $Type -Force | Out-Null
}

function Remove-RegKey {
    param([string]$Path)
    if ($DryRun) {
        Write-Host "[dry-run] remove key $Path"
        return
    }
    if (Test-Path -LiteralPath $Path) {
        Remove-Item -LiteralPath $Path -Recurse -Force -ErrorAction SilentlyContinue
    }
}

function Remove-RegValue {
    param([string]$Path, [string]$Name)
    if ($DryRun) {
        Write-Host "[dry-run] remove value $Path : $Name"
        return
    }
    if (Test-Path -LiteralPath $Path) {
        Remove-ItemProperty -LiteralPath $Path -Name $Name -Force -ErrorAction SilentlyContinue
    }
}

function Resolve-MpvExe {
    param([string]$Explicit)
    $candidates = @()
    if ($Explicit) {
        $candidates += $Explicit
        $candidates += (Join-Path $Explicit 'mpv.exe')
    }
    if ($PSScriptRoot) {
        $candidates += (Join-Path $PSScriptRoot 'mpv.exe')
        $parent = Split-Path -Parent $PSScriptRoot
        if ($parent) { $candidates += (Join-Path $parent 'mpv.exe') }
    }
    if ($env:LOCALAPPDATA) {
        $candidates += (Join-Path $env:LOCALAPPDATA 'Programs\mpv\mpv.exe')
    }
    if ($env:ProgramFiles) {
        $candidates += (Join-Path $env:ProgramFiles 'mpv\mpv.exe')
    }
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Leaf)) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
    }
    $cmd = Get-Command 'mpv.exe' -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    return $null
}

function Resolve-Icon {
    param([string]$Exe)
    $candidates = @()
    if ($PSScriptRoot) {
        $candidates += (Join-Path $PSScriptRoot 'mpv-icon.ico')
        $parent = Split-Path -Parent $PSScriptRoot
        if ($parent) { $candidates += (Join-Path $parent 'mpv-icon.ico') }
    }
    if ($Exe) {
        $candidates += (Join-Path (Split-Path -Parent $Exe) 'mpv-icon.ico')
    }
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Leaf)) {
            return $candidate
        }
    }
    return ($Exe + ',0')
}

# ---- 组装扩展名表 ----------------------------------------------------------
$types = @()
if ($Extensions.Count -gt 0) {
    foreach ($raw in $Extensions) {
        $ext = $raw.Trim().ToLowerInvariant()
        if (-not $ext.StartsWith('.')) { $ext = '.' + $ext }
        $desc = $ext.TrimStart('.').ToUpperInvariant() + ' 文件'
        foreach ($entry in $DefaultTypes) {
            $parts = $entry.Split('|', 2)
            if ($parts[0] -eq $ext) { $desc = $parts[1]; break }
        }
        $types += [pscustomobject]@{ Ext = $ext; Desc = $desc }
    }
} else {
    foreach ($entry in $DefaultTypes) {
        $parts = $entry.Split('|', 2)
        $types += [pscustomobject]@{ Ext = $parts[0]; Desc = $parts[1] }
    }
}

if ($Uninstall) {
    foreach ($t in $types) {
        $progId = 'mpv-emo' + $t.Ext
        Remove-RegKey ($classesRoot + '\' + $progId)
        Remove-RegValue ($classesRoot + '\' + $t.Ext + '\OpenWithProgids') $progId
    }
    Remove-RegKey ($classesRoot + '\Applications\mpv.exe')
    Remove-RegKey $clientsBase
    Remove-RegValue $registeredApps $AppRegName
    Remove-RegKey $appPathsKey
    Write-Step ('已撤销 {0} 的 {1} 个扩展名注册' -f $AppName, $types.Count)
    exit 0
}

$exe = Resolve-MpvExe -Explicit $MpvExe
if (-not $exe) {
    Write-Step '找不到 mpv.exe：请把本脚本放在便携包 portable_config\ 下，或用 -MpvExe 指定路径'
    exit 2
}
$exeDir = Split-Path -Parent $exe
$icon = Resolve-Icon -Exe $exe
$openCommand = '"' + $exe + '" -- "%1"'

# ---- Applications\mpv.exe（“打开方式”里的应用条目）------------------------
$appKey = $classesRoot + '\Applications\mpv.exe'
Set-KeyDefault $appKey $AppName
Set-KeyValue $appKey 'FriendlyAppName' $AppName
Set-KeyDefault ($appKey + '\DefaultIcon') $icon
Set-KeyDefault ($appKey + '\shell') 'open'
Set-KeyDefault ($appKey + '\shell\open') $AppName
Set-KeyValue ($appKey + '\shell\open') 'FriendlyAppName' $AppName
Set-KeyDefault ($appKey + '\shell\open\command') $openCommand

# ---- 每个扩展名一个 ProgID + OpenWithProgids + Capabilities ----------------
foreach ($t in $types) {
    $progId = 'mpv-emo' + $t.Ext
    $progKey = $classesRoot + '\' + $progId
    Set-KeyDefault $progKey $t.Desc
    Set-KeyValue $progKey 'FriendlyTypeName' $t.Desc
    Set-KeyValue $progKey 'EditFlags' 65536 'DWord'
    Set-KeyDefault ($progKey + '\DefaultIcon') $icon
    Set-KeyDefault ($progKey + '\shell') 'open'
    Set-KeyDefault ($progKey + '\shell\open') $AppName
    Set-KeyDefault ($progKey + '\shell\open\command') $openCommand

    Set-KeyValue ($classesRoot + '\' + $t.Ext + '\OpenWithProgids') $progId ''
    Set-KeyValue ($appKey + '\SupportedTypes') $t.Ext ''
    Set-KeyValue ($capabilitiesKey + '\FileAssociations') $t.Ext $progId
}

# ---- Capabilities / RegisteredApplications（默认应用页显示 mpv-Emo）------
Set-KeyValue $capabilitiesKey 'ApplicationName' $AppName
Set-KeyValue $capabilitiesKey 'ApplicationDescription' 'mpv 媒体播放器（mpv-Emo 配置）'
Set-KeyValue $registeredApps $AppRegName $capabilitiesRegPath
Set-KeyDefault $appPathsKey $exe
Set-KeyValue $appPathsKey 'Path' $exeDir

if ($DryRun) {
    Write-Step ('dry-run 完成：{0} 个扩展名，可执行文件 {1}' -f $types.Count, $exe)
    exit 0
}

Write-Step ('已注册 {0} 个扩展名 -> {1}' -f $types.Count, $exe)
Write-Step 'Windows 10/11 的默认程序受 UserChoice 保护，脚本无法静默设置：'
Write-Step '  1) 在打开的“默认应用”设置页找到 mpv-Emo，把扩展名逐个设为默认；'
Write-Step '  2) 或对媒体文件右键 -> 打开方式 -> 选择其他应用 -> mpv-Emo -> 始终使用。'
if (-not $NoOpenSettings) {
    try {
        Start-Process 'ms-settings:defaultapps?registeredAppUser=mpv-Emo'
    } catch {
        try {
            Start-Process 'ms-settings:defaultapps'
        } catch {
            Write-Step '请手动打开 设置 -> 应用 -> 默认应用'
        }
    }
}
exit 0
