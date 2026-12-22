"""Projeção financeira categorizada para a consulta do aplicativo."""


def _registro(rs, id_):
    registro = rs.get(id_) if isinstance(id_, str) else None
    return registro if isinstance(registro, dict) else None


def resolver_categoria(rs, id_):
    """Resolve a classificação de um registro, respeitando null explícito."""
    vistos = set()
    while id_ is not None and id_ not in vistos:
        vistos.add(id_)
        registro = _registro(rs, id_)
        if registro is None:
            return None
        dados = registro.get("dados", registro)
        if "categoria_id" in dados:
            return dados["categoria_id"]
        tipo = registro.get("tipo")
        if tipo == "ajuste":
            id_ = dados.get("compra") or dados.get("cobranca")
        elif tipo == "cobranca":
            id_ = next(
                (
                    dados[k]
                    for k in ("compra", "compromisso", "previsao", "aulas", "sessao_servico")
                    if k in dados
                ),
                None,
            )
        else:
            return None
    return None


def _categoria(rs, categoria_id):
    if categoria_id is None:
        return {"categoria_id": None, "categoria_nome": "Sem categoria", "categoria_pai_id": None}
    registro = _registro(rs, categoria_id)
    if registro is None or registro.get("tipo") != "categoria":
        return {"categoria_id": None, "categoria_nome": "Sem categoria", "categoria_pai_id": None}
    dados = registro.get("dados", {})
    return {
        "categoria_id": categoria_id,
        "categoria_nome": dados.get("nome", "Sem categoria"),
        "categoria_pai_id": dados.get("pai_id"),
    }


def compra_mensal(dados):
    if "mensalidade_no_orcamento" in dados:
        return dados["mensalidade_no_orcamento"]
    return bool(dados.get("renovacao_automatica"))


def pessoal_parcela(compra, parcela):
    pessoal = parcela.get("pessoal_centavos")
    if pessoal is not None:
        return pessoal
    if compra.get("pessoal_centavos") == 0:
        return 0
    if compra.get("pessoal_centavos") is not None and compra["pessoal_centavos"] == compra["valor_centavos"]:
        return parcela["valor_centavos"]
    return None


def resumir_compras(rs):
    """Concilia o cronograma com os lançamentos conhecidos, fora do recorte mensal."""
    cobrancas = {}
    estornos = {}
    for id_, r in rs.items():
        x = r["dados"]
        if not x.get("anulado") and r["tipo"] == "cobranca" and "compra" in x:
            cobrancas.setdefault(x["compra"], {})[x["parcela"]] = (id_, x)
    for id_, r in rs.items():
        x = r["dados"]
        if r["tipo"] != "ajuste" or x.get("anulado") or x["natureza"] != "estorno":
            continue
        alvo = rs.get(x.get("cobranca"))
        compra = x.get("compra") or (
            alvo["dados"].get("compra")
            if alvo and alvo["tipo"] == "cobranca" and not alvo["dados"].get("anulado")
            else None
        )
        if compra:
            estornos.setdefault(compra, []).append(x)

    def total(eventos, campo):
        valores = [x.get(campo) if x.get("evidencia") != "pendente" else None for x in eventos]
        conhecidos = [v for v in valores if type(v) is int]
        return {
            "centavos": sum(conhecidos) if conhecidos or not valores else None,
            "parcial": len(conhecidos) != len(valores),
        }

    resumos = {}
    for id_, r in rs.items():
        x = r["dados"]
        if r["tipo"] != "compra" or x.get("anulado"):
            continue
        pagas = cobrancas.get(id_, {})
        creditos = estornos.get(id_, [])
        parcelas = []
        for n, p in enumerate(x["cronograma"], 1):
            registro, efetiva = pagas.get(n, (None, None))
            cancelada = "origens_cancelamento" in p
            linha = efetiva if efetiva is not None else dict(p, pessoal_centavos=pessoal_parcela(x, p))
            parcelas.append(
                dict(
                    parcela=n,
                    data=linha.get("vencimento", linha["data"]),
                    valor_centavos=linha["valor_centavos"],
                    pessoal_centavos=linha.get("pessoal_centavos"),
                    estado=("a_confirmar" if linha.get("evidencia") == "pendente" else "lancada")
                    if registro
                    else "cancelada"
                    if cancelada
                    else "prevista",
                    cancelamento_confirmado=cancelada,
                )
            )
        restantes = [p for p in parcelas if p["estado"] == "prevista"]
        resumo = dict(parcelas=parcelas, moeda=x["moeda"])
        for parte, campo in (("pessoal", "pessoal_centavos"), ("integral", "valor_centavos")):
            cobrado = total([p[1] for p in pagas.values()], campo)
            recebido = total(creditos, campo)
            restante = total(restantes, campo)
            parcial = not parcelas or any(v["parcial"] for v in (cobrado, recebido, restante))
            liquido = None if parcial else cobrado["centavos"] + recebido["centavos"] + restante["centavos"]
            resumo[parte] = dict(
                cobrado=cobrado, estornos=recebido, restante=restante, liquido_previsto_centavos=liquido
            )
        resumos[id_] = resumo
    return resumos


def _naturezas_compra(dados):
    if compra_mensal(dados):
        return ["recorrente"]
    cronograma = dados.get("cronograma", [])
    return ["parcelado" if len(cronograma) > 1 else "pontual"]


def _naturezas_registro(rs, id_, vistos=None):
    vistos = set() if vistos is None else vistos
    if id_ in vistos:
        return ["pontual"]
    vistos.add(id_)
    registro = _registro(rs, id_)
    if registro is None:
        return ["pontual"]
    dados = registro.get("dados", {})
    tipo = registro.get("tipo")
    if tipo == "compra":
        return _naturezas_compra(dados)
    if tipo == "compromisso":
        return ["recorrente", "periodico"] if dados.get("periodicidade_meses", 1) > 1 else ["recorrente"]
    if tipo == "cobranca":
        if "compra" in dados:
            return _naturezas_registro(rs, dados["compra"], vistos)
        if "compromisso" in dados:
            return _naturezas_registro(rs, dados["compromisso"], vistos)
        if "aulas" in dados:
            return ["recorrente"]
        movimento = next(
            (
                r["dados"]
                for r in rs.values()
                if r["tipo"] == "movimento_aulas"
                and r["dados"].get("cobranca") == id_
                and not r["dados"].get("anulado")
            ),
            None,
        )
        if movimento:
            if movimento.get("ciclo"):
                return ["recorrente"]
            professor = _registro(rs, movimento["aulas"])
            if (
                professor
                and professor["dados"].get("valor_pacote_centavos")
                and not professor["dados"].get("mensalidade_centavos")
            ):
                return ["recorrente", "periodico"]
            return ["recorrente"]
        return ["pontual"]
    if tipo == "ajuste" and ("cobranca" in dados or "compra" in dados):
        return _naturezas_registro(rs, dados.get("compra") or dados["cobranca"], vistos)
    return ["pontual"]


def analisar_mes(rs, relatorio):
    """Agrupa cobranças, previsões financeiras e mensalidades de aulas do mês."""
    mes = relatorio["mes"]
    avisos = list(relatorio.get("avisos", []))
    cobertura = relatorio.get("cobertura")
    if not cobertura:
        avisos.append(f"{mes}: cobertura não declarada.")
    elif not cobertura.get("completa"):
        avisos.append(f"{mes}: cobertura declarada incompleta.")

    itens = []
    tipos_item = []
    fora_total = []

    def criar_item(
        id_item,
        id_registro,
        descricao,
        dados_categoria,
        natureza,
        situacao,
        data,
        pessoal,
        integral,
        grupo,
        **metadados,
    ):
        item = dict(
            id=id_item,
            id_registro=id_registro,
            descricao=descricao,
            **dados_categoria,
            naturezas=natureza,
            situacao=situacao,
            data=data,
            mes=mes,
            pessoal_centavos=pessoal,
            valor_integral_centavos=integral,
            origem=id_registro,
        )
        item.update(metadados)
        itens.append(item)
        tipos_item.append(grupo)

    # Cobranças e ajustes conhecidos já passaram pelo filtro legado de moeda,
    # evidência e responsabilidade pessoal.
    for tipo_relatorio in ("cobrancas", "ajustes"):
        for linha in relatorio.get(tipo_relatorio, []):
            id_ = linha["id"]
            categoria_id = resolver_categoria(rs, id_)
            natureza = _naturezas_registro(rs, id_)
            criar_item(
                id_,
                id_,
                linha["descricao"],
                _categoria(rs, categoria_id),
                natureza,
                "lancado",
                linha["data"],
                linha["pessoal_centavos"],
                linha.get("valor_integral_centavos"),
                "realizado",
                vencimento=linha.get("vencimento"),
                tipo_movimento=linha.get("natureza", "ajuste") if tipo_relatorio == "ajustes" else "cobranca",
            )

    # Projeções de compras e compromissos são produzidas pelo contrato legado;
    # aqui só se seleciona o mês solicitado.
    for previsao in relatorio.get("previsoes_mes_e_tres_seguintes", []):
        data = previsao.get("data")
        if not isinstance(data, str) or data[:7] != mes:
            continue
        origem = previsao.get("origem")
        registro = _registro(rs, origem)
        dados = registro.get("dados", {}) if registro else {}
        moeda = previsao.get("moeda", dados.get("moeda"))
        pessoal = previsao.get("pessoal_centavos")
        integral = previsao.get("valor_integral_centavos", previsao.get("valor_centavos"))
        tipo = registro.get("tipo") if registro else None
        if moeda != "BRL" or type(pessoal) is not int:
            item = {
                "id_registro": origem,
                "descricao": dados.get("descricao", "Previsão"),
                "categoria_id": resolver_categoria(rs, origem),
                "data": data,
                "mes": mes,
                "pessoal_centavos": pessoal,
                "valor_integral_centavos": integral,
                "moeda": moeda,
                "motivo": "Moeda diferente de BRL ou responsabilidade pessoal desconhecida.",
            }
            if moeda == "BRL" and tipo == "compromisso":
                item["ocorrencia"] = data
            if moeda == "BRL" and tipo == "compra":
                item["parcela"] = previsao.get("parcela")
            fora_total.append(item)
            continue
        if tipo == "compromisso":
            id_item = f"{origem}:ocorrencia:{data}"
            metadados = {"ocorrencia": data}
            descricao = dados.get("descricao", "")
            naturezas = (
                ["recorrente", "periodico"] if dados.get("periodicidade_meses", 1) > 1 else ["recorrente"]
            )
        elif tipo == "compra":
            parcela = previsao.get("parcela")
            id_item = f"{origem}:parcela:{parcela}" if parcela is not None else f"{origem}:data:{data}"
            metadados = {"parcela": parcela} if parcela is not None else {}
            descricao = dados.get("descricao", "")
            naturezas = _naturezas_compra(dados)
        else:
            # Uma previsão core sem registro de origem reconhecido não deve
            # virar uma categoria ou despesa fabricada.
            avisos.append(f"{mes}: previsão sem registro de origem reconhecido.")
            continue
        criar_item(
            id_item,
            origem,
            descricao,
            _categoria(rs, resolver_categoria(rs, origem)),
            naturezas,
            "previsto",
            data,
            pessoal,
            integral,
            "previsto",
            **metadados,
        )

    # Previsões avulsas entram apenas na análise financeira; serviço fica na
    # agenda do aplicativo e uma cobrança vinculada substitui a previsão.
    substituidas = {
        r["dados"]["previsao"]
        for r in rs.values()
        if r.get("tipo") == "cobranca"
        and not r.get("dados", {}).get("anulado")
        and "previsao" in r.get("dados", {})
    }
    for id_, registro in rs.items():
        if registro.get("tipo") != "previsao":
            continue
        dados = registro.get("dados", {})
        if dados.get("anulado") or dados.get("mes") != mes or id_ in substituidas:
            continue
        if dados.get("referencia") != "financeira":
            continue
        moeda = dados.get("moeda")
        pessoal = dados.get("pessoal_centavos")
        integral = dados.get("valor_centavos")
        if moeda != "BRL" or type(pessoal) is not int:
            fora_total.append(
                {
                    "id_registro": id_,
                    "descricao": dados["descricao"],
                    "categoria_id": resolver_categoria(rs, id_),
                    "data": dados.get("data"),
                    "mes": mes,
                    "pessoal_centavos": pessoal,
                    "valor_integral_centavos": integral,
                    "moeda": moeda,
                    "motivo": "Moeda diferente de BRL ou responsabilidade pessoal desconhecida.",
                }
            )
            continue
        criar_item(
            f"{id_}:previsao",
            id_,
            dados["descricao"],
            _categoria(rs, resolver_categoria(rs, id_)),
            ["pontual"],
            "previsto",
            dados.get("data"),
            pessoal,
            integral,
            "previsto",
            precisao=dados["precisao"],
        )

    for sessao in relatorio.get("servicos_previstos_mes", []):
        origem = sessao["id"]
        valor = sessao["valor_centavos"]
        criar_item(
            f"{origem}:servico",
            origem,
            sessao["descricao"],
            _categoria(rs, resolver_categoria(rs, origem)),
            ["pontual"],
            "previsto",
            sessao["data"],
            valor,
            valor,
            "previsto",
        )

    # Mensalidades de aulas planejadas continuam separadas de gastos pagos.
    aulas_por_professor = {}
    for id_, registro in rs.items():
        if registro.get("tipo") == "aulas" and not registro.get("dados", {}).get("anulado"):
            professor = registro["dados"]["professor"].strip().casefold()
            aulas_por_professor[professor] = (id_, registro["dados"])
    for plano in relatorio.get("planos_aulas_mes", []):
        chave = plano.get("professor", "").strip().casefold()
        origem, aula = aulas_por_professor.get(chave, (None, {}))
        if origem is None:
            avisos.append(
                f"{mes}: mensalidade de aulas sem registro de origem reconhecido ({plano.get('professor', '')})."
            )
            continue
        valor = plano.get("valor_centavos")
        if type(valor) is not int:
            continue
        tipo_aulas = plano.get("tipo", "mensalidade")
        data_aulas = plano.get("data")
        chave_plano = data_aulas or mes
        titulo = {"pacote": "Pacote", "fixo": "Cobrança fixa"}.get(tipo_aulas, "Mensalidade")
        criar_item(
            f"{origem}:{tipo_aulas}:{chave_plano}",
            origem,
            f"{titulo} de aulas — {plano['professor']}",
            _categoria(rs, resolver_categoria(rs, origem)),
            ["recorrente", "periodico"] if tipo_aulas == "pacote" else ["recorrente"],
            "previsto",
            data_aulas,
            valor,
            valor,
            "aulas",
            tipo_aulas=tipo_aulas,
            ocorrencia_mes=plano.get("competencia", mes),
            ciclo=plano.get("ciclo"),
        )

    # Registros reais sem responsabilidade conhecida não entram nos itens
    # financeiros, mas permanecem visíveis como fora do total.
    for linha in relatorio.get("pessoal_indefinido", []):
        tipo = linha.get("tipo")
        data = linha.get("vencimento", linha.get("data"))
        if tipo not in ("cobranca", "ajuste") or not isinstance(data, str) or data[:7] != mes:
            continue
        fora_total.append(
            {
                "id_registro": linha.get("id"),
                "descricao": linha.get("descricao", ""),
                "categoria_id": resolver_categoria(rs, linha.get("id")),
                "data": linha.get("data"),
                "mes": mes,
                "pessoal_centavos": linha.get("pessoal_centavos"),
                "valor_integral_centavos": linha.get("valor_integral_centavos"),
                "moeda": linha.get("moeda"),
                "motivo": "Responsabilidade pessoal ou evidência pendente.",
            }
        )

    realizado = sum(i["pessoal_centavos"] for i, g in zip(itens, tipos_item) if g == "realizado")
    previsto = sum(i["pessoal_centavos"] for i, g in zip(itens, tipos_item) if g == "previsto")
    aulas_centavos = sum(i["pessoal_centavos"] for i, g in zip(itens, tipos_item) if g == "aulas")

    agrupados = {}
    for item, grupo in zip(itens, tipos_item):
        cid = item["categoria_id"]
        chave = cid if cid is not None else "\0sem-categoria"
        agregado = agrupados.setdefault(
            chave,
            {
                "id": cid,
                "nome": item["categoria_nome"],
                "pai_id": item["categoria_pai_id"],
                "pai_nome": (_registro(rs, item["categoria_pai_id"]) or {}).get("dados", {}).get("nome")
                if item["categoria_pai_id"]
                else None,
                "realizado_centavos": 0,
                "previsto_centavos": 0,
                "aulas_centavos": 0,
                "total_centavos": 0,
            },
        )
        valor = item["pessoal_centavos"]
        if grupo == "realizado":
            agregado["realizado_centavos"] += valor
        elif grupo == "previsto":
            agregado["previsto_centavos"] += valor
        else:
            agregado["aulas_centavos"] += valor
        agregado["total_centavos"] += valor

    principais = {}
    for grupo in agrupados.values():
        categoria_id = grupo["id"]
        if categoria_id is None:
            principal_id = None
            principal_nome = "Sem categoria"
        elif grupo["pai_id"] is None:
            principal_id = categoria_id
            principal_nome = grupo["nome"]
        else:
            principal_id = grupo["pai_id"]
            pai = _registro(rs, principal_id)
            principal_nome = (pai or {}).get("dados", {}).get("nome", "Sem categoria")
        principal = principais.setdefault(
            principal_id,
            {
                "id": principal_id,
                "nome": principal_nome,
                "pai_id": None,
                "pai_nome": None,
                "realizado_centavos": 0,
                "previsto_centavos": 0,
                "aulas_centavos": 0,
                "total_centavos": 0,
            },
        )
        for campo in ("realizado_centavos", "previsto_centavos", "aulas_centavos", "total_centavos"):
            principal[campo] += grupo[campo]

    composicao = {"mensalidades": 0, "parcelas": 0, "periodicos": 0, "pontuais": 0}
    for item in itens:
        naturezas = item["naturezas"]
        grupo = (
            "parcelas"
            if "parcelado" in naturezas
            else "periodicos"
            if "periodico" in naturezas
            else "mensalidades"
            if "recorrente" in naturezas
            else "pontuais"
        )
        composicao[grupo] += item["pessoal_centavos"]
    avisos = list(dict.fromkeys(avisos))
    itens_e_tipos = sorted(
        zip(itens, tipos_item), key=lambda par: (par[0]["data"] or "9999-99-99", par[0]["id"])
    )
    return {
        "mes": mes,
        "composicao": composicao,
        "realizado_centavos": realizado,
        "previsto_centavos": previsto,
        "aulas_centavos": aulas_centavos,
        "total_centavos": realizado + previsto + aulas_centavos,
        "itens": [item for item, _ in itens_e_tipos],
        "categorias": sorted(
            agrupados.values(), key=lambda c: (c["pai_nome"] or "", c["nome"].casefold(), c["id"] or "")
        ),
        "categorias_principais": sorted(
            principais.values(), key=lambda c: (c["nome"].casefold(), c["id"] or "")
        ),
        "avisos": avisos,
        "fora_total": fora_total,
    }


def _registros_do_mes(rs, tipo, mes, campo):
    registros = [
        dict(r["dados"], id=id_, versao=r["versao"])
        for id_, r in rs.items()
        if r["tipo"] == tipo and not r["dados"].get("anulado") and r["dados"][campo][:7] == mes
    ]
    return sorted(registros, key=lambda x: (x[campo], x["id"]))


def consultar_renda(rs, mes):
    registros = _registros_do_mes(rs, "renda", mes, "data")
    return dict(
        mes=mes,
        registros=registros,
        total_centavos=sum(r["valor_centavos"] for r in registros) if registros else None,
    )


def consultar_destinacao(rs, analise, renda=None):
    mes = analise["mes"]
    metas = _registros_do_mes(rs, "meta_destinacao", mes, "mes")
    aportes = _registros_do_mes(rs, "aporte", mes, "data")
    comparativos = {}
    for item in analise["itens"]:
        campo = item["situacao"] + "_centavos"
        for categoria in (item["categoria_id"], item["categoria_pai_id"]):
            if categoria is not None:
                valores = comparativos.setdefault(categoria, {})
                valores[campo] = valores.get(campo, 0) + item["pessoal_centavos"]

    meta_investimento = None
    for meta in metas:
        categoria = meta.get("categoria_id")
        valores = comparativos.get(categoria, {})
        meta.update(
            lancado_centavos=valores.get("lancado_centavos"),
            previsto_centavos=valores.get("previsto_centavos"),
        )
        if categoria is not None:
            meta["categoria_nome"] = rs[categoria]["dados"]["nome"]
        if meta["natureza"] == "investimento":
            meta_investimento = meta["valor_centavos"]

    total_metas = sum(meta["valor_centavos"] for meta in metas)
    total_renda = (renda if renda is not None else consultar_renda(rs, mes))["total_centavos"]
    return dict(
        mes=mes,
        metas=metas,
        aportes=aportes,
        total_metas_centavos=total_metas,
        total_aportes_centavos=sum(a["valor_centavos"] for a in aportes),
        meta_investimento_centavos=meta_investimento,
        diferenca_renda_metas_centavos=total_renda - total_metas
        if total_renda is not None and metas
        else None,
    )
