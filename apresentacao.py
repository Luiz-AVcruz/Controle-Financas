"""Resumo humano derivado exclusivamente do relatório calculado."""

from collections import defaultdict


def reais(v):
    if v is None:
        return "não informado"
    sinal = "-" if v < 0 else ""
    return sinal + "R$ " + f"{abs(v) // 100:,}".replace(",", ".") + f",{abs(v) % 100:02d}"


def moeda(v, currency="BRL"):
    return (
        reais(v)
        if currency == "BRL"
        else (f"{v} centavos {currency}" if v is not None else f"valor em {currency} não informado")
    )


def resumo(r):
    linhas = [
        f"# Gastos — {r['mes']}",
        "",
        "Cobertura: "
        + (
            "completa segundo declaração registrada"
            if r["levantamento_completo_declarado"]
            else "**levantamento incompleto ou com pendências**"
        ),
        "",
        f"Total pessoal conhecido: **{reais(r['total_conhecido_centavos'])}**",
        f"Parte pessoal em cobranças: {reais(r['gastos_brutos_centavos'])}; ajustes pessoais: {reais(r['ajustes_centavos'])}.",
        f"Valores integrais conhecidos: {reais(r['total_integral_centavos'])}; parte conhecida de terceiros: {reais(r['terceiros_centavos'])}.",
        f"Parte pessoal com valor de cobrança documentado: {reais(r['documentado_liquido_centavos'])}; sem documento de cobrança: {reais(r['informado_liquido_centavos'])}.",
        "",
        r["aviso"],
        "",
        "## Seus gastos identificados",
        "",
    ]
    for foto in r.get("saldos_informados", []):
        if not {"fatura_informada_centavos", "fatura_documental_centavos"} <= foto.keys():
            continue
        delta = foto["fatura_informada_centavos"] - foto["fatura_documental_centavos"]
        linhas.extend(
            [
                f"Saldo da fatura informado em {foto['data']}: {reais(foto['fatura_informada_centavos'])}; base documental nessa fotografia: {reais(foto['fatura_documental_centavos'])}; diferença a conciliar: {reais(delta)}. Essa diferença não foi atribuída como gasto pessoal.",
                "",
            ]
        )
    pessoais_do_mes = [x for x in r["cobrancas"] + r["ajustes"] if x["pessoal_centavos"] != 0]
    for x in pessoais_do_mes:
        linhas.append(
            f"- {x['descricao']}: pessoal {reais(x['pessoal_centavos'])}; integral {reais(x['valor_integral_centavos'])}; terceiros {reais(x['terceiros_centavos'])} — {x['evidencia']} (`{x['id']}`)."
        )
    if not pessoais_do_mes:
        linhas.append("Sem cobranças com parte pessoal conhecida registradas.")
    linhas.extend(["", "## Responsabilidade pessoal a apurar", ""])
    if r["pessoal_indefinido"]:
        for x in r["pessoal_indefinido"]:
            integral = moeda(x["valor_centavos"], x["moeda"])
            linhas.append(
                f"- {x['descricao']} (`{x['id']}`): parte pessoal desconhecida; valor integral {integral}. O valor foi excluído do total pessoal."
            )
    else:
        linhas.append("Nenhum lançamento deste mês ficou sem responsabilidade pessoal definida.")
    terceiros = []
    for x in r["cobrancas"] + r["ajustes"]:
        if x["terceiros_centavos"] not in (None, 0):
            terceiros.append(x)
    linhas.extend(["", "## Valores atribuídos a terceiros", ""])
    if terceiros:
        linhas.extend(
            f"- {x['descricao']} (`{x['id']}`): {reais(x['terceiros_centavos'])}." for x in terceiros
        )
    else:
        linhas.append("Nenhuma parte conhecida de terceiros neste mês.")
    linhas.extend(
        [
            "",
            "## Custo recorrente de referência",
            "",
            "Situação ao fim do mês; equivalentes mensais arredondados, sem somar às cobranças.",
            "",
        ]
    )
    pessoais = []
    for x in r["recorrentes_referencia_fim_do_mes"]:
        p = x["equivalente_mensal_centavos"]
        raw = x["equivalente_mensal_integral_centavos"]
        if p is not None:
            pessoais.append(p)
        linhas.append(
            f"- {x['descricao']}: pessoal {reais(p)}/mês; integral {reais(raw)}/mês equivalente (`{x['id']}`)."
        )
    linhas.append(f"Soma mensal pessoal conhecida: {reais(sum(pessoais))}.")
    if any(x["equivalente_mensal_centavos"] is None for x in r["recorrentes_referencia_fim_do_mes"]):
        linhas.append("Há recorrências sem parte pessoal conhecida; soma parcial.")
    linhas.extend(
        [
            "",
            "## Cobranças futuras já registradas",
            "",
            "Valores efetivos, separados das previsões; consultar o mês correspondente para o total mensal.",
            "",
        ]
    )
    for x in r["cobrancas_futuras"]:
        linhas.append(
            f"- {x.get('vencimento', x['data'])}: {x['descricao']}, pessoal {reais(x['pessoal_centavos'])}, integral {moeda(x['valor_centavos'], x['moeda'])} — {x['evidencia']} (`{x['id']}`)."
        )
    if not r["cobrancas_futuras"]:
        linhas.append("Nenhuma cobrança futura já registrada.")
    linhas.extend(
        [
            "",
            "## Previsões — mês consultado e três seguintes",
            "",
            "Baseadas nas condições conhecidas; cobranças vinculadas substituem a previsão correspondente. Valores previstos não entram no total realizado.",
            "",
        ]
    )
    totais_pessoais = defaultdict(int)
    totais_integrais = defaultdict(int)
    desconhecidos = defaultdict(int)
    for x in r["previsoes_mes_e_tres_seguintes"]:
        m = x["data"][:7]
        if x["moeda"] == "BRL" and x["valor_integral_centavos"] is not None:
            totais_integrais[m] += x["valor_integral_centavos"]
        if x["moeda"] == "BRL" and x["pessoal_centavos"] is not None:
            totais_pessoais[m] += x["pessoal_centavos"]
        else:
            desconhecidos[m] += 1
        linhas.append(
            f"- {x['data']}: pessoal {reais(x['pessoal_centavos'])}, integral {moeda(x['valor_integral_centavos'], x['moeda'])} (`{x['origem']}`); previsão."
        )
    for m in sorted(totais_pessoais.keys() | totais_integrais.keys() | desconhecidos.keys()):
        linhas.append(
            f"- Subtotal previsto {m}: pessoal {reais(totais_pessoais[m])}; integral {reais(totais_integrais[m])}; {desconhecidos[m]} valor(es) pessoais desconhecidos."
        )
    parcelas = r["parcelas_futuras"]
    p = sum(
        x["pessoal_centavos"] for x in parcelas if x["moeda"] == "BRL" and x["pessoal_centavos"] is not None
    )
    raw = sum(
        x["valor_integral_centavos"]
        for x in parcelas
        if x["moeda"] == "BRL" and x["valor_integral_centavos"] is not None
    )
    linhas.extend(
        [
            "",
            f"Parcelas ainda não vinculadas a cobranças até o fim dos cronogramas: pessoal conhecido {reais(p)}; integral {reais(raw)}; {sum(x['pessoal_centavos'] is None for x in parcelas)} parcela(s) com parte pessoal desconhecida. Este indicador se sobrepõe às previsões acima.",
        ]
    )
    if r.get("servicos_previstos_mes"):
        linhas.extend(["", "## Sessões de serviço previstas", ""])
        for sessao in r["servicos_previstos_mes"]:
            linhas.append(f"- {sessao['data']} · {sessao['descricao']} · {reais(sessao['valor_centavos'])}")
    if r.get("planos_aulas_mes"):
        linhas.extend(
            [
                "",
                "## Pagamentos de aulas previstos neste mês",
                "",
                "Datas exibidas são estimativas de planejamento.",
                "",
            ]
        )
        for x in r["planos_aulas_mes"]:
            tipo = "pacote" if x.get("tipo") == "pacote" else "mensalidade"
            dia = f" em {x['data']}" if x.get("data") else ""
            linhas.append(f"- {x['professor']} — {tipo} de {reais(x['valor_centavos'])}{dia}.")
    if r["avisos"]:
        linhas.extend(["", "## Pendências de conferência", ""] + ["- " + x for x in r["avisos"]])
    if r.get("premissas"):
        linhas.extend(["", "## Premissas de planejamento", ""] + ["- " + x for x in r["premissas"]])
    return "\n".join(linhas) + "\n"


def resumo_acertos(r):
    linhas = ["# Acertos com pessoas", "", r["aviso"], ""]
    for pessoa in r["pessoas"]:
        linhas.append(f"## {pessoa['pessoa']}")
        linhas.extend(
            [
                "",
                f"A receber: **{reais(pessoa['a_receber_centavos'])}**; a pagar: {reais(pessoa['a_pagar_centavos'])}.",
                "",
            ]
        )
        for x in r["registros"]:
            if x["pessoa"].strip().casefold() == pessoa["pessoa"].casefold() and x["situacao"] == "pendente":
                linhas.append(f"- {x['descricao']}: {reais(x['valor_centavos'])} ({x['sentido']}).")
        linhas.append("")
    if not r["pessoas"]:
        linhas.append("Nenhum acerto pendente explicitamente registrado.")
    return "\n".join(linhas) + "\n"


def resumo_posicao(r):
    linhas = [f"# Saldos informados — {r['data']}", "", "| Local | Saldo |", "|---|---:|"]
    for ativo in r["ativos"]:
        linhas.append(f"| {ativo['nome']} | {reais(ativo['valor_centavos'])} |")
    linhas.extend([f"| **Total dos saldos** | **{reais(r['total_ativos_centavos'])}** |", ""])
    if "ativos_menos_fatura_informada_centavos" in r:
        linhas.extend(
            [
                f"Fatura atual informada: **{reais(r['fatura_informada_centavos'])}**.",
                f"Saldos menos essa fatura: **{reais(r['ativos_menos_fatura_informada_centavos'])}**.",
            ]
        )
    if "diferenca_fatura_centavos" in r:
        linhas.append(
            f"Diferença da fatura perante o documento anterior: {reais(r['diferenca_fatura_centavos'])}; origem ainda não conciliada."
        )
    linhas.extend(["", r["observacao"], "", r["aviso"]])
    return "\n".join(linhas) + "\n"


def resumo_aulas(r):
    linhas = ["# Aulas e pagamentos antecipados", "", r["aviso"], ""]
    for x in r["professores"]:
        linhas.extend(
            [
                f"## {x['professor']}",
                "",
                f"Saldo de aulas: **{x['saldo_aulas']} ({x['precisao']})**.",
                x["contexto"],
                "",
            ]
        )
        if "mensalidade_centavos" in x:
            linhas.append(
                f"Pagamento regular: {reais(x['mensalidade_centavos'])} por mês, retomada {x.get('retoma_pagamento_mes', 'a confirmar')}."
            )
        if x.get("meses_sem_mensalidade"):
            linhas.append(
                "Meses sem novo pagamento regular previsto: " + ", ".join(x["meses_sem_mensalidade"]) + "."
            )
        if "valor_pacote_centavos" in x:
            linhas.append(
                f"Pacote: {reais(x['valor_pacote_centavos'])} para {x.get('total_aulas', '?')} aulas. A renovação depende do consumo dos créditos."
            )
        linhas.append("")
    return "\n".join(linhas) + "\n"
