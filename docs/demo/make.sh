#!/bin/bash
# Records the dashboard demo and turns it into opspilot-demo.gif (for the README) and
# opspilot-demo.mp4. Needs the dashboard built (cd web && npm run build) and ffmpeg.
#
#   docs/demo/make.sh                     against the mock API the browser tests use
#   DEMO_API_KEY=ops_... docs/demo/make.sh   against a real stack: see README.md here
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE/../../web"
npx playwright test -c playwright.demo.config.ts
video=$(find test-results/demo -name video.webm | head -1)
# 8 frames a second at 960 px with one palette for the whole clip: small, and sharp text
ffmpeg -y -v error -i "$video" \
  -vf "fps=8,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96:stats_mode=diff[p];[b][p]paletteuse=dither=none:diff_mode=rectangle" \
  "$HERE/opspilot-demo.gif"
ffmpeg -y -v error -i "$video" -c:v libx264 -pix_fmt yuv420p -crf 28 -preset slow -movflags +faststart \
  -vf "scale=1280:-2" "$HERE/opspilot-demo.mp4"
ls -la "$HERE"/opspilot-demo.*
