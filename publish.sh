#!/usr/bin/env bash
# Regenerer den statiske rapportsiden og publiser til GitHub Pages (gren main).
# Brukes etter at en kjøring er ferdig skåret.
#
#   ./publish.sh
#   ./publish.sh "Oppdater rapport etter run-2026-11-30-01"
#
# Skriptet tar ikke med mapper under results/ som starter med _ (verktøytester)
# eller kjøringer uten summary.json (ufullstendige kjøringer).

set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

if [[ ! -f report.py ]]; then
  echo "Finner ikke report.py i $ROOT" >&2
  exit 1
fi

python3 report.py

# Ikke stag ufullstendige kjøringer eller interne tester
# (git add -A ville ellers tatt med tomme/delvise resultmapper).
git add -- . ':!results/_pipeline-selftest' ':!results/_pipeline-selftest/**'
# Fjern ufullstendige kjøre-mapper fra indeksen hvis de ble lagt til
if [[ -d results ]]; then
  while IFS= read -r -d '' dir; do
    name="$(basename "$dir")"
    if [[ "$name" == _* ]]; then
      git rm -r --cached --ignore-unmatch -- "results/$name" >/dev/null 2>&1 || true
      continue
    fi
    if [[ ! -f "$dir/summary.json" ]]; then
      git rm -r --cached --ignore-unmatch -- "results/$name" >/dev/null 2>&1 || true
    fi
  done < <(find results -mindepth 1 -maxdepth 1 -type d -print0)
fi

git add index.html report.html README.md benchmark.json scoring.md score.py report.py prompts_for_run.txt examples results/.gitkeep .gitignore .nojekyll publish.sh
# Legg til ferdige kjøringer
if [[ -d results ]]; then
  while IFS= read -r -d '' dir; do
    name="$(basename "$dir")"
    if [[ "$name" != _* && -f "$dir/summary.json" ]]; then
      git add -- "results/$name"
    fi
  done < <(find results -mindepth 1 -maxdepth 1 -type d -print0)
fi

if git diff --cached --quiet; then
  echo "Ingen endringer å publisere."
  exit 0
fi

msg="${1:-Oppdater KI-sikkerhetsbenchmark-rapport}"
git commit -m "$msg"
git push origin main
echo "Pushet til origin/main. GitHub Pages oppdateres typisk i løpet av ett til to minutter."
echo "Side: https://tussienorway.github.io/ki-sikkerhetsbenchmark/"
