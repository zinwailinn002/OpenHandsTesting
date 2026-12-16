#!/usr/bin/env bash
# Downloads the demo assets: Burmese font (Noto Sans Myanmar, OFL) and sample clips (Coverr, free license).
set -euo pipefail
DIR="${1:-$(dirname "$0")/assets}"
mkdir -p "$DIR/fonts" "$DIR/clips"
UA="TattooEditDemo/0.1"

css=$(curl -sS -A "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36" \
  "https://fonts.googleapis.com/css2?family=Noto+Sans+Myanmar:wght@400;700;900")
i=0
for w in 400 700 900; do
  i=$((i+1))
  url=$(echo "$css" | grep -oE 'https://[^)]+\.ttf' | sed -n "${i}p")
  [ -f "$DIR/fonts/NotoSansMyanmar-$w.ttf" ] || curl -sSf -o "$DIR/fonts/NotoSansMyanmar-$w.ttf" "$url"
done

for n in tattoo-artist-working-on-back-tattoo-7622 tattoo-artist-hard-at-work-8032 \
         tattoo-artist-working-5090 tattoo-artist-working-in-a-studio-8818 \
         woman-getting-a-back-tattoo-4729 woman-on-a-chair-in-a-tattoo-studio-9863; do
  [ -f "$DIR/clips/$n.mp4" ] || curl -sSf -A "$UA" -o "$DIR/clips/$n.mp4" "https://cdn.coverr.co/videos/coverr-$n/1080p.mp4"
done
echo "assets ready in $DIR"
