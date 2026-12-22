"""Consultas e relatórios calculados sobre uma leitura verificada da base."""

import datetime as dt
import hashlib
import json
from decimal import Decimal, ROUND_HALF_UP

from validacao import chave_pessoa, data, exigir, mesval, referente, somames, validar


def _reais(n):
    inteiro_, resto = divmod(abs(n), 100)
    return f"{'-' if n < 0 else ''}R$ {inteiro_:,}".replace(",", ".") + f",{resto:02d}"


def _valor(x):
    n = x.get("valor_centavos")
    if n is None:
        return "valor não informado"
    return _reais(n) if x["moeda"] == "BRL" else f"{_reais(n).replace('R$ ', '')} {x['moeda']}"


def _dia(iso):
    return "/".join(reversed(iso.split("-")))


def _faturas_superadas(rs):
    """Fotografias cujos lançamentos estão todos em outra mais completa do mesmo vencimento."""
    faturas = [
        (
            id_,
            r["dados"]["vencimento"],
            {c["registro"] for c in r["dados"]["componentes"] if "registro" in c},
            max(rs[o["fonte"]]["dados"]["data"] for o in r["dados"]["origens"]),
        )
        for id_, r in rs.items()
        if r["tipo"] == "fatura" and not r["dados"].get("anulado")
    ]
    return {
        id_
        for id_, vencimento, itens, lida in faturas
        if itens
        and any(
            outra != id_
            and vencimento == outro_vencimento
            and (itens < outros or (itens == outros and lida < outra_lida))
            for outra, outro_vencimento, outros, outra_lida in faturas
        )
    }


class Consultas:
    def _avisos(self, rs):
        """Textos dos avisos que ainda pedem conferência."""
        return [a["texto"] for a in self._separar_avisos(rs)[0]]

    def _separar_avisos(self, rs):
        """Separa os avisos ativos dos conferidos. Um valor diferente volta a avisar."""
        conferencias = {
            r["dados"]["chave"]: dict(r["dados"], id=id_, versao=r["versao"])
            for id_, r in rs.items()
            if r["tipo"] == "conferencia" and r["dados"]["ativa"]
        }
        ativos, conferidos = [], []
        for aviso in self._avisos_detalhados(rs):
            feita = conferencias.get(aviso["chave"])
            if feita and feita["impressao"] == aviso["impressao"]:
                conferidos.append(dict(aviso, conferencia=feita))
            else:
                ativos.append(aviso)
        return ativos, conferidos

    @staticmethod
    def _avisos_detalhados(rs):
        avisos = []

        def avisar(chave, texto, titulo, registro=None, valores=None):
            """Só avisos com valores comparáveis podem ser marcados como conferidos."""
            impressao = None
            if valores is not None:
                conteudo = json.dumps([chave, valores], ensure_ascii=False)
                impressao = hashlib.sha256(conteudo.encode()).hexdigest()
            avisos.append(
                dict(chave=chave, texto=texto, titulo=titulo, registro=registro, impressao=impressao)
            )

        superadas = _faturas_superadas(rs)
        usados = {}
        for id_, r in rs.items():
            x = r["dados"]
            t = r["tipo"]
            if x.get("anulado"):
                continue
            if t == "cobranca":
                esperado = None
                if "compra" in x:
                    esperado = dict(
                        rs[x["compra"]]["dados"]["cronograma"][x["parcela"] - 1],
                        moeda=rs[x["compra"]]["dados"]["moeda"],
                    )
                    if "origens_cancelamento" in esperado:
                        avisar(
                            f"cancelada:{id_}",
                            f"{id_}: parcela cobrada após confirmação de cancelamento; conferir fonte",
                            f"{x['descricao']}: parcela cobrada depois do cancelamento confirmado",
                            id_,
                            [x["valor_centavos"], x["data"]],
                        )
                if "compromisso" in x:
                    c = rs[x["compromisso"]]["dados"]
                    fase = [f for f in c["fases"] if f["desde"] <= x["ocorrencia"]][-1]
                    esperado = dict(fase, data=x["ocorrencia"])
                if esperado:
                    if x["moeda"] != esperado["moeda"] or x["valor_centavos"] != esperado["valor_centavos"]:
                        avisar(
                            f"valor-cronograma:{id_}",
                            f"{id_}: valor/moeda diverge do cronograma; conferir fonte",
                            f"{x['descricao']}: cobrado {_valor(x)}, previsto {_valor(esperado)}",
                            id_,
                            [x["moeda"], x["valor_centavos"], esperado["moeda"], esperado["valor_centavos"]],
                        )
                    efetiva = x.get("vencimento", x["data"])
                    if efetiva != esperado["data"]:
                        avisar(
                            f"data-cronograma:{id_}",
                            f"{id_}: data diverge do cronograma ({efetiva} / {esperado['data']})",
                            f"{x['descricao']}: data {_dia(efetiva)}, prevista para {_dia(esperado['data'])}",
                            id_,
                            [efetiva, esperado["data"]],
                        )
            if t == "pendencia" and not x["resolvida"] and x.get("classe") != "planejamento":
                avisar(f"pendencia:{id_}", f"{id_}: {x['descricao']}", x["descricao"], id_)
            if t in ("cobranca", "ajuste") and (
                x["moeda"] != "BRL" or x["valor_centavos"] is None or x["evidencia"] == "pendente"
            ):
                avisar(
                    f"sem-valor:{id_}",
                    f"{id_}: valor em reais ou evidência pendente; excluído do total conhecido",
                    f"{x['descricao']}: falta confirmar o valor em reais. Fora do total",
                    id_,
                )
            if t == "ajuste" and x["natureza"] == "estorno" and "cobranca" not in x and "compra" not in x:
                avisar(
                    f"estorno-sem-vinculo:{id_}",
                    f"{id_}: estorno sem cobrança vinculada; não tratado como receita ou valor a receber",
                    f"{x['descricao']}: estorno de {_dia(x['data'])} sem cobrança vinculada",
                    id_,
                    [x["valor_centavos"], x["data"]],
                )
            if t == "compra" and not x["cronograma"]:
                avisar(
                    f"sem-cronograma:{id_}",
                    f"{id_}: compra sem cronograma; projeção incompleta",
                    f"{x['descricao']}: compra sem parcelas cadastradas. Previsão incompleta",
                    id_,
                )
            if t == "fatura":
                nome = f"Fatura de {_dia(x['vencimento'])}"
                total = sum(
                    rs[c["registro"]]["dados"]["valor_centavos"] if "registro" in c else c["valor_centavos"]
                    for c in x["componentes"]
                )
                if x.get("linhas_pendentes"):
                    avisar(
                        f"linhas-pendentes:{id_}",
                        f"{id_}: {x['linhas_pendentes']} linha(s) do OFX a conciliar",
                        f"{nome}: {x['linhas_pendentes']} linha(s) a conciliar. Importe o arquivo novamente",
                    )
                if total != x["total_centavos"] and id_ not in superadas:
                    avisar(
                        f"total-fatura:{id_}",
                        f"{id_}: fatura diverge {x['total_centavos'] - total} centavos",
                        f"{nome}: os itens somam {_reais(total)} e o total informado é {_reais(x['total_centavos'])}",
                        valores=[x["total_centavos"], total],
                    )
                for co in x["componentes"]:
                    if "registro" in co and not id_.startswith("fatura-ofx-"):
                        rid = co["registro"]
                        if rid in usados:
                            avisar(
                                f"duas-faturas:{rid}",
                                f"{rid}: componente usado em duas faturas",
                                f"{rs[rid]['dados']['descricao']}: lançamento presente em duas faturas",
                                rid,
                                [usados[rid], id_],
                            )
                        usados[rid] = id_
                fontes = {o["fonte"] for o in x["origens"]}
                for rid, rr in rs.items():
                    d = rr["dados"]
                    if (
                        rr["tipo"] in ("cobranca", "ajuste")
                        and not d.get("anulado")
                        and d["meio"] == "cartao"
                        and d["vencimento"] == x["vencimento"]
                        and fontes & {o["fonte"] for o in d["origens"]}
                        and rid not in {co.get("registro") for co in x["componentes"]}
                    ):
                        avisar(
                            f"fora-da-fatura:{id_}:{rid}",
                            f"{id_}: lançamento {rid} da mesma fonte fora da composição",
                            f"{nome}: {d['descricao']}, de {_valor(d)}, ficou fora dos itens",
                            rid,
                            [d["valor_centavos"], d["data"]],
                        )
        # Similarity is a warning, not an instruction to merge legitimate purchases.
        similares = {}
        for id_, r in rs.items():
            if r["tipo"] == "cobranca" and not r["dados"].get("anulado"):
                x = r["dados"]
                k = (x["descricao"].casefold(), x["data"], x["valor_centavos"], x["moeda"])
                if k in similares:
                    par = sorted([similares[k], id_])
                    avisar(
                        "duplicacao:" + ":".join(par),
                        f"Possível duplicação: {similares[k]} / {id_}; conferir fontes",
                        f"Possível duplicação: {x['descricao']}, {_valor(x)} em {_dia(x['data'])}",
                        id_,
                        list(k),
                    )
                similares[k] = id_
        return avisos

    @staticmethod
    def _premissas(rs):
        return [
            r["dados"]["descricao"]
            for r in rs.values()
            if r["tipo"] == "pendencia"
            and not r["dados"]["resolvida"]
            and r["dados"].get("classe") == "planejamento"
        ]

    def _consulta_verificada(self):
        prova, estado = self._snapshot_verificado()
        exigir(prova["integridade"], "Relatório bloqueado: integridade inválida: " + str(prova["avisos"]))
        return estado["registros"], prova["avisos"]

    def mes(self, mes):
        with self.trava():
            rs, avisos = self._consulta_verificada()
            return self._mes(mes, rs=rs, avisos_base=avisos)

    def _mes(self, mes, *, rs=None, avisos_base=None):
        mesval(mes)
        if rs is None:
            rs = self.exportar()["registros"]
            validar(rs)
        from analise import compra_mensal, pessoal_parcela

        cobrancas = []
        ajustes = []
        previsoes = []
        recorrentes = []
        indefinidos = []
        parcelas_futuras = []

        def enriquecer(linha, x):
            linha["valor_integral_centavos"] = x.get("valor_centavos")
            linha["pessoal_centavos"] = x.get("pessoal_centavos")
            linha["terceiros_centavos"] = (
                x["valor_centavos"] - x["pessoal_centavos"]
                if x.get("valor_centavos") is not None and x.get("pessoal_centavos") is not None
                else None
            )
            return linha

        for id_, r in rs.items():
            t, x = r["tipo"], r["dados"]
            if x.get("anulado"):
                continue
            if t in ("cobranca", "ajuste") and referente(x) == mes:
                linha = enriquecer(dict(x, id=id_, tipo=t), x)
                if (
                    x.get("moeda") != "BRL"
                    or x.get("valor_centavos") is None
                    or x.get("pessoal_centavos") is None
                    or x["evidencia"] == "pendente"
                ):
                    indefinidos.append(linha)
                else:
                    (cobrancas if t == "cobranca" else ajustes).append(linha)
        fim = somames(data(mes + "-01"), 4)
        reconhecidas = {
            (r["dados"].get("compromisso"), r["dados"].get("ocorrencia"))
            for r in rs.values()
            if r["tipo"] == "cobranca" and not r["dados"].get("anulado")
        }
        parcelas = {
            (r["dados"].get("compra"), r["dados"].get("parcela"))
            for r in rs.values()
            if r["tipo"] == "cobranca" and not r["dados"].get("anulado")
        }
        aulas_cobradas = {
            (r["dados"]["aulas"], r["dados"]["ocorrencia_mes"])
            for r in rs.values()
            if r["tipo"] == "cobranca" and not r["dados"].get("anulado") and "aulas" in r["dados"]
        }
        previsoes_substituidas = {
            r["dados"]["previsao"]
            for r in rs.values()
            if r["tipo"] == "cobranca" and not r["dados"].get("anulado") and "previsao" in r["dados"]
        }
        cobrancas_futuras = []
        for id_, r in rs.items():
            x = r["dados"]
            if x.get("anulado"):
                continue
            if r["tipo"] in ("cobranca", "ajuste") and referente(x) > mes:
                cobrancas_futuras.append(enriquecer(dict(x, id=id_, tipo=r["tipo"]), x))
            if r["tipo"] == "compra":
                for n, c in enumerate(x["cronograma"], 1):
                    if mes <= c["data"][:7] and (id_, n) not in parcelas and "origens_cancelamento" not in c:
                        pessoal = pessoal_parcela(x, c)
                        linha = {
                            "data": c["data"],
                            "valor_centavos": c["valor_centavos"],
                            "valor_integral_centavos": c["valor_centavos"],
                            "pessoal_centavos": pessoal,
                            "terceiros_centavos": c["valor_centavos"] - pessoal
                            if c["valor_centavos"] is not None and pessoal is not None
                            else None,
                            "origem": id_,
                            "parcela": n,
                            "moeda": x["moeda"],
                        }
                        parcelas_futuras.append(linha)
                        if data(c["data"]) < fim:
                            previsoes.append(linha)
                pagamentos_mes = [
                    c
                    for n, c in enumerate(x["cronograma"], 1)
                    if c["data"][:7] == mes and ("origens_cancelamento" not in c or (id_, n) in parcelas)
                ]
                if compra_mensal(x) and pagamentos_mes:
                    pessoais = [pessoal_parcela(x, c) for c in pagamentos_mes]
                    integral = (
                        sum(c["valor_centavos"] for c in pagamentos_mes)
                        if all(type(c["valor_centavos"]) is int for c in pagamentos_mes)
                        else None
                    )
                    pessoal = sum(pessoais) if all(type(p) is int for p in pessoais) else None
                    recorrentes.append(
                        {
                            "id": id_,
                            "descricao": x["descricao"],
                            "equivalente_mensal_centavos": pessoal,
                            "equivalente_mensal_integral_centavos": integral,
                            "terceiros_mensal_centavos": integral - pessoal
                            if integral is not None and pessoal is not None
                            else None,
                            "fase": {
                                "desde": pagamentos_mes[0]["data"],
                                "valor_centavos": integral,
                                "pessoal_centavos": pessoal,
                                "moeda": x["moeda"],
                            },
                        }
                    )
                    if pessoal is None:
                        indefinidos.append(
                            {
                                "id": id_,
                                "tipo": "compra",
                                "descricao": x["descricao"],
                                "valor_centavos": integral,
                                "moeda": x["moeda"],
                                "pessoal_centavos": None,
                                "contexto": x.get("contexto"),
                                "origens_contexto": x.get("origens_contexto", []),
                            }
                        )
            if r["tipo"] == "compromisso":
                inicio = data(x["inicio"])
                ref = fim - dt.timedelta(days=1)
                n = max(
                    0,
                    ((data(mes + "-01").year - inicio.year) * 12 + data(mes + "-01").month - inicio.month)
                    // x["periodicidade_meses"],
                )
                d = somames(inicio, n * x["periodicidade_meses"])
                while d <= ref:
                    if (not x.get("fim") or d.isoformat() < x["fim"]) and d.isoformat()[:7] >= mes:
                        f = [f for f in x["fases"] if f["desde"] <= d.isoformat()][-1]
                        p = f.get("pessoal_centavos")
                        if p is None and x.get("pessoal_centavos") == 0:
                            p = 0
                        if p is None and x.get("pessoal_centavos") is not None:
                            p = x["pessoal_centavos"]
                        if (id_, d.isoformat()) not in reconhecidas:
                            previsoes.append(
                                {
                                    "data": d.isoformat(),
                                    "origem": id_,
                                    "moeda": f["moeda"],
                                    "valor_centavos": f["valor_centavos"],
                                    "valor_integral_centavos": f["valor_centavos"],
                                    "pessoal_centavos": p,
                                    "terceiros_centavos": f["valor_centavos"] - p
                                    if f.get("valor_centavos") is not None and p is not None
                                    else None,
                                }
                            )
                    n += 1
                    d = somames(inicio, n * x["periodicidade_meses"])
                referencia = somames(data(mes + "-01"), 1) - dt.timedelta(days=1)
                if inicio <= referencia and (not x.get("fim") or x["fim"] > referencia.isoformat()):
                    f = [f for f in x["fases"] if f["desde"] <= referencia.isoformat()][-1]
                    integral = (
                        None
                        if f["moeda"] != "BRL" or f["valor_centavos"] is None
                        else int(
                            (Decimal(f["valor_centavos"]) / x["periodicidade_meses"]).quantize(
                                Decimal("1"), rounding=ROUND_HALF_UP
                            )
                        )
                    )
                    pf = f.get("pessoal_centavos")
                    if pf is None and x.get("pessoal_centavos") == 0:
                        pf = 0
                    if pf is None and x.get("pessoal_centavos") is not None:
                        pf = x["pessoal_centavos"]
                    eq = (
                        None
                        if integral is None or pf is None
                        else int(
                            (Decimal(pf) / x["periodicidade_meses"]).quantize(
                                Decimal("1"), rounding=ROUND_HALF_UP
                            )
                        )
                    )
                    recorrentes.append(
                        {
                            "id": id_,
                            "descricao": x["descricao"],
                            "equivalente_mensal_centavos": eq,
                            "equivalente_mensal_integral_centavos": integral,
                            "terceiros_mensal_centavos": integral - eq
                            if integral is not None and eq is not None
                            else None,
                            "fase": f,
                        }
                    )
                    if eq is None:
                        indefinidos.append(
                            {
                                "id": id_,
                                "tipo": "compromisso",
                                "descricao": x["descricao"],
                                "valor_centavos": f["valor_centavos"],
                                "moeda": f["moeda"],
                                "pessoal_centavos": None,
                                "contexto": x.get("contexto"),
                                "origens_contexto": x.get("origens_contexto", []),
                            }
                        )
        integrals = [
            (r["tipo"], r["dados"])
            for r in rs.values()
            if r["tipo"] in ("cobranca", "ajuste")
            and not r["dados"].get("anulado")
            and referente(r["dados"]) == mes
            and r["dados"].get("moeda") == "BRL"
            and r["dados"].get("valor_centavos") is not None
            and r["dados"]["evidencia"] != "pendente"
        ]
        bruto = sum(x["valor_centavos"] for t, x in integrals if t == "cobranca")
        ajuste = sum(x["valor_centavos"] for t, x in integrals if t == "ajuste")
        bruto_p = sum(x["pessoal_centavos"] for x in cobrancas)
        ajuste_p = sum(x["pessoal_centavos"] for x in ajustes)
        terceros = sum(x["terceiros_centavos"] for x in cobrancas + ajustes)
        avisos = self._avisos(rs) if avisos_base is None else list(avisos_base)
        previsoes_avulsas_financeiras = [
            (id_, r["dados"])
            for id_, r in rs.items()
            if r["tipo"] == "previsao"
            and not r["dados"].get("anulado")
            and r["dados"]["mes"] == mes
            and r["dados"]["referencia"] == "financeira"
            and id_ not in previsoes_substituidas
        ]
        for id_, _ in previsoes_avulsas_financeiras:
            avisos.append(f"{id_}: previsão financeira avulsa sem cobrança; ainda não realizada.")
        if indefinidos:
            avisos.append(
                f"{len(indefinidos)} registro(s) com responsabilidade pessoal desconhecida; excluídos dos totais pessoais."
            )
        cobertura = next(
            (r["dados"] for r in rs.values() if r["tipo"] == "cobertura" and r["dados"]["mes"] == mes), None
        )
        total_pessoal = bruto_p + ajuste_p
        planos_aulas = [
            {
                "professor": r["dados"]["professor"],
                "valor_centavos": r["dados"]["mensalidade_centavos"],
                "dia_nao_informado": True,
            }
            for id_, r in rs.items()
            if r["tipo"] == "aulas"
            and not r["dados"].get("anulado")
            and "retoma_pagamento_mes" in r["dados"]
            and r["dados"]["retoma_pagamento_mes"] <= mes
            and mes not in r["dados"].get("meses_sem_mensalidade", [])
            and r["dados"].get("pagamento_mes") != mes
            and (id_, mes) not in aulas_cobradas
        ]
        from aulas import consultar_aulas
        from servicos import previsoes_servicos

        servicos_previstos = previsoes_servicos(rs, mes)
        calendario = consultar_aulas(rs, mes)
        configurados = {
            r["dados"]["aulas"]
            for r in rs.values()
            if r["tipo"] == "agenda_aulas" and not r["dados"].get("anulado")
        }
        configurados.update(
            i
            for i, r in rs.items()
            if r["tipo"] == "aulas" and r["dados"].get("planos_cobranca") and not r["dados"].get("anulado")
        )
        nomes_configurados = {rs[i]["dados"]["professor"] for i in configurados}
        planos_aulas = [p for p in planos_aulas if p["professor"] not in nomes_configurados]
        planos_aulas.extend(
            dict(p, professor=rs[p["aulas"]]["dados"]["professor"], dia_nao_informado=False)
            for p in calendario["previsoes"]
            if p["aulas"] in configurados and p["data"][:7] == mes
        )
        saldos_informados = [
            dict(r["dados"], id=id_)
            for id_, r in rs.items()
            if r["tipo"] == "posicao"
            and not r["dados"].get("anulado")
            and "fatura" in r["dados"]
            and rs[r["dados"]["fatura"]]["dados"]["vencimento"][:7] == mes
        ]
        return {
            "versao_relatorio": 2,
            "mes": mes,
            "levantamento_completo_declarado": bool(
                cobertura
                and cobertura["completa"]
                and not avisos
                and not indefinidos
                and not any(p["data"][:7] == mes for p in previsoes)
                and not previsoes_avulsas_financeiras
                and not planos_aulas
                and not servicos_previstos
            ),
            "planos_aulas_mes": planos_aulas,
            "servicos_previstos_mes": servicos_previstos,
            "premissas": self._premissas(rs),
            "cobertura": cobertura,
            "saldos_informados": sorted(saldos_informados, key=lambda x: (x["data"], x["id"])),
            "aviso": "Totais principais mostram somente a parte pessoal conhecida. Valores integrais e valores de terceiros são apresentados separadamente; desconhecidos não são atribuídos automaticamente.",
            "total_conhecido_centavos": total_pessoal,
            "gastos_brutos_centavos": bruto_p,
            "ajustes_centavos": ajuste_p,
            "documentado_liquido_centavos": sum(
                x["pessoal_centavos"] for x in cobrancas + ajustes if x["evidencia"] == "documentada"
            ),
            "informado_liquido_centavos": sum(
                x["pessoal_centavos"] for x in cobrancas + ajustes if x["evidencia"] == "informada"
            ),
            "gastos_brutos_integral_centavos": bruto,
            "tem_cobrancas_integrais_conhecidas": any(t == "cobranca" for t, _ in integrals),
            "ajustes_integral_centavos": ajuste,
            "total_integral_centavos": bruto + ajuste,
            "terceiros_centavos": terceros,
            "pessoal_indefinido": indefinidos,
            "cobrancas": cobrancas,
            "ajustes": ajustes,
            "fora_do_total": indefinidos,
            "cobrancas_futuras": cobrancas_futuras,
            "parcelas_futuras": parcelas_futuras,
            "recorrentes_referencia_fim_do_mes": recorrentes,
            "previsoes_mes_e_tres_seguintes": sorted(previsoes, key=lambda x: (x["data"], x["origem"])),
            "avisos": avisos,
        }

    def aulas(self):
        """Saldos de serviços já pagos, não dinheiro disponível nem nova despesa."""
        with self.trava():
            rs, _ = self._consulta_verificada()
            from aulas import consultar_aulas

            calendario = consultar_aulas(rs, dt.date.today().isoformat()[:7])
            derivados = {p["id"]: p for p in calendario["professores"]}
            professores = []
            for id_, r in rs.items():
                if r["tipo"] != "aulas" or r["dados"].get("anulado"):
                    continue
                x = dict(r["dados"], id=id_)
                if derivados[id_].get("agenda_id"):
                    x.update(
                        saldo_inicial=x["saldo_aulas"],
                        saldo_aulas=derivados[id_]["saldo_real"],
                        saldo_real=derivados[id_]["saldo_real"],
                        precisao=derivados[id_]["precisao"],
                    )
                professores.append(x)
            return {
                "aviso": "Saldo de serviços separado de dinheiro e despesas. Somente presenças confirmadas consomem créditos; previsões não alteram saldo. Pagamentos anteriores são contexto, não cobranças novas.",
                "professores": professores,
            }

    def posicao(self, id_):
        """Fotografia explícita de saldos; não soma snapshots nem acertos pendentes."""
        with self.trava():
            rs, _ = self._consulta_verificada()
            exigir(
                id_ in rs and rs[id_]["tipo"] == "posicao" and not rs[id_]["dados"].get("anulado"),
                "Posição não encontrada/ativa",
            )
            x = rs[id_]["dados"]
            total = sum(ativo["valor_centavos"] for ativo in x["ativos"])
            resultado = dict(x, id=id_, total_ativos_centavos=total)
            if "fatura_informada_centavos" in x:
                resultado["ativos_menos_fatura_informada_centavos"] = total - x["fatura_informada_centavos"]
                if "fatura_documental_centavos" in x:
                    resultado["diferenca_fatura_centavos"] = (
                        x["fatura_informada_centavos"] - x["fatura_documental_centavos"]
                    )
            return dict(
                resultado,
                aviso="Saldos declarados nessa data, sem receitas/despesas novas. Subtração da fatura é aritmética; não comprova liquidez, nem inclui parcelas futuras ou acertos pendentes.",
            )

    def historico(self):
        with self.trava():
            prova, estado = self._snapshot_verificado()
            exigir(prova["integridade"], "Histórico bloqueado por falha de integridade")
            resultado = []
            for evento in reversed(estado["auditoria"]):
                depois = json.loads(evento["posterior"])
                if depois["tipo"] == "fonte":
                    continue
                antes = json.loads(evento["anterior"]) if evento["anterior"] else None
                resultado.append(
                    dict(
                        id=evento["registro"],
                        lote=evento["lote"],
                        instante=evento["instante"],
                        motivo=evento["motivo"],
                        tipo=depois["tipo"],
                        versao=depois["versao"],
                        antes=antes and antes["dados"],
                        depois=depois["dados"],
                    )
                )
            return resultado

    def acertos(self):
        """Saldos explicitamente declarados, sem afetar despesas ou gerar renda."""
        with self.trava():
            rs, _ = self._consulta_verificada()
            return self._acertos(rs=rs)

    def renda(self, mes):
        from analise import consultar_renda

        mesval(mes)
        with self.trava():
            rs, _ = self._consulta_verificada()
            return consultar_renda(rs, mes)

    def destinacao(self, mes):
        from analise import analisar_mes, consultar_destinacao

        mesval(mes)
        with self.trava():
            rs, avisos = self._consulta_verificada()
            return consultar_destinacao(rs, analisar_mes(rs, self._mes(mes, rs=rs, avisos_base=avisos)))

    def _acertos(self, *, rs=None):
        if rs is None:
            rs = self.exportar()["registros"]
            validar(rs)
        pessoas = {}
        registros = []
        for id_, r in rs.items():
            if r["tipo"] != "acerto" or r["dados"].get("anulado"):
                continue
            x = r["dados"]
            chave = chave_pessoa(x["pessoa"])
            movimentos = [
                dict(rr["dados"], id=rid, versao=rr["versao"])
                for rid, rr in rs.items()
                if rr["tipo"] == "liquidacao_acerto" and rr["dados"]["acerto"] == id_
            ]
            pago = (
                sum(m["valor_centavos"] for m in movimentos if not m.get("anulado"))
                if movimentos
                else (x["valor_centavos"] if x["situacao"] == "acertado" else 0)
            )
            restante = x["valor_centavos"] - pago
            registros.append(
                dict(
                    x,
                    id=id_,
                    versao=r["versao"],
                    chave_pessoa=chave,
                    valor_original_centavos=x["valor_centavos"],
                    liquidado_centavos=pago,
                    restante_centavos=restante,
                    liquidacoes=movimentos,
                    situacao_calculada="acertado" if restante == 0 else "parcial" if pago else "pendente",
                )
            )
            if restante == 0:
                continue
            pessoa = pessoas.setdefault(
                chave, {"pessoa": x["pessoa"].strip(), "a_receber_centavos": 0, "a_pagar_centavos": 0}
            )
            pessoa[x["sentido"] + "_centavos"] += restante
        for x in pessoas.values():
            x["saldo_a_receber_centavos"] = x["a_receber_centavos"] - x["a_pagar_centavos"]
        salvas = []
        for id_, r in rs.items():
            x = r["dados"]
            if r["tipo"] != "pessoa_acerto" or not x["ativa"]:
                continue
            chave = chave_pessoa(x["nome"])
            saldo = pessoas.get(chave, {})
            salvas.append(
                dict(
                    id=id_,
                    versao=r["versao"],
                    nome=x["nome"],
                    chave=chave,
                    a_receber_centavos=saldo.get("a_receber_centavos", 0),
                    a_pagar_centavos=saldo.get("a_pagar_centavos", 0),
                )
            )
        return {
            "aviso": "Somente acertos explicitamente informados. Não são renda, despesa adicional ou prova de pagamento. Data ausente significa data original não informada.",
            "pessoas": sorted(pessoas.values(), key=lambda x: x["pessoa"].casefold()),
            "registros": registros,
            "pessoas_salvas": sorted(salvas, key=lambda x: x["chave"]),
        }
