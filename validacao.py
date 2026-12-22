"""Regras de consistência dos registros e de suas referências."""

import calendar
import datetime as dt
import re

CAMPOS = {
    "fonte": ({"natureza", "data"}, {"texto", "arquivo", "sha256", "armazenado", "nome"}),
    "compromisso": (
        {"descricao", "inicio", "periodicidade_meses", "fases", "origens"},
        {
            "fim",
            "data_servico",
            "pessoal_centavos",
            "contexto",
            "origens_contexto",
            "categoria_id",
            "origens_classificacao",
            "detalhe",
        },
    ),
    "compra": (
        {"descricao", "data", "valor_centavos", "moeda", "cronograma", "origens"},
        {
            "pessoal_centavos",
            "contexto",
            "origens_contexto",
            "categoria_id",
            "origens_classificacao",
            "renovacao_automatica",
            "mensalidade_no_orcamento",
            "detalhe",
        },
    ),
    "cobranca": (
        {"descricao", "data", "meio", "valor_centavos", "moeda", "origens", "evidencia"},
        {
            "vencimento",
            "compra",
            "parcela",
            "compromisso",
            "ocorrencia",
            "previsao",
            "aulas",
            "sessao_servico",
            "ocorrencia_mes",
            "valor_original",
            "pessoal_centavos",
            "contexto",
            "origens_contexto",
            "categoria_id",
            "origens_classificacao",
        },
    ),
    "ajuste": (
        {"descricao", "data", "meio", "valor_centavos", "moeda", "origens", "evidencia", "natureza"},
        {
            "vencimento",
            "cobranca",
            "compra",
            "pessoal_centavos",
            "contexto",
            "origens_contexto",
            "categoria_id",
            "origens_classificacao",
        },
    ),
    "pagamento": ({"descricao", "data", "valor_centavos", "moeda", "origens", "fatura"}, set()),
    "fatura": ({"descricao", "vencimento", "total_centavos", "componentes", "origens"}, {"linhas_pendentes"}),
    "aulas": (
        {"professor", "data", "saldo_aulas", "precisao", "origens", "contexto"},
        {
            "total_aulas",
            "realizadas",
            "valor_aula_centavos",
            "valor_pacote_centavos",
            "pagamento_centavos",
            "pagamento_mes",
            "pagamento_data",
            "extras_anteriores_centavos",
            "frequencia_semanal",
            "mensalidade_centavos",
            "retoma_pagamento_mes",
            "meses_sem_mensalidade",
            "planos_cobranca",
            "categoria_id",
            "origens_classificacao",
        },
    ),
    "posicao": (
        {"descricao", "data", "ativos", "origens", "observacao"},
        {"fatura", "fatura_informada_centavos", "fatura_documental_centavos"},
    ),
    "liquidacao_acerto": ({"acerto", "data", "valor_centavos", "moeda", "origens"}, set()),
    "acerto": (
        {"descricao", "pessoa", "valor_centavos", "moeda", "sentido", "situacao", "origens"},
        {"cobranca", "compra", "data", "data_prevista"},
    ),
    "renda": ({"descricao", "data", "valor_centavos", "moeda", "origens"}, set()),
    "aporte": ({"descricao", "data", "valor_centavos", "moeda", "origens"}, set()),
    "meta_destinacao": (
        {"descricao", "mes", "natureza", "valor_centavos", "moeda", "origens"},
        {"categoria_id"},
    ),
    "pessoa_acerto": ({"nome", "ativa", "origens"}, set()),
    "pendencia": ({"descricao", "resolvida"}, {"registro", "classe"}),
    "conferencia": ({"chave", "impressao", "descricao", "data", "ativa", "origens"}, set()),
    "cobertura": ({"mes", "completa", "observacao"}, set()),
    "categoria": ({"nome", "ativa", "origens"}, {"pai_id"}),
    "previsao": (
        {
            "descricao",
            "mes",
            "valor_centavos",
            "pessoal_centavos",
            "moeda",
            "origens",
            "referencia",
            "precisao",
        },
        {"data", "contexto", "origens_contexto", "categoria_id", "origens_classificacao"},
    ),
}

CAMPOS_CATEGORIA = {
    "compra",
    "compromisso",
    "cobranca",
    "ajuste",
    "aulas",
    "previsao",
    "servico",
    "sessao_servico",
}


def exigir(ok, msg):
    if not ok:
        raise ValueError(msg)


def inteiro(v):
    return type(v) is int


def data(v):
    exigir(isinstance(v, str), "Data deve ser texto ISO")
    parsed = dt.date.fromisoformat(v)
    exigir(parsed.isoformat() == v, "Data deve ser YYYY-MM-DD")
    return parsed


def mesval(v):
    exigir(isinstance(v, str) and len(v) == 7, "Mês deve ser YYYY-MM")
    data(v + "-01")
    return v


def somames(d, n):
    k = d.year * 12 + d.month - 1 + n
    y, m = divmod(k, 12)
    m += 1
    return dt.date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def quantia(x, signed=False):
    exigir(isinstance(x, dict), "Valor deve pertencer a um objeto")
    exigir(
        isinstance(x.get("moeda"), str)
        and len(x["moeda"]) == 3
        and x["moeda"].isalpha()
        and x["moeda"].isupper(),
        "Moeda deve ter três letras maiúsculas",
    )
    v = x.get("valor_centavos")
    exigir(
        v is None or (inteiro(v) and (signed or v >= 0)),
        "Centavos devem ser inteiros (ou null para valor desconhecido)",
    )


def referente(x):
    return x.get("vencimento", x["data"])[:7]


def chave_pessoa(nome):
    return nome.strip().casefold()


def validar(registros):
    """Valida o estado inteiro, inclusive referências e unicidade econômica."""
    from aulas import CAMPOS_AULAS, validar_aulas
    from servicos import CAMPOS_SERVICOS, validar_servicos

    campos = {**CAMPOS, **CAMPOS_AULAS, **CAMPOS_SERVICOS}
    ocorrencias = set()
    parcelas = set()
    cobertura = set()
    arquivos = set()
    previsoes_cobradas = set()
    ocorrencias_aulas = set()

    def ref(id_, tipo):
        exigir(
            isinstance(id_, str) and id_ in registros and registros[id_]["tipo"] == tipo,
            f"Referência inválida: {id_} ({tipo})",
        )
        return registros[id_]["dados"]

    def validar_origens(origens, campo, id_):
        exigir(isinstance(origens, list) and bool(origens), f"{campo} exige ao menos uma fonte: {id_}")
        for o in origens:
            exigir(
                isinstance(o, dict)
                and set(o) == {"fonte", "localizador"}
                and isinstance(o["fonte"], str)
                and isinstance(o["localizador"], str)
                and bool(o["localizador"].strip()),
                "Origem exige fonte e localizador",
            )
            ref(o["fonte"], "fonte")

    nomes_pessoas = set()
    avisos_conferidos = set()
    metas_investimento = set()
    categorias_das_metas = set()
    for id_, r in registros.items():
        exigir(isinstance(id_, str) and bool(id_.strip()), "ID vazio")
        exigir(set(r) == {"tipo", "dados", "versao"}, f"Envelope inválido: {id_}")
        t, x = r["tipo"], r["dados"]
        exigir(t in campos and isinstance(x, dict), f"Tipo inválido: {id_}")
        req, opt = campos[t]
        if t not in ("fonte", "pendencia", "cobertura", "categoria", "pessoa_acerto", "conferencia"):
            opt = opt | {"anulado"}
        if "anulado" in x:
            exigir(type(x["anulado"]) is bool, "anulado deve ser booleano")
        exigir(
            req <= x.keys() and x.keys() <= req | opt,
            f"Campos inválidos em {id_}: obrigatórios {sorted(req)}, permitidos {sorted(req | opt)}",
        )
        for k in ("data", "inicio", "vencimento"):
            if k in x:
                data(x[k])
        if "descricao" in x:
            exigir(isinstance(x["descricao"], str) and bool(x["descricao"].strip()), "Descrição vazia")
        if "detalhe" in x:
            exigir(
                isinstance(x["detalhe"], str) and bool(x["detalhe"].strip()),
                "Detalhe deve ser texto não vazio",
            )
        for campo_origem in ("origens", "origens_contexto", "origens_classificacao"):
            if campo_origem in x:
                validar_origens(x[campo_origem], campo_origem, id_)
        if t in CAMPOS_CATEGORIA and "categoria_id" in x:
            categoria_id = x["categoria_id"]
            exigir(
                categoria_id is None or (isinstance(categoria_id, str) and bool(categoria_id.strip())),
                "categoria_id deve ser texto não vazio ou null",
            )
            if categoria_id is not None:
                ref(categoria_id, "categoria")
                exigir("origens_classificacao" in x, "Categoria atribuída exige origem da classificação")
        if t == "categoria":
            exigir(isinstance(x["nome"], str) and bool(x["nome"].strip()), "Nome de categoria vazio")
            exigir(type(x["ativa"]) is bool, "ativa deve ser booleano")
            if "pai_id" in x:
                exigir(
                    isinstance(x["pai_id"], str) and bool(x["pai_id"].strip()),
                    "pai_id deve ser texto não vazio",
                )
                ref(x["pai_id"], "categoria")
        if t in ("renda", "aporte", "meta_destinacao"):
            exigir(
                x["moeda"] == "BRL" and inteiro(x["valor_centavos"]) and x["valor_centavos"] > 0,
                "Informe um valor positivo em centavos de real",
            )
        if t in ("renda", "aporte"):
            exigir(data(x["data"]) <= dt.date.today(), "A data efetiva não pode estar no futuro")
        if t == "meta_destinacao":
            mes = mesval(x["mes"])
            exigir(x["natureza"] in ("investimento", "prioridade"), "Natureza da meta inválida")
            categoria = x.get("categoria_id")
            if categoria is not None:
                ref(categoria, "categoria")
            if x["natureza"] == "investimento":
                exigir(
                    categoria is None and x["descricao"] == "Investimentos",
                    "Use Investimentos sem vínculo com categoria de gasto",
                )
                if not x.get("anulado"):
                    exigir(mes not in metas_investimento, "Já existe uma meta de investimento nesse mês")
                    metas_investimento.add(mes)
            elif categoria is not None and not x.get("anulado"):
                chave = (mes, categoria)
                exigir(chave not in categorias_das_metas, "Essa categoria já tem uma meta nesse mês")
                categorias_das_metas.add(chave)
        if t == "previsao":
            mesval(x["mes"])
            quantia({"moeda": x["moeda"], "valor_centavos": x["valor_centavos"]})
            pessoal = x["pessoal_centavos"]
            valor = x["valor_centavos"]
            exigir(
                pessoal is None or (inteiro(pessoal) and pessoal >= 0),
                "pessoal_centavos da previsão deve ser centavos inteiros não negativos ou null",
            )
            if pessoal is not None:
                exigir(
                    valor is not None and pessoal <= valor,
                    "Responsabilidade pessoal da previsão excede seu valor integral",
                )
                exigir(
                    x["moeda"] == "BRL", "Responsabilidade pessoal da previsão deve estar registrada em reais"
                )
                exigir(
                    isinstance(x.get("contexto"), str) and bool(x["contexto"].strip()),
                    "Responsabilidade conhecida exige contexto",
                )
                exigir("origens_contexto" in x, "Responsabilidade conhecida exige origem do contexto")
            exigir(x["referencia"] in ("financeira", "servico"), "Referência da previsão inválida")
            exigir(x["precisao"] in ("informada", "estimada"), "Precisão da previsão inválida")
            if "data" in x:
                exigir(x["data"][:7] == x["mes"], "Data da previsão deve pertencer ao mês informado")
            if "contexto" in x:
                exigir(
                    isinstance(x["contexto"], str) and bool(x["contexto"].strip()),
                    "Contexto deve ser texto não vazio",
                )
        if t == "fonte":
            exigir(x["natureza"] in ("documento", "declaracao"), "Natureza de fonte inválida")
            if x["natureza"] == "declaracao":
                exigir(isinstance(x.get("texto"), str) and bool(x["texto"].strip()), "Declaração sem texto")
            else:
                exigir(
                    isinstance(x.get("sha256"), str)
                    and re.fullmatch("[0-9a-f]{64}", x["sha256"])
                    and x.get("armazenado") == "fontes/" + x["sha256"],
                    "Documento sem hash/caminho canônico",
                )
                exigir(x["sha256"] not in arquivos, "Documento já cadastrado; vincule a fonte existente")
                arquivos.add(x["sha256"])
        if t in ("cobranca", "ajuste", "compra", "pagamento", "acerto", "liquidacao_acerto"):
            quantia(x, t == "ajuste")
        if t in ("cobranca", "ajuste", "compra", "compromisso"):
            pessoal = x.get("pessoal_centavos")
            exigir(pessoal is None or inteiro(pessoal), "pessoal_centavos deve ser centavos inteiros ou null")
            valor = x.get("valor_centavos")
            if pessoal is not None:
                if t == "compromisso":
                    exigir(pessoal >= 0, "Despesa pessoal não pode ser negativa")
                    exigir(
                        all(f["moeda"] == "BRL" for f in x.get("fases", [])),
                        "Responsabilidade pessoal exige valores de compromisso em reais",
                    )
                else:
                    exigir(
                        valor is not None, "Responsabilidade pessoal conhecida exige valor integral conhecido"
                    )
                    exigir(
                        abs(pessoal) <= abs(valor),
                        "Responsabilidade pessoal não pode exceder o valor integral",
                    )
                    if t != "ajuste":
                        exigir(pessoal >= 0, "Despesa pessoal não pode ser negativa")
                    else:
                        exigir(
                            (pessoal == 0 or (pessoal < 0) == (valor < 0)),
                            "Sinal pessoal deve acompanhar o ajuste integral",
                        )
                    exigir(x.get("moeda") == "BRL", "Responsabilidade pessoal deve estar registrada em reais")
                exigir(
                    isinstance(x.get("contexto"), str) and bool(x["contexto"].strip()),
                    "Responsabilidade conhecida exige contexto",
                )
                exigir("origens_contexto" in x, "Responsabilidade conhecida exige origem do contexto")
            if "contexto" in x:
                exigir(
                    isinstance(x["contexto"], str) and bool(x["contexto"].strip()),
                    "Contexto deve ser texto não vazio",
                )
        if "valor_original" in x:
            exigir(
                isinstance(x["valor_original"], dict)
                and set(x["valor_original"]) == {"moeda", "valor_centavos"},
                "valor_original exige moeda e valor_centavos",
            )
            quantia(x["valor_original"])
        if t in ("cobranca", "ajuste"):
            exigir(x["meio"] in ("cartao", "direto"), "Meio inválido")
            exigir(x["evidencia"] in ("documentada", "informada", "pendente"), "Evidência inválida")
            if x["meio"] == "cartao":
                exigir("vencimento" in x, "Cartão exige vencimento da fatura")
            else:
                exigir("vencimento" not in x, "Cobrança direta usa data, sem vencimento de fatura")
            if x["evidencia"] == "documentada":
                exigir(
                    any(ref(o["fonte"], "fonte")["natureza"] == "documento" for o in x["origens"]),
                    "Evidência documentada exige documento",
                )
        if t == "compromisso":
            exigir(
                inteiro(x["periodicidade_meses"]) and x["periodicidade_meses"] > 0, "Periodicidade inválida"
            )
            if "data_servico" in x:
                data(x["data_servico"])
            exigir(isinstance(x["fases"], list) and bool(x["fases"]), "Compromisso sem fases")
            anterior = None
            for f in x["fases"]:
                exigir(
                    {"desde", "valor_centavos", "moeda"} <= set(f)
                    and set(f) <= {"desde", "valor_centavos", "moeda", "pessoal_centavos"},
                    "Fase inválida",
                )
                data(f["desde"])
                quantia(f)
                pessoal_fase = f.get("pessoal_centavos")
                exigir(
                    pessoal_fase is None
                    or (
                        inteiro(pessoal_fase)
                        and f["moeda"] == "BRL"
                        and f["valor_centavos"] is not None
                        and 0 <= pessoal_fase <= f["valor_centavos"]
                    ),
                    "Responsabilidade pessoal da fase inválida",
                )
                exigir(
                    f["desde"] >= x["inicio"] and (anterior is None or f["desde"] > anterior),
                    "Fases fora de ordem",
                )
                anterior = f["desde"]
            exigir(x["fases"][0]["desde"] == x["inicio"], "Primeira fase deve começar no início")
            if any(f.get("pessoal_centavos") is not None for f in x["fases"]):
                exigir(
                    isinstance(x.get("contexto"), str)
                    and bool(x["contexto"].strip())
                    and "origens_contexto" in x,
                    "Fases com responsabilidade pessoal exigem contexto e origem no compromisso",
                )
            if x.get("pessoal_centavos") is not None:
                for f in x["fases"]:
                    if f["valor_centavos"] is not None and f.get("pessoal_centavos") is None:
                        exigir(
                            x["pessoal_centavos"] <= f["valor_centavos"],
                            "Responsabilidade do compromisso excede o valor de uma fase",
                        )
            if x.get("fim"):
                data(x["fim"])
                exigir(x["fim"] > x["inicio"], "Fim deve ser posterior ao início (exclusivo)")
        if t == "compra":
            if "renovacao_automatica" in x:
                exigir(type(x["renovacao_automatica"]) is bool, "renovacao_automatica deve ser booleano")
            if "mensalidade_no_orcamento" in x:
                exigir(
                    type(x["mensalidade_no_orcamento"]) is bool, "mensalidade_no_orcamento deve ser booleano"
                )
            exigir(isinstance(x["cronograma"], list), "Cronograma inválido")
            for c in x["cronograma"]:
                exigir(
                    isinstance(c, dict)
                    and {"data", "valor_centavos"} <= set(c)
                    and set(c) <= {"data", "valor_centavos", "pessoal_centavos", "origens_cancelamento"},
                    "Parcela exige data e valor_centavos",
                )
                if "origens_cancelamento" in c:
                    validar_origens(c["origens_cancelamento"], "origens_cancelamento", id_)
                data(c["data"])
                quantia(dict(c, moeda=x["moeda"]))
                pessoal_parcela = c.get("pessoal_centavos")
                exigir(
                    pessoal_parcela is None
                    or (
                        inteiro(pessoal_parcela)
                        and x["moeda"] == "BRL"
                        and c["valor_centavos"] is not None
                        and 0 <= pessoal_parcela <= c["valor_centavos"]
                    ),
                    "Responsabilidade pessoal da parcela inválida",
                )
            exigir(
                [c["data"] for c in x["cronograma"]] == sorted(c["data"] for c in x["cronograma"]),
                "Parcelas fora de ordem",
            )
            if (
                x["valor_centavos"] is not None
                and x["cronograma"]
                and all(c["valor_centavos"] is not None for c in x["cronograma"])
            ):
                exigir(
                    sum(c["valor_centavos"] for c in x["cronograma"]) == x["valor_centavos"],
                    "Parcelas não fecham o valor da compra",
                )
            if x.get("pessoal_centavos") is not None and x["cronograma"]:
                conhecidos = sum(
                    c["pessoal_centavos"] for c in x["cronograma"] if c.get("pessoal_centavos") is not None
                )
                exigir(
                    conhecidos <= x["pessoal_centavos"],
                    "Parcelas pessoais conhecidas excedem a responsabilidade total da compra",
                )
                if all(c["valor_centavos"] is not None for c in x["cronograma"]):
                    maximo = conhecidos + sum(
                        c["valor_centavos"] for c in x["cronograma"] if c.get("pessoal_centavos") is None
                    )
                    exigir(
                        maximo >= x["pessoal_centavos"],
                        "Cronograma não comporta a responsabilidade pessoal declarada",
                    )
            if (
                x.get("pessoal_centavos") is not None
                and x["cronograma"]
                and all(c.get("pessoal_centavos") is not None for c in x["cronograma"])
            ):
                exigir(
                    sum(c["pessoal_centavos"] for c in x["cronograma"]) == x["pessoal_centavos"],
                    "Responsabilidade pessoal das parcelas não fecha a compra",
                )
            if any(c.get("pessoal_centavos") is not None for c in x["cronograma"]):
                exigir(
                    isinstance(x.get("contexto"), str)
                    and bool(x["contexto"].strip())
                    and "origens_contexto" in x,
                    "Parcelas com responsabilidade pessoal exigem contexto e origem na compra",
                )
        if t == "cobranca":
            exigir(
                sum(campo in x for campo in ("compra", "compromisso", "previsao", "aulas", "sessao_servico"))
                <= 1,
                "Cobrança deve vincular não mais de um registro de origem",
            )
            if "aulas" in x:
                ref(x["aulas"], "aulas")
                mesval(x.get("ocorrencia_mes"))
            else:
                exigir("ocorrencia_mes" not in x, "Mês de ocorrência sem registro de aulas")
        if t == "cobranca" and not x.get("anulado"):
            if "compra" in x:
                c = ref(x["compra"], "compra")
                n = x.get("parcela")
                exigir(inteiro(n) and 1 <= n <= len(c["cronograma"]), "Parcela inválida")
                chave = (x["compra"], n)
                exigir(x.get("anulado") or chave not in parcelas, "Parcela já cobrada")
                if not x.get("anulado"):
                    parcelas.add(chave)
            else:
                exigir("parcela" not in x, "Parcela sem compra")
            if "compromisso" in x:
                c = ref(x["compromisso"], "compromisso")
                data(x.get("ocorrencia"))
                d = data(c["inicio"])
                target = data(x["ocorrencia"])
                n = (target.year - d.year) * 12 + target.month - d.month
                exigir(
                    n >= 0
                    and n % c["periodicidade_meses"] == 0
                    and somames(d, n) == target
                    and (not c.get("fim") or x["ocorrencia"] < c["fim"]),
                    "Ocorrência fora do compromisso. Há cobrança em uma data que o início, o término "
                    "ou o intervalo informado deixa de fora",
                )
                chave = (x["compromisso"], x["ocorrencia"])
                exigir(x.get("anulado") or chave not in ocorrencias, "Ocorrência já cobrada")
                if not x.get("anulado"):
                    ocorrencias.add(chave)
            else:
                exigir("ocorrencia" not in x, "Ocorrência sem compromisso")
            if "previsao" in x:
                ref(x["previsao"], "previsao")
                exigir(
                    x.get("anulado") or x["previsao"] not in previsoes_cobradas,
                    "Previsão já substituída por cobrança",
                )
                if not x.get("anulado"):
                    previsoes_cobradas.add(x["previsao"])
            if "aulas" in x:
                chave = (x["aulas"], x["ocorrencia_mes"])
                exigir(chave not in ocorrencias_aulas, "Mensalidade de aulas já cobrada nesse mês")
                ocorrencias_aulas.add(chave)
        if t == "ajuste":
            exigir(
                not ("cobranca" in x and "compra" in x),
                "Ajuste deve apontar para a compra ou para uma cobrança",
            )
            exigir(
                "compra" not in x or x["natureza"] == "estorno",
                "Vínculo direto à compra é exclusivo de estorno",
            )
            c = (
                ref(x["compra"], "compra")
                if "compra" in x
                else ref(x["cobranca"], "cobranca")
                if "cobranca" in x
                else None
            )
            exigir(x.get("anulado") or c is None or x["moeda"] == c["moeda"], "Moedas diferentes no ajuste")
            exigir(x["natureza"] in ("estorno", "desconto", "juros", "outro"), "Natureza de ajuste inválida")
            if x["valor_centavos"] is not None:
                exigir(
                    x["valor_centavos"] <= 0
                    if x["natureza"] in ("estorno", "desconto")
                    else x["valor_centavos"] >= 0
                    if x["natureza"] == "juros"
                    else True,
                    "Sinal incorreto no ajuste",
                )
        if t == "aulas":
            exigir(isinstance(x["professor"], str) and bool(x["professor"].strip()), "Professor obrigatório")
            exigir(x["precisao"] in ("estimado", "confirmado"), "Precisão do saldo inválida")
            exigir(
                isinstance(x["contexto"], str) and bool(x["contexto"].strip()),
                "Contexto obrigatório para aulas",
            )
            for campo in (
                "saldo_aulas",
                "total_aulas",
                "realizadas",
                "valor_aula_centavos",
                "valor_pacote_centavos",
                "pagamento_centavos",
                "extras_anteriores_centavos",
                "frequencia_semanal",
                "mensalidade_centavos",
            ):
                if campo in x:
                    exigir(
                        inteiro(x[campo]) and x[campo] >= 0, "Quantidade/valor de aulas inválido: " + campo
                    )
            if "total_aulas" in x and "realizadas" in x:
                exigir(
                    x["total_aulas"] - x["realizadas"] == x["saldo_aulas"],
                    "Saldo de aulas não fecha com total e realizadas",
                )
            if all(
                c in x for c in ("pagamento_centavos", "valor_pacote_centavos", "extras_anteriores_centavos")
            ):
                exigir(
                    x["pagamento_centavos"] == x["valor_pacote_centavos"] + x["extras_anteriores_centavos"],
                    "Pagamento não fecha com pacote e extras anteriores",
                )
            for campo in ("pagamento_mes", "retoma_pagamento_mes"):
                if campo in x:
                    mesval(x[campo])
            if "pagamento_data" in x:
                data(x["pagamento_data"])
            if "meses_sem_mensalidade" in x:
                exigir(isinstance(x["meses_sem_mensalidade"], list), "Meses sem mensalidade devem ser lista")
                for m in x["meses_sem_mensalidade"]:
                    mesval(m)
                exigir(
                    len(x["meses_sem_mensalidade"]) == len(set(x["meses_sem_mensalidade"])), "Mês duplicado"
                )
            if "retoma_pagamento_mes" in x:
                exigir("mensalidade_centavos" in x, "Retomada exige mensalidade")
        if t == "pendencia" and "classe" in x:
            exigir(x["classe"] in ("conciliacao", "planejamento"), "Classe de pendência inválida")
        if t == "posicao":
            exigir(isinstance(x["ativos"], list) and bool(x["ativos"]), "Posição exige lista de ativos")
            nomes = set()
            for ativo in x["ativos"]:
                exigir(
                    isinstance(ativo, dict) and set(ativo) == {"nome", "valor_centavos"},
                    "Ativo exige nome e valor_centavos",
                )
                exigir(isinstance(ativo["nome"], str) and bool(ativo["nome"].strip()), "Ativo sem nome")
                chave = ativo["nome"].strip().casefold()
                exigir(chave not in nomes, "Ativo duplicado")
                nomes.add(chave)
                exigir(
                    inteiro(ativo["valor_centavos"]) and ativo["valor_centavos"] >= 0,
                    "Saldo de ativo exige centavos inteiros não negativos",
                )
            for campo in ("fatura_informada_centavos", "fatura_documental_centavos"):
                if campo in x:
                    exigir(inteiro(x[campo]) and x[campo] >= 0, "Valor de referência da fatura inválido")
            if "fatura_documental_centavos" in x:
                exigir("fatura" in x, "Valor documental exige fatura vinculada")
            exigir(
                isinstance(x["observacao"], str) and bool(x["observacao"].strip()),
                "Posição exige contexto e limites",
            )
        if t == "pessoa_acerto":
            exigir(isinstance(x["nome"], str) and bool(x["nome"].strip()), "Informe o nome da pessoa")
            exigir(type(x["ativa"]) is bool, "Pessoa salva exige situação ativa ou inativa")
            chave = chave_pessoa(x["nome"])
            exigir(chave not in nomes_pessoas, "Já existe uma pessoa salva com esse nome")
            nomes_pessoas.add(chave)
        if t == "conferencia":
            exigir(isinstance(x["chave"], str) and bool(x["chave"].strip()), "Conferência sem aviso")
            exigir(
                isinstance(x["impressao"], str) and re.fullmatch("[0-9a-f]{64}", x["impressao"]),
                "Conferência sem os valores conferidos",
            )
            exigir(type(x["ativa"]) is bool, "Conferência exige situação ativa ou inativa")
            exigir(x["chave"] not in avisos_conferidos, "Este aviso já tem uma conferência registrada")
            avisos_conferidos.add(x["chave"])
        if t == "acerto":
            if "data_prevista" in x:
                data(x["data_prevista"])
            exigir(
                x["moeda"] == "BRL" and inteiro(x["valor_centavos"]) and x["valor_centavos"] > 0,
                "Acerto exige valor positivo conhecido em reais",
            )
            exigir(isinstance(x["pessoa"], str) and bool(x["pessoa"].strip()), "Acerto exige pessoa")
            exigir(
                x["sentido"] in ("a_receber", "a_pagar") and x["situacao"] in ("pendente", "acertado"),
                "Sentido/situação de acerto inválidos",
            )
            exigir(not ("cobranca" in x and "compra" in x), "Acerto deve vincular compra OU cobrança")
            if "cobranca" in x:
                ref(x["cobranca"], "cobranca")
            if "compra" in x:
                ref(x["compra"], "compra")
        if t == "liquidacao_acerto":
            ref(x["acerto"], "acerto")
            exigir(
                x["moeda"] == "BRL" and inteiro(x["valor_centavos"]) and x["valor_centavos"] > 0,
                "Liquidação exige valor positivo em reais",
            )
        if t == "pagamento":
            ref(x["fatura"], "fatura")
        if t == "fatura":
            exigir(inteiro(x["total_centavos"]), "Total de fatura deve ser centavos inteiros")
            exigir(isinstance(x["componentes"], list), "Fatura sem composição")
            if "linhas_pendentes" in x:
                exigir(
                    inteiro(x["linhas_pendentes"]) and x["linhas_pendentes"] >= 0,
                    "Quantidade de linhas pendentes inválida",
                )
            vistos = set()
            for c in x["componentes"]:
                exigir(
                    isinstance(c, dict)
                    and set(c) in ({"registro"}, {"descricao", "valor_centavos", "natureza"}),
                    "Componente de fatura inválido",
                )
                if "registro" in c:
                    rid = c["registro"]
                    exigir(rid not in vistos, "Componente duplicado")
                    vistos.add(rid)
                    exigir(
                        rid in registros and registros[rid]["tipo"] in ("cobranca", "ajuste"),
                        "Componente deve ser cobrança ou ajuste",
                    )
                    v = registros[rid]["dados"]
                    exigir(
                        x.get("anulado")
                        or (
                            v["moeda"] == "BRL"
                            and inteiro(v["valor_centavos"])
                            and v["meio"] == "cartao"
                            and v["vencimento"] == x["vencimento"]
                        ),
                        "Componente incompatível com fatura",
                    )
                else:
                    exigir(
                        isinstance(c["descricao"], str)
                        and bool(c["descricao"].strip())
                        and inteiro(c["valor_centavos"]),
                        "Componente externo exige descrição e centavos",
                    )
                    exigir(
                        c["natureza"] in ("saldo_anterior", "pagamento_anterior", "credito_anterior"),
                        "Despesa nova exige cobrança/ajuste, não componente externo",
                    )
                    exigir(
                        c["valor_centavos"] >= 0
                        if c["natureza"] == "saldo_anterior"
                        else c["valor_centavos"] <= 0,
                        "Sinal incompatível com componente externo",
                    )
        if t == "pendencia":
            exigir(type(x["resolvida"]) is bool, "resolvida deve ser booleano")
            if "registro" in x:
                exigir(x["registro"] in registros, "Registro da pendência inexistente")
        if t == "cobertura":
            mesval(x["mes"])
            exigir(
                type(x["completa"]) is bool
                and isinstance(x["observacao"], str)
                and bool(x["observacao"].strip()),
                "Cobertura exige booleano e justificativa",
            )
            exigir(x["mes"] not in cobertura, "Cobertura duplicada")
            cobertura.add(x["mes"])

    categorias = {id_: r["dados"] for id_, r in registros.items() if r["tipo"] == "categoria"}
    for mes, categoria in categorias_das_metas:
        pai = categorias[categoria].get("pai_id")
        exigir(
            (mes, pai) not in categorias_das_metas,
            "Metas de categoria e subcategoria não podem se sobrepor no mesmo mês",
        )
    nomes_categorias = set()
    for id_, x in categorias.items():
        pai = x.get("pai_id")
        chave = (pai, x["nome"].strip().casefold())
        exigir(chave not in nomes_categorias, "Nome de categoria duplicado entre irmãs")
        nomes_categorias.add(chave)
        vistos = {id_}
        atual = pai
        niveis = 1
        while atual is not None:
            exigir(atual not in vistos, "Ciclo na hierarquia de categorias")
            vistos.add(atual)
            niveis += 1
            exigir(niveis <= 2, "Categorias aceitam no máximo dois níveis")
            atual = categorias[atual].get("pai_id")

    for id_, r in registros.items():
        x = r["dados"]
        for campo in ("compra", "compromisso", "cobranca", "previsao", "aulas", "fatura", "acerto"):
            if campo in x:
                ref(x[campo], campo)
        if x.get("anulado"):
            continue
        for campo in ("compra", "compromisso", "cobranca", "previsao", "aulas", "fatura", "acerto"):
            if campo in x:
                exigir(
                    not registros[x[campo]]["dados"].get("anulado"),
                    f"{id_}: referência ativa a registro anulado",
                )
        if r["tipo"] == "fatura":
            for c in x["componentes"]:
                if "registro" in c:
                    exigir(
                        not registros[c["registro"]]["dados"].get("anulado"),
                        "Fatura referencia lançamento anulado",
                    )

    movimentos = {}
    for r in registros.values():
        if r["tipo"] == "liquidacao_acerto":
            x = r["dados"]
            movimentos.setdefault(x["acerto"], []).append(x)
    for aid, itens in movimentos.items():
        a = ref(aid, "acerto")
        pago = sum(x["valor_centavos"] for x in itens if not x.get("anulado"))
        exigir(pago <= a["valor_centavos"], "Liquidações ultrapassam valor original do acerto")
        exigir(
            a["situacao"] == ("acertado" if pago == a["valor_centavos"] else "pendente"),
            "Situação do acerto diverge das liquidações",
        )

    validar_aulas(registros)
    validar_servicos(registros)

    professores = set()
    for r in registros.values():
        if r["tipo"] == "aulas" and not r["dados"].get("anulado"):
            chave = r["dados"]["professor"].strip().casefold()
            exigir(
                chave not in professores,
                "Saldo de aulas ativo duplicado para o professor; corrigir registro existente",
            )
            professores.add(chave)

    # Um acerto vinculado não é outra despesa. A alocação não pode ultrapassar
    # a parte conhecida de terceiros, mesmo quando o acerto já foi liquidado.
    alocados = {}
    pessoas = set()
    compras_com_acerto = {
        r["dados"]["compra"]
        for r in registros.values()
        if r["tipo"] == "acerto" and not r["dados"].get("anulado") and "compra" in r["dados"]
    }
    alocados_compra = {}
    pessoas_compra = set()
    for id_, r in registros.items():
        x = r["dados"]
        if r["tipo"] != "acerto" or x.get("anulado"):
            continue
        if "compra" in x:
            compra = ref(x["compra"], "compra")
            exigir(
                compra["moeda"] == "BRL"
                and compra.get("pessoal_centavos") is not None
                and compra["valor_centavos"] is not None,
                "Acerto vinculado exige parte pessoal conhecida da compra",
            )
            exigir(x["sentido"] == "a_receber", "Acerto de compra própria só pode ser a receber")
            chave = (x["compra"], chave_pessoa(x["pessoa"]))
            exigir(chave not in pessoas_compra, "Pessoa duplicada nos acertos da mesma compra")
            pessoas_compra.add(chave)
            alocados_compra[x["compra"]] = alocados_compra.get(x["compra"], 0) + x["valor_centavos"]
            exigir(
                alocados_compra[x["compra"]] <= compra["valor_centavos"] - compra["pessoal_centavos"],
                "Acertos ultrapassam a parte de terceiros da compra",
            )
        if "cobranca" in x:
            c = ref(x["cobranca"], "cobranca")
            exigir(
                c["moeda"] == "BRL"
                and c.get("pessoal_centavos") is not None
                and c["valor_centavos"] is not None,
                "Acerto vinculado exige parte pessoal conhecida da cobrança",
            )
            exigir(x["sentido"] == "a_receber", "Acerto de cobrança própria só pode ser a receber")
            compra_da_cobranca = c.get("compra")
            exigir(
                compra_da_cobranca not in compras_com_acerto,
                "Acertos da compra inteira não coexistem com acertos de suas cobranças",
            )
            chave = (x["cobranca"], chave_pessoa(x["pessoa"]))
            exigir(chave not in pessoas, "Pessoa duplicada nos acertos da mesma cobrança")
            pessoas.add(chave)
            alocados[x["cobranca"]] = alocados.get(x["cobranca"], 0) + x["valor_centavos"]
            exigir(
                alocados[x["cobranca"]] <= c["valor_centavos"] - c["pessoal_centavos"],
                "Acertos ultrapassam a parte de terceiros da cobrança",
            )
