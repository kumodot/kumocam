#!/usr/bin/env bash
# Build the small LGPL FFmpeg + ffprobe that ships inside the Mac app.
# Output goes to packaging/ffmpeg_bin/, where kumocam.spec picks it up.
set -euo pipefail

VERSION="8.1.4"
MIN_MACOS="12.0"
URL="https://ffmpeg.org/releases/ffmpeg-${VERSION}.tar.xz"

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DEST="$ROOT/packaging/ffmpeg_bin"
WORK="$(mktemp -d)"

if [ "$(uname -m)" = "x86_64" ] && ! command -v nasm >/dev/null; then
    brew install nasm
fi

curl -fsSL --retry 3 "$URL" -o "$WORK/ffmpeg.tar.xz"
tar -xf "$WORK/ffmpeg.tar.xz" -C "$WORK"
cd "$WORK/ffmpeg-${VERSION}"

# No --enable-gpl: this stays an LGPL build. Only macOS system libraries.
./configure \
    --disable-autodetect \
    --enable-pthreads \
    --enable-zlib \
    --enable-videotoolbox \
    --enable-audiotoolbox \
    --disable-shared --enable-static \
    --disable-doc --disable-debug --disable-ffplay \
    --extra-cflags="-mmacosx-version-min=${MIN_MACOS}" \
    --extra-ldflags="-mmacosx-version-min=${MIN_MACOS}"
make -j"$(sysctl -n hw.ncpu)"

mkdir -p "$DEST"
cp ffmpeg ffprobe "$DEST/"
cp COPYING.LGPLv2.1 "$DEST/LICENSE.txt"
cat > "$DEST/SOURCE.txt" <<EOF
FFmpeg ${VERSION}, LGPL v2.1 or later, unmodified source.
Source: ${URL}
Build script: packaging/mac/build_ffmpeg.sh in https://github.com/kumodot/kumocam
EOF
"$DEST/ffmpeg" -hide_banner -version
# Fail here, not later, if the Mac video encoder did not get built.
"$DEST/ffmpeg" -hide_banner -encoders | grep h264_videotoolbox
