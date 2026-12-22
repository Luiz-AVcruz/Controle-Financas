"""Sessões avulsas, agenda compartilhada e vínculo com cobranças."""

import copy
import datetime as dt
import json
import uuid

from aulas import ESTADOS, consultar_aulas
from nucleo import data, exigir, inteiro, mesval

CAMPOS_SERVICOS = {
    "servico": (
        {"descricao", "unidade", "tarifa_centavos", "origens"},
        {"profissional", "categoria_id", "origens_classificacao"},
    ),
    "sessao_servico": (
        {"servico", "data", "estado", "unidade", "tarifa_centavos", "origens"},
        {"minutos", "categoria_id", "origens_classificacao"},
    ),
}

OPERACOES_SERVICOS = {"salvar_servico", "salvar_sessao_servico", "cobrar_sessao_servico"}


def valor_sessao(sessao):
    tarifa = sessao["tarifa_centavos"]
    return tarifa if sessao["unidade"] == "sessao" else (tarifa * sessao["minutos"] + 30) // 60


def cobrancas_por_sessao(registros):
    return {
        r["dados"]["sessao_servico"]: (i, r)
        for i, r in registros.items()
        if r["tipo"] == "cobranca" and "sessao_servico" in r["dados"] and not r["dados"].get("anulado")
    }


def cobrar_servico_elegivel(dados):
    return (
        not dados.get("anulado")
        and dados.get("moeda") == "BRL"
        and inteiro(dados.get("valor_centavos"))
        and dados["valor_centavos"] > 0
        and dados.get("pessoal_centavos") == dados["valor_centavos"]
        and dados.get("evidencia") in ("documentada", "informada")
    )


def validar_servicos(registros):
    vinculadas = set()
    pagamentos_aulas = {
        r["dados"].get("cobranca")
        for r in registros.values()
        if r["tipo"] == "movimento_aulas" and not r["dados"].get("anulado")
    }
    for rid, r in registros.items():
        tipo, x = r["tipo"], r["dados"]
        if tipo in CAMPOS_SERVICOS:
            exigir(x["unidade"] in ("sessao", "hora"), "Unidade de serviço inválida")
            exigir(
                inteiro(x["tarifa_centavos"]) and x["tarifa_centavos"] > 0,
                "Informe um preço positivo em centavos",
            )
        if tipo == "servico" and "profissional" in x:
            exigir(isinstance(x["profissional"], str), "Profissional deve ser texto")
        if tipo == "sessao_servico":
            origem = registros.get(x["servico"])
            exigir(
                origem is not None
                and origem["tipo"] == "servico"
                and (x.get("anulado") or not origem["dados"].get("anulado")),
                "Serviço da sessão inexistente ou anulado",
            )
            exigir(x["estado"] in ESTADOS, "Situação da sessão inválida")
            exigir(
                x["estado"] != "realizada" or data(x["data"]) <= dt.date.today(),
                "Uma sessão futura não pode estar realizada",
            )
            if x["unidade"] == "hora":
                exigir(inteiro(x.get("minutos")) and x["minutos"] > 0, "Informe a duração em minutos")
            else:
                exigir("minutos" not in x, "Preço por sessão não usa duração")
        if tipo == "cobranca" and "sessao_servico" in x:
            sid = x["sessao_servico"]
            sessao = registros.get(sid)
            exigir(
                sessao is not None and sessao["tipo"] == "sessao_servico", "Sessão da cobrança inexistente"
            )
            if not x.get("anulado"):
                exigir(
                    not sessao["dados"].get("anulado") and cobrar_servico_elegivel(x),
                    "A sessão exige uma cobrança pessoal em reais, com valor conhecido",
                )
                exigir(
                    sid not in vinculadas and rid not in pagamentos_aulas,
                    "Sessão já tem cobrança ou cobrança pertence a créditos de aula",
                )
                vinculadas.add(sid)


def previsoes_servicos(registros, mes):
    cobradas = cobrancas_por_sessao(registros)
    return [
        dict(
            r["dados"],
            id=i,
            descricao=registros[r["dados"]["servico"]]["dados"]["descricao"],
            valor_centavos=valor_sessao(r["dados"]),
        )
        for i, r in registros.items()
        if r["tipo"] == "sessao_servico"
        and not r["dados"].get("anulado")
        and r["dados"]["data"][:7] == mes
        and r["dados"]["estado"] != "nao_aconteceu"
        and i not in cobradas
    ]


def mes_padrao(registros, hoje=None):
    hoje = hoje or dt.date.today()
    hoje_iso = hoje.isoformat()
    candidatos = []
    substituidas = set()
    for r in registros.values():
        tipo, x = r["tipo"], r["dados"]
        if tipo in ("sessao_aula", "sessao_servico") and not x.get("anulado"):
            if x["estado"] == "prevista" and x["data"] >= hoje_iso:
                candidatos.append(x["data"])
            if tipo == "sessao_aula" and not x["extra"]:
                substituidas.add((x["aulas"], x["data_original"]))
    for r in registros.values():
        x = r["dados"]
        if r["tipo"] != "agenda_aulas" or x.get("anulado"):
            continue
        if registros[x["aulas"]]["dados"].get("anulado"):
            continue
        dia = max(hoje, data(x["inicio"]))
        while True:
            dia += dt.timedelta(days=min((n - dia.weekday()) % 7 for n in x["dias_semana"]))
            iso = dia.isoformat()
            pausa = next((p for p in x["pausas"] if p["inicio"] <= iso <= p["fim"]), None)
            if pausa:
                dia = data(pausa["fim"]) + dt.timedelta(days=1)
            elif (x["aulas"], iso) in substituidas:
                dia += dt.timedelta(days=1)
            else:
                candidatos.append(iso)
                break
    return min(candidatos, default=hoje_iso)[:7]


def consultar_servicos(registros, mes=None, hoje=None):
    mes = mesval(mes) if mes else mes_padrao(registros, hoje)
    agenda = consultar_aulas(registros, mes, hoje)
    servicos = [
        dict(r["dados"], id=i, versao=r["versao"])
        for i, r in registros.items()
        if r["tipo"] == "servico" and not r["dados"].get("anulado")
    ]
    nomes = {s["id"]: s["descricao"] for s in servicos}
    cobradas = cobrancas_por_sessao(registros)
    sessoes = []
    for rid, r in registros.items():
        s = r["dados"]
        if r["tipo"] != "sessao_servico" or s.get("anulado") or s["data"][:7] != mes:
            continue
        cobranca = cobradas.get(rid)
        sessoes.append(
            dict(
                s,
                id=rid,
                versao=r["versao"],
                descricao=nomes[s["servico"]],
                valor_centavos=valor_sessao(s),
                cobranca_id=cobranca[0] if cobranca else None,
            )
        )
    agenda.update(mes=mes, servicos=servicos, sessoes_servicos=sessoes)
    return agenda


def construir_servicos(base, pedido):
    registros = base.exportar()["registros"]
    operacao = pedido["operacao"]
    uid = uuid.uuid4().hex
    hoje = dt.date.today()
    motivo = pedido.get("motivo") or "Registro de serviço no aplicativo"
    exigir(isinstance(motivo, str) and motivo.strip(), "Informe o motivo da alteração")
    fonte = "declaracao-servicos-" + uid
    origem = {"fonte": fonte, "localizador": motivo}
    itens = [
        {
            "id": fonte,
            "tipo": "fonte",
            "dados": {
                "natureza": "declaracao",
                "data": hoje.isoformat(),
                "texto": motivo + "\n" + json.dumps(pedido, ensure_ascii=False),
            },
        }
    ]

    def obter(rid, tipo):
        r = registros.get(rid)
        exigir(
            r is not None and r["tipo"] == tipo and not r["dados"].get("anulado"),
            "Registro inexistente, incompatível ou anulado",
        )
        return r

    def gravar(tipo, x, rid=None, versao=None):
        if rid is None:
            itens.append(dict(id=tipo + "-" + uid, tipo=tipo, dados=x))
        else:
            r = obter(rid, tipo)
            exigir(inteiro(versao) and versao == r["versao"], "Registro mudou. Atualize antes de editar")
            itens.append(dict(id=rid, tipo=tipo, dados=x, versao_esperada=versao, motivo=motivo))

    rid = pedido.get("id")
    versao = pedido.get("versao")
    if operacao == "salvar_servico":
        descricao = pedido.get("descricao")
        exigir(isinstance(descricao, str) and descricao.strip(), "Informe o nome do serviço")
        x = dict(
            descricao=descricao.strip(),
            profissional=pedido.get("profissional", ""),
            unidade=pedido.get("unidade"),
            tarifa_centavos=pedido.get("tarifa_centavos"),
            origens=(obter(rid, "servico")["dados"]["origens"] if rid else []) + [origem],
        )
        if pedido.get("categoria_id") is not None:
            x.update(categoria_id=pedido["categoria_id"], origens_classificacao=[origem])
        gravar("servico", x, rid, versao)
    elif operacao == "salvar_sessao_servico":
        anterior = obter(rid, "sessao_servico")["dados"] if rid else None
        servico_id = pedido.get("servico")
        servico = obter(servico_id, "servico")["dados"]
        exigir(not anterior or anterior["servico"] == servico_id, "A sessão pertence a outro serviço")
        padrao = anterior or servico
        x = dict(
            servico=servico_id,
            data=pedido.get("data"),
            estado=pedido.get("estado"),
            unidade=pedido.get("unidade", padrao["unidade"]),
            tarifa_centavos=pedido.get("tarifa_centavos", padrao["tarifa_centavos"]),
            origens=(anterior["origens"] if anterior else []) + [origem],
        )
        if x["unidade"] == "hora":
            x["minutos"] = pedido.get("minutos", padrao.get("minutos"))
        if "categoria_id" in padrao:
            x["categoria_id"] = padrao["categoria_id"]
            if padrao.get("origens_classificacao"):
                x["origens_classificacao"] = padrao["origens_classificacao"]
        gravar("sessao_servico", x, rid, versao)
    elif operacao == "cobrar_sessao_servico":
        sessao = obter(rid, "sessao_servico")["dados"]
        exigir(rid not in cobrancas_por_sessao(registros), "Já existe cobrança para esta sessão")
        cid = pedido.get("cobranca_id")
        if cid:
            x = copy.deepcopy(obter(cid, "cobranca")["dados"])
            exigir(
                not any(k in x for k in ("compra", "compromisso", "previsao", "aulas", "sessao_servico")),
                "A cobrança já está vinculada a outro registro",
            )
            x["origens"].append(origem)
        else:
            servico = obter(sessao["servico"], "servico")["dados"]
            valor = pedido.get("valor_centavos")
            x = dict(
                descricao=servico["descricao"],
                data=pedido.get("data"),
                meio=pedido.get("meio"),
                valor_centavos=valor,
                pessoal_centavos=valor,
                moeda="BRL",
                evidencia="informada",
                origens=[origem],
                origens_contexto=[origem],
                contexto="Cobrança pessoal de serviço declarada no aplicativo",
            )
            exigir(data(x["data"]) <= hoje, "Informe uma cobrança que já ocorreu")
            if x["meio"] == "cartao":
                x["vencimento"] = pedido.get("vencimento")
        x["sessao_servico"] = rid
        # Revisões concorrentes da sessão ou da cobrança invalidam este rascunho.
        gravar("sessao_servico", sessao, rid, versao)
        gravar("cobranca", x, cid, pedido.get("cobranca_versao"))
    else:
        raise ValueError("Operação de serviço desconhecida")
    return dict(id="servicos-" + uid, registros=itens)
