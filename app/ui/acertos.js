window.FinancasAcertos = function ({
  getState,
  content,
  $,
  cardTitle,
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
    return `<section class="saved-people" aria-labelledby="saved-people-title">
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
    const groups = new Map();
    for (const a of all) {
      const key = personKey(a);
      const g = groups.get(key) || { pessoa: a.pessoa, receber: 0, pagar: 0 };
      const left = Number.isSafeInteger(a.restante_centavos)
        ? a.restante_centavos
        : settlementClosed(a)
          ? 0
          : a.valor_centavos;
      if (a.sentido === 'a_receber') g.receber += left;
      else g.pagar += left;
      groups.set(key, g);
    }
    const vals = [...groups.values()];
    const title =
      settlementScope === 'pendentes'
        ? 'Acertos pendentes'
        : settlementScope === 'finalizados'
          ? 'Histórico de acertos finalizados'
          : 'Todos os acertos';
    content.innerHTML = `${cardTitle(title, selected ? `Mostrando acertos de ${esc(selected.nome)}.` : 'Consulte o que falta acertar ou o histórico. Devoluções de dívidas permanecem separadas da renda.')}
      ${selected ? '<button type="button" class="button" data-filter-person="">Todas as pessoas</button>' : ''}
      <div class="settlement-summary"><div class="summary-tile"><span>A RECEBER · PENDENTES</span><b>${cents(vals.reduce((s, g) => s + g.receber, 0))}</b></div><div class="summary-tile"><span>A PAGAR · PENDENTES</span><b>${cents(vals.reduce((s, g) => s + g.pagar, 0))}</b></div></div>
      <p class="muted settlement-total-scope">Totais gerais de acertos pendentes; a busca filtra apenas a listagem.</p>
      <div class="settlement-tools"><div class="control-group" aria-label="Situação dos acertos">${[
        ['pendentes', 'Pendentes', countOpen],
        ['finalizados', 'Finalizados', countClosed],
        ['todos', 'Todos', all.length],
      ]
        .map(
          ([id, label, n]) =>
            `<button type="button" class="button ${settlementScope === id ? 'active' : ''}" data-settlement-scope="${id}" aria-pressed="${settlementScope === id}">${label} (${n})</button>`,
        )
        .join(
          '',
        )}</div><input class="search" id="settlement-search" aria-label="Buscar acertos por pessoa ou descrição" placeholder="Buscar pessoa ou descrição" value="${esc(settlementSearch)}"></div>
      <p class="muted" id="settlement-result-count"></p>
      <div class="settlement-groups" id="settlement-body"></div>
      <div class="settlement-pagination" id="settlement-pagination" hidden><button type="button" class="button" id="settlement-prev">Anterior</button><span id="settlement-page-label"></span><button type="button" class="button" id="settlement-next">Próxima</button></div>
      <p class="muted">Finalizados continuam disponíveis no histórico. Acertos confirmados sem data de pagamento mantêm essa informação em aberto.</p>
      ${renderSavedPeople(people, settlementPerson)}`;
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
      $('#settlement-result-count').textContent = list.length
        ? `${list.length} ${list.length === 1 ? 'acerto encontrado' : 'acertos encontrados'}${pages > 1 ? ` · exibindo ${start + 1} a ${start + shown.length}` : ''}`
        : 'Nenhum acerto nesta visão.';
      if (shown.length) {
        const grouped = new Map();
        for (const a of shown) {
          const key = `${personKey(a)}\0${a.sentido}`;
          const group = grouped.get(key) || { key, pessoa: a.pessoa, sentido: a.sentido, rows: [] };
          group.rows.push(a);
          grouped.set(key, group);
        }
        $('#settlement-body').innerHTML = [...grouped.values()]
          .map((group) => {
            const pending = all.filter(
              (a) =>
                personKey(a) === personKey(group.rows[0]) &&
                a.sentido === group.sentido &&
                !settlementClosed(a) &&
                (Number.isSafeInteger(a.restante_centavos) ? a.restante_centavos : a.valor_centavos) > 0,
            );
            const amount = pending.reduce(
              (sum, a) =>
                sum + (Number.isSafeInteger(a.restante_centavos) ? a.restante_centavos : a.valor_centavos),
              0,
            );
            const countLabel = pending.length === 1 ? 'acerto' : 'acertos';
            const verb = group.sentido === 'a_receber' ? 'Receber' : 'Pagar';
            const countPrefix = pending.length === 1 ? '1' : `os ${pending.length}`;
            const action =
              !query && settlementScope !== 'finalizados' && pending.length
                ? `<button type="button" class="table-action settlement-group-action" data-settle-all="${esc(pending[0].id)}">${verb} ${countPrefix} ${countLabel} de ${esc(group.pessoa)} · ${cents(amount)}</button>`
                : '';
            return `<section class="settlement-group"><header class="settlement-group-head"><h3>${esc(group.pessoa)} <span>· ${group.sentido === 'a_receber' ? 'A receber' : 'A pagar'}</span></h3>${action}</header><div class="settlement-group-rows">${group.rows
              .map((a) => {
                const closed = settlementClosed(a),
                  status = closed
                    ? 'Finalizado'
                    : a.situacao_calculada === 'parcial'
                      ? 'Parcial'
                      : 'Pendente',
                  history = a.liquidacoes || [],
                  paidDate = closed
                    ? history
                        .filter((l) => !l.anulado && l.data)
                        .map((l) => l.data)
                        .sort()
                        .at(-1)
                    : null;
                return `<article class="settlement-row"><div class="settlement-row-title"><strong class="primary-text">${esc(a.descricao)}</strong><span class="tag ${closed ? 'green' : status === 'Parcial' ? 'amber' : ''}">${status}</span></div><div class="settlement-row-meta">${a.data ? `Origem: ${esc(dateLabel(a.data))}` : 'Data original não informada'}${closed ? ` · ${paidDate ? `Quitado em ${esc(dateLabel(paidDate))}` : 'Quitação sem data informada'}` : ` · ${a.data_prevista ? `Previsto para ${esc(dateLabel(a.data_prevista))}` : 'Sem data prevista'}`}</div><dl class="settlement-row-values"><div><dt>Original</dt><dd class="money">${cents(a.valor_original_centavos ?? a.valor_centavos)}</dd></div><div><dt>${a.sentido === 'a_receber' ? 'Recebido' : 'Pago'}</dt><dd class="money">${cents(a.liquidado_centavos ?? (closed ? a.valor_centavos : 0))}</dd></div><div><dt>Restante</dt><dd class="money">${cents(a.restante_centavos ?? (closed ? 0 : a.valor_centavos))}</dd></div></dl><div class="settlement-row-actions">${!closed ? `<button type="button" class="table-action" data-settle="${esc(a.id)}">${a.sentido === 'a_receber' ? 'Registrar recebimento' : 'Registrar pagamento'}</button>` : ''}<button type="button" class="table-action" data-edit="${esc(a.id)}">Editar</button></div>${history.length ? `<details class="provenance"><summary>Histórico de pagamentos (${history.length})</summary>${history.map((l) => `<div class="settlement-movement"><span>${a.sentido === 'a_receber' ? 'Recebido' : 'Pago'} · ${esc(dateLabel(l.data))}</span><b class="money">${cents(l.valor_centavos)}</b><span class="tag ${l.anulado ? 'amber' : 'green'}">${l.anulado ? 'Cancelado' : 'Registrado'}</span>${!l.anulado ? `<button class="table-action" data-edit="${esc(l.id)}">Corrigir</button>` : ''}</div>`).join('')}</details>` : ''}</article>`;
              })
              .join('')}</div></section>`;
          })
          .join('');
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
