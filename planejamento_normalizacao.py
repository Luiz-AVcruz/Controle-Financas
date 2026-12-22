"""Cálculo de cenários de despesas sem gravar na base financeira."""

import datetime as dt
import uuid

from nucleo import exigir, mesval


_TIPOS_ADICAO = {"pontual", "fatura", "assinatura", "parcelado"}
_MEIOS = {"cartao", "direto"}


def _texto(valor, campo):
    exigir(isinstance(valor, str) and bool(valor.strip()), f"{campo} deve ser texto não vazio")
    return valor.strip()


def _data(valor, campo):
    exigir(isinstance(valor, str), f"{campo} deve ser uma data YYYY-MM-DD")
    try:
        parsed = dt.date.fromisoformat(valor)
    except ValueError:
        raise ValueError(f"{campo} deve ser uma data YYYY-MM-DD") from None
    exigir(parsed.isoformat() == valor, f"{campo} deve ser uma data YYYY-MM-DD")
    return valor


def _centavos(valor, campo):
    exigir(type(valor) is int and valor >= 0, f"{campo} deve ser um inteiro não negativo em centavos")
    return valor


def _normalizar_alteracao(alteracao):
    exigir(isinstance(alteracao, dict), "Cada alteração deve ser um objeto")
    chave = _texto(alteracao.get("chave"), "chave")
    origem = _texto(alteracao.get("origem"), "origem")
    mes = mesval(alteracao.get("mes"))
    data = _data(alteracao.get("data"), "data")
    exigir(data[:7] == mes, "O mês da alteração deve corresponder à data")
    escopo = alteracao.get("escopo")
    acao = alteracao.get("acao")
    exigir(escopo in ("item", "serie"), "Escopo da alteração deve ser item ou serie")
    exigir(acao in ("alterar", "remover"), "Ação da alteração deve ser alterar ou remover")
    resultado = {"chave": chave, "origem": origem, "mes": mes, "data": data, "escopo": escopo, "acao": acao}
    valores = [campo for campo in ("integral", "pessoal") if campo in alteracao]
    if acao == "remover":
        exigir(not valores, "Uma remoção não pode informar valores")
    else:
        exigir(bool(valores), "Uma alteração deve informar integral ou pessoal")
        for campo in valores:
            resultado[campo] = _centavos(alteracao[campo], campo)
        if "integral" in resultado and "pessoal" in resultado:
            exigir(
                resultado["pessoal"] <= resultado["integral"], "Sua parte não pode exceder o valor integral"
            )
    return resultado


def _normalizar_adicao(adicao):
    exigir(isinstance(adicao, dict), "Cada adição deve ser um objeto")
    tipo = adicao.get("tipo")
    exigir(tipo in _TIPOS_ADICAO, "Tipo de adição inválido")
    data = _data(adicao.get("data"), "data")
    integral = _centavos(adicao.get("integral"), "integral")
    pessoal = _centavos(adicao.get("pessoal"), "pessoal")
    exigir(pessoal <= integral, "Sua parte não pode exceder o valor integral")
    resultado = {
        "descricao": _texto(adicao.get("descricao"), "descricao"),
        "tipo": tipo,
        "data": data,
        "integral": integral,
        "pessoal": pessoal,
    }
    if "aula" in adicao:
        aula = adicao["aula"]
        exigir(tipo == "pontual" and isinstance(aula, dict), "aula só se aplica a uma adição pontual")
        exigir(set(aula) == {"professor", "quantidade", "unitario", "pacote"}, "Dados da aula inválidos")
        exigir(type(aula["quantidade"]) is int and aula["quantidade"] > 0, "quantidade de aulas inválida")
        exigir(type(aula["unitario"]) is int and aula["unitario"] > 0, "valor por aula inválido")
        exigir(type(aula["pacote"]) is bool, "pacote deve ser booleano")
        exigir(
            integral == pessoal == aula["quantidade"] * aula["unitario"] <= 2**53 - 1,
            "Confira o custo das aulas",
        )
        resultado["aula"] = dict(aula, professor=_texto(aula["professor"], "professor"))

    meio_padrao = "direto" if tipo == "pontual" else "cartao"
    meio = adicao.get("meio", meio_padrao)
    exigir(meio in _MEIOS, "meio deve ser cartao ou direto")
    resultado["meio"] = meio

    if "intervalo" in adicao:
        exigir(
            type(adicao["intervalo"]) is int and adicao["intervalo"] > 0,
            "intervalo deve ser um inteiro positivo em meses",
        )
        resultado["intervalo"] = adicao["intervalo"]
    if "fim" in adicao:
        fim = _data(adicao["fim"], "fim")
        exigir(tipo == "assinatura", "fim só se aplica a assinaturas")
        exigir(fim > data, "fim deve ser posterior à data inicial")
        resultado["fim"] = fim
    if "parcelas" in adicao:
        exigir(
            type(adicao["parcelas"]) is int and adicao["parcelas"] > 0,
            "parcelas deve ser um inteiro positivo",
        )
        exigir(tipo == "parcelado", "parcelas só se aplica a itens parcelados")
        resultado["parcelas"] = adicao["parcelas"]
    elif tipo == "parcelado":
        resultado["parcelas"] = 1
    if tipo in ("pontual", "fatura"):
        exigir(
            "intervalo" not in resultado and "fim" not in resultado and "parcelas" not in resultado,
            "Item pontual ou fatura não aceita intervalo, fim ou parcelas",
        )
    return resultado


def _instante(valor):
    try:
        instante = dt.datetime.fromisoformat(valor.replace("Z", "+00:00"))
        exigir(instante.tzinfo is not None, "")
        return instante.astimezone(dt.timezone.utc).isoformat()
    except (AttributeError, ValueError, OverflowError):
        raise ValueError("Momento em que o saldo foi informado inválido") from None


def _identidade_alteracao(alteracao):
    if alteracao["escopo"] == "serie":
        return ("serie", alteracao["origem"])
    return ("item", alteracao["origem"], alteracao["chave"])


def validar_cenario(cenario):
    """Normaliza um cenário. Datas passadas são válidas para reabrir cenários salvos."""
    exigir(isinstance(cenario, dict), "Cenário inválido")
    resultado = {"nome": _texto(cenario.get("nome"), "nome"), "inicio": mesval(cenario.get("inicio"))}
    if "id" in cenario and cenario["id"] is not None:
        try:
            resultado["id"] = str(uuid.UUID(_texto(cenario["id"], "id")))
        except (ValueError, AttributeError):
            raise ValueError("id deve ser um UUID válido") from None

    alteracoes = cenario.get("alteracoes", [])
    adicoes = cenario.get("adicoes", [])
    exigir(isinstance(alteracoes, list), "alteracoes deve ser uma lista")
    exigir(isinstance(adicoes, list), "adicoes deve ser uma lista")
    resultado["alteracoes"] = [_normalizar_alteracao(a) for a in alteracoes]
    resultado["adicoes"] = [_normalizar_adicao(a) for a in adicoes]
    if "saldo" in cenario:
        saldo = cenario["saldo"]
        exigir(isinstance(saldo, dict), "Informe os dados da projeção de saldo")
        inicial = saldo.get("inicial_centavos")
        exigir(type(inicial) is int and abs(inicial) <= 2**53 - 1, "Saldo inicial inválido")
        renda = _centavos(saldo.get("renda_mensal_centavos"), "Renda mensal")
        exigir(renda <= 2**53 - 1, "Renda mensal fora do limite")
        resultado["saldo"] = dict(
            mes=mesval(saldo.get("mes")), inicial_centavos=inicial, renda_mensal_centavos=renda
        )
        if saldo.get("informado_em") is not None:
            resultado["saldo"]["informado_em"] = _instante(saldo["informado_em"])

    chaves = set()
    for a in resultado["alteracoes"]:
        identidade = _identidade_alteracao(a)
        exigir(identidade not in chaves, "Há mais de uma alteração para a mesma série ou item")
        chaves.add(identidade)
    return resultado
