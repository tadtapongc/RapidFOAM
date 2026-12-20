#!/bin/bash
set -euo pipefail
cd "$1"
pattern="$2"
out="$3"
: > "$out"
for d in */; do
  d=${d%/}
  case "$d" in $pattern) ;; *) continue ;; esac
  jid=$(cd "$d" && sbatch --parsable run.sh)
  printf '%s\t%s\n' "$d" "$jid" >> "$out"
done
wc -l "$out"
head -2 "$out"
tail -2 "$out"
squeue -u tadtapongc -h | wc -l
