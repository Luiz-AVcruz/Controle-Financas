"""Leitura local e conciliação revisável de faturas OFX."""

from pathlib import Path
from decimal import Decimal, InvalidOperation
import datetime as dt
import hashlib
import html
import re
from nucleo import exigir, data, canon, inteiro


def identidade_ofx(documento, linha):
    identidade = {k: v for k, v in linha.items() if k != "ordem"}
    return hashlib.sha256((documento["conta_hash"] + "|" + canon(identidade)).encode()).hexdigest()[:28]


def ler_ofx(caminho):
    p = Path(caminho)
    bruto = p.read_bytes()
    # Estes exports são UTF-8. Outros encodings exigem adaptação explícita.
    try:
        texto = bruto.decode("utf-8-sig")
    except UnicodeError as exc:
        raise ValueError("OFX com codificação incompatível. Use um arquivo UTF-8.") from exc
    exigir("<OFX>" in texto and "</OFX>" in texto, "OFX incompleto")

    def tag(bloco, nome, obrigatorio=True):
        valores = re.findall(r"<" + nome + r">([^<\r\n]*)", bloco)
        exigir(len(valores) == 1 if obrigatorio else len(valores) <= 1, f"Tag ausente ou repetida: {nome}")
        return html.unescape(valores[0].strip()) if valores else None

    def dia(v):
        exigir(bool(re.fullmatch(r"\d{8}(?:\d{6})?(?:\.\d+)?(?:\[[^\]]+\])?", v)), "Data OFX inválida")
        return data(v[:4] + "-" + v[4:6] + "-" + v[6:8]).isoformat()

    def centavos(v):
        try:
            d = Decimal(v)
        except InvalidOperation:
            raise ValueError("Valor OFX inválido")
        exigir(
            d.is_finite() and abs(d) <= Decimal("90071992547409.91"),
            "Valor OFX fora do limite seguro em centavos",
        )
        exigir(d * 100 == (d * 100).to_integral_value(), "OFX exige valor exato em centavos")
        return int(d * 100)

    conta = tag(texto, "ACCTID")
    cartao = "<CCSTMTRS>" in texto
    exigir(bool(conta), "OFX sem identificação da conta")
    exigir(cartao or "<STMTRS>" in texto, "Tipo OFX não suportado")
    moeda = tag(texto, "CURDEF")
    exigir(moeda == "BRL", "Somente OFX em BRL é suportado")
    blocos = re.findall(r"<STMTTRN>(.*?)</STMTTRN>", texto, re.S)
    exigir(len(blocos) == texto.count("<STMTTRN>") and bool(blocos), "Transações incompletas/vazias")
    rows = []
    vistos = set()
    for n, b in enumerate(blocos, 1):
        fitid = tag(b, "FITID")
        exigir(bool(fitid), "FITID ausente")
        descricao = tag(b, "MEMO", False) or tag(b, "NAME", False)
        exigir(bool(descricao), "Transação sem descrição")
        row = {
            "fitid": fitid,
            "data": dia(tag(b, "DTPOSTED")),
            "valor_centavos": centavos(tag(b, "TRNAMT")),
            "descricao": descricao,
            "tipo_ofx": tag(b, "TRNTYPE"),
        }
        assinatura = canon(row)
        exigir(assinatura not in vistos, "Transação integralmente duplicada: exige conferência manual")
        vistos.add(assinatura)
        rows.append(dict(row, ordem=n))
    ledger = re.findall(r"<LEDGERBAL>(.*?)</LEDGERBAL>", texto, re.S)
    exigir(len(ledger) == 1, "Saldo de referência ausente/duplicado")
    if not cartao:
        conta = canon([tag(texto, "BANKID", False), tag(texto, "BRANCHID", False), conta])
    chave = hashlib.sha256((("cartao" if cartao else "conta") + "|" + conta).encode()).hexdigest()
    return {
        "arquivo": p.name,
        "sha256": hashlib.sha256(bruto).hexdigest(),
        "tipo": "cartao" if cartao else "conta",
        "conta_hash": chave,
        "inicio": dia(tag(texto, "DTSTART")),
        "fim_declarado": dia(tag(texto, "DTEND")),
        "saldo_centavos": centavos(tag(ledger[0], "BALAMT")),
        "saldo_data_declarada": dia(tag(ledger[0], "DTASOF")),
        "moeda": moeda,
        "transacoes": rows,
    }


def revisar_fatura(b, caminho, vencimento):
    """Lê a fotografia e oferece correspondências sem declarar novos gastos."""
    data(vencimento)
    doc = ler_ofx(caminho)
    exigir(doc["tipo"] == "cartao", "Escolha um OFX de cartão para importar uma fatura.")
    with b.trava():
        return _revisar_fatura(b, doc, vencimento)


def _revisar_fatura(b, doc, vencimento):
    estado = b.exportar()
    rs = estado["registros"]
    revisao = estado["auditoria"][-1]["sequencia"] if estado["auditoria"] else 0
    fatura = rs.get("fatura-ofx-" + doc["sha256"]) or rs.get("fatura-aberta-" + doc["sha256"][:20])
    if fatura:
        exigir(fatura["dados"]["vencimento"] == vencimento, "Este OFX já tem outro vencimento na base.")
        if not fatura["dados"].get("linhas_pendentes"):
            return {"ja_importado": True}
    previsoes = []
    for item in b._mes(vencimento[:7])["previsoes_mes_e_tres_seguintes"]:
        if item["data"][:7] != vencimento[:7] or item.get("moeda") != "BRL":
            continue
        rid = item["origem"]
        r = rs[rid]
        if r["tipo"] in ("compra", "compromisso"):
            previsao = dict(
                id_registro=rid,
                descricao=r["dados"]["descricao"],
                data=item["data"],
                valor_integral_centavos=item.get("valor_integral_centavos"),
                pessoal_centavos=item.get("pessoal_centavos"),
            )
            if r["tipo"] == "compra":
                previsao["parcela"] = item["parcela"]
            else:
                previsao["ocorrencia"] = item["data"]
            previsoes.append(previsao)
    realizadas = {
        r["dados"]["previsao"]
        for r in rs.values()
        if r["tipo"] == "cobranca" and not r["dados"].get("anulado") and "previsao" in r["dados"]
    }
    for rid, r in rs.items():
        x = r["dados"]
        if (
            r["tipo"] == "previsao"
            and rid not in realizadas
            and not x.get("anulado")
            and x["mes"] == vencimento[:7]
            and x["referencia"] == "financeira"
            and x["moeda"] == "BRL"
        ):
            previsoes.append(
                dict(
                    id_registro=rid,
                    descricao=x["descricao"],
                    data=x.get("data"),
                    valor_integral_centavos=x["valor_centavos"],
                    pessoal_centavos=x["pessoal_centavos"],
                )
            )

    movimentos = [
        (rid, r)
        for rid, r in rs.items()
        if r["tipo"] in ("cobranca", "ajuste")
        and not r["dados"].get("anulado")
        and r["dados"]["meio"] == "cartao"
        and r["dados"]["moeda"] == "BRL"
    ]
    fitids_pedidos = {linha["fitid"] for linha in doc["transacoes"]}
    conhecidos = {}
    fitids_conhecidos = {}
    documentos_fontes = {}

    def documento_fonte(fonte_id):
        if fonte_id in documentos_fontes:
            return documentos_fontes[fonte_id]
        fonte = rs.get(fonte_id)
        if not fonte or fonte["tipo"] != "fonte" or fonte["dados"].get("natureza") != "documento":
            documentos_fontes[fonte_id] = None
            return None
        dados = fonte["dados"]
        sha = dados.get("sha256")
        armazenado = dados.get("armazenado")
        if (
            not isinstance(sha, str)
            or not re.fullmatch(r"[0-9a-f]{64}", sha)
            or armazenado != "fontes/" + sha
        ):
            documentos_fontes[fonte_id] = None
            return None
        try:
            doc = ler_ofx(b.raiz / armazenado)
            if doc["sha256"] != sha or doc["tipo"] != "cartao":
                doc = None
        except (OSError, ValueError, KeyError, TypeError):
            doc = None
        documentos_fontes[fonte_id] = doc
        return doc

    for rid, r in movimentos:
        if rid.startswith("tx-"):
            conhecidos.setdefault(rid[3:], set()).add(rid)
        for o in r["dados"]["origens"]:
            marca = re.search(r"; identidade OFX ([0-9a-f]{28})$", o["localizador"])
            if marca:
                conhecidos.setdefault(marca[1], set()).add(rid)
            conta = re.search(
                r"; conta OFX ([0-9a-f]{64}); FITID OFX ([0-9a-f]{64}); identidade OFX [0-9a-f]{28}$",
                o["localizador"],
            )
            if conta:
                fitids_conhecidos.setdefault((conta[1], conta[2]), set()).add(rid)
                continue
            antiga = re.fullmatch(
                r"STMTTRN #(\d+); FITID (.*); identidade OFX ([0-9a-f]{28})", o["localizador"]
            )
            if antiga:
                doc_fonte = documento_fonte(o["fonte"])
                ordem = int(antiga[1])
                if doc_fonte and 1 <= ordem <= len(doc_fonte["transacoes"]):
                    transacao = doc_fonte["transacoes"][ordem - 1]
                    if transacao["fitid"] == antiga[2] and identidade_ofx(doc_fonte, transacao) == antiga[3]:
                        fitid_hash = hashlib.sha256(transacao["fitid"].encode()).hexdigest()
                        fitids_conhecidos.setdefault((doc_fonte["conta_hash"], fitid_hash), set()).add(rid)
    linhas = []
    for linha in doc["transacoes"]:
        identidade = identidade_ofx(doc, linha)
        valor = -linha["valor_centavos"]
        exatos = conhecidos.get(identidade, set())
        exigir(len(exatos) <= 1, "A mesma linha OFX aponta para mais de um registro. Confira a base.")
        existente = next(iter(exatos), None)
        if existente:
            exigir(
                rs[existente]["dados"]["vencimento"] == vencimento,
                "Uma linha já importada tem outro vencimento. Confira a fatura cadastrada.",
            )
        else:
            antigo = rs.get("tx-" + identidade)
            exigir(
                not antigo or antigo["dados"].get("anulado"),
                "Uma linha já importada tem outro vencimento. Confira a fatura cadastrada.",
            )
        tipo = linha["tipo_ofx"].upper()
        nome = linha["descricao"].casefold()
        fitid_hash = hashlib.sha256(linha["fitid"].encode()).hexdigest()
        mesmo_fitid = fitids_conhecidos.get((doc["conta_hash"], fitid_hash), set())
        revisar_fitid = bool(mesmo_fitid and not existente)
        registros_fitid_suspeitos = [
            {
                "descricao": rs[rid]["dados"]["descricao"],
                "data": rs[rid]["dados"]["data"],
                "valor_centavos": rs[rid]["dados"]["valor_centavos"],
            }
            for rid in sorted(mesmo_fitid)
        ]
        if valor == 0:
            sugestao = "pendente"
        elif valor > 0:
            sugestao = (
                ""
                if tipo in ("CREDIT", "REFUND") or nome.startswith(("estorno", "pagamento recebido"))
                else "cobranca"
            )
        elif nome in ("pagamento recebido", "pagamento de fatura", "pagamento da fatura"):
            sugestao = "pagamento"
        elif nome.startswith("estorno"):
            sugestao = "estorno"
        elif tipo == "REFUND":
            sugestao = "estorno"
        else:
            sugestao = ""
        forcar_revisao = bool(
            existente
            and (
                rs[existente]["dados"]["valor_centavos"] != valor
                or rs[existente]["dados"]["data"] != linha["data"]
            )
        )
        if forcar_revisao:
            sugestao = "pendente"
        elif revisar_fitid:
            sugestao = ""
        candidatos = [
            {"id": rid, "descricao": r["dados"]["descricao"], "tipo": r["tipo"]}
            for rid, r in movimentos
            if r["dados"]["vencimento"] == vencimento
            and r["dados"]["data"] == linha["data"]
            and r["dados"]["valor_centavos"] == valor
        ]
        if candidatos and not existente:
            sugestao = ""
        linhas.append(
            dict(
                linha,
                valor_integral_centavos=valor,
                existente=existente,
                identidade=identidade,
                conflito=forcar_revisao,
                revisar_fitid=revisar_fitid,
                registros_fitid_suspeitos=registros_fitid_suspeitos,
                pessoal_centavos=rs[existente]["dados"].get("pessoal_centavos") if existente else None,
                sugestao=sugestao,
                candidatos=candidatos,
            )
        )
    return {
        "arquivo": doc["arquivo"],
        "sha256": doc["sha256"],
        "conta_hash": doc["conta_hash"],
        "saldo_centavos": -doc["saldo_centavos"],
        "linhas": linhas,
        "previsoes": previsoes,
        "revisao": revisao,
    }


def preparar_fatura(b, caminho, pedido):
    vencimento = pedido.get("vencimento")
    leitura = revisar_fatura(b, caminho, vencimento)
    exigir(not leitura.get("ja_importado"), "Este OFX já está registrado.")
    exigir(pedido.get("sha256") == leitura["sha256"], "A fatura mudou. Leia o arquivo novamente.")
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
        "revisao-ofx-" + hashlib.sha256(canon([sha, leitura["revisao"], escolhas]).encode()).hexdigest()
    )
    origem_decisao = {
        "fonte": declaracao,
        "localizador": "Classificação e responsabilidade confirmadas durante a revisão do OFX",
    }
    componentes = []
    usados = set()
    parcelas_usadas = set()
    pendentes = 0
    subtotal = 0
    for linha, escolha in zip(leitura["linhas"], escolhas):
        exigir(isinstance(escolha, dict), "Decisão de importação inválida.")
        acao = escolha.get("acao")
        valor = linha["valor_integral_centavos"]
        existente = linha["existente"]
        fitid_hash = hashlib.sha256(linha["fitid"].encode()).hexdigest()
        origem = {
            "fonte": fonte,
            "localizador": f"STMTTRN #{linha['ordem']}; FITID {linha['fitid']}; conta OFX {leitura['conta_hash']}; FITID OFX {fitid_hash}; identidade OFX {linha['identidade']}",
        }
        if acao == "pendente":
            pendentes += 1
            continue
        if existente:
            exigir(
                acao == "manter" and not linha["conflito"],
                "Confira o lançamento já registrado antes de conciliar.",
            )
        if acao == "pagamento":
            exigir(valor < 0, "Pagamento da fatura deve ser um crédito.")
            continue
        rid = existente or escolha.get("registro")
        if acao == "vincular" or existente:
            exigir(
                isinstance(rid, str) and (rid in {c["id"] for c in linha["candidatos"]} or rid == existente),
                "Escolha um registro disponível para esta linha.",
            )
            r = rs[rid]
            dados = dict(r["dados"])
            tipo = r["tipo"]
            if origem not in dados["origens"]:
                dados.update(origens=[*dados["origens"], origem], evidencia="documentada")
                itens.append(
                    dict(
                        id=rid,
                        tipo=tipo,
                        dados=dados,
                        versao_esperada=r["versao"],
                        motivo="Conciliação de fatura OFX",
                    )
                )
        else:
            exigir(
                (valor > 0 and acao in ("cobranca", "juros", "ajuste"))
                or (valor < 0 and acao in ("estorno", "desconto", "ajuste")),
                "Classifique o movimento antes de salvar.",
            )
            rid = "tx-" + linha["identidade"]
            exigir(rid not in rs, "Esta linha já foi registrada. Confira o lançamento antes de continuar.")
            pessoal = escolha.get("pessoal_centavos")
            exigir(
                pessoal is None or (inteiro(pessoal) and 0 <= pessoal <= abs(valor)),
                "Confira a parte pessoal da linha.",
            )
            dados = dict(
                descricao=linha["descricao"],
                data=linha["data"],
                vencimento=vencimento,
                meio="cartao",
                moeda="BRL",
                valor_centavos=valor,
                evidencia="documentada",
                origens=[origem],
                pessoal_centavos=(-pessoal if valor < 0 else pessoal) if pessoal is not None else None,
            )
            tipo = "cobranca" if acao == "cobranca" else "ajuste"
            if tipo == "ajuste":
                dados["natureza"] = "outro" if acao == "ajuste" else acao
            if pessoal is not None:
                dados.update(
                    contexto="Responsabilidade confirmada na revisão do OFX",
                    origens_contexto=[origem_decisao],
                )
            indice = escolha.get("previsao")
            if indice is not None:
                exigir(
                    tipo == "cobranca"
                    and inteiro(indice)
                    and 0 <= indice < len(leitura["previsoes"])
                    and indice not in parcelas_usadas,
                    "Escolha uma previsão disponível para esta cobrança.",
                )
                parcelas_usadas.add(indice)
                previsao = leitura["previsoes"][indice]
                from cadastros import construir

                pedido_prev = dict(
                    operacao="registrar_previsao",
                    id=previsao["id_registro"],
                    versao=rs[previsao["id_registro"]]["versao"],
                    data=linha["data"],
                    meio="cartao",
                    vencimento=vencimento,
                    valor_centavos=valor,
                    pessoal_centavos=pessoal,
                )
                pedido_prev.update({k: previsao[k] for k in ("parcela", "ocorrencia") if k in previsao})
                vinculo = construir(b, pedido_prev)["registros"][-1]["dados"]
                dados.update(
                    {
                        k: vinculo[k]
                        for k in ("compra", "parcela", "compromisso", "ocorrencia", "previsao")
                        if k in vinculo
                    }
                )
            itens.append(dict(id=rid, tipo=tipo, dados=dados))
        exigir(rid not in usados, "Um lançamento só pode ser associado a uma linha desta fatura.")
        usados.add(rid)
        componentes.append({"registro": rid})
        subtotal += valor

    saldo = leitura["saldo_centavos"]
    exigir(
        subtotal == saldo or pedido.get("aceitar_diferenca") is True,
        "Confirme a diferença entre os itens e o saldo informado antes de continuar.",
    )
    fid = "fatura-ofx-" + sha
    dados = dict(
        descricao="Fatura de cartão",
        vencimento=vencimento,
        total_centavos=saldo,
        componentes=componentes,
        origens=[{"fonte": fonte, "localizador": "BANKTRANLIST/LEDGERBAL"}, origem_decisao],
        linhas_pendentes=pendentes,
    )
    item = dict(id=fid, tipo="fatura", dados=dados)
    if fid in rs:
        item.update(versao_esperada=rs[fid]["versao"], motivo="Revisão de linhas pendentes da fatura")
    itens.extend(
        [
            item,
            dict(
                id=declaracao,
                tipo="fonte",
                dados=dict(
                    natureza="declaracao",
                    data=dt.date.today().isoformat(),
                    texto=canon(
                        dict(
                            vencimento=vencimento,
                            subtotal_centavos=subtotal,
                            saldo_centavos=saldo,
                            linhas=escolhas,
                        )
                    ),
                ),
            ),
        ]
    )
    lote = {"id": "importacao-" + declaracao, "registros": itens}
    prova = b.preparar(lote, Path(caminho).parent, revisao=leitura["revisao"])
    resumo = {
        "vencimento": vencimento,
        "valor_centavos": saldo,
        "subtotal_centavos": subtotal,
        "linhas_pendentes": pendentes,
        "quantidade_lancamentos": len(componentes),
    }
    previa = [
        {"id": i["id"], "antes": rs.get(i["id"], {}).get("dados"), "depois": i["dados"]}
        for i in itens
        if i["id"] != declaracao
    ]
    return {
        "lote": lote,
        "revisao": leitura["revisao"],
        "resumo": resumo,
        "previa": previa,
        "avisos": prova["avisos"],
    }
