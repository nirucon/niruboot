#!/usr/bin/env bash
# The real-ISO matrix: Void, Arch and Debian, each as a laptop with
# encryption and a desktop without, through tests/iso-test.py (as a normal
# user; no root). Two runs at a time by default.
#
#   tests/iso-matrix.sh ISO_DIR [--mirror URL] [--jobs N] [RUN...]
#
# ISO_DIR holds void.iso, arch.iso and debian.iso (links to the downloaded
# images). RUN names pick some of the six, e.g. void-laptop-luks arch-desktop-plain.
# Logs and results: $NIRUBOOT_RUNS (default /var/tmp/niruboot-iso).
set -u
ISO_DIR=${1:?ISO directory}; shift
MIRROR='' JOBS=2 RUNS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --mirror) MIRROR=$2; shift ;;
    --jobs) JOBS=$2; shift ;;
    *) RUNS+=("$1") ;;
  esac
  shift
done
[ ${#RUNS[@]} -gt 0 ] || RUNS=(void-laptop-luks void-desktop-plain arch-laptop-luks arch-desktop-plain
                               debian-laptop-luks debian-desktop-plain)
OUT=${NIRUBOOT_RUNS:-/var/tmp/niruboot-iso}
mkdir -p "$OUT"
HERE=$(cd "$(dirname "$0")" && pwd)

one() { # NAME
  local d f e ts=n
  IFS=- read -r d f e <<< "$1"
  [ "$e" = luks ] && e=yes || e=no
  # The desktops say yes to Tailscale at the first login (the link is shown
  # and the login stopped), the laptops say no.
  [ "$f" = desktop ] && ts=y
  python3 "$HERE/iso-test.py" "$d" "$f" "$e" --iso "$ISO_DIR/$d.iso" --work "$OUT/$1" \
    --tailscale "$ts" ${MIRROR:+--mirror "$MIRROR"} > "$OUT/$1.out" 2>&1
}

for r in "${RUNS[@]}"; do
  while [ "$(jobs -rp | wc -l)" -ge "$JOBS" ]; do sleep 5; done
  one "$r" &
  sleep 30
done
wait
for r in "${RUNS[@]}"; do
  tail -n 1 "$OUT/$r.out"
done
