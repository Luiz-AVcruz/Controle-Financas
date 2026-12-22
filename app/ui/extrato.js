(() => {
  'use strict';
  let deps,
    leitura,
    escolhas = new Map(),
    somentePendentes = false,
    busy = false;
  const chaveLinha = (l) => `${l.fitid || l.id || ''}|${l.data}|${l.descricao}|${l.valor_centavos}`;
  const acoes = [
    ['', 'Escolha…'],
    ['manter', 'Manter vínculo existente'],
    ['despesa', 'Despesa'],
    ['renda', 'Renda'],
    ['reembolso', 'Reembolso / estorno financeiro'],
    ['acerto', 'Dar baixa em acertos'],
    ['baixa', 'Vincular a baixa já registrada'],
    ['devolucao', 'Devolução de dívida, sem dar baixa'],
    ['transferencia', 'Transferência entre contas'],
    ['pagamento', 'Pagamento'],
    ['vincular', 'Vincular a lançamento'],
    ['ignorar', 'Ignorar'],
    ['pendente', 'Deixar pendente'],
  ];
  const el = (id) => document.getElementById(id);
  const esc = (value) => deps.esc(value);
  function dialog() {
    let d = el('statement-dialog');
    if (d) return d;
    document.body.insertAdjacentHTML(
      'beforeend',
      `<dialog id="statement-dialog" class="dialog import-dialog" aria-labelledby="statement-title">
      <div class="dialog-head"><h2 id="statement-title">Importar extrato de conta</h2><button class="icon-button" type="button" data-close-statement aria-label="Fechar">×</button></div>
      <div id="statement-file" class="form-fields"><p class="muted">Selecione um extrato OFX de conta em reais.</p><div class="dialog-actions"><button class="button primary" id="statement-choose" type="button">Escolher OFX</button></div></div>
      <form id="statement-review" hidden><p id="statement-file-name" class="muted"></p><p id="statement-progress" role="status" aria-live="polite"></p><label><input id="statement-pending-only" type="checkbox"> Mostrar somente pendências</label><div id="statement-rows" class="schedule-list"></div><p id="statement-totals" aria-live="polite"></p><div class="dialog-actions"><button class="button quiet" id="statement-reread" type="button">Escolher outro arquivo</button><button class="button primary" type="submit">Revisar extrato</button></div></form>
    </dialog>`,
    );
    d = el('statement-dialog');
    d.querySelector('[data-close-statement]').addEventListener('click', () => d.close());
    d.addEventListener('close', () =>
      deps.invoke('importar_ofx', { acao: 'cancelar', pedido: {} }).catch(() => {}),
    );
    el('statement-choose').addEventListener('click', () => read());
    el('statement-reread').addEventListener('click', () => {
      saveChoices();
      if (
        escolhas.size &&
        !window.confirm('Escolher outro arquivo descarta as classificações deste extrato. Continuar?')
      )
        return;
      read();
    });
    el('statement-rows').addEventListener('change', (e) => {
      if (e.target.matches('[data-action], [data-record], [data-settlement], [data-debt]')) totals();
    });
    el('statement-rows').addEventListener('input', (e) => {
      if (e.target.matches('[data-personal]')) totals();
    });
    el('statement-pending-only').addEventListener('change', (e) => {
      somentePendentes = e.target.checked;
      totals();
    });
    el('statement-review').addEventListener('submit', prepare);
    return d;
  }
  function optionList(linha) {
    const sinal =
      linha.valor_centavos < 0
        ? new Set(['', 'despesa', 'transferencia', 'pagamento', 'vincular', 'ignorar', 'pendente'])
        : new Set([
            '',
            'renda',
            'reembolso',
            'devolucao',
            'transferencia',
            'pagamento',
            'vincular',
            'ignorar',
            'pendente',
          ]);
    if (linha.acertos.length) sinal.add('acerto');
    if (linha.baixas.length) sinal.add('baixa');
    if (linha.existente) {
      sinal.clear();
      for (const action of ['', 'manter', 'ignorar', 'pendente']) sinal.add(action);
    }
    if (!linha.candidatos.length) sinal.delete('vincular');
    const inicial =
      linha.existente && !linha.conflito
        ? 'manter'
        : linha.baixas.length === 1
          ? 'baixa'
          : linha.sugestao_acertos.length
            ? 'acerto'
            : '';
    return acoes
      .filter(([value]) => sinal.has(value))
      .map(
        ([value, label]) =>
          `<option value="${value}" ${value && value === inicial ? 'selected' : ''}>${label}</option>`,
      )
      .join('');
  }
  const debtInputs = (row) => [...row.querySelectorAll('[data-debt]')];
  function settlementFields(l) {
    const baixas = l.baixas.length
      ? `<label class="field span-2" data-field="baixa" hidden><span>Baixa correspondente</span><select data-settlement required>${l.baixas.length > 1 ? '<option value="">Escolha a baixa</option>' : ''}${l.baixas.map((g, i) => `<option value="${i}">${esc(g.pessoa)} · ${esc(deps.dateLabel(g.data))} · ${esc(g.descricoes.join(', '))}</option>`).join('')}</select></label>`
      : '';
    const acertos = l.acertos.length
      ? `<fieldset class="field span-2 statement-debts" data-field="acerto" hidden><legend>Acertos quitados por este movimento</legend>${l.acertos
          .map(
            (a) =>
              `<label><input type="checkbox" data-debt value="${esc(a.id)}" ${l.sugestao_acertos.includes(a.id) ? 'checked' : ''}> ${esc(a.pessoa)} · ${esc(a.descricao)} · ${deps.cents(a.restante_centavos)}</label>`,
          )
          .join('')}<p class="muted" data-debt-total></p></fieldset>`
      : '';
    return baixas + acertos;
  }
  /* O último acerto escolhido pode ficar com baixa parcial. */
  function debtState(row, linha) {
    const chosen = debtInputs(row)
      .filter((x) => x.checked)
      .map((x) => linha.acertos.find((a) => a.id === x.value));
    const total = chosen.reduce((sum, a) => sum + a.restante_centavos, 0),
      valor = Math.abs(linha.valor_centavos);
    if (!chosen.length) return { ok: false, texto: 'Escolha ao menos um acerto.' };
    if (new Set(chosen.map((a) => a.pessoa.trim().toLocaleLowerCase('pt-BR'))).size > 1)
      return { ok: false, texto: 'Escolha acertos de uma só pessoa.' };
    if (total < valor)
      return { ok: false, texto: `Os acertos escolhidos somam ${deps.cents(total)}, menos que o movimento.` };
    if (total - chosen.at(-1).restante_centavos >= valor)
      return { ok: false, texto: 'Há um acerto a mais: os outros já cobrem o valor.' };
    return {
      ok: true,
      texto:
        total === valor
          ? 'Os acertos escolhidos fecham o valor.'
          : `Baixa parcial em ${chosen.at(-1).descricao}. Continuam em aberto ${deps.cents(total - valor)}.`,
    };
  }
  function saveChoices() {
    if (!leitura || !el('statement-rows')) return;
    escolhas.clear();
    for (const row of el('statement-rows').querySelectorAll('[data-row]')) {
      const action = row.querySelector('[data-action]').value;
      if (!action) continue;
      escolhas.set(chaveLinha(leitura.linhas[Number(row.dataset.row)]), {
        action,
        record: row.querySelector('[data-record]')?.value || null,
        personal: row.querySelector('[data-personal]')?.value || '',
        settlement: row.querySelector('[data-settlement]')?.value || '',
        debts: debtInputs(row)
          .filter((x) => x.checked)
          .map((x) => x.value),
      });
    }
  }
  function render() {
    el('statement-file').hidden = true;
    el('statement-review').hidden = false;
    el('statement-file-name').textContent =
      `${leitura.arquivo} · Saldo informado: ${deps.cents(leitura.saldo_centavos)}`;
    el('statement-rows').innerHTML = leitura.linhas
      .map((l, i) => {
        return `<section class="panel panel-pad" data-row="${i}">
      <div class="primary-text">${esc(l.descricao)}</div><div class="sub-text">${esc(deps.dateLabel(l.data))} · ${deps.cents(l.valor_centavos)}</div>
      ${l.existente ? `<p class="muted">Este identificador já foi conciliado.${l.conflito ? ' A data ou o valor mudou. Manter preserva o registro anterior sem vincular a nova linha.' : ''}</p>` : ''}
      ${l.revisar_fitid ? '<p class="muted">Outra linha com o mesmo identificador já foi conciliada. Confira se esta é uma cobrança diferente antes de classificar.</p>' : ''}
      ${l.candidatos.length ? '<p class="muted">Há vínculos possíveis. Confira o lançamento antes de criar uma nova despesa.</p>' : ''}
      <div class="form-fields"><label class="field"><span>Classificação</span><select data-action required>${optionList(l)}</select></label>
      ${l.candidatos.length ? `<label class="field" data-field="registro" hidden><span>Lançamento correspondente</span><select data-record required><option value="">Escolha o lançamento</option>${l.candidatos.map((c) => `<option value="${esc(c.id)}">${esc(c.descricao)} · ${esc(c.tipo)}</option>`).join('')}</select></label>` : ''}
      <label class="field" data-field="pessoal" hidden><span>Sua parte (deixe vazio se desconhecida)</span><input data-personal inputmode="decimal" placeholder="R$ 0,00"></label>${settlementFields(l)}</div>
    </section>`;
      })
      .join('');
    for (const row of el('statement-rows').querySelectorAll('[data-row]')) {
      const saved = escolhas.get(chaveLinha(leitura.linhas[Number(row.dataset.row)]));
      if (!saved) continue;
      const action = row.querySelector('[data-action]');
      if ([...action.options].some((o) => o.value === saved.action)) action.value = saved.action;
      const record = row.querySelector('[data-record]');
      if (record && saved.record) record.value = saved.record;
      const personal = row.querySelector('[data-personal]');
      if (personal && saved.personal) personal.value = saved.personal;
      const settlement = row.querySelector('[data-settlement]');
      if (settlement && saved.settlement) settlement.value = saved.settlement;
      for (const debt of debtInputs(row)) debt.checked = saved.debts.includes(debt.value);
    }
    totals();
  }
  function totals() {
    if (!leitura) return;
    let expenses = 0,
      incomes = 0,
      excluded = 0,
      pending = 0,
      reviewed = 0;
    for (const row of el('statement-rows').querySelectorAll('[data-row]')) {
      const i = Number(row.dataset.row),
        line = leitura.linhas[i],
        action = row.querySelector('[data-action]').value;
      const link = row.querySelector('[data-field="registro"]'),
        personal = row.querySelector('[data-field="pessoal"]');
      if (link) {
        link.hidden = action !== 'vincular';
        link.querySelector('select').disabled = link.hidden;
      }
      if (personal) {
        personal.hidden = !['despesa', 'reembolso'].includes(action);
        personal.querySelector('input').disabled = personal.hidden;
      }
      const settlement = row.querySelector('[data-field="baixa"]'),
        debts = row.querySelector('[data-field="acerto"]');
      if (settlement) {
        settlement.hidden = action !== 'baixa';
        settlement.querySelector('select').disabled = settlement.hidden;
      }
      const debt = debts && debtState(row, line);
      if (debts) {
        debts.hidden = action !== 'acerto';
        debts.disabled = debts.hidden;
        debts.querySelector('[data-debt-total]').textContent = debt.texto;
      }
      const valid = deps.validOfxShare(personal?.querySelector('input'), line.valor_centavos);
      const complete =
        !!action &&
        action !== 'pendente' &&
        valid &&
        (action !== 'vincular' || !!link?.querySelector('select').value) &&
        (action !== 'baixa' || !!settlement?.querySelector('select').value) &&
        (action !== 'acerto' || debt.ok);
      row.classList.toggle('ofx-reviewed', somentePendentes && complete);
      if (complete) reviewed++;
      else pending++;
      if (action === 'despesa') expenses += -line.valor_centavos;
      else if (action === 'renda') incomes += line.valor_centavos;
      else if (
        [
          'transferencia',
          'pagamento',
          'devolucao',
          'acerto',
          'baixa',
          'ignorar',
          'vincular',
          'manter',
        ].includes(action)
      )
        excluded += 1;
      else if (action === 'reembolso') expenses -= line.valor_centavos;
    }
    el('statement-progress').textContent =
      `${reviewed} de ${leitura.linhas.length} linhas revisadas · ${pending} pendentes`;
    el('statement-totals').textContent =
      `Despesas líquidas integrais: ${deps.cents(expenses)} · Renda: ${deps.cents(incomes)} · Movimentos sem soma: ${excluded} · Pendentes: ${pending}`;
  }
  async function read() {
    if (busy) return;
    const anterior = leitura,
      escolhasAnteriores = new Map(escolhas);
    busy = true;
    deps.setNotice('Lendo extrato OFX…');
    try {
      const result = await deps.invoke('importar_ofx', { acao: 'extrato', pedido: {} });
      if (result.cancelado) return deps.setNotice('');
      if (result.ja_importado) {
        dialog().close();
        deps.setNotice('Este extrato já está registrado.');
        return;
      }
      leitura = result;
      escolhas =
        anterior &&
        anterior.sha256 === result.sha256 &&
        anterior.linhas.map(chaveLinha).join('\n') === result.linhas.map(chaveLinha).join('\n')
          ? escolhasAnteriores
          : new Map();
      render();
      el('statement-pending-only').focus();
      deps.setNotice('');
    } catch (e) {
      deps.setNotice(deps.errorText(e), 'error');
    } finally {
      busy = false;
    }
  }
  async function prepare(event) {
    event.preventDefault();
    if (!leitura || busy) return;
    busy = true;
    try {
      const linhas = [...el('statement-rows').querySelectorAll('[data-row]')].map((row) => {
        const acao = row.querySelector('[data-action]').value,
          escolha = { acao };
        const registro = row.querySelector('[data-record]'),
          pessoal = row.querySelector('[data-personal]');
        if (registro && !registro.disabled) escolha.registro = registro.value;
        if (pessoal && !pessoal.disabled && pessoal.value.trim())
          escolha.pessoal_centavos = deps.parseMoney(pessoal.value);
        const linha = leitura.linhas[Number(row.dataset.row)];
        if (acao === 'baixa')
          escolha.baixas = linha.baixas[Number(row.querySelector('[data-settlement]').value)].ids;
        if (acao === 'acerto') {
          const estado = debtState(row, linha);
          if (!estado.ok) throw Error(`${linha.descricao}: ${estado.texto}`);
          escolha.acertos = debtInputs(row)
            .filter((x) => x.checked)
            .map((x) => x.value);
        }
        return escolha;
      });
      if (linhas.some((x) => !x.acao)) throw Error('Classifique cada linha ou deixe-a pendente.');
      const r = await deps.invoke('importar_ofx', {
        acao: 'preparar_extrato',
        pedido: { sha256: leitura.sha256, revisao: leitura.revisao, linhas },
      });
      r.resumo = Object.fromEntries(
        Object.entries(r.resumo).filter(([key, value]) => value || key === 'saldo_centavos'),
      );
      deps.showReview(r, `Importar extrato ${leitura.arquivo}`);
    } catch (e) {
      deps.setNotice(deps.errorText(e), 'error');
    } finally {
      busy = false;
    }
  }
  window.FinancasExtrato = {
    abrir(options) {
      deps = options;
      leitura = null;
      const d = dialog();
      el('statement-pending-only').checked = false;
      el('statement-review').hidden = true;
      el('statement-file').hidden = false;
      el('statement-rows').replaceChildren();
      escolhas.clear();
      somentePendentes = false;
      d.showModal();
    },
  };
})();
