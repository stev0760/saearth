#!/usr/bin/env bash
# Build the ring spike with the given options, run it unattended and collect pictures.
#   bash tools/spikes/shoot.sh <label> [ring.py options]
cd "$(dirname "$0")/../.." || exit 1
label="$1"; shift
python tools/dev.py py tools/spikes/ring.py "$@" > /tmp/ring-build.txt || { cat /tmp/ring-build.txt; exit 1; }
sed -n 2p /tmp/ring-build.txt
python tools/dev.py workcopy spike ring --no-launch > /dev/null || exit 1
python tools/dev.py py tools/spikes/run_unattended.py --shots local/spikes/ring.shots.txt \
  --label "$label" --timeout 300 | grep -E "RESULT|FAULT code=C0000005 addr=00|STACK 00" | cut -c1-200
