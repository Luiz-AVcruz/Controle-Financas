/* Leituras de custo fixo, calendário e conferências a partir do snapshot consultado. */
window.FinancasAcompanhamento = (() => {
  const known = Number.isSafeInteger;

  function render({
    state = {},
    content,
    mes,
    esc,
    cents,
    dateLabel,
    monthLabel,
    openEdit,
    openEntries,
    checkIssue,
  }) {
    const reports = state.meses || [],
      analyses = state.analises || [],
      regs = state.registros || {};
    const selectedMonth = mes || state.mes_selecionado;
    const byMonth = new Map(analyses.map((a) => [a.mes, a]));
    const monthName = monthLabel || ((m) => m);
    const amount = (value) => (known(value) ? cents(value) : '<span class="unknown">não informado</span>');
    const records = Object.entries(regs).map(([id, r]) => ({ id, ...r }));
    const incomeByMonth = new Map();
    for (const r of records) {
      if (r.tipo !== 'renda' || r.dados?.anulado || !/^\d{4}-\d{2}-\d{2}$/.test(r.dados?.data || ''))
        continue;
      const key = r.dados.data.slice(0, 7),
        sum = incomeByMonth.get(key) || 0;
      incomeByMonth.set(key, sum + (known(r.dados.valor_centavos) ? r.dados.valor_centavos : 0));
    }
    const fixed = (month) => {
      const rows = month.recorrentes_referencia_fim_do_mes || [],
        values = rows.filter((i) => known(i.equivalente_mensal_centavos));
      return {
        total: values.length ? values.reduce((s, i) => s + i.equivalente_mensal_centavos, 0) : null,
        partial: values.length < rows.length,
      };
    };
    const partialMonth = (a) => !!a?.fora_total?.length || !!a?.avisos?.length;
    const allPartial = reports.length > 0 && reports.every((m) => partialMonth(byMonth.get(m.mes)));
    const reportsTable = reports
      .map((m) => {
        const value = fixed(m),
          income = incomeByMonth.get(m.mes),
          analysis = byMonth.get(m.mes),
          spent = analysis?.itens?.some((i) => known(i.pessoal_centavos)) ? analysis.total_centavos : null;
        const partial = !allPartial && partialMonth(analysis);
        const available = known(income) && known(spent) ? income - spent : null;
        return `<tr${m.mes === selectedMonth ? ' class="selected-month" aria-current="true"' : ''}><th scope="row">${esc(monthName(m.mes))}${m.mes === selectedMonth ? ' <span class="tag green">Selecionado</span>' : ''}</th><td class="numeric money">${amount(value.total)}${value.partial ? ' <span class="tag amber">Parcial</span>' : ''}</td><td class="numeric money">${amount(spent)}${partial ? ' <span class="tag amber">Parcial</span>' : ''}</td><td class="numeric money">${amount(income)}</td><td class="numeric money">${amount(available)}${known(available) && partial ? ' <span class="tag amber">Parcial</span>' : ''}</td></tr>`;
      })
      .join('');

    const calendar = [];
    for (const a of analyses.filter((x) => x.mes === selectedMonth))
      for (const i of a.itens || [])
        calendar.push({
          date: i.vencimento || i.data,
          label: i.descricao,
          status: i.situacao === 'lancado' ? 'Realizado' : 'Previsto',
          value: i.pessoal_centavos,
          kind: 'expense',
        });
    for (const { tipo, dados: d } of records) {
      if (!['renda', 'aporte'].includes(tipo) || d.anulado || d.data.slice(0, 7) !== selectedMonth) continue;
      calendar.push({
        date: d.data,
        label: d.descricao || tipo,
        status: tipo === 'renda' ? 'Renda recebida' : 'Aporte realizado',
        value: d.valor_centavos,
      });
    }
    for (const a of state.acertos?.registros || []) {
      const date = a.data_prevista;
      if (!date || date.slice(0, 7) !== selectedMonth || !(a.restante_centavos > 0) || a.anulado) continue;
      calendar.push({
        date,
        label: `${a.sentido === 'a_receber' ? 'A receber' : 'A pagar'} · ${a.pessoa} · ${a.descricao}`,
        status: 'Acerto previsto',
        value: a.restante_centavos,
        kind: 'settlement',
      });
    }
    calendar.sort(
      (a, b) => (a.date || '9999').localeCompare(b.date || '9999') || a.label.localeCompare(b.label, 'pt-BR'),
    );
    const calendarRows = calendar
      .map(
        (i) =>
          `<tr><td>${esc(dateLabel(i.date))}</td><td><strong>${esc(i.label)}</strong></td><td><span class="tag ${i.status !== 'Previsto' && i.status !== 'Acerto previsto' ? 'green' : 'amber'}">${i.status}</span></td><td class="numeric money">${amount(i.value)}</td></tr>`,
      )
      .join('');

    const comparisons = [];
    for (const actual of records) {
      if (
        actual.tipo !== 'cobranca' ||
        actual.dados?.anulado ||
        actual.dados.evidencia === 'pendente' ||
        (actual.dados.vencimento || actual.dados.data || '').slice(0, 7) !== selectedMonth
      )
        continue;
      const d = actual.dados,
        origin = d.previsao
          ? regs[d.previsao]
          : d.compromisso
            ? regs[d.compromisso]
            : d.compra
              ? regs[d.compra]
              : null;
      if (!origin || origin.dados.anulado) continue;
      let expected = null,
        link = '';
      if (d.previsao) {
        const od = origin.dados || {};
        expected = od.pessoal_centavos;
        link = od.descricao || d.previsao;
      } else if (d.compromisso) {
        const od = origin.dados || {},
          phase = (od.fases || []).filter((f) => f.desde <= (d.ocorrencia || d.data)).at(-1);
        expected = phase?.pessoal_centavos ?? od.pessoal_centavos;
        link = `${od.descricao || 'Compromisso'} · ${d.ocorrencia || d.vencimento || d.data}`;
      } else {
        const od = origin.dados || {},
          part = od.cronograma?.[Number(d.parcela) - 1];
        expected =
          part?.pessoal_centavos ??
          (od.pessoal_centavos === 0
            ? 0
            : known(od.pessoal_centavos) &&
                known(od.valor_centavos) &&
                od.pessoal_centavos === od.valor_centavos
              ? part?.valor_centavos
              : null);
        link = `${od.descricao || 'Compra'} · parcela ${d.parcela || '—'}`;
      }
      if (!known(expected)) continue;
      comparisons.push({ date: d.vencimento || d.data, link, expected, actual: d.pessoal_centavos });
    }
    comparisons.sort((a, b) => (a.date || '').localeCompare(b.date || ''));
    const comparisonRows = comparisons
      .map(
        (i) =>
          `<tr><td>${esc(dateLabel(i.date))}</td><th scope="row">${esc(i.link)}</th><td class="numeric money">${amount(i.expected)}</td><td class="numeric money">${amount(i.actual)}</td><td class="numeric money">${known(i.actual) ? amount(i.actual - i.expected) : '<span class="unknown">não informado</span>'}</td></tr>`,
      )
      .join('');

    const issues = [],
      generalIssues = [],
      baseWarnings = state.avisos_base || [],
      baseTexts = new Set(baseWarnings.map((a) => a.texto));
    const editable = (id) => (regs[id] && state.editaveis?.[regs[id].tipo] ? id : null);
    const addIssue = (list, key, text, id, entries = false, check = null) => {
      if (text && !list.some((i) => i.key === key)) list.push({ key, text, id, entries, check });
    };
    for (const p of state.pendencias || []) {
      if (p.mes && p.mes !== selectedMonth) continue;
      addIssue(
        p.mes ? issues : generalIssues,
        `p:${p.id || p.descricao || p.texto}`,
        p.descricao || p.texto || p.contexto || 'Pendência registrada',
        p.id_registro || p.registro_id || editable(p.registro),
        false,
        Number.isInteger(p.versao) ? { acao: 'resolver', id: p.id, versao: p.versao } : null,
      );
    }
    for (const a of baseWarnings) {
      if (regs[a.registro]?.tipo === 'pendencia') continue;
      addIssue(
        generalIssues,
        `b:${a.chave}`,
        a.titulo,
        editable(a.registro),
        false,
        a.impressao ? { acao: 'conferir', chave: a.chave, impressao: a.impressao } : null,
      );
    }
    for (const a of analyses.filter((x) => x.mes === selectedMonth)) {
      for (const aviso of a.avisos || [])
        if (!baseTexts.has(aviso)) addIssue(issues, `a:${selectedMonth}:${aviso}`, aviso);
      for (const i of a.fora_total || [])
        addIssue(
          issues,
          `u:${i.id_registro}:${i.data}`,
          `${i.descricao || 'Registro'}: ${i.motivo || 'valor pessoal desconhecido'}`,
          i.id_registro,
          true,
        );
      for (const i of a.itens || [])
        if (!i.categoria_id)
          addIssue(
            issues,
            `c:${i.id_registro}:${i.data}`,
            `${i.descricao || 'Registro'}: sem categoria`,
            i.id_registro,
            true,
          );
    }
    for (const aviso of reports.find((m) => m.mes === selectedMonth)?.avisos || [])
      if (!baseTexts.has(aviso)) addIssue(issues, `a:${selectedMonth}:${aviso}`, aviso);
    for (const p of state.posicoes || [])
      if (
        p.data?.slice(0, 7) === selectedMonth &&
        known(p.diferenca_fatura_centavos) &&
        p.diferenca_fatura_centavos !== 0
      )
        addIssue(
          issues,
          `d:${p.id}`,
          `Diferença entre fatura e documento: ${cents(p.diferenca_fatura_centavos)} (${dateLabel(p.data)})`,
          p.id_registro || p.registro_id || p.id,
        );

    const checks = [];
    const checkButton = (check, text, label) => {
      if (!check || !checkIssue) return '';
      checks.push({ ...check, texto: text });
      return `<button type="button" class="table-action" data-check-issue="${checks.length - 1}">${label}</button>`;
    };
    const issueRow = (i) =>
      `<li>${esc(i.text)} <span class="inline-actions">${i.id ? `<button type="button" class="table-action" data-open-record="${esc(i.id)}" ${i.entries ? 'data-open-entries' : ''}>Abrir registro</button>` : ''}${checkButton(i.check, i.text, i.check?.acao === 'resolver' ? 'Resolver' : 'Marcar como conferido')}</span></li>`;
    const closed = [
      ...(state.avisos_conferidos || []).map((a) => ({
        text: a.titulo,
        note: `Conferido em ${dateLabel(a.data)} · ${a.motivo}`,
        check: { acao: 'voltar', id: a.id, versao: a.versao },
        label: 'Voltar a avisar',
      })),
      ...(state.pendencias_resolvidas || []).map((p) => ({
        text: p.descricao,
        note: 'Pendência resolvida',
        check: { acao: 'reabrir', id: p.id, versao: p.versao },
        label: 'Reabrir',
      })),
    ];
    const closedIssues = closed.length
      ? `<details class="provenance"><summary>Conferidos e resolvidos (${closed.length})</summary><ul>${closed.map((i) => `<li>${esc(i.text)}<div class="sub-text">${esc(i.note)}</div>${checkButton(i.check, i.text, i.label)}</li>`).join('')}</ul></details>`
      : '';

    const previous = content.querySelector?.('[data-tracking-view][aria-pressed=true]')?.dataset.trackingView;
    content.innerHTML = `<section class="panel panel-pad" aria-labelledby="page-title">
      <nav class="control-group tracking-nav" aria-label="Seções de acompanhamento"><button type="button" class="button" data-tracking-view="fixos" aria-pressed="true">Custo fixo</button><button type="button" class="button" data-tracking-view="calendario" aria-pressed="false">Calendário</button><button type="button" class="button" data-tracking-view="vinculos" aria-pressed="false">Previsto e realizado</button><button type="button" class="button" data-tracking-view="pendencias" aria-pressed="false">Pendências</button></nav>
      <section id="acompanhamento-fixos" class="horizon-section" data-tracking-panel="fixos"><h2>Evolução do custo fixo pessoal · ${esc(monthName(selectedMonth))} em destaque</h2><p class="muted">Custo fixo usa equivalentes mensais de compromissos e compras recorrentes, sem aulas. Disponível = renda recebida menos o total pessoal conhecido na análise do mês (lançado e previsto). Valores parciais podem mudar com a conferência. Acertos e aportes ficam fora.</p>${allPartial ? '<p class="notice">Todos os meses têm valores parciais. Veja os motivos em Pendências.</p>' : ''}
        <div class="table-wrap"><table><thead><tr><th>Mês</th><th class="numeric">Custo fixo equivalente</th><th class="numeric">Total pessoal conhecido</th><th class="numeric">Renda recebida</th><th class="numeric">Disponível após compromissos</th></tr></thead><tbody>${reportsTable || '<tr><td colspan="5" class="empty">Sem meses disponíveis.</td></tr>'}</tbody></table></div>
      </section>
      <section id="acompanhamento-calendario" class="horizon-section" data-tracking-panel="calendario" hidden><h2>Calendário financeiro · ${esc(monthName(selectedMonth))}</h2><p class="muted">O calendário inclui renda, aportes e despesas. Cartões usam a data de vencimento. Acertos previstos aparecem como eventos próprios e não somam em despesas ou renda.</p>
        <div class="table-wrap"><table><thead><tr><th>Data</th><th>Evento</th><th>Situação</th><th class="numeric">Valor pessoal / restante</th></tr></thead><tbody>${calendarRows || '<tr><td colspan="4" class="empty">Nenhum evento no período consultado.</td></tr>'}</tbody></table></div>
      </section>
      <section id="acompanhamento-vinculos" class="horizon-section" data-tracking-panel="vinculos" hidden><h2>Previsão do vínculo e realizado · ${esc(monthName(selectedMonth))}</h2><p class="muted">Só entram cobranças realizadas com vínculo explícito à previsão, ao compromisso ou à parcela de origem. A comparação usa o cronograma atual e exclui cobranças com evidência pendente.</p>
        <div class="table-wrap"><table><thead><tr><th>Data realizada</th><th>Vínculo</th><th class="numeric">Previsto no vínculo</th><th class="numeric">Realizado</th><th class="numeric">Diferença</th></tr></thead><tbody>${comparisonRows || '<tr><td colspan="5" class="empty">Nenhuma cobrança realizada com vínculo comparável.</td></tr>'}</tbody></table></div>
      </section>
      <section id="acompanhamento-pendencias" class="horizon-section" data-tracking-panel="pendencias" hidden><h2>Pendências de ${esc(monthName(selectedMonth))}</h2>${issues.length ? `<ul>${issues.map(issueRow).join('')}</ul>` : '<p class="empty">Nenhuma pendência do mês.</p>'}<h3>Avisos gerais da base${generalIssues.length ? ` (${generalIssues.length})` : ''}</h3>${generalIssues.length ? `<ul>${generalIssues.map(issueRow).join('')}</ul>` : '<p class="empty">Nenhum aviso geral.</p>'}${closedIssues}</section>
    </section>`;
    content.querySelectorAll('[data-tracking-view]').forEach((button) =>
      button.addEventListener('click', () => {
        content
          .querySelectorAll('[data-tracking-view]')
          .forEach((item) => item.setAttribute('aria-pressed', String(item === button)));
        content.querySelectorAll('[data-tracking-panel]').forEach((panel) => {
          panel.hidden = panel.dataset.trackingPanel !== button.dataset.trackingView;
        });
      }),
    );
    if (previous) content.querySelector(`[data-tracking-view="${previous}"]`)?.click();
    content
      .querySelectorAll('[data-check-issue]')
      .forEach((button) =>
        button.addEventListener('click', () => checkIssue(checks[Number(button.dataset.checkIssue)])),
      );
    content.querySelectorAll('[data-open-record]').forEach((button) =>
      button.addEventListener('click', () => {
        if (button.hasAttribute('data-open-entries')) openEntries?.(button.dataset.openRecord);
        else openEdit?.(button.dataset.openRecord);
      }),
    );
  }
  return { render };
})();
