#!/bin/sh
set -eu
repo=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT HUP INT TERM
mkdir -m 700 "$tmp/base"
python3 "$repo/financeiro.py" --raiz "$tmp/base" --backups "$tmp/backups" iniciar
python3 "$repo/financeiro.py" --raiz "$tmp/base" --backups "$tmp/backups" preparar "$repo/exemplos/lote-sintetico.json"
python3 "$repo/financeiro.py" --raiz "$tmp/base" --backups "$tmp/backups" aplicar "$repo/exemplos/lote-sintetico.json"
python3 "$repo/financeiro.py" --raiz "$tmp/base" --backups "$tmp/backups" verificar
python3 "$repo/financeiro.py" --raiz "$tmp/base" --backups "$tmp/backups" mes 2026-11
python3 "$repo/financeiro.py" --raiz "$tmp/base" --backups "$tmp/backups" mes 2026-11 --markdown
if [ "${1:-}" = "--desktop" ]; then
    XDG_DATA_HOME="$tmp/data" XDG_CONFIG_HOME="$tmp/config" \
        dbus-run-session -- cargo run --locked --manifest-path "$repo/app/src-tauri/Cargo.toml" -- \
        --raiz "$tmp/base" --backups "$tmp/backups"
fi
