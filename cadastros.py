"""Pedidos do desktop viram lotes revisáveis; nunca há gravação direta no SQLite."""

import copy
import datetime as dt
import uuid
from nucleo import chave_pessoa, exigir, inteiro, data, somames

OPERACOES = {
    "classificar",
    "criar_categoria",
    "editar_categoria",
    "criar_despesa",
    "criar_ajuste",
    "criar_posicao",
    "criar_compra",
    "criar_compromisso",
    "criar_acerto",
    "registrar_previsao",
    "salvar_pessoa_acerto",
    "remover_pessoa_acerto",
    "conferir_aviso",
    "voltar_aviso",
    "resolver_pendencia",
    "reabrir_pendencia",
    "criar_renda",
    "criar_meta_destinacao",
    "criar_aporte",
}


def construir(b, p):
    rs = b.exportar()["registros"]
    op = p["operacao"]
    uid = uuid.uuid4().hex
    motivo = p.get("motivo") or {
        "classificar": "Classificação escolhida no aplicativo",
        "criar_categoria": "Categoria criada no aplicativo",
        "editar_categoria": "Categoria atualizada no aplicativo",
    }.get(op, "Cadastro confirmado no aplicativo")
    exigir(isinstance(motivo, str) and bool(motivo.strip()), "Motivo inválido")
    sid = "declaracao-app-" + uid
    origem = {"fonte": sid, "localizador": motivo}
    itens = [
        {
            "id": sid,
            "tipo": "fonte",
            "dados": {
                "natureza": "declaracao",
                "data": dt.date.today().isoformat(),
                "texto": motivo + "\n" + __import__("json").dumps(p, ensure_ascii=False),
            },
        }
    ]

    def novo(tipo, x, prefixo=None):
        rid = (prefixo or tipo) + "-" + uuid.uuid4().hex
        itens.append({"id": rid, "tipo": tipo, "dados": x})
        return rid

    def corrigir(rid, x):
        r = rs[rid]
        itens.append(dict(id=rid, tipo=r["tipo"], dados=x, versao_esperada=r["versao"], motivo=motivo))

    def registro(rid, tipo=None):
        exigir(rid in rs, "Registro não encontrado")
        r = rs[rid]
        exigir(not r["dados"].get("anulado"), "Registro anulado")
        if tipo:
            exigir(r["tipo"] == tipo, "Tipo de registro incompatível")
        return r

    def versao(rid, v):
        r = registro(rid)
        exigir(inteiro(v) and v == r["versao"], "Registro mudou; atualize a tela")
        return r

    def categoria(x):
        if "categoria_id" not in p:
            return
        cid = p["categoria_id"]
        if cid is not None:
            c = registro(cid, "categoria")["dados"]
            exigir(c["ativa"], "Categoria desativada")
            if c.get("pai_id"):
                exigir(registro(c["pai_id"], "categoria")["dados"]["ativa"], "Categoria principal desativada")
        x["categoria_id"] = cid
        x["origens_classificacao"] = [origem]

    def valores():
        total = p.get("valor_centavos")
        pessoal = p.get("pessoal_centavos")
        exigir(inteiro(total) and total > 0, "Informe um valor positivo em centavos")
        exigir(
            ("pessoal_centavos" in p and pessoal is None) or (inteiro(pessoal) and 0 <= pessoal <= total),
            "Escolha explicitamente sua responsabilidade pelo gasto",
        )
        return total, pessoal

    def comum(total, pessoal):
        x = dict(
            descricao=p.get("descricao"),
            valor_centavos=total,
            pessoal_centavos=pessoal,
            moeda="BRL",
            origens=[origem],
        )
        if p.get("contexto"):
            x["contexto"] = p["contexto"]
        if pessoal is not None:
            x.setdefault(
                "contexto",
                f"Responsabilidade declarada: {pessoal} centavos pessoais de {total} centavos integrais.",
            )
            x["origens_contexto"] = [origem]
        categoria(x)
        return x

    def meio(x, meio_, vencimento):
        exigir(meio_ in ("cartao", "direto"), "Escolha cartão ou pagamento direto")
        x["meio"] = meio_
        if meio_ == "cartao":
            data(vencimento)
            x["vencimento"] = vencimento
        x["evidencia"] = "informada"

    def acertos(vinculo, limite):
        lista = p.get("acertos", [])
        exigir(isinstance(lista, list), "Lista de acertos inválida")
        exigir(
            all(
                isinstance(a, dict) and inteiro(a.get("valor_centavos")) and a["valor_centavos"] > 0
                for a in lista
            ),
            "Valor de acerto inválido",
        )
        exigir(sum(a["valor_centavos"] for a in lista) <= limite, "Acertos excedem a parte de terceiros")
        for a in lista:
            x = dict(
                descricao=p.get("descricao"),
                pessoa=a.get("pessoa"),
                valor_centavos=a["valor_centavos"],
                moeda="BRL",
                sentido="a_receber",
                situacao="pendente",
                origens=[origem],
                **vinculo,
            )
            if p.get("data"):
                x["data"] = p["data"]
            if a.get("data_prevista"):
                x["data_prevista"] = a["data_prevista"]
            novo("acerto", x)

    if op == "salvar_pessoa_acerto":
        nome = p.get("nome")
        exigir(isinstance(nome, str) and bool(nome.strip()), "Informe o nome da pessoa")
        existente = next(
            (
                (rid, r["dados"])
                for rid, r in rs.items()
                if r["tipo"] == "pessoa_acerto" and chave_pessoa(r["dados"]["nome"]) == chave_pessoa(nome)
            ),
            None,
        )
        if existente is None:
            novo("pessoa_acerto", dict(nome=nome.strip(), ativa=True, origens=[origem]))
        else:
            rid, x = existente
            exigir(not x["ativa"], "Essa pessoa já está salva")
            corrigir(rid, dict(x, nome=nome.strip(), ativa=True, origens=[*x["origens"], origem]))
    elif op == "remover_pessoa_acerto":
        rid = p.get("id")
        r = versao(rid, p.get("versao"))
        exigir(r["tipo"] == "pessoa_acerto" and r["dados"]["ativa"], "Pessoa salva inválida")
        x = r["dados"]
        corrigir(rid, dict(x, ativa=False, origens=[*x["origens"], origem]))
    elif op == "conferir_aviso":
        exigir(bool(p.get("motivo")), "Informe o que você conferiu")
        aviso = next((a for a in b._separar_avisos(rs)[0] if a["chave"] == p.get("chave")), None)
        exigir(
            aviso is not None and aviso["impressao"] == p.get("impressao"),
            "O aviso mudou. Atualize os dados antes de conferir",
        )
        exigir(aviso["impressao"] is not None, "Este aviso só sai da lista quando o registro for corrigido")
        x = dict(
            chave=aviso["chave"],
            impressao=aviso["impressao"],
            descricao=aviso["titulo"],
            data=dt.date.today().isoformat(),
            ativa=True,
            origens=[origem],
        )
        anterior = next(
            (
                rid
                for rid, r in rs.items()
                if r["tipo"] == "conferencia" and r["dados"]["chave"] == aviso["chave"]
            ),
            None,
        )
        if anterior:
            corrigir(anterior, dict(x, origens=[*rs[anterior]["dados"]["origens"], origem]))
        else:
            novo("conferencia", x)
    elif op == "voltar_aviso":
        rid = p.get("id")
        r = versao(rid, p.get("versao"))
        exigir(r["tipo"] == "conferencia" and r["dados"]["ativa"], "Conferência inválida")
        x = r["dados"]
        corrigir(rid, dict(x, ativa=False, origens=[*x["origens"], origem]))
    elif op in ("resolver_pendencia", "reabrir_pendencia"):
        resolver = op == "resolver_pendencia"
        exigir(not resolver or bool(p.get("motivo")), "Informe como a pendência foi resolvida")
        rid = p.get("id")
        r = versao(rid, p.get("versao"))
        exigir(
            r["tipo"] == "pendencia" and r["dados"]["resolvida"] is not resolver,
            "A pendência mudou. Atualize os dados",
        )
        corrigir(rid, dict(r["dados"], resolvida=resolver))
    elif op == "criar_categoria":
        x = {"nome": p.get("nome"), "ativa": True, "origens": [origem]}
        if p.get("pai_id"):
            x["pai_id"] = p["pai_id"]
        novo("categoria", x)
    elif op == "editar_categoria":
        rid = p.get("id")
        r = versao(rid, p.get("versao"))
        exigir(r["tipo"] == "categoria", "Categoria inválida")
        x = copy.deepcopy(r["dados"])
        for k in ("nome", "ativa"):
            if k in p:
                x[k] = p[k]
        x["origens"].append(origem)
        corrigir(rid, x)
    elif op == "classificar":
        ids = p.get("ids")
        exigir(isinstance(ids, list) and bool(ids), "Selecione os registros")
        exigir(p.get("escopo", "origem") in ("origem", "item"), "Escopo inválido")
        alvos = set()
        for rid in ids:
            r = versao(rid, p.get("versoes", {}).get(rid))
            exigir(
                r["tipo"]
                in ("compra", "compromisso", "cobranca", "ajuste", "aulas", "previsao", "sessao_servico"),
                "Registro não classificável",
            )
            if p.get("escopo", "origem") == "origem":
                visitados = set()
                while rid not in visitados:
                    visitados.add(rid)
                    x = r["dados"]
                    outro = (
                        x.get("compra")
                        or x.get("compromisso")
                        or x.get("previsao")
                        or x.get("aulas")
                        or x.get("sessao_servico")
                        or (x.get("cobranca") if r["tipo"] == "ajuste" else None)
                    )
                    if not outro:
                        break
                    rid = outro
                    r = registro(rid)
            alvos.add(rid)
        exigir("categoria_id" in p, "Informe a categoria, ou Sem categoria")
        for rid in sorted(alvos):
            x = copy.deepcopy(rs[rid]["dados"])
            categoria(x)
            corrigir(rid, x)
    elif op in ("criar_renda", "criar_meta_destinacao", "criar_aporte"):
        tipo = op.removeprefix("criar_")
        x = dict(
            descricao=p.get("descricao"),
            valor_centavos=p.get("valor_centavos"),
            moeda="BRL",
            origens=[origem],
        )
        if tipo == "meta_destinacao":
            x.update(mes=p.get("mes"), natureza=p.get("natureza"))
            if x["natureza"] == "investimento":
                x["descricao"] = "Investimentos"
            if p.get("categoria_id") is not None:
                x["categoria_id"] = p["categoria_id"]
        else:
            x["data"] = p.get("data")
        novo(tipo, x)
    elif op == "criar_posicao":
        x = dict(
            descricao=p.get("descricao"),
            data=p.get("data"),
            ativos=p.get("ativos"),
            observacao=p.get("observacao") or "Saldos declarados na data indicada.",
            origens=[origem],
        )
        if p.get("fatura"):
            fatura = registro(p["fatura"], "fatura")["dados"]
            x.update(fatura=p["fatura"], fatura_documental_centavos=fatura["total_centavos"])
        if p.get("fatura_informada_centavos") is not None:
            x["fatura_informada_centavos"] = p["fatura_informada_centavos"]
        novo("posicao", x)
    elif op == "criar_ajuste":
        total, pessoal = valores()
        natureza = p.get("natureza")
        exigir(natureza in ("estorno", "desconto", "juros", "outro"), "Escolha a natureza do ajuste")
        sinal = -1 if natureza in ("estorno", "desconto") else 1
        x = comum(sinal * total, sinal * pessoal if pessoal is not None else None)
        x.update(natureza=natureza, data=p.get("data"))
        if p.get("cobranca"):
            registro(p["cobranca"], "cobranca")
            x["cobranca"] = p["cobranca"]
        meio(x, p.get("meio"), p.get("vencimento"))
        novo("ajuste", x)
    elif op == "criar_despesa":
        total, pessoal = valores()
        x = comum(total, pessoal)
        x["data"] = p.get("data")
        meio(x, p.get("meio"), p.get("vencimento"))
        rid = novo("cobranca", x)
        acertos({"cobranca": rid}, 0 if pessoal is None else total - pessoal)
    elif op == "criar_compra":
        total, pessoal = valores()
        n = p.get("parcelas")
        exigir(inteiro(n) and 1 <= n <= 600, "Quantidade de parcelas inválida (1 a 600)")
        mensalidade = p.get("mensalidade_no_orcamento", False)
        exigir(type(mensalidade) is bool, "Classificação mensal inválida")
        primeiro = data(p.get("primeiro_vencimento"))
        cronograma = copy.deepcopy(p.get("cronograma"))
        if cronograma is None:
            exigir(pessoal in (None, 0, total), "Informe sua parte em cada parcela para uma compra dividida")
            base, resto = divmod(total, n)
            cronograma = []
            for i in range(n):
                v = base + (resto if i == n - 1 else 0)
                cronograma.append(
                    {
                        "data": somames(primeiro, i).isoformat(),
                        "valor_centavos": v,
                        "pessoal_centavos": None if pessoal is None else v if pessoal == total else 0,
                    }
                )
        exigir(
            isinstance(cronograma, list) and len(cronograma) == n,
            "Cronograma não corresponde à quantidade de parcelas",
        )
        exigir(
            all(
                isinstance(c, dict)
                and inteiro(c.get("valor_centavos"))
                and (
                    c.get("pessoal_centavos") is None
                    if pessoal is None
                    else inteiro(c.get("pessoal_centavos"))
                )
                for c in cronograma
            ),
            "Confira valor integral e pessoal de cada parcela",
        )
        exigir(
            sum(c["valor_centavos"] for c in cronograma) == total
            and (pessoal is None or sum(c["pessoal_centavos"] for c in cronograma) == pessoal),
            "Parcelas não fecham os valores integrais e pessoais",
        )
        exigir(cronograma[0]["data"] == primeiro.isoformat(), "Primeiro vencimento diverge do cronograma")
        x = comum(total, pessoal)
        x.update(data=p.get("data"), cronograma=cronograma, mensalidade_no_orcamento=mensalidade)
        if p.get("detalhe"):
            x["detalhe"] = p["detalhe"]
        rid = novo("compra", x)
        if p.get("cobrar_primeira"):
            c = cronograma[0]
            y = comum(c["valor_centavos"], c["pessoal_centavos"])
            y.update(data=p.get("data"), compra=rid, parcela=1)
            y.pop("categoria_id", None)
            y.pop("origens_classificacao", None)
            meio(y, p.get("meio", "cartao"), c["data"])
            novo("cobranca", y)
        acertos({"compra": rid}, 0 if pessoal is None else total - pessoal)
    elif op == "criar_compromisso":
        total, pessoal = valores()
        inicio = p.get("inicio")
        data(inicio)
        x = comum(total, pessoal)
        x.pop("valor_centavos")
        x.pop("moeda")
        x.update(
            inicio=inicio,
            periodicidade_meses=p.get("periodicidade_meses"),
            fases=[{"desde": inicio, "valor_centavos": total, "pessoal_centavos": pessoal, "moeda": "BRL"}],
        )
        if p.get("fim"):
            x["fim"] = p["fim"]
        if p.get("detalhe"):
            x["detalhe"] = p["detalhe"]
        novo("compromisso", x)
    elif op == "criar_acerto":
        x = dict(
            descricao=p.get("descricao"),
            pessoa=p.get("pessoa"),
            valor_centavos=p.get("valor_centavos"),
            moeda="BRL",
            sentido=p.get("sentido"),
            situacao="pendente",
            origens=[origem],
        )
        for k in ("data", "data_prevista", "cobranca", "compra"):
            if p.get(k):
                x[k] = p[k]
        novo("acerto", x)
    elif op == "registrar_previsao":
        rid = p.get("id")
        r = versao(rid, p.get("versao"))
        x = r["dados"]
        t = r["tipo"]
        exigir(t in ("compra", "compromisso", "previsao", "aulas"), "Previsão incompatível")
        total, pessoal = valores()
        y = comum(total, pessoal)
        y["descricao"] = (
            p.get("descricao") or x.get("descricao") or ("Mensalidade de aulas — " + x.get("professor", ""))
        )
        y["data"] = p.get("data")
        data(y["data"])
        # Sem categoria própria, a cobrança herda a origem. Uma escolha explícita é respeitada.
        if t == "compra":
            n = p.get("parcela")
            exigir(inteiro(n) and 1 <= n <= len(x["cronograma"]), "Parcela inválida")
            prev = x["cronograma"][n - 1]
            y.update(compra=rid, parcela=n)
            venc = p.get("vencimento") or prev["data"]
        elif t == "compromisso":
            y.update(compromisso=rid, ocorrencia=p.get("ocorrencia"))
            venc = p.get("vencimento") or p.get("ocorrencia")
        elif t == "aulas":
            exigir(
                not any(
                    rr["tipo"] == "agenda_aulas"
                    and rr["dados"]["aulas"] == rid
                    and not rr["dados"].get("anulado")
                    for rr in rs.values()
                ),
                "Use o pagamento em Aulas para registrar cobrança e créditos juntos",
            )
            y.update(aulas=rid, ocorrencia_mes=p.get("ocorrencia_mes"))
            venc = p.get("vencimento")
        else:
            y["previsao"] = rid
            venc = p.get("vencimento")
        meio(y, p.get("meio", "direto" if t == "aulas" else "cartao"), venc)
        novo("cobranca", y)
    else:
        raise ValueError("Operação desconhecida")
    lote = {"id": "app-" + uid, "registros": itens}
    return lote
