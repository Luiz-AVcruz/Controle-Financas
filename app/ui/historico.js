window.FinancasHistorico = function ({ root, invoke, esc, humanPreview, resumirPrevia, errorText }) {
  async function loadHistory() {
    root.innerHTML = '<p role="status">Carregando histórico…</p>';
    try {
      const rows = await invoke('dados', { acao: 'historico' });
      root.innerHTML = `<h2>Histórico de alterações</h2>
        <label class="field"><span>Pesquisar por registro, lote ou motivo</span><input type="search"></label>
        <p class="muted" role="status"></p><div class="plain-list"></div>
        <button class="button" type="button">Mostrar mais</button>`;
      const input = root.querySelector('input'),
        more = root.querySelector('button');
      let limit = 25;
      const label = (item) => item.depois.descricao || item.depois.nome || item.depois.professor || item.tipo;
      function render() {
        const query = input.value.trim().toLocaleLowerCase('pt-BR');
        const found = rows.filter((item) =>
          [label(item), item.id, item.lote, item.motivo, item.tipo].some((value) =>
            value.toLocaleLowerCase('pt-BR').includes(query),
          ),
        );
        root.querySelector('[role=status]').textContent =
          `${found.length} ${found.length === 1 ? 'alteração' : 'alterações'} · mais recentes primeiro`;
        more.hidden = limit >= found.length;
        root.querySelector('.plain-list').innerHTML = found
          .slice(0, limit)
          .map(
            (item) => `
          <details class="provenance">
            <summary>${esc(label(item))} · versão ${esc(item.versao)} · ${esc(new Date(item.instante).toLocaleString('pt-BR'))}</summary>
            <p>${esc(item.motivo)}</p>
            <pre>${esc(humanPreview(resumirPrevia([item])[0]))}</pre>
            <p class="muted data-path">Registro ${esc(item.id)} · Lote ${esc(item.lote)}</p>
          </details>`,
          )
          .join('');
      }
      input.oninput = () => {
        limit = 25;
        render();
      };
      more.onclick = () => {
        limit += 25;
        render();
      };
      render();
    } catch (error) {
      root.textContent = errorText(error);
    }
  }
  loadHistory();
};
