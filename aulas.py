"""Agenda e projeção de aulas pré-pagas e mensalidades de professores.

Os registros ``aulas`` existentes são snapshots-base imutáveis. Sessões e
movimentos posteriores são eventos auditáveis que derivam saldo e projeções.
"""
from __future__ import annotations

import calendar
import copy
import datetime as dt
import uuid


CAMPOS_AULAS = {
    'agenda_aulas': ({'aulas', 'inicio', 'dias_semana', 'pausas', 'origens'}, {'regras'}),
    'sessao_aula': ({'aulas', 'data', 'data_original', 'estado', 'extra', 'origens'}, {'anulado'}),
    'movimento_aulas': ({'aulas', 'data', 'quantidade', 'natureza', 'precisao', 'origens'},
                         {'cobranca', 'competencia', 'ciclo', 'anulado'}),
}

ESTADOS = {'prevista', 'realizada', 'nao_aconteceu'}
OPERACOES_AULAS = {'configurar_cobranca_aulas', 'configurar_aulas', 'registrar_aula', 'excluir_aula_extra', 'ajustar_saldo_aulas',
                   'pagar_aulas', 'corrigir_movimento_aulas'}


def _d(s):
    return dt.date.fromisoformat(s)


def _ym(d):
    return d.strftime('%Y-%m')


def _next_month(s):
    d = _d(s + '-01')
    y, m = d.year + (d.month == 12), 1 if d.month == 12 else d.month + 1
    return f'{y:04d}-{m:02d}'


def _origens_validas(registros, origens):
    return (isinstance(origens, list) and bool(origens) and all(
        isinstance(o, dict) and set(o) == {'fonte', 'localizador'}
        and isinstance(o['localizador'], str) and o['localizador'].strip()
        and o['fonte'] in registros and registros[o['fonte']]['tipo'] == 'fonte'
        for o in origens))


def validar_planos_aulas(planos, inicio_base):
    anterior = inicio_base - dt.timedelta(days=1)
    if not isinstance(planos, list):
        raise ValueError('Configuração de cobrança inválida')
    for plano in planos:
        if not isinstance(plano, dict):
            raise ValueError('Configuração de cobrança inválida')
        modo = plano.get('modo')
        campos = {'inicio', 'modo'}
        if modo in ('fixo', 'pontual_automatico'):
            campos |= {'valor_centavos', 'creditos'}
            if any(type(plano[k]) is not int or plano[k] <= 0
                   for k in ('valor_centavos', 'creditos') if k in plano):
                raise ValueError('Informe um valor e uma quantidade de créditos positivos')
        if modo == 'fixo':
            campos.add('periodicidade')
            if plano.get('periodicidade') not in ('semanal', 'mensal', 'anual'):
                raise ValueError('Periodicidade de cobrança inválida')
        if modo not in ('fixo', 'pontual_manual', 'pontual_automatico') or plano.keys() != campos:
            raise ValueError('Configuração de cobrança inválida')
        inicio = _d(plano['inicio'])
        if inicio <= anterior:
            raise ValueError('Datas da configuração de cobrança fora de ordem')
        anterior = inicio


def _ciclo_fixo(plano, candidato):
    inicio = _d(plano['inicio'])
    if candidato < inicio:
        return False
    if plano['periodicidade'] == 'semanal':
        return (candidato - inicio).days % 7 == 0
    if plano['periodicidade'] == 'anual' and candidato.month != inicio.month:
        return False
    return candidato.day == min(inicio.day, calendar.monthrange(candidato.year, candidato.month)[1])


def validar_aulas(registros):
    """Valida relações, estados e unicidade dos eventos de aula.

    ``registros`` usa o envelope da base: ``id: {tipo, dados, versao}``.
    O módulo central valida os campos simples via CAMPOS_AULAS e chama esta
    função para invariantes que dependem de outros registros.
    """
    agendas = {}
    aulas = {i: r for i, r in registros.items()
             if r['tipo'] == 'aulas' and not r['dados'].get('anulado')}
    for aula in aulas.values():
        perfil = aula['dados']
        validar_planos_aulas(perfil.get('planos_cobranca', []), _d(perfil['data']))
    ciclos_pagos = set()
    billing_movements = set()
    monthly_credits = set()
    sessions = set()
    for rid, r in registros.items():
        t, x = r['tipo'], r['dados']
        if t not in CAMPOS_AULAS:
            continue
        req, opt = CAMPOS_AULAS[t]
        if not req <= x.keys() or not x.keys() <= req | opt:
            raise ValueError(f'Campos inválidos em {rid}')
        if not _origens_validas(registros, x['origens']):
            raise ValueError(f'Origem inválida em {rid}')
        if x['aulas'] not in aulas:
            raise ValueError(f'Referência de aulas inexistente/inativa em {rid}')
        baseline = aulas[x['aulas']]['dados']
        inicio_base = _d(baseline['data'])
        if t == 'agenda_aulas':
            if x['aulas'] in agendas:
                raise ValueError('Uma agenda ativa por registro de aulas')
            agendas[x['aulas']] = (rid, x)
            inicio = _d(x['inicio'])
            if inicio < inicio_base:
                raise ValueError('Agenda não pode começar antes do saldo-base')
            dias = x['dias_semana']
            if not isinstance(dias, list) or not dias or any(type(n) is not int or not 0 <= n <= 6 for n in dias) or len(set(dias)) != len(dias):
                raise ValueError('Dias da semana inválidos')
            anterior = None
            for regra in x.get('regras', []):
                vigencia = _d(regra['inicio'])
                semana = regra['dias_semana']
                if vigencia < inicio or (anterior and vigencia <= anterior):
                    raise ValueError('Datas das mudanças da agenda inválidas')
                if not semana or any(type(d) is not int or not 0 <= d <= 6 for d in semana) or len(set(semana)) != len(semana):
                    raise ValueError('Dias da semana inválidos')
                if type(regra['intervalo']) is not int or regra['intervalo'] not in (1, 2):
                    raise ValueError('Escolha frequência semanal ou quinzenal')
                valor = regra.get('valor_centavos')
                if valor is not None and (type(valor) is not int or valor <= 0):
                    raise ValueError('Informe um valor previsto positivo')
                anterior = vigencia
            if not isinstance(x['pausas'], list):
                raise ValueError('Pausas inválidas')
            fim_anterior = None
            for pausa in sorted(x['pausas'], key=lambda p: p.get('inicio', '')):
                if not isinstance(pausa, dict) or set(pausa) != {'inicio', 'fim'}:
                    raise ValueError('Pausa deve ter início e fim')
                a, b = _d(pausa['inicio']), _d(pausa['fim'])
                if a > b or (fim_anterior is not None and a <= fim_anterior):
                    raise ValueError('Pausas inválidas ou sobrepostas')
                fim_anterior = b
        elif t == 'sessao_aula':
            data, original = _d(x['data']), _d(x['data_original'])
            if min(data, original) < inicio_base:
                raise ValueError('Sessão anterior ao saldo-base')
            if x['estado'] not in ESTADOS or type(x['extra']) is not bool:
                raise ValueError('Estado ou marca extra de sessão inválido')
            if x['estado'] == 'realizada' and data > dt.date.today():
                raise ValueError('Não é possível confirmar aula realizada em data futura')
            if x.get('anulado') and not x['extra']:
                raise ValueError('Apenas aulas extras podem ser excluídas')
            if not x['extra']:
                key = (x['aulas'], x['data_original'])
                if key in sessions:
                    raise ValueError('Sessão habitual duplicada')
                sessions.add(key)
        else:
            if type(x['quantidade']) is not int or x['quantidade'] == 0:
                raise ValueError('Quantidade de créditos inválida')
            if x['precisao'] not in ('estimado', 'confirmado'):
                raise ValueError('Precisão do movimento inválida')
            if x['natureza'] not in ('credito', 'ajuste') or (x['natureza'] == 'credito' and x['quantidade'] <= 0):
                raise ValueError('Natureza ou sinal do movimento inválido')
            if _d(x['data']) < inicio_base or _d(x['data']) > dt.date.today():
                raise ValueError('Movimento anterior ao saldo-base')
            ativo = not x.get('anulado')
            if 'ciclo' in x:
                _d(x['ciclo'])
                if 'competencia' in x or x['natureza'] != 'credito':
                    raise ValueError('Ciclo exige um crédito de cobrança fixa')
                chave = (x['aulas'], x['ciclo'])
                if ativo and chave in ciclos_pagos:
                    raise ValueError('Cobrança deste ciclo já registrada')
                if ativo:
                    ciclos_pagos.add(chave)
            if 'competencia' in x:
                comp = x['competencia']
                if (not isinstance(comp, str) or len(comp) != 7 or
                        _ym(_d(comp + '-01')) != comp):
                    raise ValueError('Competência deve ser AAAA-MM')
                if ativo and x['natureza'] == 'credito':
                    key = (x['aulas'], comp)
                    if key in monthly_credits:
                        raise ValueError('Crédito mensal já registrado nessa competência')
                    monthly_credits.add(key)
            if ativo and x['natureza'] == 'credito' and 'cobranca' not in x:
                raise ValueError('Crédito de aula exige vínculo à cobrança efetivamente paga')
            if x['natureza'] == 'ajuste' and any(k in x for k in ('cobranca', 'competencia')):
                raise ValueError('Ajuste manual não pode vincular cobrança ou competência')
            if 'cobranca' in x:
                cr = registros.get(x['cobranca'])
                if not cr or cr['tipo'] != 'cobranca' or (
                        cr['dados'].get('anulado') and not x.get('anulado')):
                    raise ValueError('Cobrança de crédito inválida')
                if ativo:
                    bill = cr['dados']
                    if (bill.get('moeda') != 'BRL' or type(bill.get('valor_centavos')) is not int
                            or bill['valor_centavos'] <= 0
                            or bill.get('pessoal_centavos') != bill['valor_centavos']
                            or bill.get('evidencia') not in ('documentada', 'informada')
                            or bill.get('data') != x['data']):
                        raise ValueError('Cobrança não confirma pagamento pessoal compatível')
                    if x.get('competencia'):
                        if bill.get('aulas') != x['aulas'] or bill.get('ocorrencia_mes') != x['competencia']:
                            raise ValueError('Professor ou competência diverge da cobrança')
                    elif 'aulas' in bill or 'ocorrencia_mes' in bill:
                        raise ValueError('Cobrança mensal exige competência correspondente')
                    if x['cobranca'] in billing_movements:
                        raise ValueError('Cobrança já vinculada a movimento de crédito')
                    billing_movements.add(x['cobranca'])
            if 'anulado' in x and type(x['anulado']) is not bool:
                raise ValueError('anulado deve ser booleano')


def _sessao_id(aulas_id, data_original):
    return f'sessao-{aulas_id}-{data_original}'


def _pausa(d, pausas):
    return any(p['inicio'] <= d.isoformat() <= p['fim'] for p in pausas)


def _regra_em(regras, dia):
    return next((r for r in reversed(regras) if _d(r['inicio']) <= dia), None)


def _recorrentes(inicio, fim, agenda):
    d = inicio
    regras = agenda.get('regras', [])
    while d <= fim:
        regra = _regra_em(regras, d) or agenda
        ancora = _d(regra['inicio'])
        semanas = ((d - ancora).days + ancora.weekday()) // 7
        if d.weekday() in regra['dias_semana'] and semanas % regra.get('intervalo', 1) == 0 and not _pausa(d, agenda['pausas']):
            yield d
        d += dt.timedelta(days=1)


def _movements(registros, aulas_id):
    return [r['dados'] for r in registros.values()
            if r['tipo'] == 'movimento_aulas' and r['dados']['aulas'] == aulas_id
            and not r['dados'].get('anulado')]


def consultar_aulas(registros, mes, hoje=None):
    """Projeta compromissos de aulas em janela de 12 meses sem gravar eventos.

    A projeção assume que cada sessão prevista acontece, inclusive sessões
    passadas ainda sem confirmação. Ela nunca altera o saldo real.
    """
    if not isinstance(mes, str) or len(mes) != 7:
        raise ValueError('Mês deve ser AAAA-MM')
    mes_inicio = _d(mes + '-01')
    _d(_next_month(mes) + '-01')
    hoje = _d(hoje) if isinstance(hoje, str) else (hoje or dt.date.today())
    inicio_horizonte = mes_inicio
    fim_horizonte = _d(_next_month(mes) + '-01')
    for _ in range(11):
        fim_horizonte = _d(_next_month(_ym(fim_horizonte)) + '-01')

    result_prof, result_sess, result_prev = [], [], []
    agendas = {r['dados']['aulas']: (i, r) for i, r in registros.items()
               if r['tipo'] == 'agenda_aulas' and not r['dados'].get('anulado')}
    for aulas_id, ar in sorted(((i, r) for i, r in registros.items()
                                if r['tipo'] == 'aulas' and not r['dados'].get('anulado')),
                               key=lambda z: z[1]['dados']['professor'].casefold()):
        base = ar['dados']; agenda_pair = agendas.get(aulas_id)
        agid, agenda_reg = agenda_pair if agenda_pair else (None, None)
        agenda = agenda_reg['dados'] if agenda_reg else None
        movimentos = _movements(registros, aulas_id)
        sess_regs = [dict(r['dados'], id=i, versao=r['versao']) for i, r in registros.items()
                     if r['tipo'] == 'sessao_aula' and r['dados']['aulas'] == aulas_id
                     and not r['dados'].get('anulado')]
        saldoini = base['saldo_aulas']
        saldo_real = saldoini + sum(m['quantidade'] for m in movimentos) - sum(
            1 for s in sess_regs if s['estado'] == 'realizada')
        ajustes_ativos = [m for m in movimentos if m['natureza'] == 'ajuste']
        precisao_saldo = (max(ajustes_ativos, key=lambda m: m['data'])['precisao']
                          if ajustes_ativos else base['precisao'])
        overrides = {s['data_original']: s for s in sess_regs if not s.get('extra')}
        virtual = {}
        if agenda:
            for d in _recorrentes(max(_d(agenda['inicio']), inicio_horizonte), fim_horizonte,
                                  agenda):
                sid = _sessao_id(aulas_id, d.isoformat())
                if d.isoformat() not in overrides:
                    virtual[d.isoformat()] = dict(id=sid, aulas=aulas_id,
                        professor=base['professor'], data=d.isoformat(), data_original=d.isoformat(),
                        estado='prevista', extra=False, versao=0, pendente_confirmacao=d < hoje)
        rendered = list(virtual.values())
        for s in sess_regs:
            if inicio_horizonte <= _d(s['data']) < fim_horizonte:
                rendered.append(dict(s, professor=base['professor'],
                    pendente_confirmacao=s['estado'] == 'prevista' and _d(s['data']) < hoje))
        for s in rendered:
            if _d(s['data']).strftime('%Y-%m') == mes:
                result_sess.append(s)
        paid_months = {m['competencia'] for m in movimentos if m.get('competencia')}
        paid_months.update(r['dados']['ocorrencia_mes'] for r in registros.values()
                           if r['tipo'] == 'cobranca' and not r['dados'].get('anulado')
                           and r['dados'].get('aulas') == aulas_id and 'ocorrencia_mes' in r['dados'])
        # Simulate sessions from baseline through projection end. Past unknown
        # occurrences remain forecast-as-realized; only explicit cancellation
        # removes one. Credits are applied on their recorded dates.
        events = []
        simulated_originals = set()
        if agenda:
            for d in _recorrentes(max(_d(agenda['inicio']), _d(base['data'])), fim_horizonte,
                                  agenda):
                simulated_originals.add(d.isoformat())
                sess = overrides.get(d.isoformat())
                if sess:
                    if sess['estado'] != 'nao_aconteceu': events.append((_d(sess['data']), 'aula', d.isoformat()))
                else:
                    events.append((d, 'aula', d.isoformat()))
        for s in sess_regs:
            if s['estado'] != 'nao_aconteceu' and (s.get('extra') or s['data_original'] not in simulated_originals):
                events.append((_d(s['data']), 'aula', s['data_original']))
        for m in movimentos:
            events.append((_d(m['data']), 'mov', m))
        planos = base.get('planos_cobranca', [])
        ciclos_pagos = {m['ciclo'] for m in movimentos if 'ciclo' in m}
        dia = _d(planos[0]['inicio']) if planos else fim_horizonte
        while dia < fim_horizonte:
            plano = _regra_em(planos, dia)
            if (plano['modo'] == 'fixo' and _ciclo_fixo(plano, dia)
                    and dia.isoformat() not in ciclos_pagos
                    and (plano['periodicidade'] != 'mensal' or _ym(dia) not in paid_months)):
                events.append((dia, 'forecast_fixed', plano))
            dia += dt.timedelta(days=1)
        mensal = base.get('mensalidade_centavos')
        pacote = base.get('valor_pacote_centavos')
        regras = agenda.get('regras', []) if agenda else []
        def valor_previsto(dia, padrao):
            regra = _regra_em(regras, dia)
            return regra.get('valor_centavos') or padrao if regra else padrao

        tam_pacote = base.get('total_aulas') or 10
        if mensal:
            # A monthly contract is projected once per eligible month even
            # when the weekly lesson count varies. The date is an estimate:
            # first habitual lesson in that month, or its first day on a break.
            eligible_start = _d(base.get('data', '1900-01-01'))
            month = _ym(eligible_start)
            lower_bound = base.get('retoma_pagamento_mes', '0000-01')
            no_charge = set(base.get('meses_sem_mensalidade', []))
            while _d(month + '-01') < fim_horizonte:
                if month >= lower_bound and month not in no_charge and month not in paid_months:
                    dates = [e[0] for e in events if e[1] == 'aula' and _ym(e[0]) == month]
                    charge_date = min(dates) if dates else _d(month + '-01')
                    if charge_date < fim_horizonte and not _regra_em(planos, charge_date):
                        events.append((charge_date, 'forecast_month', month))
                month = _next_month(month)
        events.sort(key=lambda e: (e[0], 0 if e[1] == 'mov' else 1 if e[1] in ('forecast_month', 'forecast_fixed') else 2))
        saldo = saldoini
        previsoes = []
        package_estimates = []
        for data_ev, tipo, payload in events:
            plano = _regra_em(planos, data_ev)
            automatico = plano and plano['modo'] == 'pontual_automatico'
            pacote_ativo = automatico or (not plano and pacote and not mensal)
            if tipo == 'mov':
                if (payload['natureza'] == 'credito' and payload['precisao'] == 'confirmado'
                        and 'ciclo' not in payload and 'competencia' not in payload and package_estimates):
                    # A real package arriving after the first uncovered class
                    # replaces the forecast that caused that temporary credit.
                    _, prior_quantity, estimate = package_estimates.pop(0)
                    if estimate in previsoes:
                        previsoes.remove(estimate)
                    saldo -= prior_quantity
                saldo += payload['quantidade']
            elif tipo == 'forecast_fixed':
                previsoes.append(dict(aulas=aulas_id, data=data_ev.isoformat(),
                                      valor_centavos=payload['valor_centavos'], tipo='fixo',
                                      ciclo=data_ev.isoformat(), creditos=payload['creditos']))
                saldo += payload['creditos']
            elif tipo == 'forecast_month':
                previsoes.append(dict(aulas=aulas_id, data=data_ev.isoformat(),
                                      valor_centavos=valor_previsto(data_ev, mensal), tipo='mensalidade',
                                      competencia=payload))
                saldo += 8
            elif saldo > 0:
                saldo -= 1
            elif pacote_ativo:
                quantidade = plano['creditos'] if automatico else tam_pacote
                valor = plano['valor_centavos'] if automatico else valor_previsto(data_ev, pacote)
                estimate = dict(aulas=aulas_id, data=data_ev.isoformat(),
                                valor_centavos=valor, tipo='pacote', creditos=quantidade)
                previsoes.append(estimate)
                package_estimates.append((data_ev, quantidade, estimate))
                saldo += quantidade - 1
            else:
                # A monthly contract persists even if the starting credit
                # estimate temporarily goes below zero.
                saldo -= 1
        result_prev.extend(p for p in previsoes if inicio_horizonte <= _d(p['data']) < fim_horizonte)
        overdue = [p for p in previsoes if _d(p['data']) < hoje]
        nextpay = min((p for p in previsoes if _d(p['data']) >= hoje),
                      key=lambda p: p['data'], default=None)
        if overdue:
            nextpay = dict(min(overdue, key=lambda p: p['data']), vencido=True)
        if nextpay is None and saldo_real <= 0 and pacote and not mensal and not planos:
            next_class = min((e[0] for e in events if e[1] == 'aula' and e[0] >= hoje), default=None)
            if next_class:
                nextpay = dict(aulas=aulas_id, data=next_class.isoformat(),
                               valor_centavos=valor_previsto(next_class, pacote), tipo='pacote',
                               vencido=True)
        vigente = _regra_em(regras, hoje) or agenda
        ultima = regras[-1] if regras else vigente
        plano_atual = _regra_em(planos, hoje)
        plano_edicao = planos[-1] if planos else None
        result_prof.append(dict(id=aulas_id, versao=ar['versao'], professor=base['professor'],
            plano_cobranca=plano_atual, plano_edicao=plano_edicao, planos_cobranca=planos,
            saldo_inicial=saldoini, saldo_real=saldo_real, precisao=precisao_saldo,
            dias_semana=vigente['dias_semana'] if vigente else [], intervalo=vigente.get('intervalo', 1) if vigente else 1,
            regra_edicao={k: ultima[k] for k in ('inicio', 'dias_semana', 'intervalo') if k in ultima} if ultima else None, valor_previsto_centavos=(ultima or {}).get('valor_centavos') or mensal or pacote,
            tipo_pagamento='mensalidade' if mensal else 'pacote', pausas=agenda['pausas'] if agenda else [],
            inicio=agenda['inicio'] if agenda else base['data'], agenda_id=agid,
            agenda_versao=agenda_pair[1]['versao'] if agenda_pair else None,
            proximo_pagamento=(dict(nextpay) if nextpay else None),
            saldo_estimado_projecao=saldo,
        ))
    return dict(professores=result_prof,
                sessoes=sorted(result_sess, key=lambda x: (x['data'], x['professor'].casefold())),
                previsoes=sorted(result_prev, key=lambda x: (x['data'], x['aulas'])))


def construir_aulas(base, pedido):
    """Prepara lote auditável para configuração, presença e crédito pago."""
    from nucleo import exigir, inteiro, data
    rs = base.exportar()['registros']
    op = pedido.get('operacao')
    motivo = pedido.get('motivo')
    exigir(isinstance(motivo, str) and len(motivo.strip()) >= 4, 'Informe o motivo da alteração')
    uid = uuid.uuid4().hex
    source_id = 'declaracao-aulas-' + uid
    source = {'id': source_id, 'tipo': 'fonte', 'dados': {
        'natureza': 'declaracao', 'data': dt.date.today().isoformat(),
        'texto': motivo + '\n' + __import__('json').dumps(pedido, ensure_ascii=False)}}
    origin = {'fonte': source_id, 'localizador': motivo}
    entries = [source]

    def record(rid, typ=None):
        exigir(rid in rs, 'Registro não encontrado')
        r = rs[rid]
        if typ: exigir(r['tipo'] == typ, 'Tipo de registro incompatível')
        exigir(not r['dados'].get('anulado'), 'Registro anulado')
        return r

    def version(rid, value):
        r = record(rid)
        exigir(inteiro(value) and value == r['versao'], 'Registro mudou; atualize os dados')
        return r

    def correct(rid, dados, reason=motivo):
        entries.append(dict(id=rid, tipo=rs[rid]['tipo'], dados=dados,
                            versao_esperada=rs[rid]['versao'], motivo=reason))

    aulas_id = pedido.get('aulas_id')
    teacher = record(aulas_id, 'aulas')
    version(aulas_id, pedido.get('versao'))
    # Compare-and-swap marker: even operations creating only child events bump
    # the parent revision. This rejects stale concurrent payments and absolute
    # balance corrections without changing the baseline snapshot's values.
    correct(aulas_id, copy.deepcopy(teacher['dados']), motivo)
    agpair = next(((i, r) for i, r in rs.items()
                   if r['tipo'] == 'agenda_aulas' and r['dados']['aulas'] == aulas_id
                   and not r['dados'].get('anulado')), None)
    if op == 'configurar_cobranca_aulas':
        plano = dict(pedido['plano'])
        data(plano.get('inicio'))
        dados = entries[-1]['dados']
        planos = dados.get('planos_cobranca', [])
        exigir(not planos or plano['inicio'] >= planos[-1]['inicio'],
               'Use uma data igual ou posterior à última configuração')
        dados['planos_cobranca'] = [p for p in planos if p['inicio'] != plano['inicio']] + [plano]
    elif op == 'configurar_aulas':
        x = dict(aulas=aulas_id, inicio=pedido.get('inicio'),
                 dias_semana=pedido.get('dias_semana'), pausas=pedido.get('pausas', []),
                 origens=[origin])
        if agpair:
            rid, old = agpair
            exigir(inteiro(pedido.get('agenda_versao')) and pedido['agenda_versao'] == old['versao'],
                   'Agenda mudou; atualize os dados')
            x['origens'] = list(old['dados']['origens']) + [origin]
            regras = copy.deepcopy(old['dados'].get('regras', []))
            if 'vigencia' in pedido:
                vigencia = pedido['vigencia']
                data(vigencia)
                exigir(not regras or vigencia >= regras[-1]['inicio'], 'Use uma data igual ou posterior à última mudança')
                x['inicio'] = old['dados']['inicio']
                x['dias_semana'] = old['dados']['dias_semana']
                regras = [r for r in regras if r['inicio'] != vigencia]
                regras.append(dict(inicio=vigencia, dias_semana=pedido.get('dias_semana'),
                                   intervalo=pedido.get('intervalo'), valor_centavos=pedido.get('valor_centavos')))
            if regras:
                x['regras'] = regras
            correct(rid, x)
        else:
            if 'vigencia' in pedido:
                x['inicio'] = pedido['vigencia']
                x['regras'] = [dict(inicio=x['inicio'], dias_semana=x['dias_semana'],
                                    intervalo=pedido.get('intervalo'), valor_centavos=pedido.get('valor_centavos'))]
            entries.append(dict(id='agenda-' + aulas_id, tipo='agenda_aulas', dados=x))
    elif op == 'registrar_aula':
        state = pedido.get('estado'); exigir(state in ESTADOS, 'Estado de aula inválido')
        original = pedido.get('data_original'); moved = pedido.get('data')
        data(original); data(moved)
        extra = pedido.get('extra', False)
        exigir(type(extra) is bool, 'extra deve ser booleano')
        session_id = pedido.get('id_sessao')
        if extra:
            session_id = session_id or 'sessao-extra-' + uuid.uuid4().hex
            exigir(session_id.startswith('sessao-extra-'), 'ID de aula extra inválido')
        else:
            canonical = _sessao_id(aulas_id, original)
            exigir(session_id in (None, canonical), 'ID de sessão habitual incompatível')
            session_id = canonical
        old = rs.get(session_id)
        if old:
            exigir(old['tipo'] == 'sessao_aula' and old['dados']['aulas'] == aulas_id,
                   'Sessão incompatível')
            exigir(inteiro(pedido.get('versao_sessao')) and pedido['versao_sessao'] == old['versao'],
                   'Sessão mudou; atualize os dados')
            exigir(not old['dados'].get('anulado'), 'Aula excluída')
            x = copy.deepcopy(old['dados'])
            x.update(data=moved, estado=state)
            x['origens'] = x['origens'] + [origin]
            correct(session_id, x)
        else:
            exigir(pedido.get('versao_sessao', 0) == 0, 'Sessão já existe ou mudou')
            x = dict(aulas=aulas_id, data=moved, data_original=original, estado=state,
                     extra=extra, origens=[origin])
            entries.append(dict(id=session_id, tipo='sessao_aula', dados=x))
    elif op == 'excluir_aula_extra':
        rid = pedido.get('id_sessao')
        old = version(rid, pedido.get('versao_sessao'))
        exigir(old['tipo'] == 'sessao_aula' and old['dados']['aulas'] == aulas_id
               and old['dados']['extra'], 'Somente uma aula extra deste professor pode ser excluída')
        x = copy.deepcopy(old['dados'])
        x['anulado'] = True
        x['origens'].append(origin)
        correct(rid, x)
    elif op == 'ajustar_saldo_aulas':
        data(pedido.get('data'))
        exigir(pedido['data'] == dt.date.today().isoformat(), 'Ajuste de saldo atual deve usar a data de hoje')
        desired = pedido.get('saldo_desejado')
        exigir(inteiro(desired), 'Saldo desejado inválido')
        current = teacher['dados']['saldo_aulas'] + sum(
            m['dados']['quantidade'] for m in rs.values()
            if m['tipo'] == 'movimento_aulas' and m['dados']['aulas'] == aulas_id
            and not m['dados'].get('anulado')) - sum(
            1 for s in rs.values() if s['tipo'] == 'sessao_aula'
            and s['dados']['aulas'] == aulas_id and s['dados']['estado'] == 'realizada'
            and not s['dados'].get('anulado'))
        difference = desired - current
        exigir(difference != 0, 'Saldo já corresponde ao valor informado')
        entries.append(dict(id='mov-aulas-' + uid, tipo='movimento_aulas', dados=dict(
            aulas=aulas_id, data=pedido['data'], quantidade=difference, natureza='ajuste',
            precisao=pedido.get('precisao', 'confirmado'), origens=[origin])))
    elif op in ('pagar_aulas', 'corrigir_movimento_aulas'):
        if op == 'corrigir_movimento_aulas':
            rid = pedido.get('id'); old = rs.get(rid)
            exigir(old is not None and old['tipo'] == 'movimento_aulas'
                   and old['dados']['aulas'] == aulas_id
                   and inteiro(pedido.get('movimento_versao'))
                   and old['versao'] == pedido['movimento_versao'],
                   'Movimento de créditos incompatível')
            x = copy.deepcopy(old['dados'])
            if 'quantidade' in pedido: x['quantidade'] = pedido['quantidade']
            if 'anulado' in pedido: x['anulado'] = pedido['anulado']
            x['origens'] = x['origens'] + [origin]
            correct(rid, x)
            if x.get('anulado') and x.get('cobranca', '').startswith('cobranca-aula-'):
                # A charge created atomically with this credit is one financial
                # event. Cancelling only the credit would leave a false expense.
                others = any(m['tipo'] == 'movimento_aulas' and mid != rid
                    and m['dados'].get('cobranca') == x['cobranca']
                    and not m['dados'].get('anulado') for mid, m in rs.items())
                if not others:
                    bill = record(x['cobranca'], 'cobranca')
                    canceled_bill = copy.deepcopy(bill['dados']); canceled_bill['anulado'] = True
                    correct(x['cobranca'], canceled_bill)
        else:
            data(pedido.get('data'))
            exigir(pedido['data'] <= dt.date.today().isoformat(), 'Pagamento de aulas não pode ter data futura')
            qty, amount = pedido.get('quantidade'), pedido.get('valor_centavos')
            exigir(inteiro(qty) and qty > 0 and inteiro(amount) and amount > 0,
                   'Informe créditos e valor positivos')
            comp = pedido.get('competencia')
            ciclo = pedido.get('ciclo')
            planos = teacher['dados'].get('planos_cobranca', [])
            if ciclo:
                data(ciclo)
                plano = _regra_em(planos, _d(ciclo))
                exigir(not comp and plano and plano['modo'] == 'fixo' and _ciclo_fixo(plano, _d(ciclo)),
                       'Selecione uma data de cobrança fixa válida')
                exigir(qty == plano['creditos'], 'Use os créditos configurados para este ciclo')
                exigir(not any(m['tipo'] == 'movimento_aulas' and not m['dados'].get('anulado')
                               and m['dados']['aulas'] == aulas_id
                               and (m['dados'].get('ciclo') == ciclo or
                                    (plano['periodicidade'] == 'mensal' and m['dados'].get('competencia') == ciclo[:7]))
                               for m in rs.values()), 'Cobrança deste ciclo já registrada')
            elif comp:
                exigir(not _regra_em(planos, _d(comp + '-01')), 'Use o ciclo da cobrança configurada')
                exigir(teacher['dados'].get('mensalidade_centavos') is not None and qty == 8,
                       'Competência mensal exige mensalidade cadastrada e oito créditos')
            else:
                plano = _regra_em(planos, _d(pedido['data']))
                exigir(not plano or plano['modo'] != 'fixo', 'Informe o ciclo da cobrança fixa')
                duplicate = any(m['tipo'] == 'movimento_aulas' and m['dados']['aulas'] == aulas_id
                    and m['dados']['natureza'] == 'credito' and not m['dados'].get('anulado')
                    and m['dados']['data'] == pedido['data'] and 'cobranca' in m['dados']
                    and rs.get(m['dados']['cobranca'], {}).get('dados', {}).get('valor_centavos') == amount
                    for m in rs.values())
                exigir(not duplicate, 'Pacote já registrado para este professor, data e valor')
            billing_id = pedido.get('cobranca_id')
            if billing_id:
                bill = record(billing_id, 'cobranca')
                bd = bill['dados']
                exigir(bd['valor_centavos'] == amount and bd['valor_centavos'] > 0
                       and bd['moeda'] == 'BRL'
                       and bd.get('pessoal_centavos') == amount
                       and bd.get('evidencia') in ('documentada', 'informada')
                       and bd['data'] == pedido['data'],
                       'Cobrança existente não corresponde a um pagamento pessoal conhecido')
                exigir(all(k not in bd for k in ('compra', 'compromisso', 'previsao')),
                       'Cobrança pertence a outro compromisso')
                bill_update = copy.deepcopy(bd)
                bill_changed = False
                if comp:
                    if 'aulas' not in bd and 'ocorrencia_mes' not in bd:
                        bill_update.update(aulas=aulas_id, ocorrencia_mes=comp)
                        bill_update['origens'] = bill_update['origens'] + [origin]
                        bill_changed = True
                    else:
                        exigir(bd.get('aulas') == aulas_id and bd.get('ocorrencia_mes') == comp,
                               'Cobrança não corresponde à competência mensal deste professor')
                else:
                    exigir('aulas' not in bd, 'Cobrança mensal exige competência')
                    category = teacher['dados'].get('categoria_id')
                    if category and bd.get('categoria_id') not in (None, category):
                        raise ValueError('Cobrança está classificada em outra categoria')
                category = teacher['dados'].get('categoria_id')
                if category and bill_update.get('categoria_id') is None:
                    bill_update['categoria_id'] = category
                    bill_update['origens_classificacao'] = [origin]
                    bill_changed = True
                if bill_changed:
                    correct(billing_id, bill_update)
                exigir(not any(m['tipo'] == 'movimento_aulas' and not m['dados'].get('anulado')
                               and m['dados'].get('cobranca') == billing_id for m in rs.values()),
                       'Cobrança já adicionou créditos')
                cobrar = None
            else:
                meio = pedido.get('meio')
                exigir(meio in ('direto', 'cartao'), 'Escolha pagamento direto ou cartão')
                bill_id = 'cobranca-aula-' + uid
                bill_data = dict(descricao='Aulas — ' + teacher['dados']['professor'],
                    data=pedido['data'], meio=meio, valor_centavos=amount,
                    pessoal_centavos=amount, moeda='BRL', evidencia='informada',
                    origens=[origin], contexto='Pagamento de aulas declarado pelo usuário.',
                    origens_contexto=[origin])
                category = teacher['dados'].get('categoria_id')
                if category:
                    bill_data['categoria_id'] = category
                    bill_data['origens_classificacao'] = [origin]
                if meio == 'cartao':
                    data(pedido.get('vencimento')); bill_data['vencimento'] = pedido['vencimento']
                else:
                    data(pedido['data'])
                if comp:
                    bill_data['aulas'] = aulas_id; bill_data['ocorrencia_mes'] = comp
                entries.append(dict(id=bill_id, tipo='cobranca', dados=bill_data))
                cobrar = bill_id
            move = dict(aulas=aulas_id, data=pedido['data'], quantidade=qty,
                natureza='credito', precisao='confirmado', origens=[origin])
            if comp: move['competencia'] = comp
            if ciclo: move['ciclo'] = ciclo
            if cobrar or billing_id: move['cobranca'] = cobrar or billing_id
            entries.append(dict(id='mov-aulas-' + uid, tipo='movimento_aulas', dados=move))
    else:
        raise ValueError('Operação de aulas desconhecida')
    return {'id': 'aulas-' + uid, 'registros': entries}
