"""Servidor opcional por stdio. A base é escolhida ao iniciar e não pelo cliente."""

import argparse
from pathlib import Path
from typing import Literal
from mcp.server.fastmcp import FastMCP
from app_bridge import preparar
from nucleo import Base, exigir, mesval


def criar_servidor(base):
    servidor = FastMCP("Finanças")

    @servidor.tool()
    def consultar(
        consulta: Literal["mes", "renda", "destinacao", "acertos", "verificar"], mes: str | None = None
    ) -> dict[str, object]:
        """Consulta dados locais. Mês em AAAA-MM para mes, renda e destinacao."""
        if consulta in ("acertos", "verificar"):
            return getattr(base, consulta)()
        return getattr(base, consulta)(mesval(mes))

    @servidor.tool()
    def previa(pedido: dict) -> dict[str, object]:
        """Valida um pedido do desktop e mostra mudanças e avisos sem aplicar o lote."""
        exigir(base.verificar()["integridade"], "Base inválida")
        resultado = preparar(base, pedido)
        return {"previa": resultado["previa"], "avisos": resultado["avisos"]}

    return servidor


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raiz", type=Path, required=True)
    parser.add_argument("--backups", type=Path, required=True)
    opcoes = parser.parse_args()
    base = Base(opcoes.raiz, opcoes.backups)
    if not base.db.is_file():
        parser.error("Base não iniciada")
    criar_servidor(base).run(transport="stdio")
