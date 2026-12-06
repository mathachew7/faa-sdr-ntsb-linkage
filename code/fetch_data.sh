#!/usr/bin/env bash
# Download public inputs from official URLs (plain curl, default client, no workarounds).
# Writes results/data_manifest.csv with URL, fetch time, bytes and SHA-256.
# Files already present are not re-downloaded, so the frozen snapshot is kept (condition C1).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RAW="$ROOT/data/raw"
mkdir -p "$RAW/sdr" "$RAW/ntsb" "$RAW/registry" "$ROOT/results"
MAN="$ROOT/results/data_manifest.csv"

get() { # url dest
  if [ ! -s "$2" ]; then
    curl -sS -L --fail --max-time 900 -o "$2" "$1" || { echo "FAILED $1" >&2; rm -f "$2"; return 1; }
  fi
}

for y in $(seq 2004 2026); do
  get "https://external.apic4e.faa.gov/sdrs/retrieve/SDR-$y.csv" "$RAW/sdr/SDR-$y.csv"
done
get "https://data.ntsb.gov/avdata/FileDirectory/DownloadFile?fileID=C%3A%5Cavdata%5Cavall.zip" "$RAW/ntsb/avall.zip"

# FAA registry: registry.faa.gov returns HTTP 403 to non-browser clients (checked 2026-12-05).
# Not worked around. Download it in a browser into data/raw/registry/ (see code/DATA.md).
if [ ! -s "$RAW/registry/ReleasableAircraft.zip" ]; then
  echo "MISSING data/raw/registry/ReleasableAircraft.zip (manual browser download required)" >&2
fi

echo "file,bytes,sha256,mtime_utc" > "$MAN"
for f in "$RAW"/sdr/*.csv "$RAW"/ntsb/avall.zip "$RAW"/registry/*; do
  [ -f "$f" ] || continue
  b=$(stat -f %z "$f"); h=$(shasum -a 256 "$f" | cut -d' ' -f1)
  m=$(date -u -r "$f" +%Y-%m-%dT%H:%M:%SZ)
  echo "${f#$ROOT/},$b,$h,$m" >> "$MAN"
done
