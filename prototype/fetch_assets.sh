#!/usr/bin/env bash
# Downloads the demo assets: fonts (Noto Sans Myanmar + Anton, OFL), sample clips
# (Coverr and Mixkit, free licenses) and the ink pack used by the Ink Drop style (Mixkit).
set -euo pipefail
DIR="${1:-$(dirname "$0")/assets}"
mkdir -p "$DIR/fonts" "$DIR/clips" "$DIR/clips_mixkit" "$DIR/ink"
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
# Display font for English kinetic captions.
if [ ! -f "$DIR/fonts/Anton-400.ttf" ]; then
  css=$(curl -sS -A "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36" \
    "https://fonts.googleapis.com/css2?family=Anton")
  curl -sSf -o "$DIR/fonts/Anton-400.ttf" "$(echo "$css" | grep -oE 'https://[^)]+\.ttf' | head -1)"
fi

# Second set of tattoo clips (Mixkit free license): forearm, chest portrait, colour fill, close-up.
mixkit() {  # id dir
  [ -f "$2/mixkit-$1.mp4" ] && return
  curl -sSf -A "$UA" -o "$2/mixkit-$1.mp4" "https://assets.mixkit.co/videos/$1/$1-1080.mp4" ||
    curl -sSf -A "$UA" -o "$2/mixkit-$1.mp4" "https://assets.mixkit.co/videos/$1/$1-720.mp4"
}
for id in 393 396 397 46644; do mixkit "$id" "$DIR/clips_mixkit"; done
# Ink pack: ink spreading on white (transition mattes) and ink in water (b-roll).
for id in 489 505 492 203 152; do mixkit "$id" "$DIR/ink"; done

echo "assets ready in $DIR"

# One full session (stencil -> colour -> finished dreamcatcher reveal), Wikimedia Commons
# ("Tattoo artist Nassu making a colourful tattoo at TattooCamy parlour in Tampere", open
# licence: credit the author when posting). Used by projects/ai_nassu.json.
mkdir -p assets/clips_wiki
n="Tattoo_artist_Nassu_making_a_colourful_tattoo_at_TattooCamy_parlour_in_Tampere..webm"
[ -s assets/clips_wiki/nassu.webm ] || curl -sSfL -A "TattooEditDemo/0.1" -o assets/clips_wiki/nassu.webm \
  "https://upload.wikimedia.org/wikipedia/commons/transcoded/c/ca/$n/$n.720p.vp9.webm"

# Healed-tattoo lifestyle clips for the lookbook demo (Coverr + Mixkit free licences).
mkdir -p assets/clips_life
for n in man-with-tattoos-looks-at-his-watch-1512 a-tattooed-man-takes-his-shirt-off-during-the-workout-1983 \
         tattooed-hand-with-a-ring-and-a-tablet-2017 close-up-of-a-tattooed-man-cleaning-the-table-2692; do
  [ -s "assets/clips_life/$n.mp4" ] || curl -sSf -A "TattooEditDemo/0.1" -o "assets/clips_life/$n.mp4" \
    "https://cdn.coverr.co/videos/coverr-$n/1080p.mp4"
done
for id in 43960 1229 1231 1255; do mixkit "$id" assets/clips_life; done

# Third tattooing set (Mixkit free licence): lotus mandala back piece (16325), the cinematic
# "plaid artist" studio series (46640-46645), and more artists at work. Used by
# projects/claude_ritual.json.
mkdir -p assets/clips_mixkit2
for id in 16325 46640 46641 46642 46643 46644 46645 373 388 389 390 391 392 394 395 48196; do
  mixkit "$id" assets/clips_mixkit2
done
