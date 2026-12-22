"""Ponte privada do desktop. Sem rede; todas as escritas passam por Base.aplicar."""

import argparse
import copy
import datetime as dt
import json
import os
from pathlib import Path
import sys
import tempfile
import uuid
from nucleo import Base, exigir, mesval, somames, restaurar, sincronizar_pasta

EDITAVEIS = {
    "cobranca": "descricao data vencimento valor_centavos pessoal_centavos contexto",
    "ajuste": "descricao data vencimento valor_centavos pessoal_centavos contexto",
    "compra": "descricao data valor_centavos pessoal_centavos cronograma contexto mensalidade_no_orcamento detalhe",
    "compromisso": "descricao inicio fim periodicidade_meses fases pessoal_centavos contexto detalhe",
    "acerto": "descricao pessoa data data_prevista valor_centavos",
    "liquidacao_acerto": "data valor_centavos anulado",
    "aulas": "data saldo_aulas precisao contexto realizadas total_aulas mensalidade_centavos retoma_pagamento_mes meses_sem_mensalidade",
    "previsao": "descricao mes data valor_centavos pessoal_centavos contexto",
    "posicao": "descricao data ativos fatura_informada_centavos observacao",
    "renda": "descricao data valor_centavos",
    "aporte": "descricao data valor_centavos",
    "meta_destinacao": "descricao mes valor_centavos categoria_id",
}


def consultar(b, mes=None, inicio_horizonte=None, mes_servicos=None):
    with b.trava():
        prova, e = b._snapshot_verificado()
        exigir(prova["integridade"], "Base sem integridade: consulta bloqueada")
        rs = e["registros"]
        mes = mes or max(
            (
                r["dados"]["vencimento"][:7]
                for r in rs.values()
                if r["tipo"] == "fatura" and not r["dados"].get("anulado")
            ),
            default=dt.date.today().isoformat()[:7],
        )
        mes = mesval(mes)
        inicio = dt.date.fromisoformat(mesval(inicio_horizonte or mes) + "-01")
        referencias = [somames(inicio, n).isoformat()[:7] for n in range(12)]
        exigir(mes in referencias, "O mês selecionado deve estar no período exibido")
        meses = [b._mes(ref, rs=rs, avisos_base=prova["avisos"]) for ref in referencias]
        from analise import analisar_mes, consultar_destinacao, consultar_renda, resumir_compras

        analises = [analisar_mes(rs, m) for m in meses]
        for m, a in zip(meses, analises):
            m["previsao_pessoal_centavos"] = a["previsto_centavos"]
            m["aulas_planejadas_centavos"] = a["aulas_centavos"]
            m["total_planejado_conhecido_centavos"] = a["total_centavos"]
        categorias = [
            dict(r["dados"], id=i, versao=r["versao"], pai_id=r["dados"].get("pai_id"))
            for i, r in rs.items()
            if r["tipo"] == "categoria" and not r["dados"].get("anulado")
        ]
        substituidas = {
            r["dados"]["previsao"]
            for r in rs.values()
            if r["tipo"] == "cobranca" and not r["dados"].get("anulado") and "previsao" in r["dados"]
        }
        agenda = sorted(
            [
                dict(r["dados"], id=i, versao=r["versao"])
                for i, r in rs.items()
                if r["tipo"] == "previsao" and not r["dados"].get("anulado") and i not in substituidas
            ],
            key=lambda x: (x["mes"], x.get("data", "")),
        )
        pos = []
        for i, r in rs.items():
            x = r["dados"]
            if r["tipo"] == "posicao" and not x.get("anulado"):
                total = sum(a["valor_centavos"] for a in x["ativos"])
                foto = dict(x, id=i, total_ativos_centavos=total)
                if "fatura_informada_centavos" in x:
                    foto["ativos_menos_fatura_informada_centavos"] = total - x["fatura_informada_centavos"]
                    if "fatura_documental_centavos" in x:
                        foto["diferenca_fatura_centavos"] = (
                            x["fatura_informada_centavos"] - x["fatura_documental_centavos"]
                        )
                pos.append(foto)
        from aulas import consultar_aulas

        calendario = consultar_aulas(rs, mes)
        from servicos import consultar_servicos

        servicos = consultar_servicos(rs, mes_servicos)
        renda = consultar_renda(rs, mes)
        destinacao = consultar_destinacao(rs, analises[referencias.index(mes)], renda)
        relatorios = {m["mes"]: (m, a) for m, a in zip(meses, analises)}
        saldo_base = _consultar_saldo_base(b, (prova, e), relatorios)
        avisos_base, conferidos = b._separar_avisos(rs)
        return dict(
            registros=rs,
            mes_selecionado=mes,
            inicio_horizonte=referencias[0],
            meses=meses,
            categorias=categorias,
            analises=analises,
            resumos_compras=resumir_compras(rs),
            agenda=agenda,
            acertos=b._acertos(rs=rs),
            posicoes=sorted(pos, key=lambda x: x["data"], reverse=True),
            aulas=calendario,
            servicos=servicos,
            renda=renda,
            destinacao=destinacao,
            saldo_base=saldo_base,
            pendencias=[
                dict(r["dados"], id=i, versao=r["versao"])
                for i, r in rs.items()
                if r["tipo"] == "pendencia" and not r["dados"]["resolvida"]
            ],
            pendencias_resolvidas=[
                dict(r["dados"], id=i, versao=r["versao"])
                for i, r in rs.items()
                if r["tipo"] == "pendencia" and r["dados"]["resolvida"]
            ],
            avisos_base=avisos_base,
            avisos_conferidos=[
                dict(
                    id=a["conferencia"]["id"],
                    versao=a["conferencia"]["versao"],
                    titulo=a["titulo"],
                    data=a["conferencia"]["data"],
                    motivo=a["conferencia"]["origens"][-1]["localizador"],
                )
                for a in conferidos
            ],
            atualizado=e["auditoria"][-1]["instante"] if e["auditoria"] else None,
            editaveis={t: s.split() for t, s in EDITAVEIS.items()},
        )


def _acompanhar_fases(antes, x, patch):
    """Leva às fases as mudanças feitas nos campos gerais da assinatura."""
    fases = x["fases"]
    if "inicio" in patch and fases and fases[0].get("desde") == antes["inicio"]:
        fases[0]["desde"] = x["inicio"]
    if "pessoal_centavos" not in patch:
        return
    geral = antes.get("pessoal_centavos")
    originais = antes["fases"]
    aplicada = False
    for i, fase in enumerate(fases):
        parte = fase.get("pessoal_centavos")
        mudou = i >= len(originais) or parte != originais[i].get("pessoal_centavos")
        if not mudou and parte == geral:
            fase["pessoal_centavos"] = x["pessoal_centavos"]
        aplicada = aplicada or fase.get("pessoal_centavos") in (None, x["pessoal_centavos"])
    exigir(aplicada, "Cada preço desta assinatura tem uma parte própria. Altere sua parte em cada um.")


def preparar(b, pedido):
    exigir(isinstance(pedido, dict), "Pedido inválido")
    from aulas import OPERACOES_AULAS, construir_aulas
    from servicos import OPERACOES_SERVICOS, construir_servicos

    op = pedido.get("operacao")
    if op in OPERACOES_AULAS or op in OPERACOES_SERVICOS:
        lote = (construir_aulas if op in OPERACOES_AULAS else construir_servicos)(b, pedido)
        prova = b.preparar(lote)
        rs = b.exportar()["registros"]
        return dict(
            lote=lote,
            previa=[
                {"id": it["id"], "antes": rs.get(it["id"], {}).get("dados"), "depois": it["dados"]}
                for it in lote["registros"]
                if it["tipo"] != "fonte"
            ],
            avisos=prova["avisos"],
        )
    from cadastros import OPERACOES, construir

    if pedido.get("operacao") in OPERACOES:
        lote = construir(b, pedido)
        prova = b.preparar(lote)
        rs = b.exportar()["registros"]
        return dict(
            lote=lote,
            previa=[
                {"id": it["id"], "antes": rs.get(it["id"], {}).get("dados"), "depois": it["dados"]}
                for it in lote["registros"]
                if it["tipo"] != "fonte"
            ],
            avisos=prova["avisos"],
        )
    if op == "liquidar_todos":
        estado = b.exportar()
        rs = estado["registros"]
        revisao = estado["auditoria"][-1]["sequencia"] if estado["auditoria"] else 0
        from nucleo import chave_pessoa

        pessoa, sentido = pedido.get("pessoa"), pedido.get("sentido")
        exigir(
            isinstance(pessoa, str) and bool(pessoa.strip()) and sentido in ("a_receber", "a_pagar"),
            "Escolha uma pessoa e a direção dos acertos",
        )
        abertos = [
            a
            for a in b._acertos(rs=rs)["registros"]
            if a["chave_pessoa"] == chave_pessoa(pessoa)
            and a["sentido"] == sentido
            and a["restante_centavos"] > 0
        ]
        versoes = {a["id"]: a["versao"] for a in abertos}
        exigir(
            versoes and versoes == pedido.get("versoes"),
            "Os acertos mudaram. Atualize os dados antes de quitar.",
        )
        motivo = pedido.get("motivo")
        exigir(isinstance(motivo, str) and bool(motivo.strip()), "Informe o motivo")
        uid = uuid.uuid4().hex
        sid = "declaracao-app-" + uid
        origem = {"fonte": sid, "localizador": motivo}
        entradas = [
            dict(
                id=sid,
                tipo="fonte",
                dados=dict(natureza="declaracao", data=dt.date.today().isoformat(), texto=motivo),
            )
        ]
        previa = []
        for indice, a in enumerate(abertos):
            rid = a["id"]
            antigo = rs[rid]["dados"]
            novo = dict(antigo, situacao="acertado", origens=[*antigo["origens"], origem])
            entradas.append(
                dict(id=rid, tipo="acerto", dados=novo, versao_esperada=a["versao"], motivo=motivo)
            )
            entradas.append(
                dict(
                    id=f"liquidacao-{uid}-{indice}",
                    tipo="liquidacao_acerto",
                    dados=dict(
                        acerto=rid,
                        data=pedido.get("data"),
                        valor_centavos=a["restante_centavos"],
                        moeda="BRL",
                        origens=[origem],
                    ),
                )
            )
            previa.append(
                dict(
                    id=rid,
                    antes=None,
                    depois=dict(
                        descricao=a["descricao"],
                        data=pedido.get("data"),
                        valor_centavos=a["restante_centavos"],
                        situacao="acertado",
                    ),
                )
            )
        lote = dict(id="app-" + uid, registros=entradas)
        prova = b.preparar(lote, revisao=revisao)
        return dict(lote=lote, previa=previa, avisos=prova["avisos"], revisao=revisao)
    rs = b.exportar()["registros"]
    rid = pedido.get("id")
    exigir(rid in rs, "Registro inexistente")
    r = rs[rid]
    exigir(
        type(pedido.get("versao")) is int and pedido["versao"] == r["versao"],
        "Registro mudou; atualize a tela antes de editar",
    )
    exigir(not r["dados"].get("anulado"), "Registro anulado não pode ser editado aqui")
    motivo = pedido.get("motivo", "")
    exigir(isinstance(motivo, str) and bool(motivo.strip()), "Informe o motivo")
    uid = uuid.uuid4().hex
    sid = "declaracao-app-" + uid
    origem = {"fonte": sid, "localizador": "Declaração no aplicativo desktop: " + motivo}
    entradas = [
        {
            "id": sid,
            "tipo": "fonte",
            "dados": {
                "natureza": "declaracao",
                "data": dt.date.today().isoformat(),
                "texto": motivo + "\n" + json.dumps(pedido, ensure_ascii=False),
            },
        }
    ]

    def corrigir(i, d):
        old = rs[i]
        d = copy.deepcopy(d)
        if "origens" in d:
            d["origens"].append(origem)
        entradas.append(dict(id=i, tipo=old["tipo"], dados=d, versao_esperada=old["versao"], motivo=motivo))

    x = copy.deepcopy(r["dados"])
    alvo = None
    if pedido.get("operacao") == "editar":
        if r["tipo"] == "aulas" and any(
            rr["tipo"] == "agenda_aulas" and rr["dados"]["aulas"] == rid and not rr["dados"].get("anulado")
            for rr in rs.values()
        ):
            raise ValueError(
                "Saldo inicial preservado. Use Serviços para ajustar o saldo ou corrigir presenças."
            )
        patch = pedido.get("patch")
        exigir(isinstance(patch, dict) and bool(patch), "Nenhuma alteração informada")
        exigir(
            r["tipo"] in EDITAVEIS and set(patch) <= set(EDITAVEIS[r["tipo"]].split()), "Campo não editável"
        )
        for k, v in patch.items():
            if v is None and (
                k in ("fim", "detalhe", "fatura_informada_centavos")
                or (k in ("data", "data_prevista") and r["tipo"] == "acerto")
            ):
                x.pop(k, None)
            elif k == "observacao" and v is None:
                x[k] = "Saldos declarados na data indicada."
            else:
                x[k] = v
        if r["tipo"] == "compromisso":
            _acompanhar_fases(r["dados"], x, patch)
        if (
            r["tipo"] in ("cobranca", "ajuste")
            and r["dados"]["evidencia"] == "documentada"
            and any(
                k in patch and patch[k] != r["dados"].get(k) for k in ("valor_centavos", "data", "vencimento")
            )
        ):
            x["evidencia"] = "informada"
        if any(k in patch for k in ("pessoal_centavos", "fases", "cronograma", "contexto")) and r["tipo"] in (
            "cobranca",
            "ajuste",
            "compra",
            "compromisso",
        ):
            x["contexto"] = x.get("contexto") or motivo
            x.setdefault("origens_contexto", []).append(origem)
        if r["tipo"] == "liquidacao_acerto":
            alvo = x["acerto"]
        if r["tipo"] == "acerto":
            alvo = rid
        corrigir(rid, x)
    elif op == "anular":
        exigir(
            r["tipo"] in ("cobranca", "ajuste", "renda", "meta_destinacao", "aporte"),
            "Este tipo de registro não pode ser anulado por esta ação",
        )
        x["anulado"] = True
        corrigir(rid, x)
    elif pedido.get("operacao") == "liquidar":
        exigir(r["tipo"] == "acerto" and x["situacao"] == "pendente", "Acerto já quitado ou inválido")
        entradas.append(
            {
                "id": "liquidacao-" + uid,
                "tipo": "liquidacao_acerto",
                "dados": {
                    "acerto": rid,
                    "data": pedido.get("data"),
                    "valor_centavos": pedido.get("valor_centavos"),
                    "moeda": "BRL",
                    "origens": [origem],
                },
            }
        )
        alvo = rid
    else:
        raise ValueError("Operação desconhecida")
    if alvo:
        futuro = copy.deepcopy(rs)
        for it in entradas:
            futuro[it["id"]] = {"tipo": it["tipo"], "dados": it["dados"]}
        movimentos = [
            rr["dados"]
            for rr in futuro.values()
            if rr["tipo"] == "liquidacao_acerto" and rr["dados"]["acerto"] == alvo
        ]
        if movimentos:
            pago = sum(m["valor_centavos"] for m in movimentos if not m.get("anulado"))
            a = copy.deepcopy(futuro[alvo]["dados"])
            a["situacao"] = "acertado" if pago == a["valor_centavos"] else "pendente"
            existentes = [it for it in entradas if it["id"] == alvo]
            if existentes:
                existentes[0]["dados"]["situacao"] = a["situacao"]
            else:
                corrigir(alvo, a)
    lote = {"id": "app-" + uid, "registros": entradas}
    prova = b.preparar(lote)
    return dict(
        lote=lote,
        previa=[
            {"id": it["id"], "antes": rs.get(it["id"], {}).get("dados"), "depois": it["dados"]}
            for it in entradas
            if it["tipo"] != "fonte"
        ],
        avisos=prova["avisos"],
    )


def aplicar(b, lote, pasta=Path("."), revisao=None):
    resultado = b.aplicar(lote, pasta, revisao)
    if resultado.get("aplicado"):
        try:
            pasta = b.raiz / "lotes"
            pasta.mkdir(mode=0o700, exist_ok=True)
            arquivo = pasta / (lote["id"] + ".json")
            arquivo.write_text(json.dumps(lote, ensure_ascii=False, indent=2))
            arquivo.chmod(0o600)
            (b.raiz / "docs").mkdir(mode=0o700, exist_ok=True)
            with (b.raiz / "docs/ESTADO.md").open("a") as f:
                f.write(
                    "\n\n## Edição pelo aplicativo — "
                    + dt.datetime.now().isoformat(timespec="seconds")
                    + "\n\nLote `"
                    + lote["id"]
                    + "` aplicado com backup verificado e auditoria. Motivos e fontes preservados nos registros. Acertos continuam separados de despesas e renda.\n"
                )
        except OSError as exc:
            resultado.setdefault("avisos_operacao", []).append(
                "Gravação financeira concluída; falhou somente o registro auxiliar em arquivo: " + str(exc)
            )
    return resultado


def _gravar_configuracao(arquivo, valor):
    temporario = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=arquivo.parent, delete=False) as tmp:
            temporario = Path(tmp.name)
            json.dump(valor, tmp, ensure_ascii=False)
            tmp.flush()
            os.fsync(tmp.fileno())
        temporario.replace(arquivo)
        sincronizar_pasta(arquivo.parent)
    finally:
        if temporario is not None:
            temporario.unlink(missing_ok=True)


def _datar_saldo(arquivo, saldo):
    """Arquivos antigos não guardam quando o saldo foi informado; vale a data da gravação."""
    exigir(isinstance(saldo, dict), "Configuração de saldo inválida")
    if saldo.get("informado_em") is None:
        gravado = dt.datetime.fromtimestamp(arquivo.stat().st_mtime, dt.timezone.utc)
        saldo = dict(saldo, informado_em=gravado.isoformat())
    return saldo


def _momento_do_saldo(arquivo, saldo):
    """Mudar só a renda não altera o momento a que o saldo se refere."""
    try:
        anterior = _datar_saldo(arquivo, json.loads(arquivo.read_text(encoding="utf-8")))
        if all(anterior.get(k) == saldo.get(k) for k in ("mes", "inicial_centavos")):
            return anterior["informado_em"]
    except (OSError, ValueError, RecursionError):
        pass
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _consultar_saldo_base(b, estado, relatorios):
    from planejamento import simular, validar_cenario

    arquivo = b.db.with_name("saldo-base.json")
    resultado = dict(parametros=None, projecao=None, avisos=[])
    try:
        conteudo = arquivo.read_text(encoding="utf-8")
    except FileNotFoundError:
        return resultado
    except (OSError, UnicodeError):
        resultado["avisos"].append(
            "Não foi possível ler o arquivo de saldo. Confira as permissões e o conteúdo."
        )
        return resultado
    try:
        saldo = _datar_saldo(arquivo, json.loads(conteudo))
        cenario = validar_cenario(dict(nome="Projeção da base", inicio=saldo.get("mes"), saldo=saldo))
        if cenario["inicio"] >= dt.date.today().isoformat()[:7]:
            resultado["projecao"] = simular(b, cenario, estado=estado, relatorios=relatorios)[
                "saldo_projetado"
            ]
        resultado["parametros"] = cenario["saldo"]
    except (ValueError, OverflowError, RecursionError):
        resultado["avisos"].append(
            "Saldo inválido ou fora dos limites da projeção. Informe saldo e renda novamente na Visão geral."
        )
    return resultado


def planejamento(b, pedido):
    from planejamento import simular, validar_cenario

    exigir(isinstance(pedido, dict), "Pedido de planejamento inválido")
    acao = pedido.get("acao")
    with b.trava():
        exigir(b.db.is_file(), "Crie ou abra uma base para planejar")
        if acao == "simular":
            return simular(b, pedido.get("cenario"))
        if acao == "salvar_saldo_base":
            saldo = pedido.get("saldo")
            exigir(isinstance(saldo, dict), "Informe o saldo e a renda estimada")
            inicio = mesval(saldo.get("mes"))
            exigir(inicio >= dt.date.today().isoformat()[:7], "Escolha o mês atual ou um futuro")
            arquivo_saldo = b.db.with_name("saldo-base.json")
            saldo = dict(saldo, informado_em=_momento_do_saldo(arquivo_saldo, saldo))
            cenario = validar_cenario(dict(nome="Projeção da base", inicio=inicio, saldo=saldo))
            projecao = simular(b, cenario)["saldo_projetado"]
            if arquivo_saldo.exists():
                b._backup()
            _gravar_configuracao(arquivo_saldo, cenario["saldo"])
            return dict(parametros=cenario["saldo"], projecao=projecao, avisos=[])
        arquivo = b.db.with_name("planejamento.json")
        if arquivo.exists():
            salvos = json.loads(arquivo.read_text(encoding="utf-8"))
            exigir(isinstance(salvos, list), "Arquivo de cenários inválido")
            cenarios = [validar_cenario(c) for c in salvos]
            ids = {c.get("id") for c in cenarios}
            exigir(None not in ids and len(ids) == len(cenarios), "IDs inválidos no arquivo de cenários")
        else:
            cenarios = []
        if acao == "listar":
            return {"cenarios": cenarios}
        if acao == "salvar":
            cenario = validar_cenario(pedido.get("cenario"))
            id_ = cenario.get("id")
            if id_ is None:
                cenario["id"] = str(uuid.uuid4())
                cenarios.append(cenario)
            else:
                exigir(any(c["id"] == id_ for c in cenarios), "Cenário salvo não encontrado")
                cenarios = [cenario if c["id"] == id_ else c for c in cenarios]
            resultado = {"cenario": cenario}
        elif acao == "excluir":
            id_ = pedido.get("id")
            exigir(any(c["id"] == id_ for c in cenarios), "Cenário salvo não encontrado")
            cenarios = [c for c in cenarios if c["id"] != id_]
            resultado = {}
        else:
            raise ValueError("Ação de planejamento desconhecida")
        _gravar_configuracao(arquivo, cenarios)
        return resultado


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--raiz", required=True, type=Path)
    parser.add_argument("--backups", type=Path, default=Path.home() / "Misc/Backups/Finanças")
    a = parser.parse_args()
    try:
        req = json.load(sys.stdin)
        b = Base(a.raiz, a.backups)
        acao = req["acao"]
        d = req.get("dados", {})
        if acao == "consultar":
            res = (
                consultar(b, d.get("mes"), d.get("inicio_horizonte"), d.get("mes_servicos"))
                if b.db.exists() or b.db.is_symlink()
                else {"base_ausente": True}
            )
        elif acao == "iniciar":
            b.raiz.mkdir(parents=True, exist_ok=True, mode=0o700)
            res = b.iniciar()
        elif acao == "backup":
            exigir(b.db.is_file(), "Crie ou abra uma base para fazer backup.")
            res = b.backup()
        elif acao == "restaurar":
            exigir(Path(d["arquivo"]).is_file(), "Escolha um arquivo de backup local.")
            destino = Path(d["destino"])
            destino.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            res = restaurar(d["arquivo"], destino, exigir_base=True)
        elif acao == "historico":
            res = b.historico()
        elif acao == "ler_extrato":
            from extrato import revisar_extrato

            res = revisar_extrato(b, Path(d["arquivo"]))
        elif acao == "preparar_extrato":
            from extrato import preparar_extrato

            res = preparar_extrato(b, Path(d["arquivo"]), d["pedido"])
        elif acao == "ler_ofx":
            from ofx import revisar_fatura

            res = revisar_fatura(b, Path(d["arquivo"]), d.get("vencimento"))
        elif acao == "preparar_ofx":
            from ofx import preparar_fatura

            res = preparar_fatura(b, Path(d["arquivo"]), d["pedido"])
        elif acao == "preparar":
            res = preparar(b, d)
        elif acao == "planejamento":
            res = planejamento(b, d)
        elif acao == "aplicar":
            res = aplicar(b, d["lote"], Path(d.get("pasta", ".")), d.get("revisao"))
        else:
            raise ValueError("Operação desconhecida")
        print(json.dumps({"ok": True, "resultado": res}, ensure_ascii=False))
    except Exception as exc:
        print(json.dumps({"ok": False, "erro": str(exc)}, ensure_ascii=False))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
