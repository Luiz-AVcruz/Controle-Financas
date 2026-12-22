"""Preparação de lotes para operações de aulas."""

import copy
import datetime as dt
import uuid

from aulas_calendario import ESTADOS, _ciclo_fixo, _d, _regra_em, _sessao_id


def construir_aulas(base, pedido):
    """Prepara lote auditável para configuração, presença e crédito pago."""
    from nucleo import exigir, inteiro, data

    rs = base.exportar()["registros"]
    op = pedido.get("operacao")
    motivo = pedido.get("motivo")
    exigir(isinstance(motivo, str) and len(motivo.strip()) >= 4, "Informe o motivo da alteração")
    uid = uuid.uuid4().hex
    source_id = "declaracao-aulas-" + uid
    source = {
        "id": source_id,
        "tipo": "fonte",
        "dados": {
            "natureza": "declaracao",
            "data": dt.date.today().isoformat(),
            "texto": motivo + "\n" + __import__("json").dumps(pedido, ensure_ascii=False),
        },
    }
    origin = {"fonte": source_id, "localizador": motivo}
    entries = [source]

    def record(rid, typ=None):
        exigir(rid in rs, "Registro não encontrado")
        r = rs[rid]
        if typ:
            exigir(r["tipo"] == typ, "Tipo de registro incompatível")
        exigir(not r["dados"].get("anulado"), "Registro anulado")
        return r

    def version(rid, value):
        r = record(rid)
        exigir(inteiro(value) and value == r["versao"], "Registro mudou; atualize os dados")
        return r

    def correct(rid, dados, reason=motivo):
        entries.append(
            dict(id=rid, tipo=rs[rid]["tipo"], dados=dados, versao_esperada=rs[rid]["versao"], motivo=reason)
        )

    aulas_id = pedido.get("aulas_id")
    teacher = record(aulas_id, "aulas")
    version(aulas_id, pedido.get("versao"))
    # Compare-and-swap marker: even operations creating only child events bump
    # the parent revision. This rejects stale concurrent payments and absolute
    # balance corrections without changing the baseline snapshot's values.
    correct(aulas_id, copy.deepcopy(teacher["dados"]), motivo)
    agpair = next(
        (
            (i, r)
            for i, r in rs.items()
            if r["tipo"] == "agenda_aulas"
            and r["dados"]["aulas"] == aulas_id
            and not r["dados"].get("anulado")
        ),
        None,
    )
    if op == "configurar_cobranca_aulas":
        plano = dict(pedido["plano"])
        data(plano.get("inicio"))
        dados = entries[-1]["dados"]
        planos = dados.get("planos_cobranca", [])
        exigir(
            not planos or plano["inicio"] >= planos[-1]["inicio"],
            "Use uma data igual ou posterior à última configuração",
        )
        dados["planos_cobranca"] = [p for p in planos if p["inicio"] != plano["inicio"]] + [plano]
    elif op == "configurar_aulas":
        x = dict(
            aulas=aulas_id,
            inicio=pedido.get("inicio"),
            dias_semana=pedido.get("dias_semana"),
            pausas=pedido.get("pausas", []),
            origens=[origin],
        )
        if agpair:
            rid, old = agpair
            exigir(
                inteiro(pedido.get("agenda_versao")) and pedido["agenda_versao"] == old["versao"],
                "Agenda mudou; atualize os dados",
            )
            x["origens"] = list(old["dados"]["origens"]) + [origin]
            regras = copy.deepcopy(old["dados"].get("regras", []))
            if "vigencia" in pedido:
                vigencia = pedido["vigencia"]
                data(vigencia)
                exigir(
                    not regras or vigencia >= regras[-1]["inicio"],
                    "Use uma data igual ou posterior à última mudança",
                )
                x["inicio"] = old["dados"]["inicio"]
                x["dias_semana"] = old["dados"]["dias_semana"]
                regras = [r for r in regras if r["inicio"] != vigencia]
                regras.append(
                    dict(
                        inicio=vigencia,
                        dias_semana=pedido.get("dias_semana"),
                        intervalo=pedido.get("intervalo"),
                        valor_centavos=pedido.get("valor_centavos"),
                    )
                )
            if regras:
                x["regras"] = regras
            correct(rid, x)
        else:
            if "vigencia" in pedido:
                x["inicio"] = pedido["vigencia"]
                x["regras"] = [
                    dict(
                        inicio=x["inicio"],
                        dias_semana=x["dias_semana"],
                        intervalo=pedido.get("intervalo"),
                        valor_centavos=pedido.get("valor_centavos"),
                    )
                ]
            entries.append(dict(id="agenda-" + aulas_id, tipo="agenda_aulas", dados=x))
    elif op == "registrar_aula":
        state = pedido.get("estado")
        exigir(state in ESTADOS, "Estado de aula inválido")
        original = pedido.get("data_original")
        moved = pedido.get("data")
        data(original)
        data(moved)
        extra = pedido.get("extra", False)
        exigir(type(extra) is bool, "extra deve ser booleano")
        session_id = pedido.get("id_sessao")
        if extra:
            session_id = session_id or "sessao-extra-" + uuid.uuid4().hex
            exigir(session_id.startswith("sessao-extra-"), "ID de aula extra inválido")
        else:
            canonical = _sessao_id(aulas_id, original)
            exigir(session_id in (None, canonical), "ID de sessão habitual incompatível")
            session_id = canonical
        old = rs.get(session_id)
        if old:
            exigir(old["tipo"] == "sessao_aula" and old["dados"]["aulas"] == aulas_id, "Sessão incompatível")
            exigir(
                inteiro(pedido.get("versao_sessao")) and pedido["versao_sessao"] == old["versao"],
                "Sessão mudou; atualize os dados",
            )
            exigir(not old["dados"].get("anulado"), "Aula excluída")
            x = copy.deepcopy(old["dados"])
            x.update(data=moved, estado=state)
            x["origens"] = x["origens"] + [origin]
            correct(session_id, x)
        else:
            exigir(pedido.get("versao_sessao", 0) == 0, "Sessão já existe ou mudou")
            x = dict(
                aulas=aulas_id,
                data=moved,
                data_original=original,
                estado=state,
                extra=extra,
                origens=[origin],
            )
            entries.append(dict(id=session_id, tipo="sessao_aula", dados=x))
    elif op == "excluir_aula_extra":
        rid = pedido.get("id_sessao")
        old = version(rid, pedido.get("versao_sessao"))
        exigir(
            old["tipo"] == "sessao_aula" and old["dados"]["aulas"] == aulas_id and old["dados"]["extra"],
            "Somente uma aula extra deste professor pode ser excluída",
        )
        x = copy.deepcopy(old["dados"])
        x["anulado"] = True
        x["origens"].append(origin)
        correct(rid, x)
    elif op == "ajustar_saldo_aulas":
        data(pedido.get("data"))
        exigir(
            pedido["data"] == dt.date.today().isoformat(), "Ajuste de saldo atual deve usar a data de hoje"
        )
        desired = pedido.get("saldo_desejado")
        exigir(inteiro(desired), "Saldo desejado inválido")
        current = (
            teacher["dados"]["saldo_aulas"]
            + sum(
                m["dados"]["quantidade"]
                for m in rs.values()
                if m["tipo"] == "movimento_aulas"
                and m["dados"]["aulas"] == aulas_id
                and not m["dados"].get("anulado")
            )
            - sum(
                1
                for s in rs.values()
                if s["tipo"] == "sessao_aula"
                and s["dados"]["aulas"] == aulas_id
                and s["dados"]["estado"] == "realizada"
                and not s["dados"].get("anulado")
            )
        )
        difference = desired - current
        exigir(difference != 0, "Saldo já corresponde ao valor informado")
        entries.append(
            dict(
                id="mov-aulas-" + uid,
                tipo="movimento_aulas",
                dados=dict(
                    aulas=aulas_id,
                    data=pedido["data"],
                    quantidade=difference,
                    natureza="ajuste",
                    precisao=pedido.get("precisao", "confirmado"),
                    origens=[origin],
                ),
            )
        )
    elif op in ("pagar_aulas", "corrigir_movimento_aulas"):
        if op == "corrigir_movimento_aulas":
            rid = pedido.get("id")
            old = rs.get(rid)
            exigir(
                old is not None
                and old["tipo"] == "movimento_aulas"
                and old["dados"]["aulas"] == aulas_id
                and inteiro(pedido.get("movimento_versao"))
                and old["versao"] == pedido["movimento_versao"],
                "Movimento de créditos incompatível",
            )
            x = copy.deepcopy(old["dados"])
            if "quantidade" in pedido:
                x["quantidade"] = pedido["quantidade"]
            if "anulado" in pedido:
                x["anulado"] = pedido["anulado"]
            x["origens"] = x["origens"] + [origin]
            correct(rid, x)
            if x.get("anulado") and x.get("cobranca", "").startswith("cobranca-aula-"):
                # A charge created atomically with this credit is one financial
                # event. Cancelling only the credit would leave a false expense.
                others = any(
                    m["tipo"] == "movimento_aulas"
                    and mid != rid
                    and m["dados"].get("cobranca") == x["cobranca"]
                    and not m["dados"].get("anulado")
                    for mid, m in rs.items()
                )
                if not others:
                    bill = record(x["cobranca"], "cobranca")
                    canceled_bill = copy.deepcopy(bill["dados"])
                    canceled_bill["anulado"] = True
                    correct(x["cobranca"], canceled_bill)
        else:
            data(pedido.get("data"))
            exigir(
                pedido["data"] <= dt.date.today().isoformat(), "Pagamento de aulas não pode ter data futura"
            )
            qty, amount = pedido.get("quantidade"), pedido.get("valor_centavos")
            exigir(
                inteiro(qty) and qty > 0 and inteiro(amount) and amount > 0,
                "Informe créditos e valor positivos",
            )
            comp = pedido.get("competencia")
            ciclo = pedido.get("ciclo")
            planos = teacher["dados"].get("planos_cobranca", [])
            if ciclo:
                data(ciclo)
                plano = _regra_em(planos, _d(ciclo))
                exigir(
                    not comp and plano and plano["modo"] == "fixo" and _ciclo_fixo(plano, _d(ciclo)),
                    "Selecione uma data de cobrança fixa válida",
                )
                exigir(qty == plano["creditos"], "Use os créditos configurados para este ciclo")
                exigir(
                    not any(
                        m["tipo"] == "movimento_aulas"
                        and not m["dados"].get("anulado")
                        and m["dados"]["aulas"] == aulas_id
                        and (
                            m["dados"].get("ciclo") == ciclo
                            or (
                                plano["periodicidade"] == "mensal"
                                and m["dados"].get("competencia") == ciclo[:7]
                            )
                        )
                        for m in rs.values()
                    ),
                    "Cobrança deste ciclo já registrada",
                )
            elif comp:
                exigir(not _regra_em(planos, _d(comp + "-01")), "Use o ciclo da cobrança configurada")
                exigir(
                    teacher["dados"].get("mensalidade_centavos") is not None and qty == 8,
                    "Competência mensal exige mensalidade cadastrada e oito créditos",
                )
            else:
                plano = _regra_em(planos, _d(pedido["data"]))
                exigir(not plano or plano["modo"] != "fixo", "Informe o ciclo da cobrança fixa")
                duplicate = any(
                    m["tipo"] == "movimento_aulas"
                    and m["dados"]["aulas"] == aulas_id
                    and m["dados"]["natureza"] == "credito"
                    and not m["dados"].get("anulado")
                    and m["dados"]["data"] == pedido["data"]
                    and "cobranca" in m["dados"]
                    and rs.get(m["dados"]["cobranca"], {}).get("dados", {}).get("valor_centavos") == amount
                    for m in rs.values()
                )
                exigir(not duplicate, "Pacote já registrado para este professor, data e valor")
            billing_id = pedido.get("cobranca_id")
            if billing_id:
                bill = record(billing_id, "cobranca")
                bd = bill["dados"]
                exigir(
                    bd["valor_centavos"] == amount
                    and bd["valor_centavos"] > 0
                    and bd["moeda"] == "BRL"
                    and bd.get("pessoal_centavos") == amount
                    and bd.get("evidencia") in ("documentada", "informada")
                    and bd["data"] == pedido["data"],
                    "Cobrança existente não corresponde a um pagamento pessoal conhecido",
                )
                exigir(
                    all(k not in bd for k in ("compra", "compromisso", "previsao")),
                    "Cobrança pertence a outro compromisso",
                )
                bill_update = copy.deepcopy(bd)
                bill_changed = False
                if comp:
                    if "aulas" not in bd and "ocorrencia_mes" not in bd:
                        bill_update.update(aulas=aulas_id, ocorrencia_mes=comp)
                        bill_update["origens"] = bill_update["origens"] + [origin]
                        bill_changed = True
                    else:
                        exigir(
                            bd.get("aulas") == aulas_id and bd.get("ocorrencia_mes") == comp,
                            "Cobrança não corresponde à competência mensal deste professor",
                        )
                else:
                    exigir("aulas" not in bd, "Cobrança mensal exige competência")
                    category = teacher["dados"].get("categoria_id")
                    if category and bd.get("categoria_id") not in (None, category):
                        raise ValueError("Cobrança está classificada em outra categoria")
                category = teacher["dados"].get("categoria_id")
                if category and bill_update.get("categoria_id") is None:
                    bill_update["categoria_id"] = category
                    bill_update["origens_classificacao"] = [origin]
                    bill_changed = True
                if bill_changed:
                    correct(billing_id, bill_update)
                exigir(
                    not any(
                        m["tipo"] == "movimento_aulas"
                        and not m["dados"].get("anulado")
                        and m["dados"].get("cobranca") == billing_id
                        for m in rs.values()
                    ),
                    "Cobrança já adicionou créditos",
                )
                cobrar = None
            else:
                meio = pedido.get("meio")
                exigir(meio in ("direto", "cartao"), "Escolha pagamento direto ou cartão")
                bill_id = "cobranca-aula-" + uid
                bill_data = dict(
                    descricao="Aulas — " + teacher["dados"]["professor"],
                    data=pedido["data"],
                    meio=meio,
                    valor_centavos=amount,
                    pessoal_centavos=amount,
                    moeda="BRL",
                    evidencia="informada",
                    origens=[origin],
                    contexto="Pagamento de aulas declarado pelo usuário.",
                    origens_contexto=[origin],
                )
                category = teacher["dados"].get("categoria_id")
                if category:
                    bill_data["categoria_id"] = category
                    bill_data["origens_classificacao"] = [origin]
                if meio == "cartao":
                    data(pedido.get("vencimento"))
                    bill_data["vencimento"] = pedido["vencimento"]
                else:
                    data(pedido["data"])
                if comp:
                    bill_data["aulas"] = aulas_id
                    bill_data["ocorrencia_mes"] = comp
                entries.append(dict(id=bill_id, tipo="cobranca", dados=bill_data))
                cobrar = bill_id
            move = dict(
                aulas=aulas_id,
                data=pedido["data"],
                quantidade=qty,
                natureza="credito",
                precisao="confirmado",
                origens=[origin],
            )
            if comp:
                move["competencia"] = comp
            if ciclo:
                move["ciclo"] = ciclo
            if cobrar or billing_id:
                move["cobranca"] = cobrar or billing_id
            entries.append(dict(id="mov-aulas-" + uid, tipo="movimento_aulas", dados=move))
    else:
        raise ValueError("Operação de aulas desconhecida")
    return {"id": "aulas-" + uid, "registros": entries}
