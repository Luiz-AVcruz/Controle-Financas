window.FinancasAcertos = function ({
  getState,
  content,
  $,
  esc,
  cents,
  dateLabel,
  wireEdits,
  openSettle,
  openNewEntry,
  prepare,
  setNotice,
  errorText,
}) {
  const personKey = (a) => a.chave_pessoa ?? a.pessoa.trim().toLocaleLowerCase('pt-BR');
  let settlementScope = 'pendentes',
    settlementSearch = '',
    settlementPage = 1,
    settlementPerson = '';
  function settlementClosed(a) {
    return (a.situacao_calculada || a.situacao) === 'acertado';
  }

  function remaining(a) {
    return settlementClosed(a) ? 0 : (a.restante_centavos ?? a.valor_centavos);
  }

  function icon(path) {
    return `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${path}"/></svg>`;
  }

  const arrow = icon('M5 19 19 5M6 5h13v13');

  function shortDate(date) {
    return `<time datetime="${esc(date)}" title="${esc(dateLabel(date))}">${esc(date.split('-').reverse().join('/'))}</time>`;
  }

  function openMessage(items) {
    const dialog = $('#settlement-message');
    const preview = $('#message-text');
    const copy = $('#message-copy');
    const status = $('#message-status');
    const incoming = items[0].sentido === 'a_receber';
    const choices = $('#message-choices');
    const money = (amount) => cents(amount).replaceAll('\u00a0', ' ');
    const lines = items.map((a) => {
      const date = a.data ? ` (${a.data.split('-').reverse().join('/')})` : '';
      const paid = a.liquidado_centavos ? ` (já descontei ${money(a.liquidado_centavos)})` : '';
      return `${a.descricao.trim()}${date} — ${money(remaining(a))}${paid}`;
    });
    $('#message-title').textContent = `Mensagem para ${items[0].pessoa}`;
    $('#message-direction').textContent = incoming ? 'A receber' : 'A pagar';
    choices.hidden = items.length === 1;
    choices.open = false;
    $('#message-items').innerHTML = lines
      .map((line) => `<label><input type="checkbox" checked> ${esc(line)}</label>`)
      .join('');
    function update() {
      const selected = [];
      let total = 0;
      choices.querySelectorAll('input').forEach((box, i) => {
        if (!box.checked) return;
        selected.push(`• ${lines[i]}`);
        total += remaining(items[i]);
      });
      $('#message-count').textContent = `Escolher itens (${selected.length} de ${items.length})`;
      status.textContent = selected.length ? '' : 'Escolha pelo menos um item.';
      copy.disabled = !selected.length;
      const summary = incoming ? 'Sua parte ficou em' : 'Minha parte ficou em';
      preview.value = selected.length ? `${selected.join('\n')}\n\n${summary} ${money(total)}.` : '';
      preview.rows = Math.min(12, selected.length + 3);
    }
    choices.onchange = update;
    update();
    copy.onclick = async () => {
      try {
        await navigator.clipboard.writeText(preview.value);
      } catch {
        preview.focus();
        preview.select();
        if (!document.execCommand?.('copy')) {
          status.textContent = 'O texto está selecionado. Use Ctrl+C para copiar.';
          return;
        }
      }
      status.textContent = 'Texto copiado!';
    };
    dialog.showModal();
  }

  function renderRow(a) {
    const closed = settlementClosed(a);
    const incoming = a.sentido === 'a_receber';
    const status = closed ? 'Finalizado' : a.situacao_calculada === 'parcial' ? 'Parcial' : 'Pendente';
    const history = a.liquidacoes || [];
    const date = closed
      ? history
          .filter((l) => !l.anulado && l.data)
          .map((l) => l.data)
          .sort()
          .at(-1)
      : a.data_prevista;
    const origin = a.data ? shortDate(a.data) : 'Sem data de origem';
    const due = date
      ? `${closed ? 'Em' : 'Prev.'} ${shortDate(date)}`
      : closed
        ? '<span title="Quitação sem data informada">Sem data</span>'
        : '';
    const paid = cents(a.liquidado_centavos ?? (closed ? a.valor_centavos : 0));
    const id = esc(a.id);
    const label = esc(a.descricao);
    const badge = `<span class="settlement-status ${closed ? 'closed' : status === 'Parcial' ? 'partial' : ''}">${status}</span>`;
    return `<tr class="settlement-row">
      <th scope="row"><span class="primary-text">${label}</span>
        <div class="settlement-meta">${origin}</div>
      </th>
      <td>${badge}${due ? `<div class="settlement-meta">${due}</div>` : ''}</td>
      <td class="numeric money">${cents(a.valor_original_centavos ?? a.valor_centavos)}</td>
      <td class="numeric money">${
        history.length
          ? `<button type="button" class="settlement-history" aria-expanded="false" aria-controls="history-${id}" title="Histórico de pagamentos (${history.length})" aria-label="${paid} · Histórico de pagamentos de ${label} (${history.length})">${paid}</button>`
          : paid
      }</td>
      <td class="numeric money"><b>${cents(remaining(a))}</b></td>
      <td><div class="settlement-actions">
        ${closed ? '' : `<button type="button" class="table-action" data-settle="${id}" aria-label="Registrar ${incoming ? 'recebimento' : 'pagamento'} de ${label}">${incoming ? 'Receber' : 'Pagar'}</button>`}
        <button type="button" class="table-action" data-edit="${id}" aria-label="Editar ${label}" title="Editar">
          ${icon('m4 16 12-12a2.83 2.83 0 0 1 4 4L8 20l-5 1zM14 6l4 4')}
        </button>
      </div></td>
    </tr>${
      history.length
        ? `<tr class="settlement-detail" id="history-${id}" hidden><td colspan="6">
      ${history
        .map(
          (l) => `<div class="settlement-movement">
        <span>${incoming ? 'Recebido' : 'Pago'} · ${esc(dateLabel(l.data))}</span>
        <b class="money">${cents(l.valor_centavos)}</b>
        <span class="tag ${l.anulado ? 'amber' : 'green'}">${l.anulado ? 'Cancelado' : 'Registrado'}</span>
        ${!l.anulado ? `<button type="button" class="table-action" data-edit="${esc(l.id)}">Corrigir</button>` : ''}
      </div>`,
        )
        .join('')}
    </td></tr>`
        : ''
    }`;
  }

  function renderSavedPeople(people, selected) {
    const rows = people
      .map(
        (p) => `<tr>
      <th scope="row">${esc(p.nome)}</th>
      <td class="numeric money">${cents(p.a_receber_centavos)}</td>
      <td class="numeric money">${cents(p.a_pagar_centavos)}</td>
      <td><div class="inline-actions">
        <button type="button" class="table-action" data-filter-person="${esc(p.id)}" aria-pressed="${p.id === selected}" aria-label="Ver acertos de ${esc(p.nome)}">Ver acertos</button>
        <button type="button" class="table-action" data-new-with-person="${esc(p.id)}" aria-label="Novo acerto com ${esc(p.nome)}">Novo acerto</button>
        <button type="button" class="table-action" data-remove-person="${esc(p.id)}" aria-label="Tirar ${esc(p.nome)} dos salvos">Remover</button>
      </div></td>
    </tr>`,
      )
      .join('');
    return `<section id="saved-people" class="saved-people" hidden aria-labelledby="saved-people-title">
      <div class="section-head"><h2 id="saved-people-title">Pessoas salvas</h2><button type="button" class="button" data-save-person>＋ Salvar pessoa</button></div>
      ${
        rows
          ? `<div class="panel table-wrap"><table><thead><tr><th>Pessoa</th><th class="numeric">A receber</th><th class="numeric">A pagar</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>`
          : '<p class="muted">Salve quem costuma fazer acertos com você para consultar o saldo em aberto.</p>'
      }
    </section>`;
  }
  function renderSettlements() {
    const state = getState();
    const people = state.acertos?.pessoas_salvas || [];
    const selected = people.find((p) => p.id === settlementPerson);
    if (!selected) settlementPerson = '';
    const all = (state.acertos?.registros || []).filter(
      (a) => !a.anulado && (!selected || a.chave_pessoa === selected.chave),
    );
    const countClosed = all.filter(settlementClosed).length,
      countOpen = all.length - countClosed;
    const totals = { a_receber: 0, a_pagar: 0 };
    for (const a of all) totals[a.sentido] += remaining(a);
    content.innerHTML = `
      <div class="settlement-summary settlement-balances" role="group" aria-label="Saldos pendentes">
        ${selected ? `<button type="button" class="button" data-filter-person="" aria-label="Todas as pessoas, remover filtro de ${esc(selected.nome)}">${esc(selected.nome)} ×</button>` : ''}
        <span class="incoming">${arrow}A receber <b class="money">${cents(totals.a_receber)}</b></span>
        <span class="outgoing">${arrow}A pagar <b class="money">${cents(totals.a_pagar)}</b></span>
        <button type="button" class="table-action" id="settlement-people" aria-controls="saved-people" aria-expanded="false">${icon('M3 20v-2a5 5 0 0 1 5-5h3a5 5 0 0 1 5 5v2M9.5 3a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7M16 4a3.5 3.5 0 0 1 0 6.5M18 14a5 5 0 0 1 3 4.5V20')}Pessoas salvas (${people.length})</button>
      </div>
      ${renderSavedPeople(people, settlementPerson)}
      <div class="settlement-tools"><div class="settlement-tabs" role="group" aria-label="Situação dos acertos">${[
        ['pendentes', 'Pendentes', countOpen],
        ['finalizados', 'Finalizados', countClosed],
        ['todos', 'Todos', all.length],
      ]
        .map(
          ([id, label, n]) =>
            `<button type="button" class="button ${settlementScope === id ? 'active' : ''}" data-settlement-scope="${id}" aria-pressed="${settlementScope === id}">${label} <span>${n}</span></button>`,
        )
        .join(
          '',
        )}</div><label class="settlement-search">${icon('M18 10a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0ZM16 16l5 5')}<input type="search" class="search" id="settlement-search" aria-label="Buscar acertos por pessoa ou descrição" placeholder="Pessoa ou descrição" value="${esc(settlementSearch)}"></label></div>
      <p class="muted" id="settlement-result-count" role="status"></p>
      <div id="settlement-body"></div>
      <div class="settlement-pagination" id="settlement-pagination" hidden><button type="button" class="button" id="settlement-prev">Anterior</button><span id="settlement-page-label"></span><button type="button" class="button" id="settlement-next">Próxima</button></div>
      <p class="muted settlement-note">Os saldos mostram valores pendentes. Devoluções de dívidas ficam fora da renda.</p>`;
    $('#settlement-people').addEventListener('click', (event) => {
      const panel = $('#saved-people');
      panel.hidden = !panel.hidden;
      event.currentTarget.setAttribute('aria-expanded', String(!panel.hidden));
    });
    function updateRows() {
      const query = settlementSearch.trim().toLocaleLowerCase('pt-BR');
      const list = all
        .filter(
          (a) =>
            (settlementScope === 'todos' || (settlementScope === 'finalizados') === settlementClosed(a)) &&
            (!query || `${a.pessoa} ${a.descricao}`.toLocaleLowerCase('pt-BR').includes(query)),
        )
        .sort(
          (a, b) =>
            Number(settlementClosed(a)) - Number(settlementClosed(b)) ||
            a.pessoa.localeCompare(b.pessoa, 'pt-BR') ||
            a.sentido.localeCompare(b.sentido) ||
            a.descricao.localeCompare(b.descricao, 'pt-BR'),
        );
      const pages = Math.max(1, Math.ceil(list.length / 25));
      settlementPage = Math.max(1, Math.min(settlementPage, pages));
      const start = (settlementPage - 1) * 25,
        shown = list.slice(start, start + 25);
      $('#settlement-result-count').textContent =
        query || pages > 1
          ? `${list.length} ${list.length === 1 ? 'acerto encontrado' : 'acertos encontrados'}${pages > 1 ? ` · exibindo ${start + 1} a ${start + shown.length}` : ''}${query ? ' · A busca filtra apenas a lista, sem alterar os saldos.' : ''}`
          : '';
      if (shown.length) {
        const grouped = new Map();
        for (const a of shown) {
          const key = `${personKey(a)}\0${a.sentido}`;
          const group = grouped.get(key) || { pessoa: a.pessoa, sentido: a.sentido, rows: [] };
          group.rows.push(a);
          grouped.set(key, group);
        }
        const groups = [...grouped.values()];
        $('#settlement-body').innerHTML = `<table class="settlement-table" aria-label="Acertos por pessoa">
          <thead><tr><th>Descrição</th><th>Situação</th><th class="numeric">Original</th>
          <th class="numeric" title="Pago ou recebido">Liquidado</th><th class="numeric">Restante</th><th class="numeric">Ações</th></tr></thead>
          ${groups
            .map((group, index) => {
              const incoming = group.sentido === 'a_receber';
              const person = esc(group.pessoa);
              const closed = group.rows.every(settlementClosed);
              const direction = closed
                ? incoming
                  ? 'Recebido'
                  : 'Pago'
                : incoming
                  ? 'A receber'
                  : 'A pagar';
              const pending = list.filter(
                (a) =>
                  personKey(a) === personKey(group.rows[0]) &&
                  a.sentido === group.sentido &&
                  remaining(a) > 0,
              );
              const amount = pending.reduce((sum, a) => sum + remaining(a), 0);
              group.pending = pending;
              const message =
                pending.length && !closed
                  ? `<button type="button" class="table-action" data-message="${index}" aria-label="Mensagem para ${person} · ${direction}" title="Preparar mensagem para ${person}">${icon('M4 4h16a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H9l-6 4V5a1 1 0 0 1 1-1ZM7 9h10M7 13h6')}<span>Mensagem</span></button>`
                  : '';
              const verb = incoming ? 'Receber' : 'Pagar';
              const count = pending.length === 1 ? '1 acerto' : `os ${pending.length} acertos`;
              const action =
                !query && !closed && amount > 0
                  ? `<button type="button" class="table-action" data-settle-all="${esc(pending[0].id)}" aria-label="${verb} ${count} de ${person} · ${cents(amount)}">${pending.length === 1 ? 'Quitar' : `${verb}<span> todos</span> (${pending.length})`}</button>`
                  : '';
              return `<tbody>
              <tr class="settlement-group">
                <th scope="rowgroup" colspan="4"><div class="settlement-group-head">
                  <span class="settlement-initial" aria-hidden="true">${esc([...group.pessoa.trim()][0]?.toLocaleUpperCase('pt-BR'))}</span>
                  <strong>${person}</strong>
                  <span class="${incoming ? 'incoming' : 'outgoing'}">${arrow}${direction}</span>
                  ${message}
                </div></th>
                <td class="numeric money">${action ? `<b>${cents(amount)}</b>` : ''}</td>
                <td class="numeric">${action}</td>
              </tr>
              ${group.rows.map(renderRow).join('')}
            </tbody>`;
            })
            .join('')}</table>`;
        document
          .querySelectorAll('[data-message]')
          .forEach((button) =>
            button.addEventListener('click', () => openMessage(groups[button.dataset.message].pending)),
          );
        document.querySelectorAll('.settlement-history').forEach((button) =>
          button.addEventListener('click', () => {
            const row = document.getElementById(button.getAttribute('aria-controls'));
            row.hidden = !row.hidden;
            button.setAttribute('aria-expanded', String(!row.hidden));
          }),
        );
      } else {
        $('#settlement-body').innerHTML =
          `<p class="empty">${settlementScope === 'pendentes' && !query ? 'Nenhum acerto pendente. Consulte os finalizados no histórico.' : 'Nenhum acerto encontrado.'}</p>`;
      }
      $('#settlement-pagination').hidden = pages <= 1;
      $('#settlement-page-label').textContent = `Página ${settlementPage} de ${pages}`;
      $('#settlement-prev').disabled = settlementPage <= 1;
      $('#settlement-next').disabled = settlementPage >= pages;
      wireEdits();
      document
        .querySelectorAll('[data-settle]')
        .forEach((b) => b.addEventListener('click', () => openSettle(b.dataset.settle)));
      document
        .querySelectorAll('[data-settle-all]')
        .forEach((b) => b.addEventListener('click', () => openSettle(b.dataset.settleAll, true)));
    }
    document.querySelectorAll('[data-save-person]').forEach((b) =>
      b.addEventListener('click', () => {
        $('#person-form').reset();
        $('#person-dialog').showModal();
      }),
    );
    document.querySelectorAll('[data-filter-person]').forEach((b) =>
      b.addEventListener('click', () => {
        settlementPerson = b.dataset.filterPerson;
        settlementSearch = '';
        settlementPage = 1;
        renderSettlements();
      }),
    );
    document.querySelectorAll('[data-new-with-person]').forEach((b) =>
      b.addEventListener('click', () => {
        openNewEntry('acerto', people.find((p) => p.id === b.dataset.newWithPerson).nome);
      }),
    );
    document.querySelectorAll('[data-remove-person]').forEach((b) =>
      b.addEventListener('click', async () => {
        const p = people.find((p) => p.id === b.dataset.removePerson);
        try {
          await prepare(
            { operacao: 'remover_pessoa_acerto', id: p.id, versao: p.versao },
            `Tirar ${p.nome} dos salvos`,
          );
        } catch (err) {
          setNotice(errorText(err), 'error');
        }
      }),
    );
    document.querySelectorAll('[data-settlement-scope]').forEach((b) =>
      b.addEventListener('click', () => {
        settlementScope = b.dataset.settlementScope;
        settlementPage = 1;
        renderSettlements();
      }),
    );
    $('#settlement-search').addEventListener('input', (e) => {
      settlementSearch = e.target.value;
      settlementPage = 1;
      updateRows();
    });
    $('#settlement-prev').addEventListener('click', () => {
      settlementPage--;
      updateRows();
    });
    $('#settlement-next').addEventListener('click', () => {
      settlementPage++;
      updateRows();
    });
    updateRows();
  }

  return renderSettlements;
};
