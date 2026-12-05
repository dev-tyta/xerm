#!/usr/bin/env bash
# Record the demo from the staged window: docs/media/demo.mp4, demo.gif and a poster. Needs stage.sh's requirements plus ffmpeg.
set -euo pipefail
repo=$(cd "$(dirname "$0")/../.." && pwd)
out="$repo/docs/media"; mkdir -p "$out"
D=$("$repo/scripts/demo/stage.sh" start | tail -1)
trap '"$repo/scripts/demo/stage.sh" stop "$D"' EXIT
export DISPLAY=${XERM_DEMO_DISPLAY:-:77}
sleep 3
ffmpeg -loglevel error -y -f x11grab -framerate 20 -video_size 1160x680 -i "$DISPLAY" -c:v libx264 -preset veryfast -crf 20 -pix_fmt yuv420p "$D/raw.mp4" & rec=$!
sleep 0.5
python3 "$repo/scripts/demo/drive.py" "$repo/scripts/demo/tour.txt"
sleep 0.5; kill -INT $rec; wait $rec 2>/dev/null || true
F=/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf
cap() { printf "drawtext=fontfile=%s:text='%s':fontcolor=white:fontsize=30:box=1:boxcolor=0x0f1822@0.88:boxborderw=14:x=(w-text_w)/2:y=h-70:enable='between(t,%s,%s)'," "$F" "$1" "$2" "$3"; }
vf="$(cap 'Five agents. One of them needs you.' 0.4 3.3)$(cap 'Approve it from the Board' 3.6 7.6)$(cap 'Deleting files asks for a second, deliberate click' 7.9 9.8)$(cap 'The agent carries on. Nothing else was touched.' 10 16)$(cap 'Back on the Board.' 16.3 19)$(cap 'Queue tasks. Nothing starts until you approve.' 19.2 22.4)$(cap 'See where the hours went.' 22.6 26)$(cap 'github.com/dev-tyta/xerm' 26.3 29.5)"
ffmpeg -loglevel error -y -i "$D/raw.mp4" -vf "${vf%,}" -c:v libx264 -preset slow -crf 22 -pix_fmt yuv420p -movflags +faststart -an "$out/demo.mp4"
ffmpeg -loglevel error -y -ss 4 -i "$out/demo.mp4" -frames:v 1 "$out/board.png"
ffmpeg -loglevel error -y -ss 7 -i "$D/raw.mp4" -frames:v 1 "$out/approve.png"
ffmpeg -loglevel error -y -i "$out/demo.mp4" -vf "fps=10,scale=720:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96[p];[b][p]paletteuse=dither=bayer:bayer_scale=4" "$out/demo.gif"
ls -la "$out"
