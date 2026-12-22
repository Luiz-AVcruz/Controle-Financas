/* Cadastro e cobrança de serviços avulsos com a revisão comum do aplicativo. */
window.FinancasServicos = (() => {
  let abrirCobranca = () => {};
  const reais = (n) => (Number.isSafeInteger(n) ? (n / 100).toFixed(2).replace('.', ',') : '');
  const situacoes = { prevista: 'Prevista', realizada: 'Realizada', nao_aconteceu: 'Não aconteceu' };

  function wire(ctx, servicos, sessoes, filtro) {
    const { state, content, mes, prepare, esc, cents, dateLabel, parseMoney, setNotice, categoryOptions } =
      ctx;
    const dialog = content.querySelector('#service-dialog');
    if (!dialog) return;
    const form = dialog.querySelector('form');
    const fields = dialog.querySelector('#service-fields');
    const title = dialog.querySelector('h2');
    const hoje = () => {
      const now = new Date();
      return [now.getFullYear(), now.getMonth() + 1, now.getDate()]
        .map((x, i) => String(x).padStart(i ? 2 : 4, '0'))
        .join('-');
    };
    const dataInicial = () => (mes === hoje().slice(0, 7) ? hoje() : `${mes}-01`);
    const field = (label, name, value = '', type = 'text', attrs = '') =>
      `<label class="field"><span>${label}</span><input type="${type}" name="${name}" value="${esc(value)}" ${attrs}></label>`;
    const select = (label, name, options, attrs = '') =>
      `<label class="field"><span>${label}</span><select name="${name}" ${attrs}>${options}</select></label>`;
    const option = (value, label, selected = false) =>
      `<option value="${esc(value)}"${selected ? ' selected' : ''}>${esc(label)}</option>`;
    const unidades = (unidade) =>
      select(
        'Forma de cobrança',
        'unidade',
        option('sessao', 'Por sessão', unidade === 'sessao') + option('hora', 'Por hora', unidade === 'hora'),
      );
    const preco = (n) => field('Tarifa em reais', 'valor', reais(n), 'text', 'required inputmode="decimal"');
    let current;
    const show = (kind, record, label, html) => {
      current = { kind, record };
      title.textContent = label;
      fields.innerHTML = html;
      if (!dialog.open) dialog.showModal();
      fields.querySelector('input,select')?.focus();
    };

    function cadastro(s) {
      show(
        'servico',
        s,
        s ? 'Editar serviço' : 'Novo serviço',
        field('Nome do serviço', 'descricao', s?.descricao, 'text', 'required maxlength="100"') +
          field('Profissional (opcional)', 'profissional', s?.profissional) +
          unidades(s?.unidade) +
          preco(s?.tarifa_centavos) +
          select('Categoria', 'categoria_id', categoryOptions(s?.categoria_id)),
      );
    }

    function sessao(s) {
      const escolha = s?.servico || (servicos.some((p) => p.id === filtro) ? filtro : servicos[0]?.id);
      const perfil = servicos.find((p) => p.id === escolha);
      if (!perfil) return cadastro();
      const pagamentos = s?.cobranca_id ? state.registros[s.cobranca_id]?.dados : null;
      show(
        'sessao',
        s,
        s ? 'Editar sessão' : 'Agendar sessão',
        select(
          'Serviço',
          'servico',
          servicos.map((p) => option(p.id, p.descricao, p.id === escolha)).join(''),
          s ? 'disabled' : 'required',
        ) +
          field('Data', 'data', s?.data || dataInicial(), 'date', 'required') +
          select(
            'Situação',
            'estado',
            Object.entries(situacoes)
              .map(([value, label]) => option(value, label, value === (s?.estado || 'prevista')))
              .join(''),
          ) +
          unidades(s?.unidade || perfil.unidade) +
          preco(s?.tarifa_centavos ?? perfil.tarifa_centavos) +
          `<div class="form-fields span-2 service-duration">${field('Horas', 'horas', Math.floor((s?.minutos ?? 60) / 60), 'number', 'min="0" step="1" required')}${field('Minutos', 'minutos', (s?.minutos ?? 60) % 60, 'number', 'min="0" max="59" step="1" required')}</div>` +
          '<output class="span-2" id="service-estimate" aria-live="polite"></output>' +
          (pagamentos
            ? `<p class="span-2">Cobrança vinculada de ${cents(pagamentos.valor_centavos)} em ${esc(dateLabel(pagamentos.data))}.</p>`
            : s
              ? `<button class="button span-2" id="service-charge" type="button">Registrar cobrança</button>`
              : ''),
      );
      function mostrarDuracao() {
        const hora = form.elements.unidade.value === 'hora';
        const duration = fields.querySelector('.service-duration');
        duration.hidden = !hora;
        duration.querySelectorAll('input').forEach((i) => (i.disabled = !hora));
        atualizarEstimativa();
      }
      function atualizarEstimativa() {
        const out = fields.querySelector('#service-estimate');
        try {
          const e = form.elements,
            tarifa = BigInt(parseMoney(e.valor.value));
          const minutos = BigInt(60 * Number(e.horas.value) + Number(e.minutos.value));
          const total = e.unidade.value === 'hora' ? (tarifa * minutos + 30n) / 60n : tarifa;
          out.textContent =
            total > 0n && total <= BigInt(Number.MAX_SAFE_INTEGER)
              ? `Estimativa da sessão · ${cents(Number(total))}`
              : '';
        } catch {
          out.textContent = '';
        }
      }
      mostrarDuracao();
      form.elements.unidade.onchange = mostrarDuracao;
      for (const nome of ['valor', 'horas', 'minutos']) form.elements[nome].oninput = atualizarEstimativa;
      if (!s)
        form.elements.servico.onchange = () => {
          const novo = servicos.find((p) => p.id === form.elements.servico.value);
          if (!novo) return;
          form.elements.unidade.value = novo.unidade;
          form.elements.valor.value = reais(novo.tarifa_centavos);
          mostrarDuracao();
        };
      fields.querySelector('#service-charge')?.addEventListener('click', () => cobranca(s));
    }

    function cobranca(s) {
      if (!s || s.cobranca_id) return;
      const vinculadasAulas = new Set(
        Object.values(state.registros)
          .filter((r) => r.tipo === 'movimento_aulas' && !r.dados.anulado)
          .map((r) => r.dados.cobranca),
      );
      const existentes = Object.entries(state.registros)
        .filter(([id, r]) => {
          const x = r.dados;
          return (
            r.tipo === 'cobranca' &&
            !x.anulado &&
            x.moeda === 'BRL' &&
            x.valor_centavos > 0 &&
            x.valor_centavos === x.pessoal_centavos &&
            ['documentada', 'informada'].includes(x.evidencia) &&
            !x.compra &&
            !x.compromisso &&
            !x.previsao &&
            !x.aulas &&
            !x.sessao_servico &&
            !vinculadasAulas.has(id)
          );
        })
        .sort((a, b) => b[1].dados.data.localeCompare(a[1].dados.data));
      show(
        'cobranca',
        s,
        `Cobrança · ${s.descricao}`,
        select(
          'Origem da cobrança',
          'cobranca_id',
          option('', 'Criar lançamento') +
            existentes
              .map(([id, r]) =>
                option(
                  id,
                  `${r.dados.descricao} · ${reais(r.dados.valor_centavos)} · ${dateLabel(r.dados.data)}`,
                ),
              )
              .join(''),
        ) +
          `<div class="form-fields span-2" id="service-charge-fields">${field('Data da cobrança', 'data', hoje(), 'date', 'required')}${field('Valor cobrado em reais', 'valor', reais(s.valor_centavos), 'text', 'required inputmode="decimal"')}${select('Meio', 'meio', option('direto', 'Direto') + option('cartao', 'Cartão'))}${field('Vencimento da fatura', 'vencimento', '', 'date')}</div>`,
      );
      function ajustarFormulario() {
        const existente = !!form.elements.cobranca_id.value;
        const bloco = fields.querySelector('#service-charge-fields');
        bloco.hidden = existente;
        bloco.querySelectorAll('input,select').forEach((el) => (el.disabled = existente));
        const cartao = !existente && form.elements.meio.value === 'cartao';
        form.elements.vencimento.required = cartao;
        form.elements.vencimento.disabled = !cartao;
        form.elements.vencimento.closest('label').hidden = !cartao;
      }
      ajustarFormulario();
      form.elements.cobranca_id.onchange = ajustarFormulario;
      form.elements.meio.onchange = ajustarFormulario;
    }

    abrirCobranca = (id) => cobranca(sessoes.find((s) => s.id === id));
    dialog.querySelector('#service-close').onclick = () => dialog.close();
    dialog.querySelector('#service-cancel').onclick = () => dialog.close();
    content.querySelector('#new-service').onclick = () => cadastro();
    content.querySelector('#new-service-session').onclick = () => sessao();
    content
      .querySelectorAll('[data-service-profile]')
      .forEach((b) => (b.onclick = () => cadastro(servicos.find((s) => s.id === b.dataset.serviceProfile))));
    content
      .querySelectorAll('[data-service-session]')
      .forEach((b) => (b.onclick = () => sessao(sessoes.find((s) => s.id === b.dataset.serviceSession))));
    form.onsubmit = async (event) => {
      event.preventDefault();
      try {
        const data = new FormData(form);
        const { kind, record } = current;
        const pedido = record ? { id: record.id, versao: record.versao } : {};
        if (kind === 'servico') {
          Object.assign(pedido, {
            operacao: 'salvar_servico',
            descricao: data.get('descricao').trim(),
            profissional: data.get('profissional').trim(),
            unidade: data.get('unidade'),
            categoria_id: data.get('categoria_id') || null,
            tarifa_centavos: parseMoney(data.get('valor')),
          });
        } else if (kind === 'sessao') {
          const unidade = data.get('unidade');
          Object.assign(pedido, {
            operacao: 'salvar_sessao_servico',
            servico: record?.servico || data.get('servico'),
            data: data.get('data'),
            estado: data.get('estado'),
            unidade,
            tarifa_centavos: parseMoney(data.get('valor')),
          });
          if (unidade === 'hora')
            pedido.minutos = 60 * Number(data.get('horas')) + Number(data.get('minutos'));
        } else {
          pedido.operacao = 'cobrar_sessao_servico';
          const cid = data.get('cobranca_id');
          if (cid) Object.assign(pedido, { cobranca_id: cid, cobranca_versao: state.registros[cid].versao });
          else
            Object.assign(pedido, {
              data: data.get('data'),
              valor_centavos: parseMoney(data.get('valor')),
              meio: data.get('meio'),
              vencimento: data.get('vencimento'),
            });
        }
        let resumo = title.textContent;
        if (kind === 'sessao') {
          const perfil = servicos.find((p) => p.id === pedido.servico);
          resumo += ` · ${perfil.descricao} em ${dateLabel(pedido.data)}.`;
        }
        if (kind === 'cobranca' && pedido.cobranca_id) {
          const x = state.registros[pedido.cobranca_id].dados;
          resumo = `Vincular à sessão de ${record.descricao} a cobrança “${x.descricao}” de ${cents(x.valor_centavos)}, em ${dateLabel(x.data)}.`;
        }
        await prepare(pedido, resumo);
        dialog.close();
      } catch (err) {
        setNotice(err.message || String(err), 'error');
      }
    };
  }
  return { wire, openCharge: (id) => abrirCobranca(id) };
})();
