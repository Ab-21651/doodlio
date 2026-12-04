#!/usr/bin/env sh
# Download Meta's pretrained pose estimator (the only model Doodlio needs) into ./models.
# Official source: https://github.com/facebookresearch/AnimatedDrawings (release v0.0.1).
# Not run automatically anywhere: it is a 375 MB download, so you start it yourself.
set -eu
URL="https://github.com/facebookresearch/AnimatedDrawings/releases/download/v0.0.1/drawn_humanoid_pose_estimator.mar"
EXPECTED_BYTES=374824711
DEST="$(cd "$(dirname "$0")/.." && pwd)/models"
mkdir -p "$DEST"
OUT="$DEST/drawn_humanoid_pose_estimator.mar"
if [ -f "$OUT" ] && [ "$(wc -c < "$OUT")" -eq "$EXPECTED_BYTES" ]; then
  echo "Already downloaded: $OUT"
else
  curl -fL --retry 3 -o "$OUT.part" "$URL"
  GOT="$(wc -c < "$OUT.part")"
  if [ "$GOT" -ne "$EXPECTED_BYTES" ]; then
    echo "Size mismatch: got $GOT bytes, expected $EXPECTED_BYTES. Not installing." >&2
    exit 1
  fi
  mv "$OUT.part" "$OUT"
fi
echo "OK: $OUT"
(sha256sum "$OUT" 2>/dev/null || shasum -a 256 "$OUT") | cut -d' ' -f1 | sed 's/^/sha256: /'
