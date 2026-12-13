#!/usr/bin/env bash
set -euo pipefail
if (( $# < 1 || $# > 2 )); then
    echo "Usage: ${0##*/} INPUT [OUTPUT.mp4]" >&2
    exit 2
fi
input=$1
output=${2:-"$input.mp4"}
ffmpeg=ffmpeg
bin_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ -x "$bin_dir/ffmpeg" ]]; then
    ffmpeg="$bin_dir/ffmpeg"
fi

# Probe a real encode: an encoder listed by FFmpeg may not have a usable
# driver, GPU, or access to the device (such as in a headless container).
probe_nvenc() {
    timeout 10 "$ffmpeg" -hide_banner -nostdin -loglevel error \
        -f lavfi -i color=size=128x128:rate=1 -frames:v 1 -c:v h264_nvenc \
        -f null - >/dev/null 2>&1
}
decode=()
encode=(-c:v libx264 -crf 23)
case ${VWORKBENCH_FFMPEG_HWACCEL:-auto} in
    off) ;;
    auto|on)
        if probe_nvenc; then
            decode=(-hwaccel auto)
            encode=(-c:v h264_nvenc -preset p5 -cq 23 -b:v 0)
        elif [[ ${VWORKBENCH_FFMPEG_HWACCEL:-auto} == on ]]; then
            echo "NVENC requested, but a test encode failed. Check the NVIDIA driver and device access." >&2
            exit 1
        fi
        ;;
    *) echo "VWORKBENCH_FFMPEG_HWACCEL must be auto, on, or off" >&2; exit 2 ;;
esac
exec "$ffmpeg" "${decode[@]}" -i "$input" "${encode[@]}" -pix_fmt yuv420p -c:a aac -movflags +faststart "$output"

