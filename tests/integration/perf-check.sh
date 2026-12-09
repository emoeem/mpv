#!/usr/bin/env bash
# 性能基准 (宿主机执行; 路线图 14.2「开启新功能前后对比」的可复跑实现)
#
# 用法:
#   tests/integration/perf-check.sh [startup|playback|screenshot|scripts|all] [mpv路径]
#   CLIP=/path/to/av1.mkv perf-check.sh all        # 默认自动用 ffmpeg 生成 1080p60 AV1
#
# 输出: 人读摘要; 明细 JSON 落 /tmp/perf-check-<时间戳>/ 供对比留档。
# 判定口径: 只测量与报告, 不改配置; 优化决策看数据。
set -u

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
MPV_BIN="${2:-mpv}"
MODE="${1:-all}"
STAMP="$(date +%Y%m%d-%H%M%S)"
OUT="/tmp/perf-check-$STAMP"
mkdir -p "$OUT"

command -v "$MPV_BIN" >/dev/null 2>&1 || { echo "找不到 mpv"; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo "需要 python3"; exit 1; }

CLIP="${CLIP:-/tmp/perf-av1-1080.mkv}"
if [ ! -s "$CLIP" ]; then
    echo "生成测试片 (1080p60 AV1 8s + 静音轨: 用音频时钟钉住实时播放)..."
    ffmpeg -y -loglevel error \
        -f lavfi -i "testsrc2=size=1920x1080:rate=60" \
        -f lavfi -i "anullsrc=r=48000:cl=stereo" \
        -t 8 -pix_fmt yuv420p10le -c:v libsvtav1 -preset 8 -c:a aac -shortest \
        "$CLIP" || exit 1
fi

EMPTY_CFG=/tmp/perf-empty-cfg
mkdir -p "$EMPTY_CFG"

median3() { printf '%s\n' "$@" | sort -n | sed -n 2p; }

# ---------------------------------------------------------------- 1. 启动到首帧
startup_check() {
    echo "== 启动到首帧 (frames=1 完整退出耗时, 3 次取中位) =="
    for CFG in "$EMPTY_CFG" "$REPO_ROOT"; do
        times=()
        for i in 1 2 3; do
            t0=$(date +%s%N)
            "$MPV_BIN" --config-dir="$CFG" --frames=1 --idle=no --keep-open=no \
                --terminal=no --msg-level=all=error "$CLIP" >/dev/null 2>&1
            t1=$(date +%s%N)
            times+=( $(( (t1 - t0) / 1000000 )) )
        done
        m=$(median3 "${times[@]}")
        echo "  $CFG: ${m}ms  (原始: ${times[*]}ms)"
        echo "{\"cfg\": \"$CFG\", \"median_ms\": $m, \"raw\": [${times[*]}]}" >> "$OUT/startup.jsonl"
    done
}

# ---------------------------------------------------------------- 2. 播放丢帧
playback_check() {
    echo "== 播放丢帧 (AV1 1080p60, 900 帧 = 15s, 完整配置) =="
    SOCK=/tmp/perf-play-ipc; rm -f "$SOCK"
    "$MPV_BIN" --config-dir="$REPO_ROOT" --input-ipc-server="$SOCK" \
        --frames=900 --loop-file=inf --idle=no --keep-open=no --msg-level=all=info \
        "$CLIP" > "$OUT/playback-mpv.log" 2>&1 &
    MPID=$!
    sleep 2
    nvidia-smi --query-gpu=utilization.gpu,memory.used --format=csv,noheader,nounits \
        > "$OUT/gpu.csv" 2>/dev/null
    sleep 10
    python3 - "$SOCK" > "$OUT/playback.json" <<'PYEOF'
import json, socket, sys
s = socket.socket(socket.AF_UNIX); s.connect(sys.argv[1])
def prop(name):
    s.send((json.dumps({"command": ["get_property", name]}) + "\n").encode())
    s.settimeout(2)
    try:
        resp = json.loads(s.recv(65536).decode().strip())
        return resp.get("data") if resp.get("error") == "success" else None
    except Exception:
        return None
out = {k: prop(k) for k in (
    "frame-drop-count", "decoder-frame-drop-count", "vo-delayed-frames",
    "estimated-vf-fps", "display-fps", "hwdec-current", "time-pos")}
print(json.dumps(out, ensure_ascii=False))
s.close()
PYEOF
    wait "$MPID" 2>/dev/null
    echo "  $(cat "$OUT/playback.json")"
    echo "  GPU 采样(t=2s): $(head -1 "$OUT/gpu.csv" 2>/dev/null)"
}

# ---------------------------------------------------------------- 3. 截图耗时
screenshot_check() {
    echo "== 截图耗时 (IPC 往返 ×3 取中位; webp 压缩 6 vs 4) =="
    for LEVEL in 6 4; do
        SOCK=/tmp/perf-shot-ipc; rm -f "$SOCK"
        "$MPV_BIN" --config-dir="$REPO_ROOT" --input-ipc-server="$SOCK" \
            --start=2 --pause --loop-file=inf --idle=no \
            --screenshot-webp-compression="$LEVEL" --msg-level=all=error \
            "$CLIP" >/dev/null 2>&1 &
        MPID=$!
        sleep 3
        timeout 20 python3 - "$SOCK" "$LEVEL" > "$OUT/shot-$LEVEL.json" 2>/dev/null <<'PYEOF'
import json, socket, sys, time
s = socket.socket(socket.AF_UNIX); s.connect(sys.argv[1])
level = sys.argv[2]
times = []
for _ in range(3):
    try:
        s.send((json.dumps({"command": ["screenshot"]}) + "\n").encode())
        s.settimeout(8)
        t0 = time.time()
        s.recv(65536)
        times.append(round((time.time() - t0) * 1000))
        time.sleep(0.2)
    except Exception as exc:
        print(json.dumps({"compression": level, "error": str(exc), "ms": times}))
        sys.exit(0)
print(json.dumps({"compression": level, "ms": times, "median": sorted(times)[1]}))
s.close()
PYEOF
        kill "$MPID" 2>/dev/null
        echo "  compression=$LEVEL: $(cat "$OUT/shot-$LEVEL.json" 2>/dev/null || echo '(无输出)')"
    done
}

# ---------------------------------------------------------------- 4. 脚本加载耗时
scripts_check() {
    echo "== 脚本加载耗时 top10 (idle 5s 后解析 log 时间戳) =="
    LOG="$OUT/mpv-log.txt"
    "$MPV_BIN" --config-dir="$REPO_ROOT" --idle --terminal=no \
        --log-file="$LOG" >/dev/null 2>&1 &
    MPID=$!
    sleep 5
    kill "$MPID" 2>/dev/null; wait "$MPID" 2>/dev/null
    python3 - "$LOG" > "$OUT/scripts.json" <<'PYEOF'
import re, sys
lines = open(sys.argv[1], encoding="utf-8", errors="replace").read().splitlines()
loads = []   # (t, script)
for line in lines:
    m = re.match(r"\[\s*([\d.]+)\].*?Loading lua script (\S+)", line)
    if m:
        loads.append((float(m.group(1)), m.group(2)))
# 相邻两个加载的间隔近似该脚本自身的加载耗时
gaps = []
for i, (t, path) in enumerate(loads):
    end = loads[i + 1][0] if i + 1 < len(loads) else (loads[-1][0] if loads else 0)
    gaps.append((end - t, path.split("/")[-1]))
gaps.sort(reverse=True)
print("{")
for dt, name in gaps[:10]:
    print('  "%s": %.3f,' % (name, dt))
print('  "_total_scripts": %d}' % len(loads))
PYEOF
    echo "  $(cat "$OUT/scripts.json")"
}

case "$MODE" in
    startup)   startup_check ;;
    playback)  playback_check ;;
    screenshot) screenshot_check ;;
    scripts)   scripts_check ;;
    all)       startup_check; playback_check; screenshot_check; scripts_check ;;
    *) echo "未知模式 $MODE"; exit 1 ;;
esac

echo "明细与 JSON: $OUT"
