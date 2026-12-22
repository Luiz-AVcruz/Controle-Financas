/* Cenários de planejamento: toda simulação é local e não grava despesas. */
window.FinancasPlanejamento = (() => {
  let ctx,
    cenarios = [],
    cenario = null,
    referencia = null,
    resultado = null,
    ativo = false,
    ocupado = false;
  let versao = 0,
    versaoSimulacao = 0,
    mesAberto = '',
    comparar = false,
    todos = false,
    medida = 'pessoal',
    simulando = false;
  const hojeMes = () => ctx.localToday().slice(0, 7);
  const vazio = () => {
    const saldo = ctx.state?.saldo_base?.parametros;
    return saldo?.mes >= hojeMes()
      ? { nome: 'Novo cenário', inicio: saldo.mes, alteracoes: [], adicoes: [], saldo: { ...saldo } }
      : { nome: 'Novo cenário', inicio: hojeMes(), alteracoes: [], adicoes: [] };
  };
  const copiar = (value) => JSON.parse(JSON.stringify(value));
  const serializar = (value) => JSON.stringify(value);
  const dirty = () => serializar(cenario) !== (referencia || serializar(vazio()));
  const ocupadoAgora = () => ocupado || simulando;
  const mesNome = (mes) =>
    new Intl.DateTimeFormat('pt-BR', { month: 'long', year: 'numeric', timeZone: 'UTC' }).format(
      new Date(`${mes}-15T12:00:00Z`),
    );
  const esc = (value) => ctx.esc(value);
  const err = (value) => (typeof value === 'string' ? value : value?.message || JSON.stringify(value));

  function snapshot(value, persisted = false) {
    const saved = copiar(value);
    cenario = copiar(saved);
    if (persisted && cenario.inicio < hojeMes()) cenario.inicio = hojeMes();
    cenario.alteracoes ||= [];
    cenario.adicoes ||= [];
    referencia = persisted ? serializar(cenario) : null;
    resultado = null;
    mesAberto = '';
    comparar = false;
    todos = false;
  }
  function currentValid(next) {
    return !!next && /^\d{4}-(0[1-9]|1[0-2])$/.test(next.inicio || '') && next.inicio >= hojeMes();
  }
  const calculos = window.FinancasPlanejamentoCalculos;
  const medidaOptions = () => calculos.medidas;
  const measure = (value, key) => calculos.measure(value, key);
  const editable = (item) => calculos.editable(item);
  const changedFor = (item, scope) => calculos.changedFor(item, scope);
  const apresentacao = window.FinancasPlanejamentoApresentacao;

  function draw(error = '') {
    if (!ativo || !ctx?.content) return;
    const months = resultado?.meses || [];
    const month = months.find((m) => m.mes === mesAberto) || months[0];
    if (month) mesAberto = month.mes;
    const disabled = ocupadoAgora() ? 'disabled' : '';
    calculos.configure({ ctx, medida, cenario });
    apresentacao.configure({ ctx, resultado, cenario, medida, comparar, todos });
    const metricOptions = Object.entries(medidaOptions())
      .map(([key, label]) => `<option value="${key}" ${key === medida ? 'selected' : ''}>${label}</option>`)
      .join('');
    const comparisonOpen = ctx.content.querySelector('.plan-compare')?.open;
    ctx.content.innerHTML = `<section class="plan-page">
      ${error ? `<p class="plan-error" role="alert">${esc(error)} ${month ? '' : `<span class="inline-actions"><button type="button" class="table-action" data-plan-retry>Tentar de novo</button>${cenario ? '<button type="button" class="table-action" data-plan-scenarios>Abrir cenários</button>' : ''}</span>`}</p>` : ''}
      ${
        month
          ? `<header class="plan-bar">
        <label class="field"><span>Valores</span><select data-plan-measure ${disabled}>${metricOptions}</select></label>
        <div class="plan-actions">
          <button type="button" class="button quiet" data-plan-scenarios ${disabled}>Cenários</button>
          <button type="button" class="button quiet" data-plan-comparison aria-pressed="${comparar}" ${disabled}>Comparar mudanças</button>
          <button type="button" class="button" data-plan-manage ${disabled}>Alterar previsões</button>
          ${lessonRates().length ? `<button type="button" class="button" data-plan-lessons ${disabled}>Simular aulas</button>` : ''}
          <button type="button" class="button primary" data-plan-add ${disabled}>Simular gasto</button>
        </div>
      </header>
      <h1 class="plan-title">Simulação</h1><p class="muted plan-scenario-status">${cenario.id ? esc(cenario.nome) : 'Cenário atual'}${dirty() ? ' · mudanças por salvar' : ' · sem mudanças'}</p>
      ${apresentacao.renderBalance(resultado.saldo_projetado, cenario.saldo, ctx, disabled, false, ctx.state?.saldo_base?.avisos || [])}${apresentacao.renderForecast(month, months, disabled)}${apresentacao.renderDetails(month)}
      `
          : !error
            ? '<div class="loading" role="status">Calculando gastos…</div>'
            : ''
      }
      <dialog class="dialog plan-dialog" data-plan-dialog aria-labelledby="plan-dialog-title">
      <form data-plan-form><div class="dialog-head"><h2 id="plan-dialog-title"></h2><button type="button" class="icon-button" data-plan-close aria-label="Fechar">×</button></div>
      <div class="form-fields" data-plan-fields></div><p class="plan-error" data-plan-error role="alert" hidden></p>
      <div class="dialog-actions" data-plan-dialog-actions><button type="button" class="button quiet" data-plan-close>Cancelar</button><button type="submit" class="button primary" data-plan-submit>Salvar</button></div></form></dialog>
    </section>`;
    window.FinancasGraficoMensal.apply(ctx.content);
    if (comparisonOpen && comparar) ctx.content.querySelector('.plan-compare')?.setAttribute('open', '');
    wire();
    if (error && !month)
      ctx.content
        .querySelector(cenario ? '[data-plan-scenarios]' : '[data-plan-retry]')
        ?.focus({ preventScroll: true });
  }

  function changedItem(key) {
    return (resultado?.meses || []).flatMap((m) => m.itens).find((i) => i.chave === key);
  }

  function wire() {
    const root = ctx.content;
    const bind = (selector, handler) => root.querySelector(selector)?.addEventListener('click', handler);
    bind('[data-plan-retry]', listAndDraw);
    bind('[data-plan-scenarios]', openScenarios);
    bind('[data-plan-lessons]', openLessons);
    bind('[data-plan-add]', () => openAddition());
    bind('[data-plan-balance]', openBalance);
    bind('[data-plan-manage]', () => openManage());
    bind('[data-plan-comparison]', () => {
      comparar = !comparar;
      draw();
      root.querySelector('[data-plan-comparison]').focus();
    });
    bind('[data-plan-all]', () => {
      todos = !todos;
      draw();
      root.querySelector('[data-plan-all]')?.focus();
    });
    root.querySelector('[data-plan-measure]')?.addEventListener('change', (e) => {
      medida = e.target.value;
      draw();
      root.querySelector('[data-plan-measure]').focus();
    });
    apresentacao.wireBalanceChart(root);
    root.querySelectorAll('.monthly-chart-month[data-month]').forEach(
      (button) =>
        (button.onclick = () => {
          mesAberto = button.dataset.month;
          todos = false;
          draw();
          root.querySelector(`.monthly-chart-month[data-month="${mesAberto}"]`).focus();
        }),
    );
    root
      .querySelectorAll('[data-plan-close]')
      .forEach((button) => (button.onclick = () => root.querySelector('[data-plan-dialog]').close()));
    root.querySelector('[data-plan-form]').onsubmit = submitDialog;
  }

  function wireUndo(root) {
    root
      .querySelectorAll('[data-plan-remove-add]')
      .forEach(
        (button) => (button.onclick = () => removeAt('adicoes', Number(button.dataset.planRemoveAdd))),
      );
    root
      .querySelectorAll('[data-plan-remove-rule]')
      .forEach(
        (button) => (button.onclick = () => removeAt('alteracoes', Number(button.dataset.planRemoveRule))),
      );
  }

  async function listAndDraw() {
    const request = ++versao;
    ctx.content.innerHTML = '<div class="loading"><span class="spinner"></span>Carregando cenários…</div>';
    try {
      const data = await ctx.invoke('planejamento', { pedido: { acao: 'listar' } });
      if (request !== versao || !ativo) return;
      cenarios = Array.isArray(data?.cenarios) ? data.cenarios : [];
      if (!cenario) snapshot(vazio());
      else if (cenario.id) {
        const latest = cenarios.find((s) => s.id === cenario.id);
        if (latest && !dirty()) snapshot(latest, true);
      }
      await simulate();
    } catch (e) {
      if (request === versao && ativo) draw(`Falha ao carregar cenários: ${err(e)}`);
    }
  }
  async function simulate(next = cenario, editor = null, month = mesAberto) {
    if (!ativo || !next || !currentValid(next)) return false;
    const request = ++versaoSimulacao;
    simulando = true;
    if (!editor) draw();
    try {
      const value = await ctx.invoke('planejamento', { pedido: { acao: 'simular', cenario: copiar(next) } });
      if (request !== versaoSimulacao || !ativo) return false;
      cenario = next;
      resultado = value;
      simulando = false;
      mesAberto = month;
      draw();
      return true;
    } catch (e) {
      if (request !== versaoSimulacao || !ativo) return false;
      simulando = false;
      if (editor) throw e;
      draw(`Falha ao simular: ${err(e)}`);
      return false;
    }
  }
  async function save(nome, dialog) {
    const request = versao;
    const saved = await ctx.invoke('planejamento', {
      pedido: { acao: 'salvar', cenario: { ...copiar(cenario), nome } },
    });
    if (request !== versao || !ativo) return;
    const value = saved.cenario || saved;
    cenarios = [value, ...cenarios.filter((s) => s.id !== value.id)];
    cenario = copiar(value);
    referencia = serializar(cenario);
    ocupado = false;
    dialog.close();
    draw();
    ctx.content.querySelector('[data-plan-scenarios]')?.focus();
  }
  async function loadScenario(id) {
    if (!id || ocupadoAgora()) return;
    if (dirty() && !confirm('Descartar o rascunho atual e carregar o cenário escolhido?')) return;
    const found = cenarios.find((s) => String(s.id) === id);
    if (!found) return;
    snapshot(found, true);
    await simulate();
  }
  async function removeScenario() {
    if (!cenario?.id || ocupadoAgora() || !confirm(`Excluir o cenário “${cenario.nome}”?`)) return;
    const request = versao,
      id = cenario.id;
    ocupado = true;
    draw();
    try {
      await ctx.invoke('planejamento', { pedido: { acao: 'excluir', id } });
      ocupado = false;
      if (request !== versao || !ativo) return;
      cenarios = cenarios.filter((s) => s.id !== id);
      snapshot(vazio());
      await simulate();
    } catch (e) {
      ocupado = false;
      if (request === versao && ativo) draw(`Falha ao excluir o cenário: ${err(e)}`);
    }
  }
  function removeAt(key, index) {
    if (ocupadoAgora() || !cenario[key][index]) return;
    simulate({ ...cenario, [key]: cenario[key].filter((_, i) => i !== index) }).then((applied) => {
      if (applied) ctx.content.querySelector('.plan-month-detail')?.focus({ preventScroll: true });
    });
  }
  const field = (label, name, value = '', type = 'text', attrs = '') =>
    `<label class="field"><span>${label}</span><input name="${name}" type="${type}" value="${esc(value)}" ${attrs}></label>`;

  function showDialog(mode, title, html, button = 'Ver impacto') {
    const dialog = ctx.content.querySelector('[data-plan-dialog]');
    dialog.dataset.mode = mode;
    dialog.querySelector('#plan-dialog-title').textContent = title;
    dialog.querySelector('[data-plan-fields]').innerHTML = html;
    dialog.querySelector('[data-plan-submit]').textContent = button;
    dialog.querySelector('[data-plan-dialog-actions]').hidden = ['scenarios', 'manage'].includes(mode);
    dialog.querySelector('[data-plan-error]').hidden = true;
    if (!dialog.open) dialog.showModal();
    return dialog;
  }

  function openScenarios() {
    const options = cenarios
      .map(
        (s) =>
          `<option value="${esc(s.id)}" ${s.id === cenario.id ? 'selected' : ''}>${esc(s.nome)}</option>`,
      )
      .join('');
    const dialog = showDialog(
      'scenarios',
      'Cenários',
      `
      ${cenarios.length ? `<label class="field"><span>Abrir cenário salvo</span><select data-plan-select><option value="">Escolha um cenário</option>${options}</select></label>` : '<p class="muted">Nenhum cenário salvo.</p>'}
      ${field('Início da projeção', 'inicio', cenario.inicio, 'month', `min="${hojeMes()}"`)}
      <div class="plan-settings-fields span-2">
        ${dirty() ? `<button type="button" class="button primary" data-plan-save>Salvar cenário</button>` : ''}
        ${cenario.id || dirty() ? `<button type="button" class="button" data-plan-new>Nova simulação</button>` : ''}
        ${cenario.id ? `<button type="button" class="button quiet" data-plan-delete>Excluir cenário</button>` : ''}
      </div>
      `,
    );
    dialog.querySelector('[data-plan-save]')?.addEventListener('click', openSave);
    dialog.querySelector('[data-plan-new]')?.addEventListener('click', () => {
      if (ocupadoAgora() || (dirty() && !confirm('Descartar as mudanças desta simulação?'))) return;
      snapshot(vazio());
      simulate();
    });
    dialog.querySelector('[data-plan-delete]')?.addEventListener('click', removeScenario);
    const select = dialog.querySelector('[data-plan-select]');
    if (select)
      select.onchange = () => {
        const id = select.value;
        select.value = cenario.id || '';
        loadScenario(id);
      };
    const start = dialog.querySelector('[name="inicio"]');
    start.onchange = () => {
      if (!start.value || !start.checkValidity()) {
        start.reportValidity();
        start.value = cenario.inicio;
        return;
      }
      simulate({ ...cenario, inicio: start.value }, null, start.value);
    };
  }

  function openManage(selected = mesAberto) {
    const month = resultado.meses.find((m) => m.mes === selected);
    const options = resultado.meses
      .map((m) => `<option value="${m.mes}" ${m === month ? 'selected' : ''}>${esc(mesNome(m.mes))}</option>`)
      .join('');
    const rows = month.itens.filter(editable);
    const dialog = showDialog(
      'manage',
      'Alterar previsões',
      `
      <label class="field span-2"><span>Mês da previsão</span><select name="mes">${options}</select></label>
      <div class="span-2">${
        rows.length
          ? `<ul class="plan-list">${rows
              .map(
                (item) => `<li class="plan-driver-row">
        <div class="plan-entry-name"><strong>${esc(item.descricao)}</strong><small>${esc(ctx.dateLabel(item.data))}</small></div>
        <span class="money">${item.simulado ? measure(item.simulado, 'pessoal') : 'Retirado'}</span>
        <button type="button" class="table-action" data-plan-edit="${esc(item.chave)}" aria-label="Alterar ${esc(item.descricao)}">Alterar</button></li>`,
              )
              .join('')}</ul>`
          : '<p class="muted">Nenhuma previsão editável neste mês.</p>'
      }</div>
      <div class="span-2">${apresentacao.draftItems()}${apresentacao.semEfeito()}</div>`,
    );
    const select = dialog.querySelector('[name="mes"]');
    select.onchange = () => openManage(select.value);
    select.focus();
    dialog
      .querySelectorAll('[data-plan-edit]')
      .forEach((button) => (button.onclick = () => openEdit(button.dataset.planEdit)));
    dialog
      .querySelectorAll('[data-plan-edit-add]')
      .forEach((button) => (button.onclick = () => openAddition(Number(button.dataset.planEditAdd))));
    wireUndo(dialog);
  }

  function openSave() {
    const dialog = showDialog(
      'save',
      'Salvar cenário',
      field('Nome do cenário', 'nome', cenario.id ? cenario.nome : '', 'text', 'required maxlength="100"'),
      'Salvar',
    );
    dialog.querySelector('[name="nome"]').focus();
  }

  function openBalance() {
    if (ocupadoAgora()) return;
    const saldo = cenario.saldo;
    const dialog = showDialog(
      'balance',
      'Saldo do cenário',
      field('Mês inicial', 'inicio', resultado.meses[0].mes, 'month', `required min="${hojeMes()}"`) +
        field(
          'Saldo disponível no 1º dia (R$)',
          'saldo',
          saldo?.mes === resultado.meses[0].mes ? ctx.inputMoney(saldo.inicial_centavos) : '',
          'text',
          'required inputmode="decimal"',
        ) +
        field(
          'Renda líquida mensal estimada (R$)',
          'renda',
          saldo ? ctx.inputMoney(saldo.renda_mensal_centavos) : '',
          'text',
          'required inputmode="decimal"',
        ) +
        '<p class="muted span-2">Informe quanto espera ter no primeiro dia do mês, contando os acertos já recebidos até hoje. Os que forem quitados depois entram sozinhos. Mudar só a renda mantém a data do saldo. Informe renda 0 se estiver sem renda. Aportes ficam de fora.</p>',
      'Calcular saldo',
    );
    const form = dialog.querySelector('form');
    form.elements.inicio.onchange = () => {
      form.elements.saldo.value =
        saldo?.mes === form.elements.inicio.value ? ctx.inputMoney(saldo.inicial_centavos) : '';
    };
  }

  function openEdit(key) {
    const item = changedItem(key);
    if (ocupadoAgora() || !item || !editable(item)) return;
    const series = changedFor(item, 'serie'),
      single = changedFor(item, 'item');
    const rule = single || (series?.chave === key ? series : null);
    const repeats =
      !!series ||
      ctx.state?.registros?.[item.origem]?.tipo === 'compromisso' ||
      resultado.meses.some((m) => m.itens.some((row) => row.origem === item.origem && row.chave !== key));
    const dialog = showDialog(
      'edit',
      `Alterar ${item.descricao}`,
      `
      <label class="field"><span>O que você quer testar?</span><select name="acao"><option value="alterar">Mudar o valor</option><option value="remover">Tirar da simulação</option></select></label>
      <label class="field" ${repeats ? '' : 'hidden'}><span>Onde aplicar?</span><select name="escopo"><option value="item">Só esta cobrança</option><option value="serie">A partir desta cobrança</option></select></label>
      ${field('Quanto você paga (R$)', 'pessoal', ctx.inputMoney(rule?.pessoal), 'text', 'inputmode="decimal" placeholder="Manter valor atual"')}
      ${field('Novo valor total (R$)', 'integral', ctx.inputMoney(rule?.integral), 'text', 'inputmode="decimal" placeholder="Manter valor atual"')}`,
    );
    dialog.dataset.key = key;
    const form = dialog.querySelector('form');
    const { acao, escopo, pessoal, integral } = form.elements;
    acao.value = rule?.acao || 'alterar';
    escopo.value = rule?.escopo || 'item';
    acao.onchange = () => {
      pessoal.closest('.field').hidden = integral.closest('.field').hidden = acao.value === 'remover';
    };
    acao.onchange();
    acao.focus();
  }
  function lessonRates() {
    const rates = [];
    for (const p of ctx.state?.aulas?.professores || []) {
      if (p.plano_edicao?.modo !== 'pontual_manual') continue;
      const d = ctx.state.registros[p.id].dados;
      if (d.valor_aula_centavos > 0)
        rates.push({
          professor: p.id,
          nome: p.professor,
          pacote: false,
          unitario: d.valor_aula_centavos,
          creditos: 1,
        });
      if (d.valor_pacote_centavos > 0 && d.total_aulas > 0)
        rates.push({
          professor: p.id,
          nome: p.professor,
          pacote: true,
          unitario: d.valor_pacote_centavos,
          creditos: d.total_aulas,
        });
    }
    return rates;
  }

  function openLessons() {
    const rates = lessonRates();
    const months = resultado.meses;
    const saldo = resultado.saldo_projetado;
    const matches = (a, rate) => a.aula?.professor === rate.professor && a.aula.pacote === rate.pacote;
    const previous = months.map((m) =>
      rates.map((rate) => cenario.adicoes.find((a) => a.data.slice(0, 7) === m.mes && matches(a, rate))),
    );
    const changedPrice = previous.some((row) =>
      row.some((a, j) => a && a.aula.unitario !== rates[j].unitario),
    );
    const heading = (r) => r.nome + (r.pacote ? ' · pacote de ' + r.creditos : ' · avulsa');
    const dialog = showDialog(
      'lessons',
      'Simular aulas',
      `
      <div class="span-2">
        <p>Informe quantas avulsas ou pacotes pagaria por mês. Cada pacote inclui o bônus e é pago de uma vez.</p>
        ${changedPrice ? '<p class="plan-error">Os preços mudaram. Ao aplicar, as aulas deste período serão recalculadas pelos preços atuais.</p>' : ''}
        <p class="muted">${saldo ? 'O saldo considera gastos integrais e acertos liquidados.' : 'Para ver quanto sobra, use Informar saldo e renda no Planejamento.'} A simulação não altera os créditos reais.</p>
        <div class="inline-actions"><button type="button" class="table-action" data-lessons-copy>Repetir primeiro mês nos demais</button>
        <button type="button" class="table-action" data-lessons-clear>Zerar quantidades</button></div>
      </div>
      <div class="span-2 table-wrap plan-lessons"><table>
      <thead><tr><th scope="col">Mês</th>${rates.map((r) => `<th scope="col">${esc(r.nome)}<br>${r.pacote ? 'Pacote de ' + r.creditos : 'Avulsa'}<br>${ctx.cents(r.unitario)}</th>`).join('')}
      <th class="numeric" scope="col">Custo das aulas</th><th class="numeric" scope="col">Gasto total</th><th class="numeric" scope="col">Saldo final</th></tr></thead>
      <tbody>${months
        .map(
          (m, i) => `<tr><th scope="row">${esc(mesNome(m.mes).replace(' de ', ' '))}</th>
      ${rates.map((r, j) => `<td><input type="number" min="0" step="1" max="${Math.floor(Number.MAX_SAFE_INTEGER / r.unitario)}" placeholder="0" value="${previous[i][j]?.aula.quantidade || ''}" aria-label="${esc(heading(r) + ' em ' + mesNome(m.mes))}"></td>`).join('')}
      <td class="numeric money"></td><td class="numeric money"></td><td class="numeric money"></td></tr>`,
        )
        .join('')}</tbody></table></div>
      <div class="span-2" role="status" data-lessons-summary></div>`,
      'Aplicar à simulação',
    );
    const table = dialog.querySelector('table');
    const rows = [...table.tBodies[0].rows];
    function update() {
      const quantities = rows.map((row) =>
        [...row.querySelectorAll('input')].map((input) => Number(input.value)),
      );
      const preview = calculos.lessonPlan(months, saldo, rates, previous, quantities);
      rows.forEach((row, i) => {
        const { cost, total, balance } = preview[i];
        const cells = row.cells;
        cells[rates.length + 1].textContent = ctx.cents(cost);
        cells[rates.length + 2].textContent = ctx.cents(total);
        const last = cells[rates.length + 3];
        last.textContent = saldo ? ctx.cents(balance) : '—';
        last.classList.toggle('amount-negative', balance < 0);
      });
      const credits = preview.reduce((sum, m) => sum + m.credits, 0);
      dialog.querySelector('[data-lessons-summary]').textContent =
        `${credits} aulas em 12 meses · ${ctx.cents(preview.reduce((sum, m) => sum + m.cost, 0))} em aulas`;
      return preview;
    }
    table.oninput = update;
    dialog.querySelector('[data-lessons-clear]').onclick = () => {
      table.querySelectorAll('input').forEach((input) => (input.value = ''));
      update();
    };
    dialog.querySelector('[data-lessons-copy]').onclick = () => {
      const first = rows[0].querySelectorAll('input');
      rows
        .slice(1)
        .forEach((row) =>
          row.querySelectorAll('input').forEach((input, j) => (input.value = first[j].value)),
        );
      update();
    };
    dialog.lessonAdditions = () => {
      const replaced = new Set(previous.flat());
      return [...cenario.adicoes.filter((a) => !replaced.has(a)), ...update().flatMap((m) => m.items)];
    };
    update();
    table.querySelector('input').focus();
  }

  function openAddition(index = null) {
    if (ocupadoAgora()) return;
    const existing = index === null ? null : cenario.adicoes[index];
    if (
      existing?.aula &&
      resultado.meses.some((m) => m.mes === existing.data.slice(0, 7)) &&
      lessonRates().some((r) => r.professor === existing.aula.professor && r.pacote === existing.aula.pacote)
    )
      return openLessons();
    const firstDay = `${cenario.inicio}-01`;
    const date = mesAberto === hojeMes() ? ctx.localToday() : `${mesAberto || cenario.inicio}-01`;
    const dialog = showDialog(
      'add',
      existing ? 'Editar gasto simulado' : 'Simular gasto',
      field(
        'Nome do gasto',
        'descricao',
        existing?.descricao || '',
        'text',
        'required maxlength="120" placeholder="Ex.: academia"',
      ) +
        `<label class="field"><span>Tipo</span><select name="tipo"><option value="pontual" ${existing?.tipo === 'pontual' ? 'selected' : ''}>Gasto único</option><option value="fatura" ${existing?.tipo === 'fatura' ? 'selected' : ''}>Gasto na fatura do cartão</option><option value="assinatura" ${existing?.tipo === 'assinatura' ? 'selected' : ''}>Assinatura</option><option value="parcelado" ${existing?.tipo === 'parcelado' ? 'selected' : ''}>Compra parcelada</option></select></label>` +
        field(
          'Valor (R$)',
          'integral',
          existing ? ctx.inputMoney(existing.integral) : '',
          'text',
          'required inputmode="decimal" placeholder="0,00"',
        ) +
        field(
          'Data do gasto',
          'data',
          existing?.data || date,
          'date',
          `required min="${existing?.data < firstDay ? existing.data : firstDay}"`,
        ) +
        `<label class="field plan-paid-all span-2"><span><input name="pago_tudo" type="checkbox" ${!existing || existing.pessoal === existing.integral ? 'checked' : ''}> Eu pago o valor todo</span></label>` +
        field(
          'Quanto você paga (R$)',
          'pessoal',
          existing ? ctx.inputMoney(existing.pessoal) : '',
          'text',
          'inputmode="decimal" placeholder="0,00"',
        ) +
        `<label class="field plan-extra-field" data-plan-interval><span>Repetir a cada quantos meses?</span><input name="intervalo" type="number" min="1" max="120" value="${existing?.intervalo || 1}"></label>` +
        field('Parar a partir de (opcional)', 'fim', existing?.fim || '', 'date') +
        field(
          'Número de parcelas',
          'parcelas',
          existing?.parcelas || 2,
          'number',
          'min="2" max="120" step="1"',
        ) +
        `<label class="field" data-plan-method><span>Forma de pagamento</span><select name="meio"><option value="cartao" selected>Cartão</option><option value="direto">Direto</option></select></label>`,
    );
    dialog.dataset.index = index === null ? '' : String(index);
    const form = dialog.querySelector('form');
    const type = form.elements.tipo,
      total = form.elements.integral,
      personal = form.elements.pessoal,
      paid = form.elements.pago_tudo;
    function updateType() {
      const v = type.value;
      total.previousElementSibling.textContent =
        { assinatura: 'Valor por cobrança (R$)', parcelado: 'Valor total da compra (R$)' }[v] || 'Valor (R$)';
      form.elements.data.previousElementSibling.textContent = ['assinatura', 'parcelado'].includes(v)
        ? 'Data da primeira cobrança'
        : 'Data do gasto';
      for (const [name, visible] of Object.entries({
        intervalo: v === 'assinatura',
        fim: v === 'assinatura',
        parcelas: v === 'parcelado',
        meio: ['assinatura', 'parcelado'].includes(v),
      })) {
        const field = form.elements[name];
        field.closest('.field').hidden = field.disabled = !visible;
      }
    }
    if (existing?.meio === 'direto') form.elements.meio.value = 'direto';
    const syncPaid = () => {
      personal.closest('.field').hidden = personal.disabled = paid.checked;
    };
    type.onchange = updateType;
    paid.onchange = syncPaid;
    updateType();
    syncPaid();
    form.elements.descricao.focus();
  }
  async function submitDialog(event) {
    event.preventDefault();
    if (ocupadoAgora()) return;
    const form = event.currentTarget,
      dialog = form.closest('dialog'),
      fd = new FormData(form);
    const mode = dialog.dataset.mode;
    if (['scenarios', 'manage'].includes(mode)) return;
    const error = dialog.querySelector('[data-plan-error]');
    error.hidden = true;
    const buttons = form.querySelectorAll('button');
    buttons.forEach((button) => (button.disabled = true));
    if (dialog) dialog.oncancel = (event) => event.preventDefault();
    let month = mesAberto;
    try {
      if (mode === 'save') {
        const nome = fd.get('nome').trim();
        if (!nome) throw Error('Informe o nome do cenário.');
        ocupado = true;
        await save(nome, dialog);
        return;
      }

      const next = copiar(cenario);
      if (mode === 'lessons') next.adicoes = dialog.lessonAdditions();
      else if (mode === 'balance') {
        next.inicio = fd.get('inicio');
        next.saldo = {
          mes: next.inicio,
          inicial_centavos: ctx.parseMoney(fd.get('saldo'), true),
          renda_mensal_centavos: ctx.parseMoney(fd.get('renda')),
        };
        const anterior = cenario.saldo;
        const mesmoSaldo =
          anterior?.mes === next.saldo.mes && anterior.inicial_centavos === next.saldo.inicial_centavos;
        const informado = mesmoSaldo ? anterior.informado_em : new Date().toISOString();
        if (informado) next.saldo.informado_em = informado;
        month = next.inicio;
      } else if (mode === 'edit') {
        const item = changedItem(dialog.dataset.key),
          scope = fd.get('escopo'),
          acao = fd.get('acao');
        const change = {
          chave: item.chave,
          origem: item.origem,
          mes: item.mes,
          data: item.data,
          escopo: scope,
          acao,
        };
        if (acao === 'alterar') {
          const integral = fd.get('integral').trim(),
            personal = fd.get('pessoal').trim();
          if (!integral && !personal) throw Error('Informe um novo valor total ou quanto você paga.');
          if (integral) change.integral = ctx.parseMoney(integral);
          if (personal) change.pessoal = ctx.parseMoney(personal);
          const total = change.integral ?? item.atual.integral;
          const part = change.pessoal ?? item.atual.pessoal;
          if (total !== null && part !== null && part > total)
            throw Error('Quanto você paga deve ser igual ou menor que o valor total.');
        }
        const previous = changedFor(item, scope);
        next.alteracoes = next.alteracoes.filter(
          (a) => previous?.chave !== a.chave || previous.escopo !== a.escopo,
        );
        next.alteracoes.push(change);
        month = item.mes;
      } else {
        const tipo = fd.get('tipo'),
          total = ctx.parseMoney(fd.get('integral'));
        const pessoal = fd.has('pago_tudo') ? total : ctx.parseMoney(fd.get('pessoal'));
        if (total <= 0) throw Error('Informe um valor maior que zero.');
        if (pessoal > total) throw Error('Quanto você paga deve ser igual ou menor que o valor do gasto.');
        const descricao = fd.get('descricao').trim(),
          data = fd.get('data');
        if (!descricao) throw Error('Informe o nome do gasto.');
        const index = dialog.dataset.index;
        const lastMonth = resultado?.meses.at(-1)?.mes;
        if (data !== next.adicoes[index]?.data && lastMonth && data.slice(0, 7) > lastMonth)
          throw Error('Escolha uma data que apareça no período da simulação.');
        const addition = { descricao, tipo, data, integral: total, pessoal };
        if (tipo === 'assinatura') {
          addition.intervalo = Number(fd.get('intervalo'));
          if (!Number.isInteger(addition.intervalo) || addition.intervalo < 1 || addition.intervalo > 120)
            throw Error('Informe um intervalo de 1 a 120 meses.');
          if (fd.get('fim')) {
            if (fd.get('fim') <= data) throw Error('A assinatura deve acabar depois da primeira cobrança.');
            addition.fim = fd.get('fim');
          }
          addition.meio = fd.get('meio');
        }
        if (tipo === 'parcelado') {
          addition.parcelas = Number(fd.get('parcelas'));
          if (!Number.isInteger(addition.parcelas) || addition.parcelas < 2 || addition.parcelas > 120)
            throw Error('Informe de 2 a 120 parcelas.');
          addition.meio = fd.get('meio');
        }
        if (index === '') next.adicoes.push(addition);
        else next.adicoes[Number(index)] = addition;
        if (data.slice(0, 7) >= next.inicio) month = data.slice(0, 7);
      }
      if (await simulate(next, dialog, month)) {
        ctx.content
          .querySelector(mode === 'balance' ? '#plan-balance-title' : '.plan-month-detail')
          ?.focus({ preventScroll: true });
      }
    } catch (e) {
      error.textContent = err(e);
      error.hidden = false;
    } finally {
      if (mode === 'save') ocupado = false;
      if (dialog) dialog.oncancel = null;
      buttons.forEach((button) => (button.disabled = false));
    }
  }
  function reset() {
    versao++;
    versaoSimulacao++;
    cenario = null;
    referencia = null;
    cenarios = [];
    resultado = null;
    mesAberto = '';
    comparar = false;
    todos = false;
    medida = 'pessoal';
    simulando = false;
  }
  function renderBalance(...args) {
    calculos.configure({ ctx: args[2], medida, cenario });
    apresentacao.configure({ ctx: args[2], resultado, cenario, medida, comparar, todos });
    return apresentacao.renderBalance(...args);
  }
  function wireBalanceChart(...args) {
    return apresentacao.wireBalanceChart(...args);
  }
  return {
    renderBalance,
    wireBalanceChart,
    render(value) {
      ctx = value;
      ativo = true;
      listAndDraw();
    },
    deactivate() {
      ativo = false;
      comparar = false;
      versao++;
      versaoSimulacao++;
      simulando = false;
    },
    reset,
  };
})();
