/* Calendário local de aulas. As alterações passam pela mesma revisão da base. */
window.FinancasAulas = (() => {
  let filtro = '',
    abrirPagamento = () => {};
  const dias = ['Segunda', 'Terça', 'Quarta', 'Quinta', 'Sexta', 'Sábado', 'Domingo'];
  const hoje = () => {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  };
  const input = (label, name, value = '', type = 'text', more = '') =>
    `<label class="field"><span>${label}</span><input name="${name}" type="${type}" value="${value}" ${more}></label>`;
  function render(ctx) {
    const { state, mes, content, prepare, cents, esc, dateLabel, parseMoney, setNotice, onMonthChange } = ctx;
    const data = state.servicos || state.aulas || {},
      professores = data.professores || [],
      sessions = data.sessoes || [];
    const servicos = data.servicos || [],
      sessoesServicos = data.sessoes_servicos || [];
    const perfis = [
      ...professores.map((p) => ({ id: p.id, nome: p.professor })),
      ...servicos.map((p) => ({ id: p.id, nome: p.descricao })),
    ];
    if (filtro && !perfis.some((p) => p.id === filtro)) filtro = '';
    const selected = professores.filter((p) => !filtro || p.id === filtro);
    const visibles = [...sessions, ...sessoesServicos].filter(
      (s) => (!filtro || (s.aulas || s.servico) === filtro) && s.data.slice(0, 7) === mes,
    );
    const realizadas = visibles.filter((s) => s.estado === 'realizada');
    const extras = realizadas.filter((s) => s.extra).length;
    const ausentes = visibles.filter((s) => s.estado === 'nao_aconteceu').length;
    const title = (x) => esc(x ?? '');
    const movements = Object.entries(state.registros || {})
      .filter(([, r]) => r.tipo === 'movimento_aulas' && (!filtro || r.dados.aulas === filtro))
      .map(([id, r]) => ({ id, ...r }))
      .sort((a, b) => String(b.dados.data).localeCompare(String(a.dados.data)));
    const status = (s) =>
      ({ prevista: 'Prevista', realizada: 'Realizada', nao_aconteceu: 'Não aconteceu' })[s] || s;
    const map = {};
    visibles.forEach((s) => (map[s.data] ??= []).push(s));
    const [year, month] = mes.split('-').map(Number),
      first = new Date(Date.UTC(year, month - 1, 1)),
      offset = (first.getUTCDay() + 6) % 7,
      length = new Date(Date.UTC(year, month, 0)).getUTCDate();
    const calendar = Array.from({ length: Math.ceil((offset + length) / 7) * 7 }, (_, i) => {
      const day = i - offset + 1;
      if (day < 1 || day > length) return '<div class="lesson-day lesson-blank"></div>';
      const date = `${mes}-${String(day).padStart(2, '0')}`;
      return `<div class="lesson-day"><span class="lesson-day-number"><time datetime="${date}">${day}</time></span>${(map[date] || []).map((s) => `<button aria-label="${title(dateLabel(date))} · ${title(s.professor || s.descricao)} · ${title(status(s.estado))}${s.extra ? ' · Extra' : ''}${s.pendente_confirmacao ? ' · conferir' : ''}" class="lesson-event ${s.estado === 'realizada' ? 'done' : s.estado === 'nao_aconteceu' ? 'cancelled' : 'planned'}" ${s.servico ? 'data-service-session' : 'data-session'}="${title(s.id)}"><b>${title(s.professor || s.descricao)}</b><span>${s.extra ? 'Extra · ' : ''}${title(status(s.estado))}${s.pendente_confirmacao ? ' · conferir' : ''}</span></button>`).join('')}</div>`;
    }).join('');
    content.innerHTML = `<section class="panel calendar-workspace" aria-labelledby="service-calendar-title">
      <div class="calendar-head">
        <h2 id="service-calendar-title">Calendário de serviços</h2>
        <div class="calendar-actions" role="group" aria-label="Ações do calendário">
          <button type="button" class="button" id="lesson-extra" ${professores.length ? '' : 'hidden disabled'}>Reposição ou aula extra</button>
          <button type="button" class="button" id="new-service-session" ${servicos.length ? '' : 'hidden disabled'}>Agendar sessão</button>
          <button type="button" class="button" id="new-service">Novo serviço</button>
        </div>
      </div>
      <div class="lesson-toolbar">
        <div class="lesson-filters">
          <label class="field"><span>Mês do calendário</span><input id="service-month" type="month" value="${title(mes)}"></label>
          <label class="field"><span>Serviço ou professor</span><select id="lesson-filter"><option value="">Todos</option>${perfis.map((p) => `<option value="${title(p.id)}" ${filtro === p.id ? 'selected' : ''}>${title(p.nome)}</option>`).join('')}</select></label>
        </div>
        <dl class="service-month-summary" aria-label="Resumo do mês"><div><dt>Realizadas</dt><dd>${realizadas.length}</dd></div><div><dt>Extras realizadas</dt><dd>${extras}</dd></div><div><dt>Não aconteceram</dt><dd>${ausentes}</dd></div></dl>
      </div>
      <div class="calendar-scroll" tabindex="0" role="region" aria-label="Grade mensal de serviços">
        <div class="lesson-calendar">${dias.map((d) => `<div class="lesson-weekday">${d.slice(0, 3)}</div>`).join('')}${calendar}</div>
      </div>
      <div class="lesson-agenda" role="region" aria-label="Sessões do mês">${
        visibles.length
          ? visibles
              .slice()
              .sort((a, b) => a.data.localeCompare(b.data))
              .map(
                (s) =>
                  `<button class="lesson-agenda-item" aria-label="${title(dateLabel(s.data))} · ${title(s.professor || s.descricao)} · ${title(status(s.estado))}${s.extra ? ' · Extra' : ''}${s.pendente_confirmacao ? ' · conferir' : ''}" ${s.servico ? 'data-service-session' : 'data-session'}="${title(s.id)}"><time datetime="${title(s.data)}">${title(dateLabel(s.data))}</time><b>${title(s.professor || s.descricao)}</b><span>${title(status(s.estado))}${s.extra ? ' · Extra' : ''}${s.pendente_confirmacao ? ' · conferir' : ''}</span></button>`,
              )
              .join('')
          : '<p class="muted">Nenhuma sessão neste mês.</p>'
      }</div>
      </section>
      ${
        selected.length
          ? `<section aria-labelledby="lesson-credits-title"><div class="section-head"><h2 id="lesson-credits-title">Professores e créditos</h2></div>
        <div class="card-list lesson-cards">${selected
          .map((p) => {
            const next = p.proximo_pagamento;
            const realizadas = sessions.filter(
              (s) => s.aulas === p.id && s.data?.slice(0, 7) === mes && s.estado === 'realizada',
            ).length;
            const previsto = (data.previsoes || [])
              .filter((x) => x.aulas === p.id && x.data?.slice(0, 7) === mes)
              .reduce(
                (total, x) => total + (Number.isSafeInteger(x.valor_centavos) ? x.valor_centavos : 0),
                0,
              );
            return `<article class="data-card">
            <div class="data-card-head">
              <div><h3>${title(p.professor)}</h3><p>Saldo inicial: ${title(p.saldo_inicial)} · ${p.precisao === 'estimado' ? 'estimado' : 'confirmado'}</p></div>
              <div class="button-group" role="group" aria-label="Ações para ${title(p.professor)}">
                <button type="button" class="table-action" data-lesson-action="agenda" data-id="${title(p.id)}">Editar agenda</button>
                <button type="button" class="table-action" data-lesson-action="cobranca" data-id="${title(p.id)}">Editar cobrança</button>
                <button type="button" class="table-action" data-lesson-action="saldo" data-id="${title(p.id)}">Ajustar saldo</button>
                <button type="button" class="table-action" data-lesson-action="pagar" data-id="${title(p.id)}">Registrar pagamento</button>
              </div>
            </div>
            <div class="data-card-grid">
              <div class="data-cell"><span>Créditos atuais</span><b>${p.saldo_real < 0 ? `${Math.abs(p.saldo_real)} sem crédito` : title(p.saldo_real)}</b></div>
              <div class="data-cell"><span>Frequência habitual</span><b>${(p.dias_semana || []).map((i) => dias[i]).join(' · ') || 'Não informada'}${p.intervalo === 2 ? ' · Semana sim, semana não' : ''}</b></div>
              <div class="data-cell"><span>Próximo pagamento previsto</span><b>${next ? `${cents(next.valor_centavos)} · ${title(dateLabel(next.data))}${next.vencido ? ' · conferir' : ''}` : p.plano_cobranca?.modo === 'pontual_manual' ? (p.saldo_real <= 0 ? 'Reposição manual disponível' : 'Reposição manual') : 'Sem previsão'}</b></div>
              <div class="data-cell"><span>Realizadas no mês</span><b>${realizadas}</b></div>
              <div class="data-cell"><span>Custo previsto no mês</span><b>${cents(previsto)}</b></div>
            </div>
          </article>`;
          })
          .join('')}</div>
      </section>`
          : ''
      }
      ${servicos.length ? `<details class="panel panel-pad"><summary>Serviços cadastrados (${servicos.length})</summary><ul>${servicos.map((p) => `<li>${title(p.descricao)}${p.profissional ? ` · ${title(p.profissional)}` : ''} · ${cents(p.tarifa_centavos)} por ${p.unidade === 'hora' ? 'hora' : 'sessão'} <button type="button" class="table-action" data-service-profile="${title(p.id)}">Editar</button></li>`).join('')}</ul></details>` : ''}
      <dialog id="service-dialog" class="dialog"><form><div class="dialog-head"><h2></h2><button type="button" class="icon-button" id="service-close" aria-label="Fechar">×</button></div><div class="form-fields" id="service-fields"></div><div class="dialog-actions"><button type="button" class="button quiet" id="service-cancel">Cancelar</button><button type="submit" class="button primary">Revisar registro</button></div></form></dialog>
      <details class="panel panel-pad provenance"><summary>Histórico de créditos e ajustes (${movements.length})</summary>${
        movements.length
          ? movements
              .map((m) => {
                const p = professores.find((x) => x.id === m.dados.aulas),
                  x = m.dados,
                  cobranca = x.cobranca ? state.registros?.[x.cobranca] : null;
                return `<div class="settlement-movement"><span>${title(p?.professor || 'Professor')} · ${title(dateLabel(x.data))} · ${x.natureza === 'credito' ? 'Crédito' : 'Ajuste'}</span><b>${x.quantidade > 0 ? '+' : ''}${title(x.quantidade)} aula(s)</b>${Number.isSafeInteger(cobranca?.dados?.valor_centavos) ? `<span>Pagamento: ${cents(cobranca.dados.valor_centavos)}</span>` : ''}<span>${x.anulado ? 'Cancelado' : title(x.precisao)}</span>${!x.anulado ? `<button class="table-action" data-movement="${title(m.id)}">Corrigir</button>` : ''}</div>`;
              })
              .join('')
          : '<p class="muted">Nenhum movimento desde o saldo inicial.</p>'
      }</details>
      <dialog id="lesson-dialog" class="dialog"><form id="lesson-form"><div class="dialog-head"><h2 id="lesson-form-title"></h2><button type="button" class="icon-button" id="lesson-close" aria-label="Fechar">×</button></div><div id="lesson-fields" class="form-fields"></div><label class="field"><span>Motivo ou referência</span><input name="motivo" required minlength="4" value="Registro informado no aplicativo"></label><div class="dialog-actions"><button type="button" class="button quiet" id="lesson-cancel">Cancelar</button><button type="submit" class="button primary">Revisar registro</button></div></form></dialog>`;
    const root = content,
      dialog = root.querySelector('#lesson-dialog'),
      form = root.querySelector('#lesson-form'),
      fields = root.querySelector('#lesson-fields');
    let context = null;
    root.querySelector('#lesson-filter').onchange = (e) => {
      filtro = e.target.value;
      render(ctx);
      root.querySelector('#lesson-filter')?.focus?.();
    };
    const seletorMes = root.querySelector('#service-month');
    if (seletorMes)
      seletorMes.onchange = (e) => (e.target.value ? onMonthChange(e.target.value) : (e.target.value = mes));
    window.FinancasServicos?.wire(ctx, servicos, sessoesServicos, filtro);
    const byId = (id) => professores.find((p) => p.id === id);
    const options = professores
      .map(
        (p) =>
          `<option value="${title(p.id)}" ${p.id === filtro ? 'selected' : ''}>${title(p.professor)}</option>`,
      )
      .join('');
    const professorSelect = `<label class="field"><span>Professor</span><select name="professor" required><option value="">Escolha o professor</option>${options}</select></label>`;
    const open = (kind, object) => {
      context = { kind, object };
      form.reset();
      root.querySelector('#lesson-form-title').textContent = {
        session: 'Registrar aula',
        extra: 'Registrar reposição ou aula extra',
        agenda: 'Configurar agenda',
        cobranca: 'Configurar cobrança',
        saldo: 'Ajustar saldo',
        pagar: 'Registrar pagamento',
        movimento: 'Corrigir movimento',
      }[kind];
      let html = '';
      if (kind === 'session' || kind === 'extra') {
        const s = object || {};
        html =
          (kind === 'extra' ? professorSelect : '') +
          input('Data', 'data', title(s.data || hoje()), 'date', 'required') +
          `<label class="field"><span>Situação</span><select name="estado"><option value="prevista" ${s.estado === 'prevista' ? 'selected' : ''}>Prevista</option><option value="realizada" ${s.estado === 'realizada' ? 'selected' : ''}>Realizada</option><option value="nao_aconteceu" ${s.estado === 'nao_aconteceu' ? 'selected' : ''}>Não aconteceu</option></select></label><p class="muted span-2">${kind === 'extra' ? 'Use esta opção para acrescentar uma aula ao calendário.' : 'Alterar a data remarca esta aula e mantém o mesmo registro.'} Só aulas realizadas consomem crédito.</p>`;
      }
      if (kind === 'agenda') {
        const p = object,
          r = p.regra_edicao || p,
          min = r.inicio > hoje() ? r.inicio : hoje();
        html =
          input('Aplicar a partir de', 'inicio', title(min), 'date', `required min="${title(min)}"`) +
          `<label class="field"><span>Frequência</span><select name="intervalo"><option value="1">Toda semana</option><option value="2" ${r.intervalo === 2 ? 'selected' : ''}>Semana sim, semana não</option></select></label>` +
          (p.plano_edicao
            ? ''
            : input(
                p.tipo_pagamento === 'mensalidade'
                  ? 'Valor previsto da mensalidade'
                  : 'Valor previsto do pacote',
                'valor',
                p.valor_previsto_centavos
                  ? (p.valor_previsto_centavos / 100).toFixed(2).replace('.', ',')
                  : '',
                'text',
                'inputmode="decimal"',
              )) +
          `<p class="muted span-2">A data define a primeira semana do novo ritmo. Pagamentos já registrados ficam no histórico.</p>` +
          `<fieldset class="field span-2 agenda-weekdays"><legend>Dias habituais</legend><div class="lesson-days">${dias.map((d, i) => `<label><input type="checkbox" name="dias" value="${i}" ${(r.dias_semana || []).includes(i) ? 'checked' : ''}> ${d}</label>`).join('')}</div></fieldset><label class="field span-2"><span>Pausas (uma por linha: início até fim)</span><textarea name="pausas" rows="3" placeholder="2027-07-12 até 2027-07-23">${(p.pausas || []).map((v) => `${title(v.inicio)} até ${title(v.fim)}`).join('\n')}</textarea></label>`;
      }
      if (kind === 'saldo') {
        html =
          input('Data', 'data', hoje(), 'date', 'required') +
          input('Saldo de aulas', 'saldo', object.saldo_real, 'number', 'required step="1"') +
          `<label class="field"><span>Precisão</span><select name="precisao"><option value="confirmado">Confirmado</option><option value="estimado">Estimado</option></select></label><p class="muted span-2">O ajuste preserva os movimentos anteriores.</p>`;
      }
      if (kind === 'cobranca') {
        const p = object,
          plano = p.plano_edicao || {},
          modo = plano.modo || (p.tipo_pagamento === 'mensalidade' ? 'fixo' : 'pontual_automatico');
        html =
          input(
            'Aplicar a partir de',
            'inicio',
            title(plano.inicio > hoje() ? plano.inicio : hoje()),
            'date',
            `required min="${title(plano.inicio > hoje() ? plano.inicio : hoje())}"`,
          ) +
          `<label class="field"><span>Modalidade</span><select name="modo"><option value="pontual_manual" ${modo === 'pontual_manual' ? 'selected' : ''}>Pontual · reposição manual</option><option value="pontual_automatico" ${modo === 'pontual_automatico' ? 'selected' : ''}>Pontual · previsão automática</option><option value="fixo" ${modo === 'fixo' ? 'selected' : ''}>Fixo</option></select></label>` +
          `<label class="field"><span>Frequência de cobrança fixa</span><select name="periodicidade">${[
            ['semanal', 'Semanal'],
            ['mensal', 'Mensal'],
            ['anual', 'Anual'],
          ]
            .map(
              ([value, label]) =>
                `<option value="${value}" ${(plano.periodicidade || 'mensal') === value ? 'selected' : ''}>${label}</option>`,
            )
            .join('')}</select></label>` +
          input(
            'Valor previsto',
            'valor',
            ((plano.valor_centavos || p.valor_previsto_centavos || 0) / 100).toFixed(2).replace('.', ','),
            'text',
            'inputmode="decimal"',
          ) +
          input(
            'Créditos por cobrança',
            'quantidade',
            plano.creditos || (modo === 'fixo' ? 8 : 10),
            'number',
            'min="1" step="1"',
          ) +
          '<p class="muted span-2">Valor e créditos são usados no plano fixo e na previsão automática. Confirme o pagamento para adicionar créditos ao saldo real.</p>';
      }
      if (kind === 'pagar') {
        const p = object,
          next = p.proximo_pagamento,
          plano = p.plano_cobranca,
          fixo = !!next?.ciclo || plano?.modo === 'fixo',
          monthly =
            !fixo &&
            !plano &&
            (p.proximo_pagamento?.tipo === 'mensalidade' ||
              !!state.registros?.[p.id]?.dados?.mensalidade_centavos);
        const previsto = next?.valor_centavos ?? plano?.valor_centavos ?? p.valor_previsto_centavos;
        const valorSugerido = previsto == null ? '' : (previsto / 100).toFixed(2).replace('.', ',');
        const charges = Object.entries(state.registros || {})
          .filter(([id, r]) => {
            const d = r.dados;
            return (
              r.tipo === 'cobranca' &&
              !d.anulado &&
              d.moeda === 'BRL' &&
              d.valor_centavos > 0 &&
              d.pessoal_centavos === d.valor_centavos &&
              ['documentada', 'informada'].includes(d.evidencia) &&
              (!d.aulas || d.aulas === p.id) &&
              !d.compra &&
              !d.compromisso &&
              !d.previsao &&
              !movements.some((m) => m.dados.cobranca === id && !m.dados.anulado)
            );
          })
          .sort((a, b) => String(b[1].dados.data).localeCompare(String(a[1].dados.data)));
        html =
          input('Data do pagamento', 'data', hoje(), 'date', 'required') +
          input(
            'Valor pago',
            'valor',
            valorSugerido,
            'text',
            'required inputmode="decimal"',
          ) +
          input(
            'Aulas adquiridas',
            'quantidade',
            next?.creditos ?? plano?.creditos ?? (monthly ? 8 : 10),
            'number',
            'required min="1" step="1"',
          ) +
          (fixo
            ? input(
                'Data do ciclo',
                'ciclo',
                title(next?.ciclo || plano?.inicio || hoje()),
                'date',
                'required',
              )
            : monthly
              ? input(
                  'Mês da mensalidade',
                  'competencia',
                  title(next?.competencia || mes),
                  'month',
                  'required',
                )
              : '') +
          `<label class="field span-2"><span>Vincular cobrança já registrada (opcional)</span><select name="cobranca_id"><option value="">Criar nova cobrança</option>${charges.map(([id, r]) => `<option value="${title(id)}">${title(r.dados.data)} · ${title(r.dados.descricao)} · ${title((r.dados.valor_centavos / 100).toFixed(2).replace('.', ','))}</option>`).join('')}</select></label><label class="field"><span>Meio da nova cobrança</span><select name="meio"><option value="direto">Direto</option><option value="cartao">Cartão</option></select></label>` +
          input('Vencimento da fatura, se cartão', 'vencimento', '', 'date');
      }
      if (kind === 'movimento') {
        const charge = object.dados.cobranca;
        const effect = charge?.startsWith('cobranca-aula-')
          ? 'Cancelar remove os créditos e a cobrança criada junto do registro.'
          : charge
            ? 'Cancelar retira os créditos. A cobrança que já existia continua registrada.'
            : 'Cancelar retira este ajuste do saldo.';
        html =
          input('Quantidade de aulas', 'quantidade', object.dados.quantidade, 'number', 'required step="1"') +
          `<label class="field"><span>Estado</span><select name="anulado"><option value="false">Ativo</option><option value="true">Cancelar este movimento</option></select></label><p class="muted span-2">${effect}</p>`;
      }
      if (kind === 'session' && object.extra && object.versao > 0) {
        html +=
          '<button type="button" class="button danger span-2" id="remove-extra">Excluir aula extra</button>';
      }
      fields.innerHTML = html;
      fields.querySelector?.('#remove-extra')?.addEventListener('click', async () => {
        try {
          const p = byId(object.aulas);
          const label = `Excluir aula extra de ${p.professor} em ${dateLabel(object.data)}. ${object.estado === 'realizada' ? 'Um crédito volta ao saldo.' : 'O saldo atual permanece igual.'}`;
          await prepare(
            {
              operacao: 'excluir_aula_extra',
              aulas_id: p.id,
              versao: p.versao,
              id_sessao: object.id,
              versao_sessao: object.versao,
              motivo: 'Exclusão de aula extra cadastrada por engano',
            },
            label,
          );
          dialog.close();
        } catch (err) {
          setNotice(err.message || String(err), 'error');
        }
      });
      if (kind === 'pagar' && form.elements.ciclo) {
        form.elements.ciclo.onchange = () => {
          const data = form.elements.ciclo.value;
          const plano = (object.planos_cobranca || []).filter((p) => p.inicio <= data).at(-1);
          if (plano?.modo === 'fixo') {
            form.elements.quantidade.value = plano.creditos;
            form.elements.valor.value = (plano.valor_centavos / 100).toFixed(2).replace('.', ',');
          }
        };
      }
      if (kind === 'cobranca' && form.elements.modo) {
        const atualizarCampos = () => {
          const modo = form.elements.modo.value;
          for (const campo of ['periodicidade', 'valor', 'quantidade']) {
            const habilitado = campo === 'periodicidade' ? modo === 'fixo' : modo !== 'pontual_manual';
            const controle = form.elements[campo];
            controle.disabled = !habilitado;
            controle.closest('label').hidden = !habilitado;
          }
        };
        form.elements.modo.onchange = atualizarCampos;
        atualizarCampos();
      }
      if (kind === 'pagar' && form.elements.cobranca_id) {
        form.elements.cobranca_id.onchange = () => {
          const d = state.registros?.[form.elements.cobranca_id.value]?.dados;
          if (!d) return;
          form.elements.data.value = d.data;
          form.elements.valor.value = (d.valor_centavos / 100).toFixed(2).replace('.', ',');
          if (d.ocorrencia_mes && form.elements.competencia)
            form.elements.competencia.value = d.ocorrencia_mes;
        };
      }
      dialog.showModal();
    };
    abrirPagamento = (id, competencia, ciclo, data) => {
      const p = byId(id);
      if (p) {
        const previsao = (state.aulas?.previsoes || []).find(
          (item) => item.aulas === id && item.data === (ciclo || data),
        );
        open('pagar', previsao ? { ...p, proximo_pagamento: previsao } : p);
        if (competencia && form.elements.competencia) form.elements.competencia.value = competencia;
        if (ciclo && form.elements.ciclo) {
          form.elements.ciclo.value = ciclo;
          form.elements.ciclo.onchange();
        }
      }
    };
    root.querySelector('#lesson-extra').onclick = () => open('extra');
    root.querySelector('#lesson-close').onclick = () => dialog.close();
    root.querySelector('#lesson-cancel').onclick = () => dialog.close();
    root.querySelectorAll('[data-session]').forEach(
      (b) =>
        (b.onclick = () =>
          open(
            'session',
            sessions.find((s) => s.id === b.dataset.session),
          )),
    );
    root
      .querySelectorAll('[data-lesson-action]')
      .forEach((b) => (b.onclick = () => open(b.dataset.lessonAction, byId(b.dataset.id))));
    root.querySelectorAll('[data-movement]').forEach(
      (b) =>
        (b.onclick = () =>
          open(
            'movimento',
            movements.find((m) => m.id === b.dataset.movement),
          )),
    );
    form.onsubmit = async (e) => {
      e.preventDefault();
      try {
        const f = new FormData(form),
          { kind, object } = context;
        let p = object?.aulas ? byId(object.aulas) : object,
          pedido = { motivo: f.get('motivo').trim() };
        if (kind === 'extra') p = byId(f.get('professor'));
        if (!p && kind !== 'movimento') throw Error('Professor não encontrado; atualize os dados.');
        if (kind === 'session' || kind === 'extra') {
          pedido = {
            ...pedido,
            operacao: 'registrar_aula',
            aulas_id: p.id,
            versao: p.versao,
            data: f.get('data'),
            data_original: kind === 'session' ? object.data_original : f.get('data'),
            estado: f.get('estado'),
            extra: kind === 'extra' || !!object.extra,
          };
          if (kind === 'session') {
            pedido.id_sessao = object.id;
            pedido.versao_sessao = object.versao;
          }
        }
        if (kind === 'agenda') {
          const pausas = String(f.get('pausas'))
            .trim()
            .split('\n')
            .filter(Boolean)
            .map((line) => {
              const m = line.trim().match(/^(\d{4}-\d{2}-\d{2})\s+(?:até|ate|a)\s+(\d{4}-\d{2}-\d{2})$/i);
              if (!m) throw Error('Use uma pausa por linha no formato AAAA-MM-DD até AAAA-MM-DD.');
              return { inicio: m[1], fim: m[2] };
            });
          pedido = {
            ...pedido,
            operacao: 'configurar_aulas',
            aulas_id: p.id,
            versao: p.versao,
            inicio: f.get('inicio'),
            vigencia: f.get('inicio'),
            intervalo: Number(f.get('intervalo') || 1),
            valor_centavos: f.get('valor') ? parseMoney(f.get('valor')) : null,
            dias_semana: f.getAll('dias').map(Number),
            pausas,
          };
          if (p.agenda_id) {
            pedido.agenda_id = p.agenda_id;
            pedido.agenda_versao = p.agenda_versao;
          }
        }
        if (kind === 'saldo')
          pedido = {
            ...pedido,
            operacao: 'ajustar_saldo_aulas',
            aulas_id: p.id,
            versao: p.versao,
            data: f.get('data'),
            saldo_desejado: Number(f.get('saldo')),
            precisao: f.get('precisao'),
          };
        if (kind === 'cobranca') {
          const modo = f.get('modo'),
            plano = { modo, inicio: f.get('inicio') };
          if (modo !== 'pontual_manual') {
            plano.valor_centavos = parseMoney(f.get('valor'));
            plano.creditos = Number(f.get('quantidade'));
          }
          if (modo === 'fixo') plano.periodicidade = f.get('periodicidade');
          pedido = {
            ...pedido,
            operacao: 'configurar_cobranca_aulas',
            aulas_id: p.id,
            versao: p.versao,
            plano,
          };
        }
        if (kind === 'pagar') {
          pedido = {
            ...pedido,
            operacao: 'pagar_aulas',
            aulas_id: p.id,
            versao: p.versao,
            data: f.get('data'),
            valor_centavos: parseMoney(f.get('valor')),
            quantidade: Number(f.get('quantidade')),
          };
          if (f.get('ciclo')) pedido.ciclo = f.get('ciclo');
          if (f.get('competencia')) pedido.competencia = f.get('competencia');
          if (f.get('cobranca_id')) pedido.cobranca_id = f.get('cobranca_id');
          else {
            pedido.meio = f.get('meio');
            if (pedido.meio === 'cartao') pedido.vencimento = f.get('vencimento');
          }
        }
        if (kind === 'movimento') {
          p = byId(object.dados.aulas);
          if (!p) throw Error('Professor não encontrado; atualize os dados.');
          pedido = {
            ...pedido,
            operacao: 'corrigir_movimento_aulas',
            aulas_id: p.id,
            versao: p.versao,
            id: object.id,
            movimento_versao: object.versao,
            quantidade: Number(f.get('quantidade')),
            anulado: f.get('anulado') === 'true',
          };
        }
        await prepare(
          pedido,
          `${root.querySelector('#lesson-form-title').textContent}${p?.professor ? ' · ' + p.professor : ''}`,
        );
        dialog.close();
      } catch (err) {
        setNotice(err?.message || String(err), 'error');
      }
    };
  }
  return { render, openPayment: (...args) => abrirPagamento(...args) };
})();
