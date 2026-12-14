#!/usr/bin/env bash
# mpv-Emo 交互式安装器（Linux / macOS）
#
# 在解包出的 mpv-emo-config-<版本>/ 目录里运行：
#   bash install.sh            # 交互模式：选安装目录、检测依赖、可选重建 venv
#   bash install.sh --all      # 全部默认项直装（CI/无 tty 场景）
#   bash install.sh --dir PATH # 指定安装目录，跳过询问
#   bash install.sh --check    # 只做依赖检测，不复制任何文件
#
# 行为：复制配置到目标目录（已存在同名文件会先备份到 <目标>/install-backup-<时间戳>/），
# 再跑 deploy.py 检测，最后按需重建 online-media venv。
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET=""
MODE="interactive"
BACKUP_DIR=""
SKIP_VENV=0

say() { printf '%s\n' "$*"; }
hr()  { say "------------------------------------------------------------"; }

usage() {
  grep '^#' "$0" | sed -n '2,14p'
  exit 0
}

while [ $# -gt 0 ]; do
  case "$1" in
    --dir) TARGET="${2:?--dir 需要路径}"; shift 2 ;;
    --all) MODE="all"; shift ;;
    --check) MODE="check"; shift ;;
    --skip-venv) SKIP_VENV=1; shift ;;
    -h|--help) usage ;;
    *) say "未知参数：$1"; usage ;;
  esac
done

system="$(uname -s)"
case "$system" in
  Linux) PKG_HINT="Arch: sudo pacman -S mpv yt-dlp git python wl-clipboard xclip zenity
Debian: sudo apt install mpv yt-dlp git python3 wl-clipboard xclip zenity" ;;
  Darwin) PKG_HINT="brew install mpv yt-dlp git deno python" ;;
  *) PKG_HINT="" ;;
esac

# ---- 选择安装目录 -----------------------------------------------------------
if [ -z "$TARGET" ]; then
  case "$system" in
    Darwin) DEFAULT_TARGET="$HOME/.config/mpv" ;;
    *)      DEFAULT_TARGET="$HOME/.config/mpv" ;;
  esac
  if [ "$MODE" = "interactive" ] && [ -t 0 ]; then
    hr
    say "mpv-Emo 安装器（$system）"
    say "源目录: $SRC"
    say "默认安装到: $DEFAULT_TARGET（mpv 标准配置目录）"
    hr
    printf '安装目录回车确认，或输入其它路径: '
    read -r ANSWER
    TARGET="${ANSWER:-$DEFAULT_TARGET}"
  else
    TARGET="$DEFAULT_TARGET"
  fi
fi
mkdir -p "$TARGET"
TARGET="$(cd "$TARGET" && pwd)"

# ---- check 模式：只检测 ------------------------------------------------------
if [ "$MODE" = "check" ]; then
  python3 "$SRC/deploy.py" --check
  exit $?
fi

# ---- 依赖检测（提示但不硬失败） --------------------------------------------
hr
say "[1/4] 依赖检测"
if command -v mpv >/dev/null 2>&1; then
  say "  mpv: $(mpv --version 2>/dev/null | head -1)"
else
  say "  ⚠ mpv 不在 PATH。安装后再用；配置可以先装好："
  printf '%s\n' "$PKG_HINT" | sed 's/^/    /'
fi
command -v python3 >/dev/null 2>&1 || { say "  ✗ 需要 Python 3.9+（deploy.py 依赖它）"; exit 2; }
say "  python3: $(python3 --version)"

# ---- 备份并复制配置 --------------------------------------------------------
hr
say "[2/4] 复制配置到 $TARGET"
if [ "$SRC" != "$TARGET" ] && [ -d "$TARGET" ] && [ -n "$(ls -A "$TARGET" 2>/dev/null)" ]; then
  BACKUP_DIR="$TARGET/install-backup-$(date +%Y%m%d-%H%M%S)"
  mkdir -p "$BACKUP_DIR"
  say "  目标目录非空，先备份既有文件 → $BACKUP_DIR"
  if command -v rsync >/dev/null 2>&1; then
    rsync -a --ignore-existing --exclude 'install.sh' --exclude 'install.bat' --exclude 'install.ps1' \
      --exclude 'install-backup-*' "$TARGET/" "$BACKUP_DIR/"
  else
    find "$TARGET" -maxdepth 1 -type f -exec cp -p {} "$BACKUP_DIR/" \;
  fi
fi
mkdir -p "$TARGET"
if command -v rsync >/dev/null 2>&1; then
  rsync -a --exclude 'install.sh' --exclude 'install.bat' --exclude 'install.ps1' --exclude 'install-backup-*' \
    --exclude '.git/' "$SRC/" "$TARGET/"
else
  cp -R "$SRC"/. "$TARGET/"
  rm -f "$TARGET/install.sh" "$TARGET/install.bat"
fi
say "  完成。"

# ---- 运行时准备（deploy.py） ----------------------------------------------
hr
say "[3/4] 运行时准备（目录补建 + 字体检查）"
python3 "$TARGET/deploy.py" --prepare --skip-fonts || true

# ---- 可选：重建 online-media venv -----------------------------------------
hr
if [ "$SKIP_VENV" -eq 0 ]; then
  if [ "$MODE" = "interactive" ] && [ -t 0 ]; then
    printf '是否重建在线媒体 venv（streamlink/yt-dlp 弹幕与解析依赖）? [Y/n]: '
    read -r ANSWER
    DO_VENV=1
    case "$ANSWER" in [nN]*) DO_VENV=0 ;; esac
  else
    DO_VENV=1
  fi
  if [ "$DO_VENV" -eq 1 ]; then
    say "[4/4] 重建 online-media venv"
    python3 "$TARGET/deploy.py" --prepare --rebuild-venv --skip-fonts
  else
    say "[4/4] 跳过 venv 重建（后续可手动：python3 $TARGET/deploy.py --rebuild-venv）"
  fi
else
  say "[4/4] 跳过 venv 重建（--skip-venv）"
fi

# ---- 收尾 -----------------------------------------------------------------
hr
say "完成。最终自检："
python3 "$TARGET/deploy.py" --check || true
hr
say "启动: mpv --force-window=yes"
[ -n "$BACKUP_DIR" ] && say "旧配置备份: $BACKUP_DIR"
