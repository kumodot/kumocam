#!/usr/bin/env bash
# Smoke test for the packaged Mac app. Usage: check_app.sh path/to/KumoCam.app
set -uo pipefail

APP="$(cd "$1" && pwd)"
OUT="$PWD/mac-check"
MAX="12.0"
ARCH="$(uname -m)"
mkdir -p "$OUT"
failed=0
fail() { echo "::error::$1"; failed=1; }

echo "== 1. Every binary must load on macOS $MAX ($ARCH)"
count=0
while IFS= read -r -d '' f; do
    file -b "$f" | grep -q 'Mach-O' || continue
    count=$((count + 1))
    minos="$(vtool -arch "$ARCH" -show-build "$f" 2>/dev/null |
        awk '$1 == "minos" || $1 == "version" {print $2; exit}')"
    if [ -z "$minos" ]; then
        echo "  ? no version info: ${f#"$APP"/}"
    elif [ "$(printf '%s\n%s\n' "$minos" "$MAX" | sort -V | tail -1)" != "$MAX" ]; then
        fail "needs macOS $minos: ${f#"$APP"/}"
    fi
done < <(find "$APP" -type f -print0)
echo "  checked $count binaries"

echo "== 2. Packaged app finds its own FFmpeg and libraries"
if "$APP/Contents/MacOS/KumoCam" --selftest > "$OUT/selftest.txt" 2>&1; then
    cat "$OUT/selftest.txt"
    grep -q "^ffmpeg: .*\.app/" "$OUT/selftest.txt" || fail "FFmpeg is not the bundled one"
else
    cat "$OUT/selftest.txt"
    fail "self test failed"
fi

echo "== 3. Bundled FFmpeg"
FFMPEG="$(find -L "$APP/Contents" -type f -name ffmpeg | head -1)"
FFPROBE="$(find -L "$APP/Contents" -type f -name ffprobe | head -1)"
"$FFMPEG" -hide_banner -encoders | grep h264_videotoolbox >/dev/null ||
    fail "no h264_videotoolbox encoder"
for codec in h264 hevc; do
    tag=(); [ "$codec" = hevc ] && tag=(-tag:v hvc1)
    if "$FFMPEG" -v error -y -f lavfi -i testsrc=size=1280x720:rate=30 -t 1 \
            -c:v "${codec}_videotoolbox" -allow_sw 1 -b:v 8M ${tag[@]+"${tag[@]}"} \
            -pix_fmt yuv420p "$OUT/$codec.mp4" &&
        "$FFPROBE" -v error -show_entries stream=codec_name -of csv=p=0 "$OUT/$codec.mp4"; then
        echo "  $codec encode ok"
    else
        # The build machines are virtual and may lack the video hardware.
        echo "::warning::$codec test encode did not work on this runner"
    fi
    rm -f "$OUT/$codec.mp4"
done

echo "== 4. The app starts and stays open"
"$APP/Contents/MacOS/KumoCam" > "$OUT/app.log" 2>&1 &
pid=$!
sleep 20
if kill -0 "$pid" 2>/dev/null; then
    screencapture -x "$OUT/screen.png" || echo "  (no screenshot)"
    kill "$pid"
    echo "  still running after 20 s"
else
    fail "the app closed by itself"
fi
cat "$OUT/app.log"

exit "$failed"
