#!/usr/bin/env bash
# mpv 冒烟测试: 在隔离会话里验证配置可被真实 mpv 加载且脚本能启动。
#
# 用法:
#   tests/integration/mpv-smoke.sh [mpv路径]     # 默认 mpv, 配置目录 = 仓库根
#   CONFIG_DIR=/tmp/isolated mpv-smoke.sh        # 用隔离配置 (CI 不加载用户真实配置)
#
# 判定口径:
#   FAIL = mpv 非预期退出 / 输出出现脚本加载失败或 Lua 错误
#   PASS = mpv 持续运行到超时被杀 (idle) 或正常播放完 lavfi 测试源
# 说明: 无窗口环境用 vo=null/ao=null, 只验证加载与解码链, 不验证渲染正确性。
set -u

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
MPV_BIN="${1:-mpv}"
CONFIG_DIR="${CONFIG_DIR:-$REPO_ROOT}"
FAILURES=0
LOG="$(mktemp /tmp/mpv-smoke.XXXXXX.log)"
trap 'rm -f "$LOG"' EXIT

check_log() {
    local stage="$1"
    if grep -E "Error loading script|Lua error|lua error|stack traceback|attempt to (index|call) a nil value" "$LOG" >/dev/null 2>&1; then
        echo "FAIL [$stage] 检测到脚本加载/Lua 错误:"
        grep -E "Error loading script|Lua error|lua error|stack traceback|attempt to (index|call) a nil value" "$LOG" | head -5
        FAILURES=$((FAILURES + 1))
        return 1
    fi
    echo "PASS [$stage]"
    return 0
}

echo "mpv 冒烟: $(command -v "$MPV_BIN") $($MPV_BIN --version 2>/dev/null | head -1)"
echo "配置目录: $CONFIG_DIR"

# 阶段 1: idle 加载全部脚本 (vo=null 避免窗口依赖)
"$MPV_BIN" --config-dir="$CONFIG_DIR" --idle=yes --force-window=no \
    --vo=null --ao=null --hwdec=no --msg-level=all=info \
    >"$LOG" 2>&1 &
MPV_PID=$!
sleep 8
if kill -0 "$MPV_PID" 2>/dev/null; then
    # mpv 仍在运行 = 配置没有把它弄死; 同时扫描日志里的脚本加载错误
    kill "$MPV_PID" 2>/dev/null
    wait "$MPV_PID" 2>/dev/null
    if check_log "idle-script-errors"; then
        echo "PASS [idle-alive] mpv 存活 8s, 配置未导致退出"
    fi
else
    wait "$MPV_PID" 2>/dev/null
    RC=$?
    echo "FAIL [idle-alive] mpv 提前退出 (rc=$RC)"
    FAILURES=$((FAILURES + 1))
fi

# 阶段 2: 生成 3 秒真实测试片并解码 60 帧 (lavfi:// 协议在部分 mpv 构建不可用, 落盘更稳)
TMPDIR_SMOKE="$(mktemp -d /tmp/mpv-smoke-media.XXXXXX)"
TEST_CLIP="$TMPDIR_SMOKE/test.mkv"
if command -v ffmpeg >/dev/null 2>&1; then
    ffmpeg -y -loglevel error -f lavfi -i "testsrc2=size=640x360:rate=24" \
        -t 3 -pix_fmt yuv420p -c:v libx264 -preset ultrafast "$TEST_CLIP" || true
fi
if [ -s "$TEST_CLIP" ]; then
    # --idle=no 显式覆盖仓库 mpv.conf 的 idle=yes (否则播放结束进入待机, 脚本只能靠超时杀)
    "$MPV_BIN" --config-dir="$CONFIG_DIR" --vo=null --ao=null --hwdec=no \
        --frames=60 --idle=no --keep-open=no --msg-level=all=info "$TEST_CLIP" >"$LOG" 2>&1
    RC=$?
    if [ "$RC" -eq 0 ]; then
        check_log "testclip-playback"
    else
        echo "FAIL [testclip-playback] mpv 播放测试片退出码 $RC"
        tail -20 "$LOG"
        FAILURES=$((FAILURES + 1))
    fi
else
    echo "SKIP [testclip-playback] 无 ffmpeg 可生成测试片, 跳过播放验证"
fi
rm -rf "$TMPDIR_SMOKE"

if [ "$FAILURES" -gt 0 ]; then
    echo "冒烟结论: FAIL ($FAILURES 项)"
    exit 1
fi
echo "冒烟结论: PASS"
exit 0
