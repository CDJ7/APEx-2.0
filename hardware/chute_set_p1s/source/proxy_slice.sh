#!/usr/bin/env bash
# usage: proxy_slice.sh out.gcode file.stl [extra prusa options...]; prints grams, support grams, time
set -e
S="$(cd "$(dirname "$0")" && pwd)"   # this folder (holds p1s_proxy.ini)
out=$1; shift; f=$1; shift
prusa-slicer --export-gcode --load $S/p1s_proxy.ini --dont-arrange "$@" -o "$out" "$f" >"$out.log" 2>&1 || { tail -5 "$out.log"; exit 1; }
g=$(grep -m1 "^; total filament used \[g\]" "$out" | awk -F= '{print $2}')
t=$(grep -m1 "^; estimated printing time (normal mode)" "$out" | awk -F= '{print $2}')
# support material share from feature tags
sup=$(awk '/^;TYPE:/{t=$0} /^G1 .*E[0-9.]+/{ if (match($0,/E[0-9.]+/)) { e=substr($0,RSTART+1,RLENGTH-1); if (t ~ /Support/) s+=e; a+=e } } END{ printf "%.1f", (a>0? 100*s/a:0) }' "$out")
echo "$(basename $f): ${g} g, support ${sup}% of extrusion, time${t}"
