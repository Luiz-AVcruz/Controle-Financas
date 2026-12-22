"""Conciliação revisável de extratos bancários OFX."""

from collections import Counter
from pathlib import Path
import datetime as dt
import hashlib
import json
import re

from nucleo import exigir, canon, inteiro
from ofx import ler_ofx, identidade_ofx


def _diverge(snapshot, linha):
    """Compara a linha com o que foi guardado na conciliação anterior."""
    valor = snapshot.get("valor_centavos")
    if snapshot.get("_tipo") in ("cobranca", "ajuste") and inteiro(valor):
        valor = -valor
    return ("data" in snapshot and snapshot["data"] != linha["data"]) or (
        type(valor) is int and valor != linha["valor_centavos"]
    )


def revisar_extrato(b, caminho):
    doc = ler_ofx(caminho)
    exigir(doc["tipo"] == "conta", "Escolha um OFX de conta, não de cartão.")
    with b.trava():
        prova, estado = b._snapshot_verificado()
        exigir(prova["integridade"], "Extrato bloqueado por falha de integridade da base.")
        rs = estado["registros"]
        revisao = estado["auditoria"][-1]["sequencia"] if estado["auditoria"] else 0
        fontes = {
            r["dados"].get("sha256")
            for r in rs.values()
            if r["tipo"] == "fonte" and r["dados"].get("natureza") == "documento"
        }
        movimentos = [
            (rid, r)
            for rid, r in rs.items()
            if r["tipo"] in ("cobranca", "ajuste", "renda") and not r["dados"].get("anulado")
        ]
        processados = {}
        for rid, r in rs.items():
            if re.fullmatch(r"extrato-[0-9a-f]{64}", rid) and r["tipo"] == "fonte":
                try:
                    snapshot = json.loads(r["dados"].get("texto", "{}"))
                except (TypeError, ValueError):
                    snapshot = {}
                processados[rid[8:]] = (rid, snapshot if isinstance(snapshot, dict) else {})
            for origem in r["dados"].get("origens", []):
                marca = re.search(r"; FITID chave OFX ([0-9a-f]{64})$", origem.get("localizador", ""))
                if marca:
                    processados.setdefault(marca[1], (rid, dict(r["dados"], _tipo=r["tipo"])))
        vinculados = {rid for rid, _ in processados.values()}
        indice = {}
        for rid, reg in movimentos:
            d = reg["dados"]
            if rid in vinculados or d["moeda"] != "BRL" or not inteiro(d["valor_centavos"]):
                continue
            if reg["tipo"] != "renda" and d["meio"] != "direto":
                continue
            valor = d["valor_centavos"] if reg["tipo"] == "renda" else -d["valor_centavos"]
            indice.setdefault((d["data"], valor), []).append(
                {"id": rid, "tipo": reg["tipo"], "descricao": d["descricao"]}
            )
        fitids = Counter(linha["fitid"] for linha in doc["transacoes"])
        reconhecidos = set()
        linhas = []
        for linha in doc["transacoes"]:
            identidade = identidade_ofx(doc, linha)
            fitid_hash = hashlib.sha256(linha["fitid"].encode()).hexdigest()
            chave = hashlib.sha256((doc["conta_hash"] + "|" + fitid_hash).encode()).hexdigest()
            propria = hashlib.sha256((chave + "|" + identidade).encode()).hexdigest()
            repetido = fitids[linha["fitid"]] > 1
            revisar_fitid = False
            processado = processados.get(propria)
            if processado:
                chave = propria
            else:
                processado = processados.get(chave)
                if (
                    repetido
                    and processado
                    and (processado[0] in reconhecidos or _diverge(processado[1], linha))
                ):
                    processado = None
                    revisar_fitid = True
                # O banco repetiu o FITID em movimentos distintos. Cada linha recebe uma chave própria.
                if repetido and not processado:
                    chave = propria
            existente, snapshot = processado if processado else (None, {})
            if existente:
                reconhecidos.add(existente)
            valor = linha["valor_centavos"]
            candidatos = indice.get((linha["data"], valor), [])
            conflito = bool(existente and _diverge(snapshot, linha))
            linhas.append(
                dict(
                    linha,
                    identidade=identidade,
                    fitid_chave=chave,
                    existente=existente,
                    candidatos=candidatos,
                    conflito=conflito,
                    revisar_fitid=revisar_fitid,
                )
            )
        completa = doc["sha256"] in fontes and all(x["existente"] and not x["conflito"] for x in linhas)
        return {
            "arquivo": doc["arquivo"],
            "sha256": doc["sha256"],
            "conta_hash": doc["conta_hash"],
            "saldo_centavos": doc["saldo_centavos"],
            "linhas": linhas,
            "revisao": revisao,
            "ja_importado": completa,
        }


def preparar_extrato(b, caminho, pedido):
    leitura = revisar_extrato(b, caminho)
    exigir(pedido.get("sha256") == leitura["sha256"], "O extrato mudou. Leia o arquivo novamente.")
    exigir(not leitura["ja_importado"], "Este extrato OFX já está conciliado.")
    exigir(leitura["revisao"] == pedido.get("revisao"), "A base mudou. Leia o OFX novamente.")
    escolhas = pedido.get("linhas")
    exigir(
        isinstance(escolhas, list) and len(escolhas) == len(leitura["linhas"]),
        "Revise todas as linhas do OFX.",
    )
    rs = b.exportar()["registros"]
    sha = leitura["sha256"]
    fonte = next(
        (rid for rid, r in rs.items() if r["tipo"] == "fonte" and r["dados"].get("sha256") == sha),
        "ofx-" + sha,
    )
    itens = []
    if fonte not in rs:
        itens.append(
            dict(
                id=fonte,
                tipo="fonte",
                dados=dict(
                    natureza="documento",
                    data=dt.date.today().isoformat(),
                    arquivo=Path(caminho).name,
                    sha256=sha,
                ),
            )
        )
    declaracao = (
        "revisao-extrato-" + hashlib.sha256(canon([sha, leitura["revisao"], escolhas]).encode()).hexdigest()
    )
    origem_decisao = {
        "fonte": declaracao,
        "localizador": "Classificação confirmada durante revisão do extrato OFX",
    }
    processados = set()
    usados = set()
    despesas = rendas = devolucoes = reembolsos = transferencias = pagamentos = 0
    for linha, escolha in zip(leitura["linhas"], escolhas):
        exigir(isinstance(escolha, dict), "Decisão de importação inválida.")
        acao = escolha.get("acao")
        identidade = linha["identidade"]
        chave = linha["fitid_chave"]
        valor = linha["valor_centavos"]
        existente = linha["existente"]
        origem = {
            "fonte": fonte,
            "localizador": f"BANKTRANLIST; FITID {linha['fitid']}; conta OFX {leitura['conta_hash']}; identidade OFX {identidade}; FITID chave OFX {chave}",
        }
        if chave in processados:
            raise ValueError("Uma linha do OFX foi escolhida mais de uma vez.")
        processados.add(chave)
        if existente:
            exigir(
                acao in ("manter", "pendente", "ignorar"),
                "Este FITID já existe nesta conta. Confira a data e o valor antes de manter o vínculo.",
            )
            if acao in ("pendente", "ignorar") or linha["conflito"]:
                continue
            r = rs[existente]
            if r["tipo"] in ("cobranca", "ajuste", "renda") and origem not in r["dados"].get("origens", []):
                dados = dict(r["dados"], origens=[*r["dados"].get("origens", []), origem])
                itens.append(
                    dict(
                        id=existente,
                        tipo=r["tipo"],
                        dados=dados,
                        versao_esperada=r["versao"],
                        motivo="Vínculo com nova fotografia do extrato OFX",
                    )
                )
            continue
        rid = "extrato-" + chave
        exigir(rid not in rs, "Esta linha já foi conciliada. Releia o extrato.")
        if acao == "vincular":
            alvo = escolha.get("registro")
            exigir(
                alvo in {c["id"] for c in linha["candidatos"]},
                "Escolha um registro compatível para vincular.",
            )
            r = rs[alvo]
            exigir(alvo not in usados, "Um registro só pode ser vinculado a uma linha do extrato.")
            usados.add(alvo)
            dados = dict(r["dados"], origens=[*r["dados"].get("origens", []), origem])
            if r["tipo"] in ("cobranca", "ajuste"):
                dados["evidencia"] = "documentada"
            itens.append(
                dict(
                    id=alvo,
                    tipo=r["tipo"],
                    dados=dados,
                    versao_esperada=r["versao"],
                    motivo="Conciliação de extrato OFX",
                )
            )
        elif acao in ("transferencia", "pagamento", "devolucao", "ignorar"):
            rotulo = {
                "transferencia": "Transferência entre contas; excluída dos totais",
                "pagamento": "Pagamento; excluído dos totais",
                "devolucao": "Devolução de dívida/reembolso de terceiros; excluída sem baixa ou renda",
                "ignorar": "Movimento ignorado conforme revisão",
            }[acao]
            texto = canon(
                dict(
                    classificacao=rotulo,
                    fonte=sha,
                    data=linha["data"],
                    valor_centavos=valor,
                    descricao=linha["descricao"],
                    conta_hash=leitura["conta_hash"],
                    fitid_chave=chave,
                )
            )
            itens.append(
                dict(
                    id=rid,
                    tipo="fonte",
                    dados=dict(natureza="declaracao", data=dt.date.today().isoformat(), texto=texto),
                )
            )
            if acao == "transferencia":
                transferencias += 1
            if acao == "pagamento":
                pagamentos += 1
            if acao == "devolucao":
                devolucoes += 1
        elif acao == "despesa":
            exigir(valor < 0, "Despesa deve ser uma saída de dinheiro.")
            pessoal = escolha.get("pessoal_centavos")
            exigir(
                pessoal is None or (inteiro(pessoal) and 0 <= pessoal <= -valor),
                "Confira a parte pessoal da despesa.",
            )
            dados = dict(
                descricao=linha["descricao"],
                data=linha["data"],
                meio="direto",
                moeda="BRL",
                valor_centavos=-valor,
                pessoal_centavos=pessoal,
                evidencia="documentada",
                origens=[origem],
            )
            if pessoal is not None:
                dados.update(
                    contexto="Responsabilidade confirmada na revisão do extrato",
                    origens_contexto=[origem_decisao],
                )
            itens.append(dict(id="tx-" + identidade, tipo="cobranca", dados=dados))
            despesas += 1
        elif acao == "renda":
            exigir(valor > 0, "Renda deve ser uma entrada de dinheiro.")
            itens.append(
                dict(
                    id="tx-" + identidade,
                    tipo="renda",
                    dados=dict(
                        descricao=linha["descricao"],
                        data=linha["data"],
                        valor_centavos=valor,
                        moeda="BRL",
                        origens=[origem],
                    ),
                )
            )
            rendas += 1
        elif acao == "reembolso":
            exigir(valor > 0, "Devolução deve ser uma entrada de dinheiro.")
            pessoal = escolha.get("pessoal_centavos")
            exigir(
                pessoal is None or (inteiro(pessoal) and 0 <= pessoal <= valor),
                "Confira a parte pessoal do reembolso.",
            )
            dados = dict(
                descricao=linha["descricao"],
                data=linha["data"],
                meio="direto",
                moeda="BRL",
                valor_centavos=-valor,
                pessoal_centavos=None if pessoal is None else -pessoal,
                natureza="estorno",
                evidencia="documentada",
                origens=[origem],
            )
            if pessoal is not None:
                dados.update(
                    contexto="Responsabilidade confirmada na revisão do extrato",
                    origens_contexto=[origem_decisao],
                )
            itens.append(dict(id="tx-" + identidade, tipo="ajuste", dados=dados))
            reembolsos += 1
        elif acao == "pendente":
            continue
        else:
            raise ValueError(
                "Classifique a linha como despesa, renda, reembolso, devolução, transferência, pagamento, vínculo, ignorar ou pendente."
            )
    itens.append(
        dict(
            id=declaracao,
            tipo="fonte",
            dados=dict(
                natureza="declaracao",
                data=dt.date.today().isoformat(),
                texto=canon(
                    dict(arquivo=leitura["arquivo"], despesas=despesas, rendas=rendas, linhas=escolhas)
                ),
            ),
        )
    )
    lote = {"id": "importacao-" + declaracao, "registros": itens}
    prova = b.preparar(lote, Path(caminho).parent, revisao=leitura["revisao"])
    previa = [
        {"id": i["id"], "antes": rs.get(i["id"], {}).get("dados"), "depois": i["dados"]}
        for i in itens
        if i["id"] != declaracao and i["tipo"] != "fonte"
    ]
    resumo = {
        "quantidade_linhas": len(leitura["linhas"]),
        "despesas": despesas,
        "rendas": rendas,
        "reembolsos": reembolsos,
        "devolucoes_excluidas": devolucoes,
        "transferencias_excluidas": transferencias,
        "pendentes": sum(e.get("acao") == "pendente" for e in escolhas),
        "novas_despesas_centavos": sum(
            i["dados"]["valor_centavos"]
            for i in itens
            if i["tipo"] in ("cobranca", "ajuste") and "versao_esperada" not in i
        ),
        "nova_renda_centavos": sum(
            i["dados"]["valor_centavos"] for i in itens if i["tipo"] == "renda" and "versao_esperada" not in i
        ),
        "ignoradas": sum(e.get("acao") == "ignorar" for e in escolhas),
        "mantidas": sum(e.get("acao") == "manter" for e in escolhas),
        "vinculos": sum(e.get("acao") == "vincular" for e in escolhas),
        "pagamentos_excluidos": pagamentos,
        "saldo_centavos": leitura["saldo_centavos"],
    }
    return {
        "lote": lote,
        "revisao": leitura["revisao"],
        "resumo": resumo,
        "previa": previa,
        "avisos": prova["avisos"],
    }
