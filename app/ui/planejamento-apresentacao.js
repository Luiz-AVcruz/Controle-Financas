/* Renderização do planejamento, sem estado de edição. */
window.FinancasPlanejamentoApresentacao = (() => {
  let ctx,
    resultado,
    cenario,
    medida = 'pessoal',
    comparar = false,
    todos = false;
  const calculos = window.FinancasPlanejamentoCalculos;
  const esc = (value) => ctx.esc(value);
  const mesNome = (mes) =>
    new Intl.DateTimeFormat('pt-BR', { month: 'long', year: 'numeric', timeZone: 'UTC' }).format(
      new Date(`${mes}-15T12:00:00Z`),
    );
  const measure = (value, key) => calculos.measure(value, key);
  const changeAmount = (value, key) => calculos.changeAmount(value, key);
  const known = (month, side) => calculos.known(month, side);
  const itemMetric = () => calculos.itemMetric();
  const relevant = (item) => calculos.relevant(item);
  const editable = (item) => calculos.editable(item);
  function configure(state) {
    ({ ctx, resultado, cenario, medida, comparar, todos } = state);
  }
  function renderDetails(month) {
    const key = itemMetric();
    const items = month.itens.filter(relevant);
    const visible = items
      .filter((i) => i.simulado)
      .sort((a, b) => (b.simulado[key] ?? -Infinity) - (a.simulado[key] ?? -Infinity));
    const drivers = todos ? visible : visible.slice(0, 3);
    const changes = comparar
      ? items.filter((i) => Boolean(i.atual) !== Boolean(i.simulado) || i.atual?.[key] !== i.simulado?.[key])
      : [];
    return `<section id="plan-month-detail" class="plan-month-detail" tabindex="-1">
      <div class="plan-detail-head"><h2>${esc(mesNome(month.mes))}</h2><strong class="money">${known(month, 'simulado') ? measure(month.simulado) : '—'}</strong></div>
      ${
        comparar
          ? `<p class="plan-comparison">Base <b>${known(month, 'atual') ? measure(month.atual) : '—'}</b>
        <span>Diferença <b>${known(month, 'atual') || known(month, 'simulado') ? changeAmount(month.diferenca) : '—'}</b></span></p>`
          : ''
      }
      ${month.simulado.parcial ? '<p class="muted">Total parcial. Alguns valores são desconhecidos.</p>' : ''}
      ${
        visible.length
          ? `<h3>${todos ? 'Gastos do mês' : 'Maiores gastos do mês'}</h3><ul class="plan-driver-list">${drivers
              .map(
                (item) => `<li class="plan-driver-row">
        <div class="plan-entry-name"><strong>${esc(item.descricao)}</strong><small>${esc(ctx.dateLabel(item.data))} · ${item.previsto ? 'Previsto' : 'Lançado'}</small></div>
        <span class="money">${measure(item.simulado, key)}</span></li>`,
              )
              .join('')}</ul>`
          : '<p class="muted">Nenhum gasto nesta projeção para o mês selecionado.</p>'
      }
      ${visible.length > 3 ? `<button type="button" class="table-action" data-plan-all aria-expanded="${todos}">${todos ? 'Ver maiores gastos' : `Ver todos os gastos (${visible.length})`}</button>` : ''}
      ${
        comparar
          ? `<div class="plan-month-changes"><h3>Mudanças no mês</h3>
        ${
          changes.length
            ? `<ul class="plan-driver-list">${changes
                .map(
                  (item) => `<li class="plan-driver-row"><strong>${esc(item.descricao)}</strong>
          <span class="money">${item.atual ? measure(item.atual, key) : 'Adicionado'} → ${item.simulado ? measure(item.simulado, key) : 'Retirado'}</span></li>`,
                )
                .join('')}</ul>`
            : '<p class="muted">Nenhuma mudança nesta medida.</p>'
        }</div>`
          : ''
      }
    </section>`;
  }

  function renderForecast(month, months, disabled) {
    const plotted = months.filter((m) => known(m, 'simulado'));
    const peak = plotted.reduce(
      (max, m) => (!max || m.simulado[medida] > max.simulado[medida] ? m : max),
      null,
    );
    const chart = window.FinancasGraficoMensal.render(
      months.map((m) => {
        const label = mesNome(m.mes);
        const scenario = known(m, 'simulado') ? m.simulado[medida] : null;
        const base = known(m, 'atual') ? m.atual[medida] : null;
        const amount = (value) => (value === null ? 'sem valor conhecido' : ctx.cents(value));
        const partial = (value) => (value.parcial ? ' (parcial)' : '');
        const descricao = `${label}: cenário ${amount(scenario)}${partial(m.simulado)}${comparar ? `, base ${amount(base)}${partial(m.atual)}` : ''}`;
        return {
          mes: m.mes,
          rotulo: label.slice(0, 3),
          descricao,
          valores: comparar ? [base, scenario] : [scenario],
          marca: scenario === null ? '—' : m.simulado.parcial ? '*' : '',
        };
      }),
      { selecionado: month.mes, esc, controles: 'plan-month-detail', desabilitado: !!disabled },
    );
    const accumulated = resultado.acumulado;
    return `<section class="plan-forecast" aria-labelledby="plan-forecast-title">
      <div class="plan-forecast-head">
        <div><h2 id="plan-forecast-title">Gastos na simulação</h2><p class="muted">${esc(mesNome(months[0].mes))} a ${esc(mesNome(months.at(-1).mes))}. Alterações e gastos adicionados afetam este cenário.</p></div>
        <dl class="plan-kpis">
          <div><dt>${accumulated.simulado.parcial ? 'Total conhecido em 12 meses' : 'Total em 12 meses'}</dt><dd>${plotted.length ? measure(accumulated.simulado) : '—'}</dd></div>
          <div><dt>Mês mais caro${accumulated.simulado.parcial ? ' entre os valores conhecidos' : ''}</dt><dd>${peak ? `${measure(peak.simulado)} <small>${esc(mesNome(peak.mes))}</small>` : '—'}</dd></div>
          ${comparar ? `<div><dt>Diferença em 12 meses</dt><dd>${plotted.length || months.some((m) => known(m, 'atual')) ? changeAmount(accumulated.diferenca) : '—'}</dd></div>` : ''}
        </dl>
      </div>
      ${chart}
      <p class="plan-legend muted">${comparar ? '<span><i class="monthly-chart-reference" aria-hidden="true"></i> Previsão da base</span>' : ''}<span><i class="monthly-chart-value" aria-hidden="true"></i> Projeção do cenário</span>
        ${months.some((m) => !known(m, 'simulado')) ? '<span>— Sem valor conhecido</span>' : ''}
        ${accumulated.simulado.parcial || (comparar && accumulated.atual.parcial) ? '<span>* Valores parciais</span>' : ''}</p>
      ${
        comparar
          ? `<details class="plan-compare"><summary>Diferenças por mês</summary><div class="table-wrap"><table>
        <thead><tr><th>Mês</th><th class="numeric">Base</th><th class="numeric">Cenário</th><th class="numeric">Diferença</th></tr></thead>
        <tbody>${months
          .map((m) => {
            const base = known(m, 'atual'),
              scenario = known(m, 'simulado');
            return `<tr><th scope="row">${esc(mesNome(m.mes))}${m.atual.parcial || m.simulado.parcial ? ' <span class="tag amber">Parcial</span>' : ''}</th><td class="numeric">${base ? measure(m.atual) : '—'}</td><td class="numeric">${scenario ? measure(m.simulado) : '—'}</td><td class="numeric">${base || scenario ? changeAmount(m.diferenca) : '—'}</td></tr>`;
          })
          .join('')}</tbody></table></div></details>`
          : ''
      }
    </section>`;
  }
  const diaLocal = (instante) => new Date(instante).toLocaleDateString('pt-BR');
  function renderBalance(saldo, parametros, formato, disabled = '', base = false, avisos = []) {
    const { esc, cents } = formato;
    const vencido = parametros && !saldo;
    const pontos = saldo?.meses.map((linha) => ({
      mes: linha.mes,
      rotulo: mesNome(linha.mes).slice(0, 3),
      valores: [linha.saldo_centavos],
      descricao: `${mesNome(linha.mes)} · ${cents(linha.saldo_centavos)}`,
    }));
    return `<section class="panel panel-pad plan-balance" aria-labelledby="plan-balance-title">
      <div class="section-head"><h2 id="plan-balance-title" tabindex="-1">${base ? 'Projeção de saldo com os dados atuais' : 'Saldo do cenário'}</h2>
        <button type="button" class="button" data-plan-balance ${disabled}>${saldo ? 'Editar saldo e renda' : 'Informar saldo e renda'}</button></div>
      ${avisos.length ? `<p class="plan-error" role="alert">${avisos.map(esc).join(' ')}</p>` : ''}
      ${
        saldo
          ? `
        ${saldo.primeiro_negativo ? `<p class="plan-balance-status"><strong class="amount-negative">Primeiro mês no negativo: ${esc(mesNome(saldo.primeiro_negativo))}</strong></p>` : ''}
        <p class="muted">Saldo inicial de ${cents(saldo.inicial_centavos)} · Renda líquida estimada de ${cents(saldo.renda_mensal_centavos)} por mês.</p>
        <p class="muted">A parte de terceiros conta como gasto até a baixa do acerto. Depois, o valor recebido abate o mês da despesa.${saldo.informado_em ? ` O saldo inicial foi informado em ${esc(diaLocal(saldo.informado_em))}. Baixas feitas até então já devem estar nele.` : ' Baixas anteriores ao período devem estar no saldo inicial.'}</p>
        ${saldo.a_receber_centavos ? `<p>Ainda falta receber ${cents(saldo.a_receber_centavos)} de cobranças deste período.</p>` : ''}
        ${saldo.meses.at(-1).parcial ? '<p class="muted">Projeção parcial. Há valores ou rateios a confirmar.</p>' : ''}
        ${window.FinancasGraficoMensal.render(pontos, { selecionado: pontos[0].mes, esc, controles: 'balance-graph-value', saldo: true, desabilitado: !!disabled })}
        <p class="horizon-chart-summary"><strong id="balance-graph-value" aria-live="polite">${esc(pontos[0].descricao)}</strong><span>Linha de referência: R$ 0</span></p>
        ${base ? '<details class="plan-compare"><summary>Ver tabela dos 12 meses</summary>' : ''}
        <div class="table-wrap"><table aria-label="Saldo projetado ao fim de cada mês">
          <thead><tr><th scope="col">Mês</th><th scope="col" class="numeric">Gastos integrais</th><th scope="col" class="numeric">Acertos recebidos</th><th scope="col" class="numeric">Acertos pagos</th><th scope="col" class="numeric">Saldo ao fim do mês</th></tr></thead>
          <tbody>${saldo.meses
            .map(
              (linha) => `<tr><th scope="row">${esc(mesNome(linha.mes))}</th>
            <td class="numeric money">${cents(linha.gasto_centavos)}</td>
            <td class="numeric money">${cents(linha.recebido_centavos)}</td>
            <td class="numeric money">${cents(linha.pago_centavos)}</td>
            <td class="numeric money ${linha.saldo_centavos < 0 ? 'amount-negative' : ''}">${cents(linha.saldo_centavos)}</td></tr>`,
            )
            .join('')}</tbody>
        </table></div>${base ? '</details>' : ''}`
          : `<p class="muted">${vencido ? 'Informe o saldo disponível no início do novo mês de referência.' : 'Informe quanto você tem disponível no início do período e quanto espera receber por mês.'}</p>`
      }
    </section>`;
  }
  function wireBalanceChart(root) {
    const botoes = root.querySelectorAll('[data-balance-month]');
    const valor = root.querySelector('#balance-graph-value');
    botoes.forEach((botao) =>
      botao.addEventListener('click', () => {
        botoes.forEach((item) => item.setAttribute('aria-pressed', String(item === botao)));
        valor.textContent = botao.getAttribute('aria-label');
      }),
    );
  }
  function semEfeito() {
    const keys = resultado?.sem_efeito || [];
    if (!keys.length) return '';
    const labels = new Map(
      (resultado.meses || []).flatMap((m) => m.itens || []).map((i) => [i.chave, i.descricao]),
    );
    return `<section class="panel panel-pad plan-no-effect"><h3>Regras sem efeito (${keys.length})</h3><p class="muted">Estas regras não alteraram nenhum item nos 12 meses simulados.</p><ul>${keys
      .map((key) => {
        const rule = cenario.alteracoes.find((a) => a.chave === key),
          label = labels.get(key) || rule?.descricao || sourceDescription(rule?.origem) || key;
        return `<li>${esc(label)}</li>`;
      })
      .join('')}</ul></section>`;
  }
  function sourceDescription(origin) {
    const record = ctx.state?.registros?.[origin];
    return record?.dados?.descricao || record?.dados?.professor || '';
  }
  function draftItems() {
    const additions = (cenario.adicoes || []).map(
      (item, index) =>
        `<li><span>${esc(item.descricao)} · ${esc({ pontual: 'Pontual · direto', fatura: 'Extra de fatura · cartão', assinatura: 'Assinatura', parcelado: 'Parcelado' }[item.tipo] || item.tipo)} · ${esc(ctx.dateLabel(item.data))} · ${ctx.cents(item.integral)}</span><span class="inline-actions"><button type="button" class="table-action" data-plan-edit-add="${index}">Editar</button><button type="button" class="table-action" data-plan-remove-add="${index}">Remover</button></span></li>`,
    );
    const alterations = (cenario.alteracoes || []).map((item, index) => {
      const target = (resultado?.meses || [])
        .flatMap((m) => m.itens || [])
        .find((row) => row.chave === item.chave);
      const scope = item.escopo === 'serie' ? 'série' : 'item';
      const action = item.acao === 'remover' ? 'remover previsão' : 'alterar valor';
      return `<li><span>${esc(target?.descricao || item.descricao || sourceDescription(item.origem) || item.chave)} · ${scope} · ${action}</span><span class="inline-actions">${target && editable(target) ? `<button type="button" class="table-action" data-plan-edit="${esc(target.chave)}">Editar</button>` : ''}<button type="button" class="table-action" data-plan-remove-rule="${index}">Desfazer regra</button></span></li>`;
    });
    const all = [...additions, ...alterations];
    return all.length
      ? `<details class="plan-draft-list panel panel-pad" data-plan-changes><summary>Alterações na simulação (${all.length})</summary><ul>${all.join('')}</ul></details>`
      : '';
  }
  return {
    configure,
    renderDetails,
    renderForecast,
    renderBalance,
    wireBalanceChart,
    semEfeito,
    sourceDescription,
    draftItems,
  };
})();
