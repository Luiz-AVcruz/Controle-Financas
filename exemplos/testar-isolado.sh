#!/bin/sh
set -eu
repo=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT HUP INT TERM
mkdir -m 700 "$tmp/base"
python "$repo/financeiro.py" --raiz "$tmp/base" --backups "$tmp/backups" iniciar
python "$repo/financeiro.py" --raiz "$tmp/base" --backups "$tmp/backups" preparar "$repo/exemplos/lote-sintetico.json"
python "$repo/financeiro.py" --raiz "$tmp/base" --backups "$tmp/backups" aplicar "$repo/exemplos/lote-sintetico.json"
python "$repo/financeiro.py" --raiz "$tmp/base" --backups "$tmp/backups" verificar
python "$repo/financeiro.py" --raiz "$tmp/base" --backups "$tmp/backups" mes 2026-11
python "$repo/financeiro.py" --raiz "$tmp/base" --backups "$tmp/backups" mes 2026-11 --markdown
