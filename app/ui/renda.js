window.FinancasRenda = function ({
  state,
  content,
  monthInput,
  cents,
  esc,
  dateLabel,
  openFinancialForm,
  wireEdits,
}) {
  const knownFinancialValue = (value) =>
    Number.isSafeInteger(value) ? cents(value) : '<span class="unknown">não conhecido</span>';

  const renda = state.renda || {},
    dest = state.destinacao || {},
    records = (renda.registros || []).filter((r) => !r.anulado),
    metas = (dest.metas || []).filter((m) => m.mes === monthInput.value && !m.anulado),
    aportes = (dest.aportes || []).filter((a) => !a.anulado);
  const investments = metas.filter((m) => m.natureza === 'investimento');
  const incomeTotal = records.length ? cents(renda.total_centavos) : 'Sem renda registrada';
  const incomeMetaDifference =
    records.length && metas.length && Number.isSafeInteger(dest.diferenca_renda_metas_centavos)
      ? `<div class="summary-tile"><span>RENDA RECEBIDA − METAS PLANEJADAS</span><b>${cents(dest.diferenca_renda_metas_centavos)}</b></div>`
      : '';
  const metaRows = metas
    .map(
      (m) =>
        `<tr><th scope="row"><div class="primary-text">${esc(m.descricao)}</div>${m.natureza === 'prioridade' ? `<div class="sub-text">${esc(m.categoria_nome || 'Sem categoria')}</div>` : '<div class="sub-text">Meta de investimento</div>'}</th><td class="numeric money">${cents(m.valor_centavos)}</td><td class="numeric money">${m.categoria_id ? knownFinancialValue(m.lancado_centavos) : '—'}</td><td class="numeric money">${m.categoria_id ? knownFinancialValue(m.previsto_centavos) : '—'}</td><td><button type="button" class="table-action" data-edit="${esc(m.id)}" aria-label="Editar meta: ${esc(m.descricao)}">Editar</button></td></tr>`,
    )
    .join('');
  const investment = investments[0],
    aportTotal = cents(dest.total_aportes_centavos ?? 0),
    investmentGoal = Number.isSafeInteger(dest.meta_investimento_centavos)
      ? cents(dest.meta_investimento_centavos)
      : 'Sem meta definida',
    investmentRemaining = Number.isSafeInteger(dest.meta_investimento_centavos)
      ? cents(Math.max(0, dest.meta_investimento_centavos - (dest.total_aportes_centavos ?? 0)))
      : '—';
  content.innerHTML = `<p class="muted income-intro">Renda recebida, metas e aportes ficam separados. Acertos com outras pessoas não são renda.</p>
      <div class="settlement-summary income-summary"><div class="summary-tile"><span>RENDA LÍQUIDA RECEBIDA</span><b>${incomeTotal}</b></div><div class="summary-tile"><span>METAS PLANEJADAS</span><b>${metas.length ? cents(dest.total_metas_centavos) : 'Nenhuma meta planejada'}</b></div>${incomeMetaDifference}<div class="summary-tile"><span>META DE INVESTIMENTO</span><b>${investmentGoal}</b></div><div class="summary-tile"><span>APORTES REALIZADOS</span><b>${aportTotal}</b></div><div class="summary-tile"><span>FALTA PARA A META</span><b>${investmentRemaining}</b></div></div>
      <p class="muted">A diferença entre renda e metas não desconta despesas.</p>
      <section><div class="section-head"><div><h2>Renda líquida recebida</h2><p>Registre o valor recebido e sua fonte.</p></div></div>
        ${records.length ? `<div class="panel table-wrap"><table aria-label="Renda líquida recebida"><thead><tr><th>Fonte</th><th>Data</th><th class="numeric">Valor</th><th></th></tr></thead><tbody>${records.map((r) => `<tr><th scope="row">${esc(r.descricao)}</th><td>${esc(dateLabel(r.data))}</td><td class="numeric money">${cents(r.valor_centavos)}</td><td><button type="button" class="table-action" data-edit="${esc(r.id)}" aria-label="Editar renda: ${esc(r.descricao)}">Editar</button></td></tr>`).join('')}</tbody></table></div>` : '<div class="panel empty">Sem renda registrada</div>'}
      </section>
      <section><div class="section-head income-plan-head"><div><h2>Plano mensal</h2><p>Gastos lançados e previsão conhecida consideram valores pessoais, em colunas separadas.</p></div><div class="inline-actions">${investment ? '' : '<button type="button" class="button" data-create-financial="meta-investimento">＋ Meta de investimento</button>'}<button type="button" class="button" data-create-financial="meta-prioridade">＋ Prioridade</button></div></div>
        ${metas.length ? `<div class="panel table-wrap"><table aria-label="Plano mensal"><thead><tr><th>Meta</th><th class="numeric">Planejado</th><th class="numeric">Líquido lançado</th><th class="numeric">Previsão conhecida</th><th></th></tr></thead><tbody>${metaRows}</tbody><tfoot><tr><th scope="row">Total das metas</th><td class="numeric money">${cents(dest.total_metas_centavos)}</td><td></td><td></td><td></td></tr></tfoot></table></div>` : '<div class="panel empty">Nenhuma meta planejada para este mês.</div>'}
      </section>
      <section><div class="section-head"><div><h2>Aportes realizados</h2><p>Registre aportes na data em que ocorreram.</p></div><button type="button" class="button" data-create-financial="aporte">＋ Registrar aporte</button></div>
        ${aportes.length ? `<div class="panel table-wrap"><table aria-label="Aportes realizados"><thead><tr><th>Destino</th><th>Data</th><th class="numeric">Valor</th><th></th></tr></thead><tbody>${aportes.map((a) => `<tr><th scope="row">${esc(a.descricao)}</th><td>${esc(dateLabel(a.data))}</td><td class="numeric money">${cents(a.valor_centavos)}</td><td><button type="button" class="table-action" data-edit="${esc(a.id)}" aria-label="Editar aporte: ${esc(a.descricao)}">Editar</button></td></tr>`).join('')}</tbody></table></div>` : '<div class="panel empty">Nenhum aporte registrado neste mês.</div>'}
      </section>`;
  content
    .querySelectorAll('[data-create-financial]')
    .forEach((b) => b.addEventListener('click', () => openFinancialForm(b.dataset.createFinancial)));
  wireEdits();
};
