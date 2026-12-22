#!/usr/bin/env python3
"""Comandos locais. Regras, banco e recuperação em nucleo.py."""

import argparse
import json
import sys
import sqlite3
from pathlib import Path
from nucleo import Base, restaurar
from apresentacao import resumo, resumo_acertos, resumo_posicao, resumo_aulas


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--raiz", type=Path, default=Path(__file__).resolve().parent)
    p.add_argument("--backups", type=Path, default=Path.home() / "Misc/Backups/Finanças")
    sub = p.add_subparsers(dest="comando", required=True)
    sub.add_parser("iniciar")
    for command in ("preparar", "aplicar"):
        sub.add_parser(command).add_argument("lote", type=Path)
    q = sub.add_parser("mes")
    q.add_argument("mes")
    q.add_argument("--markdown", action="store_true")
    for command in ("renda", "destinacao"):
        sub.add_parser(command).add_argument("mes")
    q = sub.add_parser("posicao")
    q.add_argument("id")
    q.add_argument("--markdown", action="store_true")
    sub.add_parser("aulas").add_argument("--markdown", action="store_true")
    sub.add_parser("acertos").add_argument("--markdown", action="store_true")
    sub.add_parser("historico")
    sub.add_parser("verificar")
    sub.add_parser("exportar")
    sub.add_parser("backup")
    q = sub.add_parser("restaurar")
    q.add_argument("arquivo", type=Path)
    q.add_argument("destino", type=Path)
    a = p.parse_args()
    try:
        b = Base(a.raiz, a.backups)
        if a.comando == "restaurar":
            result = restaurar(a.arquivo, a.destino)
        elif a.comando == "iniciar":
            result = b.iniciar()
        elif a.comando in ("preparar", "aplicar"):
            # Paths in batches are relative to the batch itself, never the shell cwd.
            batch = json.loads(a.lote.read_text())
            result = getattr(b, a.comando)(batch, a.lote.resolve().parent)
        elif a.comando == "mes":
            result = b.mes(a.mes)
        elif a.comando in ("renda", "destinacao"):
            result = getattr(b, a.comando)(a.mes)
        elif a.comando == "posicao":
            result = b.posicao(a.id)
        else:
            result = getattr(b, a.comando)()
        if a.comando == "mes" and a.markdown:
            print(resumo(result), end="")
        elif a.comando == "aulas" and a.markdown:
            print(resumo_aulas(result), end="")
        elif a.comando == "posicao" and a.markdown:
            print(resumo_posicao(result), end="")
        elif a.comando == "acertos" and a.markdown:
            print(resumo_acertos(result), end="")
        else:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        if a.comando == "verificar" and not result["ok"]:
            return 1
        return 0
    except (ValueError, OSError, KeyError, TypeError, sqlite3.Error) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
