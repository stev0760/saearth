#!/usr/bin/env bash
# Build a spike with the given options, run it unattended and collect pictures.
#   bash tools/spikes/shoot.sh <spike> <label> [builder options]
# <spike> is the builder script name under tools/spikes (ring, emptyworld).
cd "$(dirname "$0")/../.." || exit 1
spike="$1"; label="$2"; shift 2
python tools/dev.py py "tools/spikes/$spike.py" "$@" > /tmp/spike-build.txt || { cat /tmp/spike-build.txt; exit 1; }
sed -n "1,3p" /tmp/spike-build.txt | cut -c1-200
python tools/dev.py workcopy spike "$spike" --no-launch > /dev/null || exit 1
python tools/dev.py py tools/spikes/run_unattended.py --shots "local/spikes/$spike.shots.txt" \
  --label "$label" --timeout 300 | grep -E "RESULT|FAULT code=C0000005 addr=0|STACK 00|probe|pools" | cut -c1-220
