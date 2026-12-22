"""Cálculo de cenários de despesas sem gravar na base financeira."""

import datetime as dt
import uuid

from nucleo import exigir, mesval, somames


_TIPOS_ADICAO = {'pontual', 'fatura', 'assinatura', 'parcelado'}
_MEIOS = {'cartao', 'direto'}


def _texto(valor, campo):
    exigir(isinstance(valor, str) and bool(valor.strip()), f'{campo} deve ser texto não vazio')
    return valor.strip()


def _data(valor, campo):
    exigir(isinstance(valor, str), f'{campo} deve ser uma data YYYY-MM-DD')
    try:
        parsed = dt.date.fromisoformat(valor)
    except ValueError:
        raise ValueError(f'{campo} deve ser uma data YYYY-MM-DD') from None
    exigir(parsed.isoformat() == valor, f'{campo} deve ser uma data YYYY-MM-DD')
    return valor


def _centavos(valor, campo):
    exigir(type(valor) is int and valor >= 0, f'{campo} deve ser um inteiro não negativo em centavos')
    return valor


def _meses_entre(inicio, fim):
    return (fim.year - inicio.year) * 12 + fim.month - inicio.month


def _normalizar_alteracao(alteracao):
    exigir(isinstance(alteracao, dict), 'Cada alteração deve ser um objeto')
    chave = _texto(alteracao.get('chave'), 'chave')
    origem = _texto(alteracao.get('origem'), 'origem')
    mes = mesval(alteracao.get('mes'))
    data = _data(alteracao.get('data'), 'data')
    exigir(data[:7] == mes, 'O mês da alteração deve corresponder à data')
    escopo = alteracao.get('escopo')
    acao = alteracao.get('acao')
    exigir(escopo in ('item', 'serie'), 'Escopo da alteração deve ser item ou serie')
    exigir(acao in ('alterar', 'remover'), 'Ação da alteração deve ser alterar ou remover')
    resultado = {'chave': chave, 'origem': origem, 'mes': mes, 'data': data,
                 'escopo': escopo, 'acao': acao}
    valores = [campo for campo in ('integral', 'pessoal') if campo in alteracao]
    if acao == 'remover':
        exigir(not valores, 'Uma remoção não pode informar valores')
    else:
        exigir(bool(valores), 'Uma alteração deve informar integral ou pessoal')
        for campo in valores:
            resultado[campo] = _centavos(alteracao[campo], campo)
        if 'integral' in resultado and 'pessoal' in resultado:
            exigir(resultado['pessoal'] <= resultado['integral'], 'Sua parte não pode exceder o valor integral')
    return resultado


def _normalizar_adicao(adicao):
    exigir(isinstance(adicao, dict), 'Cada adição deve ser um objeto')
    tipo = adicao.get('tipo')
    exigir(tipo in _TIPOS_ADICAO, 'Tipo de adição inválido')
    data = _data(adicao.get('data'), 'data')
    integral = _centavos(adicao.get('integral'), 'integral')
    pessoal = _centavos(adicao.get('pessoal'), 'pessoal')
    exigir(pessoal <= integral, 'Sua parte não pode exceder o valor integral')
    resultado = {'descricao': _texto(adicao.get('descricao'), 'descricao'), 'tipo': tipo,
                 'data': data, 'integral': integral, 'pessoal': pessoal}

    meio_padrao = 'direto' if tipo == 'pontual' else 'cartao'
    meio = adicao.get('meio', meio_padrao)
    exigir(meio in _MEIOS, 'meio deve ser cartao ou direto')
    resultado['meio'] = meio

    if 'intervalo' in adicao:
        exigir(type(adicao['intervalo']) is int and adicao['intervalo'] > 0,
               'intervalo deve ser um inteiro positivo em meses')
        resultado['intervalo'] = adicao['intervalo']
    if 'fim' in adicao:
        fim = _data(adicao['fim'], 'fim')
        exigir(tipo == 'assinatura', 'fim só se aplica a assinaturas')
        exigir(fim > data, 'fim deve ser posterior à data inicial')
        resultado['fim'] = fim
    if 'parcelas' in adicao:
        exigir(type(adicao['parcelas']) is int and adicao['parcelas'] > 0,
               'parcelas deve ser um inteiro positivo')
        exigir(tipo == 'parcelado', 'parcelas só se aplica a itens parcelados')
        resultado['parcelas'] = adicao['parcelas']
    elif tipo == 'parcelado':
        resultado['parcelas'] = 1
    if tipo in ('pontual', 'fatura'):
        exigir('intervalo' not in resultado and 'fim' not in resultado and 'parcelas' not in resultado,
               'Item pontual ou fatura não aceita intervalo, fim ou parcelas')
    return resultado


def _identidade_alteracao(alteracao):
    if alteracao['escopo'] == 'serie':
        return ('serie', alteracao['origem'])
    return ('item', alteracao['origem'], alteracao['chave'])


def validar_cenario(cenario):
    """Normaliza um cenário. Datas passadas são válidas para reabrir cenários salvos."""
    exigir(isinstance(cenario, dict), 'Cenário inválido')
    resultado = {'nome': _texto(cenario.get('nome'), 'nome'),
                 'inicio': mesval(cenario.get('inicio'))}
    if 'id' in cenario and cenario['id'] is not None:
        try:
            resultado['id'] = str(uuid.UUID(_texto(cenario['id'], 'id')))
        except (ValueError, AttributeError):
            raise ValueError('id deve ser um UUID válido') from None

    alteracoes = cenario.get('alteracoes', [])
    adicoes = cenario.get('adicoes', [])
    exigir(isinstance(alteracoes, list), 'alteracoes deve ser uma lista')
    exigir(isinstance(adicoes, list), 'adicoes deve ser uma lista')
    resultado['alteracoes'] = [_normalizar_alteracao(a) for a in alteracoes]
    resultado['adicoes'] = [_normalizar_adicao(a) for a in adicoes]
    if 'saldo' in cenario:
        saldo = cenario['saldo']
        exigir(isinstance(saldo, dict), 'Informe os dados da projeção de saldo')
        inicial = saldo.get('inicial_centavos')
        exigir(type(inicial) is int and abs(inicial) <= 2**53-1, 'Saldo inicial inválido')
        renda = _centavos(saldo.get('renda_mensal_centavos'), 'Renda mensal')
        exigir(renda <= 2**53-1, 'Renda mensal fora do limite')
        resultado['saldo'] = dict(mes=mesval(saldo.get('mes')), inicial_centavos=inicial,
                                  renda_mensal_centavos=renda)

    chaves = set()
    for a in resultado['alteracoes']:
        identidade = _identidade_alteracao(a)
        exigir(identidade not in chaves, 'Há mais de uma alteração para a mesma série ou item')
        chaves.add(identidade)
    return resultado


def _chave(origem, item, mes, registro=None):
    if item.get('parcela') is not None:
        return f'{origem}:parcela:{item["parcela"]}'
    if item.get('ocorrencia'):
        return f'{origem}:ocorrencia:{item["ocorrencia"]}'
    data = item.get('data') or f'{mes}-01'
    if registro and registro.get('tipo') == 'previsao':
        return f'{origem}:competencia:{mes}:previsao'
    return f'{origem}:competencia:{mes}:data:{data}'


def _linha(origem, descricao, data, integral, pessoal, meio, mes, *, chave=None, previsao=False):
    data = data or f'{mes}-01'
    linha_chave = chave or f'{origem}:competencia:{mes}:data:{data}'
    return {'chave': linha_chave, 'origem': origem, 'descricao': descricao or 'Despesa',
            'data': data, 'mes': mes, 'meio': meio, 'previsto': previsao,
            'atual': {'integral': integral, 'pessoal': pessoal},
            'simulado': {'integral': integral, 'pessoal': pessoal},
            '_meio': meio, '_previsao': previsao,
            '_partial_atual': integral is None or pessoal is None}


def _itens_do_mes(rs, relatorio, analise, mes):
    itens = []
    por_chave = {}

    for item in analise.get('itens', []):
        if item.get('situacao') != 'previsto':
            continue
        origem = item.get('origem') or item.get('id_registro')
        if not origem:
            continue
        previsto = True
        registro = rs.get(origem)
        chave = _chave(origem, item, mes, registro)
        meio = None
        linha = _linha(origem, item.get('descricao'), item.get('data'),
                       item.get('valor_integral_centavos'), item.get('pessoal_centavos'),
                       meio, mes, chave=chave, previsao=previsto)
        linha['_partial'] = item.get('valor_integral_centavos') is None or item.get('pessoal_centavos') is None
        por_chave[(origem, chave)] = linha
        itens.append(linha)

    for item in analise.get('fora_total', []):
        origem = item.get('id_registro')
        if not origem:
            continue
        registro = rs.get(origem)
        tipo = registro.get('tipo') if registro else None
        previsto = tipo not in ('cobranca', 'ajuste')
        if not previsto:
            continue
        chave = _chave(origem, item, mes, registro)
        data = item.get('data') or f'{mes}-01'
        meio = None
        integral = item.get('valor_integral_centavos') if item.get('moeda') == 'BRL' else None
        pessoal = item.get('pessoal_centavos') if item.get('moeda') == 'BRL' else None
        linha = _linha(origem, item.get('descricao'), data,
                       integral, pessoal,
                       meio, mes, chave=chave, previsao=previsto)
        linha['_partial'] = True
        linha['_partial_atual'] = True
        if (origem, chave) not in por_chave:
            por_chave[(origem, chave)] = linha
            itens.append(linha)

    # Facts come only from _mes; analyze_mes also returns them as display items.
    for linha_mes in relatorio.get('cobrancas', []) + relatorio.get('ajustes', []):
        origem = linha_mes.get('id')
        if not origem:
            continue
        chave = f'{origem}:competencia:{mes}:fato'
        if (origem, chave) in por_chave:
            continue
        registro = rs.get(origem, {})
        dados = registro.get('dados', {})
        linha = _linha(origem, linha_mes.get('descricao'), linha_mes.get('data'),
                       linha_mes.get('valor_integral_centavos'), linha_mes.get('pessoal_centavos'),
                       dados.get('meio'), mes, chave=chave)
        linha['_partial'] = linha['_partial_atual'] = (linha['atual']['integral'] is None or
                                                        linha['atual']['pessoal'] is None)
        por_chave[(origem, chave)] = linha
        itens.append(linha)

    for linha_mes in relatorio.get('pessoal_indefinido', []):
        origem = linha_mes.get('id')
        if not origem or linha_mes.get('tipo') not in ('cobranca', 'ajuste'):
            continue
        chave = f'{origem}:competencia:{mes}:fato'
        if (origem, chave) in por_chave:
            continue
        registro = rs.get(origem, {})
        dados = registro.get('dados', {})
        confirmado = linha_mes.get('moeda') == 'BRL' and linha_mes.get('evidencia') != 'pendente'
        linha = _linha(origem, linha_mes.get('descricao'), linha_mes.get('data'),
                       linha_mes.get('valor_integral_centavos') if confirmado else None, None,
                       dados.get('meio') if confirmado else None, mes, chave=chave)
        linha['_partial'] = linha['_partial_atual'] = True
        por_chave[(origem, chave)] = linha
        itens.append(linha)
    return itens


def _adicoes_do_cenario(cenario, inicio, meses):
    primeiro = dt.date.fromisoformat(inicio + '-01')
    ultimo = somames(primeiro, meses) - dt.timedelta(days=1)
    resultado = []
    for n, adicao in enumerate(cenario['adicoes'], 1):
        ancora = dt.date.fromisoformat(adicao['data'])
        intervalo = adicao.get('intervalo', 1)
        tipo = adicao['tipo']
        if tipo in ('pontual', 'fatura'):
            datas = [ancora] if primeiro <= ancora <= ultimo else []
        else:
            n0 = max(0, (_meses_entre(ancora, primeiro) + intervalo - 1) // intervalo)
            quantidade = adicao.get('parcelas', 1) if tipo == 'parcelado' else None
            datas = []
            k = n0
            while True:
                if quantidade is not None and k >= quantidade:
                    break
                ocorrencia = somames(ancora, k * intervalo)
                if ocorrencia > ultimo:
                    break
                if tipo == 'assinatura' and adicao.get('fim') and ocorrencia.isoformat() >= adicao['fim']:
                    break
                datas.append(ocorrencia)
                k += 1
        quantidade = adicao.get('parcelas', 1) if tipo == 'parcelado' else None
        if tipo == 'parcelado':
            parte_integral, sobra_integral = divmod(adicao['integral'], quantidade)
            parte_pessoal, sobra_pessoal = divmod(adicao['pessoal'], quantidade)
        origem = f"cenario:{cenario.get('id', 'rascunho')}:adicao:{n}"
        for indice, data in enumerate(datas, 1):
            mes = data.isoformat()[:7]
            chave = f'{origem}:competencia:{mes}:data:{data.isoformat()}'
            descricao = adicao['descricao'] + (' (fatura extra)' if tipo == 'fatura' else '')
            integral = adicao['integral']
            pessoal = adicao['pessoal']
            if tipo == 'parcelado':
                # Remainders belong to the earliest installments, even when the
                # selected horizon starts after the purchase date.
                parcela = n0 + indice - 1
                integral = parte_integral + (parcela < sobra_integral)
                pessoal = parte_pessoal + (parcela < sobra_pessoal)
            item = _linha(origem, descricao, data.isoformat(), integral, pessoal,
                          adicao['meio'], mes, chave=chave, previsao=True)
            item['atual'] = None
            item['_partial'] = False
            item['_partial_atual'] = False
            resultado.append(item)
    return resultado


def _valores(item):
    return item['simulado']


def _totais(itens):
    integral = pessoal = cartao = 0
    parcial = False
    for item in itens:
        valor = _valores(item)
        if valor is None:
            continue
        if type(valor['integral']) is int:
            integral += valor['integral']
            if item['_meio'] == 'cartao':
                cartao += valor['integral']
        else:
            parcial = True
        if type(valor['pessoal']) is int:
            pessoal += valor['pessoal']
        else:
            parcial = True
        parcial = parcial or item['_partial']
    return {'integral': integral, 'pessoal': pessoal, 'cartao_integral': cartao, 'parcial': parcial}


def _totais_atual(itens):
    return _totais([dict(item, simulado=item['atual'], _partial=item.get('_partial_atual', item['_partial']))
                    for item in itens])


def _diferenca(atual, simulado):
    return {campo: simulado[campo] - atual[campo]
            for campo in ('integral', 'pessoal', 'cartao_integral')} | {
                'parcial': atual['parcial'] or simulado['parcial']}


def simular(b, cenario, *, estado=None):
    """Compara fatos e previsões da base com cenário, sem escrever nela.

    A consulta cobre 12 meses a partir do maior entre início salvo e mês atual.
    O chamador mantém b.trava() durante toda a chamada.
    """
    prova, snapshot = estado if estado is not None else b._snapshot_verificado()
    exigir(prova['integridade'], 'Planejamento bloqueado por falha de integridade da base')
    rs = snapshot['registros']
    cenario = validar_cenario(cenario)
    hoje = dt.date.today().isoformat()[:7]
    inicio = max(cenario['inicio'], hoje)
    try:
        meses_ref = [somames(dt.date.fromisoformat(inicio + '-01'), n).isoformat()[:7] for n in range(12)]
    except (OverflowError, ValueError):
        raise ValueError('O horizonte do cenário excede o calendário suportado') from None

    meses = []
    for mes in meses_ref:
        relatorio = b._mes(mes, rs=rs, avisos_base=prova['avisos'])
        from analise import analisar_mes
        analise = analisar_mes(rs, relatorio)
        linhas = _itens_do_mes(rs, relatorio, analise, mes)
        meses.append({'mes': mes, '_itens': linhas})

    adicoes = _adicoes_do_cenario(cenario, inicio, len(meses_ref))
    resultado_meses = []
    acumulado_atual = {'integral': 0, 'pessoal': 0, 'cartao_integral': 0, 'parcial': False}
    acumulado_simulado = dict(acumulado_atual)

    serie_por_origem = {a['origem']: a for a in cenario['alteracoes'] if a['escopo'] == 'serie'}
    item_por_chave = {(a['origem'], a['chave']): a for a in cenario['alteracoes'] if a['escopo'] == 'item'}
    alteracoes_aplicadas = set()
    adicoes_por_mes = {}
    for item in adicoes:
        adicoes_por_mes.setdefault(item['data'][:7], []).append(item)

    for grupo_mes in meses:
        mes = grupo_mes['mes']
        linhas = grupo_mes['_itens']
        resultado_itens = []
        for linha in linhas:
            alteracao = item_por_chave.get((linha['origem'], linha['chave'])) if linha['_previsao'] else None
            if linha['_previsao'] and alteracao is None:
                serie = serie_por_origem.get(linha['origem'])
                if serie and linha['data'] >= serie['data']:
                    alteracao = serie
            if alteracao:
                if alteracao['acao'] == 'remover':
                    linha['simulado'] = None
                else:
                    antes = linha['simulado']
                    integral = alteracao.get('integral', antes['integral'])
                    pessoal = alteracao.get('pessoal', antes['pessoal'])
                    exigir(integral is None or pessoal is None or pessoal <= integral,
                           'Sua parte não pode exceder o valor integral da previsão')
                    linha['simulado'] = {'integral': integral, 'pessoal': pessoal}
                if linha['simulado'] != linha['atual']:
                    alteracoes_aplicadas.add(_identidade_alteracao(alteracao))
                linha['_partial'] = (linha['simulado'] is None or
                                     linha['simulado']['integral'] is None or
                                     linha['simulado']['pessoal'] is None)
            resultado_itens.append({k: linha[k] for k in ('chave', 'origem', 'descricao', 'data', 'mes', 'meio', 'previsto', 'atual', 'simulado')})

        for item in adicoes_por_mes.get(mes, []):
            resultado_itens.append({k: item[k] for k in ('chave', 'origem', 'descricao', 'data', 'mes', 'meio', 'previsto', 'atual', 'simulado')})

        total_atual = _totais_atual(linhas)
        total_simulado = _totais(linhas + adicoes_por_mes.get(mes, []))
        total_diferenca = _diferenca(total_atual, total_simulado)
        for total, acumulado in ((total_atual, acumulado_atual), (total_simulado, acumulado_simulado)):
            for campo in ('integral', 'pessoal', 'cartao_integral'):
                acumulado[campo] += total[campo]
            acumulado['parcial'] = acumulado['parcial'] or total['parcial']
        resultado_meses.append({'mes': mes, 'atual': total_atual, 'simulado': total_simulado,
                                'diferenca': total_diferenca, 'itens': resultado_itens})

    saldo = cenario.get('saldo')
    projecao_saldo = None
    if saldo and saldo['mes'] == inicio:
        acumulado = saldo['inicial_centavos']
        primeiro_negativo = None
        parcial = False
        linhas_saldo = []
        for grupo in resultado_meses:
            custo = grupo['simulado']
            acumulado += saldo['renda_mensal_centavos'] - custo['pessoal']
            exigir(abs(acumulado) <= 2**53-1, 'Saldo projetado fora do limite')
            if acumulado < 0 and primeiro_negativo is None:
                primeiro_negativo = grupo['mes']
            parcial = parcial or custo['parcial']
            linhas_saldo.append(dict(mes=grupo['mes'], saldo_centavos=acumulado,
                                     gasto_centavos=custo['pessoal'], parcial=parcial))
        projecao_saldo = dict(**saldo, meses=linhas_saldo, primeiro_negativo=primeiro_negativo)

    return {'meses': resultado_meses, **({'saldo_projetado': projecao_saldo} if saldo else {}), 'acumulado': {
                'atual': acumulado_atual, 'simulado': acumulado_simulado,
                'diferenca': _diferenca(acumulado_atual, acumulado_simulado)},
            'sem_efeito': list(dict.fromkeys(
                a['chave'] for a in cenario['alteracoes']
                if _identidade_alteracao(a) not in alteracoes_aplicadas))}
