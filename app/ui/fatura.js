window.FinancasFatura = function ({
  $,
  invoke,
  esc,
  cents,
  dateLabel,
  inputMoney,
  parseMoney,
  validOfxShare,
  showReview,
  setNotice,
  errorText,
}) {
  let importacao = null;
  let escolhas = new Map(),
    somentePendentes = false;
  const chaveLinha = (l) => l.identidade;
  function guardarEscolhas() {
    if (!importacao) return;
    escolhas.clear();
    for (const row of $('#import-rows').querySelectorAll('[data-ofx-row]')) {
      const get = (name) => $(`[data-ofx="${name}"]`, row),
        acao = get('acao')?.value;

      const personal = get('pessoal');
      escolhas.set(chaveLinha(importacao.linhas[Number(row.dataset.ofxRow)]), {
        acao,
        pessoal_centavos: personal?.value ?? null,
        registro: get('registro')?.value || null,
        previsao: get('previsao')?.value || null,
      });
    }
  }
  function openImport() {
    importacao = null;
    escolhas.clear();
    somentePendentes = false;
    $('#import-file-form').reset();
    $('#import-file-form button').hidden = false;
    $('#import-file-form').hidden = false;
    $('#import-review-form').hidden = true;
    $('#import-dialog').showModal();
  }
  const acoesOfx = {
    cobranca: 'Cobrança',
    estorno: 'Estorno',
    desconto: 'Desconto',
    juros: 'Juros',
    ajuste: 'Outro ajuste',
    pagamento: 'Pagamento da fatura',
    pendente: 'Revisar depois',
    manter: 'Manter lançamento registrado',
    vincular: 'Conciliar com lançamento registrado',
  };
  const ofxOption = (value, label, selected = false) =>
    `<option value="${esc(value)}" ${selected ? 'selected' : ''}>${esc(label)}</option>`;
  function renderImport() {
    const { arquivo, linhas, previsoes } = importacao;
    $('#import-filename').textContent = `${arquivo} · vencimento ${dateLabel(importacao.vencimento)}`;
    $('#import-rows').innerHTML =
      `<p id="import-progress" role="status" aria-live="polite"></p><label><input id="import-pending-only" type="checkbox" ${somentePendentes ? 'checked' : ''}> Mostrar somente pendências</label>` +
      linhas
        .map((linha, i) => {
          const valor = linha.valor_integral_centavos;
          const acoes = linha.existente
            ? linha.conflito
              ? ['pendente']
              : ['manter']
            : valor > 0
              ? ['cobranca', 'juros', 'ajuste']
              : valor < 0
                ? ['estorno', 'desconto', 'ajuste', 'pagamento']
                : [];
          if (!linha.existente) {
            if (linha.candidatos.length) acoes.push('vincular');
            acoes.push('pendente');
          }
          const saved = escolhas.get(chaveLinha(linha));
          const atual =
            saved?.acao && acoes.includes(saved.acao)
              ? saved.acao
              : linha.existente && !linha.conflito
                ? 'manter'
                : linha.sugestao;
          const registros = linha.candidatos.map((c) => ofxOption(c.id, c.descricao));
          const previstas = previsoes.map((p, n) =>
            ofxOption(
              n,
              `${p.descricao}${p.parcela ? ` · parcela ${p.parcela}` : ''}${p.data ? ` · ${dateLabel(p.data)}` : ''} · ${Number.isSafeInteger(p.valor_integral_centavos) ? inputMoney(p.valor_integral_centavos) : 'valor a confirmar'}`,
            ),
          );
          return `<section class="import-row" data-ofx-row="${i}" aria-labelledby="ofx-item-${i}">
        <h3 id="ofx-item-${i}">${esc(linha.descricao)}</h3><p class="muted">${esc(dateLabel(linha.data))} · ${cents(valor)}</p>
        ${linha.conflito ? '<p class="muted">O valor ou a data diferem do já registrado. Confira o lançamento antes de conciliar.</p>' : ''}
        ${
          linha.revisar_fitid
            ? `<p class="muted">Já existe outra linha com o mesmo identificador neste cartão. Confira se é uma correção ou uma cobrança diferente antes de classificar.</p>
          ${linha.registros_fitid_suspeitos?.length ? `<ul class="muted">${linha.registros_fitid_suspeitos.map((r) => `<li>${esc(r.descricao)} · ${esc(dateLabel(r.data))} · ${cents(r.valor_centavos)}</li>`).join('')}</ul>` : ''}`
            : ''
        }
        <div class="form-fields">
          <label class="field"><span>Classificação</span><select data-ofx="acao" required>
            ${ofxOption('', 'Escolha')}${acoes.map((a) => ofxOption(a, acoesOfx[a], a === atual)).join('')}
          </select></label>
          ${
            linha.existente
              ? `<div class="field"><span>Sua parte registrada</span><b>${cents(linha.pessoal_centavos)}</b></div>`
              : `<label class="field" data-ofx-field="pessoal" hidden><span>Sua parte em reais</span><input data-ofx="pessoal" inputmode="decimal" placeholder="A confirmar"></label>`
          }
          ${registros.length ? `<label class="field span-2" data-ofx-field="registro" hidden><span>Lançamento existente</span><select data-ofx="registro">${ofxOption('', 'Escolha o registro')}${registros.join('')}</select></label><p class="muted">Há vínculos possíveis. Confira o lançamento antes de criar uma nova despesa.</p>` : ''}
          ${previstas.length ? `<label class="field span-2" data-ofx-field="previsao" hidden><span>Previsão relacionada (opcional)</span><select data-ofx="previsao">${ofxOption('', 'Sem vínculo')}${previstas.join('')}</select></label>` : ''}
        </div>
      </section>`;
        })
        .join('');
    $('#import-rows')
      .querySelectorAll('[data-ofx-row]')
      .forEach((row) => {
        const saved = escolhas.get(chaveLinha(linhas[Number(row.dataset.ofxRow)]));
        if (!saved) return;
        const select = $('[data-ofx="acao"]', row);
        if ([...select.options].some((o) => o.value === saved.acao)) select.value = saved.acao;
        for (const [name, value] of [
          ['pessoal', saved.pessoal_centavos],
          ['registro', saved.registro],
          ['previsao', saved.previsao],
        ]) {
          const input = $(`[data-ofx="${name}"]`, row);
          if (input && value != null) input.value = String(value);
        }
      });
    $('#import-file-form button').hidden = true;
    $('#import-review-form').hidden = false;
    updateImport();
  }
  function updateImport() {
    if (!importacao) return;
    let subtotal = 0,
      pendentes = 0,
      revisadas = 0;
    for (const row of $('#import-rows').querySelectorAll('[data-ofx-row]')) {
      const linha = importacao.linhas[Number(row.dataset.ofxRow)];
      const acao = $('[data-ofx="acao"]', row).value;
      const ativo = {
        pessoal: ['cobranca', 'estorno', 'desconto', 'juros', 'ajuste'].includes(acao),
        registro: acao === 'vincular',
        previsao: acao === 'cobranca',
      };
      for (const field of row.querySelectorAll('[data-ofx-field]')) {
        field.hidden = !ativo[field.dataset.ofxField];
        const input = field.querySelector('select,input');
        input.disabled = field.hidden;
        input.required = !field.hidden && field.dataset.ofxField === 'registro';
      }
      const valid = validOfxShare(row.querySelector('[data-ofx="pessoal"]'), linha.valor_integral_centavos);
      const complete =
        !!acao &&
        acao !== 'pendente' &&
        valid &&
        (acao !== 'vincular' || !!row.querySelector('[data-ofx="registro"]')?.value);
      row.classList.toggle('ofx-reviewed', somentePendentes && complete);
      if (complete) revisadas++;
      else pendentes++;
      if (complete && acao !== 'pagamento') subtotal += linha.valor_integral_centavos;
    }
    const diferenca = importacao.saldo_centavos - subtotal;
    $('#import-progress').textContent =
      `${revisadas} de ${importacao.linhas.length} linhas classificadas · ${pendentes} pendentes`;
    $('#import-totals').textContent =
      `Itens conciliados: ${inputMoney(subtotal)} · Saldo do OFX: ${inputMoney(importacao.saldo_centavos)}${diferenca ? ` · Diferença: ${inputMoney(diferenca)}` : ''}${pendentes ? ` · Linhas pendentes: ${pendentes}` : ''}`;
    $('#import-difference').hidden = !diferenca;
    const aceite = $('#import-review-form').elements.aceitar_diferenca;
    aceite.required = !!diferenca;
    aceite.checked = false;
  }
  let importando = false;
  async function readImport(acao) {
    if (importando) return;
    importando = true;
    try {
      guardarEscolhas();
      const vencimento = $('#import-file-form').elements.vencimento.value;
      const res = await invoke('importar_ofx', { acao, pedido: { vencimento } });
      if (res.cancelado) return;
      if (res.ja_importado) {
        $('#import-dialog').close();
        setNotice('Este OFX já está registrado.');
        return;
      }
      if (
        importacao &&
        (importacao.sha256 !== res.sha256 ||
          importacao.linhas.map(chaveLinha).join('\n') !== res.linhas.map(chaveLinha).join('\n'))
      ) {
        setNotice(
          'O arquivo ou suas linhas mudaram. A revisão anterior foi preservada; feche a importação para começar outra.',
          'error',
        );
        return;
      }
      if (importacao && JSON.stringify(importacao.previsoes) !== JSON.stringify(res.previsoes)) {
        for (const saved of escolhas.values()) saved.previsao = null;
        setNotice('As previsões mudaram. Confira os vínculos da fatura novamente.', 'error');
      } else setNotice('');
      importacao = { ...res, vencimento };
      renderImport();
      $('#import-pending-only').focus();
    } catch (err) {
      setNotice(errorText(err), 'error');
    } finally {
      importando = false;
    }
  }
  async function submitImport(e) {
    e.preventDefault();
    if (!importacao || importando) return;
    importando = true;
    try {
      const form = e.currentTarget;
      const linhas = [...form.querySelectorAll('[data-ofx-row]')].map((row) => {
        const acao = $('[data-ofx="acao"]', row).value;
        const escolha = { acao };
        for (const [nome, prop] of [
          ['pessoal', 'pessoal_centavos'],
          ['registro', 'registro'],
          ['previsao', 'previsao'],
        ]) {
          const input = $(`[data-ofx="${nome}"]`, row);
          if (input && !input.disabled && input.value.trim()) {
            escolha[prop] =
              nome === 'pessoal'
                ? parseMoney(input.value)
                : nome === 'previsao'
                  ? Number(input.value)
                  : input.value;
          }
        }
        return escolha;
      });
      const { vencimento, revisao } = importacao;
      if ($('#import-file-form').elements.vencimento.value !== vencimento)
        throw Error('O vencimento mudou. Releia o arquivo.');
      const pedido = {
        sha256: importacao.sha256,
        vencimento,
        revisao,
        linhas,
        aceitar_diferenca: form.elements.aceitar_diferenca.checked,
      };
      showReview(
        await invoke('importar_ofx', { acao: 'preparar', pedido }),
        `Importar ${importacao.arquivo}`,
      );
    } catch (err) {
      setNotice(errorText(err), 'error');
    } finally {
      importando = false;
    }
  }
  function setupImport() {
    $('#import-file-form').addEventListener('submit', (e) => {
      e.preventDefault();
      readImport(importacao ? 'reler' : 'escolher');
    });
    $('#reread-import').addEventListener('click', () => readImport('reler'));
    $('#import-rows').addEventListener('input', (e) => {
      if (e.target.matches('[data-ofx="pessoal"]')) updateImport();
    });
    $('#import-rows').addEventListener('change', (e) => {
      if (e.target.matches('[data-ofx="acao"],[data-ofx="registro"]')) updateImport();
      if (e.target.matches('#import-pending-only')) {
        somentePendentes = e.target.checked;
        updateImport();
      }
    });
    $('#import-review-form').addEventListener('submit', submitImport);
    $('#import-dialog').addEventListener('close', () => {
      importacao = null;
      escolhas.clear();
      invoke?.('importar_ofx', { acao: 'cancelar', pedido: {} }).catch(() => {});
    });
  }

  setupImport();
  return { abrir: openImport, mes: () => importacao?.vencimento.slice(0, 7) };
};
