/* Cenários de planejamento: toda simulação é local e não grava despesas. */
window.FinancasPlanejamento = (() => {
  let ctx, cenarios=[], cenario=null, referencia=null, resultado=null, ativo=false, ocupado=false;
  let versao=0, versaoSimulacao=0, mesAberto='', comparar=false, todos=false, medida='pessoal', simulando=false;
  const hojeMes=()=>ctx.localToday().slice(0,7);
  const vazio=()=>{
    const saldo=ctx.state?.saldo_base?.parametros;
    return saldo?.mes>=hojeMes()
      ?{nome:'Novo cenário',inicio:saldo.mes,alteracoes:[],adicoes:[],saldo:{...saldo}}
      :{nome:'Novo cenário',inicio:hojeMes(),alteracoes:[],adicoes:[]};
  };
  const copiar=value=>JSON.parse(JSON.stringify(value));
  const serializar=value=>JSON.stringify(value);
  const dirty=()=>serializar(cenario)!==(referencia||serializar(vazio()));
  const ocupadoAgora=()=>ocupado||simulando;
  const mesNome=mes=>new Intl.DateTimeFormat('pt-BR',{month:'long',year:'numeric',timeZone:'UTC'}).format(new Date(`${mes}-15T12:00:00Z`));
  const cardMoney=value=>Number.isSafeInteger(value)?ctx.cents(value):'—';
  const esc=value=>ctx.esc(value);
  const err=value=>typeof value==='string'?value:(value?.message||JSON.stringify(value));

  function snapshot(value, persisted=false){
    const saved=copiar(value);
    cenario=copiar(saved);
    if(persisted&&cenario.inicio<hojeMes())cenario.inicio=hojeMes();
    cenario.alteracoes ||= [];
    cenario.adicoes ||= [];
    referencia=persisted?serializar(cenario):null;
    resultado=null;
    mesAberto='';comparar=false;todos=false;
  }
  function currentValid(next){return !!next&&/^\d{4}-(0[1-9]|1[0-2])$/.test(next.inicio||'')&&next.inicio>=hojeMes()}
  const medidas={pessoal:'Sua parte',integral:'Gasto total',cartao_integral:'No cartão'};
  const measure=(value,key=medida)=>cardMoney(value?.[key]);
  const changeAmount=(value,key=medida)=>{
    const amount=value?.[key];
    return Number.isSafeInteger(amount)&&amount>0?`+${ctx.cents(amount)}`:cardMoney(amount);
  };
  const editable=item=>item.previsto===true&&item.atual;
  function changedFor(item,scope){
    return cenario.alteracoes.find(a=>a.escopo===scope&&(scope==='serie'?a.origem===item.origem:a.chave===item.chave));
  }
  const itemMetric=()=>medida==='cartao_integral'?'integral':medida;
  const relevant=item=>medida!=='cartao_integral'||item.meio==='cartao';
  const known=(month,side)=>month.itens.some(item=>relevant(item)&&
    (Number.isSafeInteger(item[side]?.[itemMetric()])||side==='simulado'&&item.simulado===null));

  function renderDetails(month){
    const key=itemMetric();
    const items=month.itens.filter(relevant);
    const visible=items.filter(i=>i.simulado).sort((a,b)=>(b.simulado[key]??-Infinity)-(a.simulado[key]??-Infinity));
    const drivers=todos?visible:visible.slice(0,3);
    const changes=comparar?items.filter(i=>Boolean(i.atual)!==Boolean(i.simulado)||i.atual?.[key]!==i.simulado?.[key]):[];
    return `<section id="plan-month-detail" class="plan-month-detail" tabindex="-1">
      <div class="plan-detail-head"><h2>${esc(mesNome(month.mes))}</h2><strong class="money">${known(month,'simulado')?measure(month.simulado):'—'}</strong></div>
      ${comparar?`<p class="plan-comparison">Base <b>${known(month,'atual')?measure(month.atual):'—'}</b>
        <span>Diferença <b>${known(month,'atual')||known(month,'simulado')?changeAmount(month.diferenca):'—'}</b></span></p>`:''}
      ${month.simulado.parcial?'<p class="muted">Total parcial. Alguns valores são desconhecidos.</p>':''}
      ${visible.length?`<h3>${todos?'Gastos do mês':'Maiores gastos do mês'}</h3><ul class="plan-driver-list">${drivers.map(item=>`<li class="plan-driver-row">
        <div class="plan-entry-name"><strong>${esc(item.descricao)}</strong><small>${esc(ctx.dateLabel(item.data))} · ${item.previsto?'Previsto':'Lançado'}</small></div>
        <span class="money">${measure(item.simulado,key)}</span></li>`).join('')}</ul>`:
        '<p class="muted">Nenhum gasto nesta projeção para o mês selecionado.</p>'}
      ${visible.length>3?`<button type="button" class="table-action" data-plan-all aria-expanded="${todos}">${todos?'Ver maiores gastos':`Ver todos os gastos (${visible.length})`}</button>`:''}
      ${comparar?`<div class="plan-month-changes"><h3>Mudanças no mês</h3>
        ${changes.length?`<ul class="plan-driver-list">${changes.map(item=>`<li class="plan-driver-row"><strong>${esc(item.descricao)}</strong>
          <span class="money">${item.atual?measure(item.atual,key):'Adicionado'} → ${item.simulado?measure(item.simulado,key):'Retirado'}</span></li>`).join('')}</ul>`:
          '<p class="muted">Nenhuma mudança nesta medida.</p>'}</div>`:''}
    </section>`;
  }

  function renderForecast(month,months,disabled){
    const plotted=months.filter(m=>known(m,'simulado'));
    const peak=plotted.reduce((max,m)=>!max||m.simulado[medida]>max.simulado[medida]?m:max,null);
    const chart=window.FinancasGraficoMensal.render(months.map(m=>{
      const label=mesNome(m.mes);
      const scenario=known(m,'simulado')?m.simulado[medida]:null;
      const base=known(m,'atual')?m.atual[medida]:null;
      const amount=value=>value===null?'sem valor conhecido':cardMoney(value);
      const partial=value=>value.parcial?' (parcial)':'';
      const descricao=`${label}: cenário ${amount(scenario)}${partial(m.simulado)}${comparar?`, base ${amount(base)}${partial(m.atual)}`:''}`;
      return {mes:m.mes,rotulo:label.slice(0,3),descricao,valores:comparar?[base,scenario]:[scenario],marca:scenario===null?'—':m.simulado.parcial?'*':''};
    }),{selecionado:month.mes,esc,controles:'plan-month-detail',desabilitado:!!disabled});
    const accumulated=resultado.acumulado;
    return `<section class="plan-forecast" aria-labelledby="plan-forecast-title">
      <div class="plan-forecast-head">
        <div><h2 id="plan-forecast-title">Projeção de gastos</h2><p class="muted">${esc(mesNome(months[0].mes))} a ${esc(mesNome(months.at(-1).mes))}</p></div>
        <dl class="plan-kpis">
          <div><dt>${accumulated.simulado.parcial?'Total conhecido em 12 meses':'Total em 12 meses'}</dt><dd>${plotted.length?measure(accumulated.simulado):'—'}</dd></div>
          <div><dt>Mês mais caro${accumulated.simulado.parcial?' entre os valores conhecidos':''}</dt><dd>${peak?`${measure(peak.simulado)} <small>${esc(mesNome(peak.mes))}</small>`:'—'}</dd></div>
          ${comparar?`<div><dt>Diferença em 12 meses</dt><dd>${plotted.length||months.some(m=>known(m,'atual'))?changeAmount(accumulated.diferenca):'—'}</dd></div>`:''}
        </dl>
      </div>
      ${chart}
      <p class="plan-legend muted">${comparar?'<span><i class="monthly-chart-reference" aria-hidden="true"></i> Previsão da base</span>':''}<span><i class="monthly-chart-value" aria-hidden="true"></i> Projeção do cenário</span>
        ${months.some(m=>!known(m,'simulado'))?'<span>— Sem valor conhecido</span>':''}
        ${accumulated.simulado.parcial||comparar&&accumulated.atual.parcial?'<span>* Valores parciais</span>':''}</p>
      ${comparar?`<details class="plan-compare"><summary>Diferenças por mês</summary><div class="table-wrap"><table>
        <thead><tr><th>Mês</th><th class="numeric">Base</th><th class="numeric">Cenário</th><th class="numeric">Diferença</th></tr></thead>
        <tbody>${months.map(m=>{
          const base=known(m,'atual'),scenario=known(m,'simulado');
          return `<tr><th scope="row">${esc(mesNome(m.mes))}${m.atual.parcial||m.simulado.parcial?' <span class="tag amber">Parcial</span>':''}</th><td class="numeric">${base?measure(m.atual):'—'}</td><td class="numeric">${scenario?measure(m.simulado):'—'}</td><td class="numeric">${base||scenario?changeAmount(m.diferenca):'—'}</td></tr>`;
        }).join('')}</tbody></table></div></details>`:''}
    </section>`;
  }
  function renderBalance(saldo, parametros, formato, disabled='', base=false){
    const {esc,cents}=formato;
    const vencido=parametros&&!saldo;
    const pontos=saldo?.meses.map(linha=>({
      mes:linha.mes, rotulo:mesNome(linha.mes).slice(0,3), valores:[linha.saldo_centavos],
      descricao:`${mesNome(linha.mes)} · ${cents(linha.saldo_centavos)}`
    }));
    return `<section class="panel panel-pad plan-balance" aria-labelledby="plan-balance-title">
      <div class="section-head"><h2 id="plan-balance-title" tabindex="-1">Saldo projetado</h2>
        <button type="button" class="button" data-plan-balance ${disabled}>${saldo?'Editar saldo e renda':'Informar saldo e renda'}</button></div>
      ${saldo?`
        ${saldo.primeiro_negativo?`<p class="plan-balance-status"><strong class="amount-negative">Primeiro mês no negativo: ${esc(mesNome(saldo.primeiro_negativo))}</strong></p>`:''}
        <p class="muted">Saldo inicial de ${cents(saldo.inicial_centavos)} · Renda líquida estimada de ${cents(saldo.renda_mensal_centavos)} por mês.</p>
        ${saldo.meses.at(-1).parcial?'<p class="muted">Projeção parcial. Há gastos ou créditos com valor pessoal a confirmar.</p>':''}
        ${window.FinancasGraficoMensal.render(pontos,{selecionado:pontos[0].mes,esc,controles:'balance-graph-value',saldo:true,desabilitado:!!disabled})}
        <p class="horizon-chart-summary"><strong id="balance-graph-value" aria-live="polite">${esc(pontos[0].descricao)}</strong><span>Linha de referência: R$ 0</span></p>
        ${base?'<details class="plan-compare"><summary>Ver tabela dos 12 meses</summary>':''}
        <div class="table-wrap"><table aria-label="Saldo projetado ao fim de cada mês">
          <thead><tr><th scope="col">Mês</th><th scope="col" class="numeric">Gasto previsto</th><th scope="col" class="numeric">Saldo ao fim do mês</th></tr></thead>
          <tbody>${saldo.meses.map(linha=>`<tr><th scope="row">${esc(mesNome(linha.mes))}</th>
            <td class="numeric money">${cents(linha.gasto_centavos)}</td>
            <td class="numeric money ${linha.saldo_centavos<0?'amount-negative':''}">${cents(linha.saldo_centavos)}</td></tr>`).join('')}</tbody>
        </table></div>${base?'</details>':''}`:
        `<p class="muted">${vencido?'Informe o saldo disponível no início do novo mês de referência.':'Informe quanto você tem disponível no início do período e quanto espera receber por mês.'}</p>`}
    </section>`;
  }
  function wireBalanceChart(root){
    const botoes=root.querySelectorAll('[data-balance-month]');
    const valor=root.querySelector('#balance-graph-value');
    botoes.forEach(botao=>botao.addEventListener('click',()=>{
      botoes.forEach(item=>item.setAttribute('aria-pressed',String(item===botao)));
      valor.textContent=botao.getAttribute('aria-label');
    }));
  }
  function semEfeito(){
    const keys=resultado?.sem_efeito||[];
    if(!keys.length)return '';
    const labels=new Map((resultado.meses||[]).flatMap(m=>m.itens||[]).map(i=>[i.chave,i.descricao]));
    return `<section class="panel panel-pad plan-no-effect"><h3>Regras sem efeito (${keys.length})</h3><p class="muted">Estas regras não alteraram nenhum item nos 12 meses simulados.</p><ul>${keys.map(key=>{const rule=cenario.alteracoes.find(a=>a.chave===key),label=labels.get(key)||rule?.descricao||sourceDescription(rule?.origem)||key;return `<li>${esc(label)}</li>`}).join('')}</ul></section>`;
  }
  function sourceDescription(origin){
    const record=ctx.state?.registros?.[origin];
    return record?.dados?.descricao||record?.dados?.professor||'';
  }
  function draftItems(){
    const additions=(cenario.adicoes||[]).map((item,index)=>`<li><span>${esc(item.descricao)} · ${esc(({pontual:'Pontual · direto',fatura:'Extra de fatura · cartão',assinatura:'Assinatura',parcelado:'Parcelado'})[item.tipo]||item.tipo)} · ${esc(ctx.dateLabel(item.data))} · ${ctx.cents(item.integral)}</span><span class="inline-actions"><button type="button" class="table-action" data-plan-edit-add="${index}">Editar</button><button type="button" class="table-action" data-plan-remove-add="${index}">Remover</button></span></li>`);
    const alterations=(cenario.alteracoes||[]).map((item,index)=>{
      const target=(resultado?.meses||[]).flatMap(m=>m.itens||[]).find(row=>row.chave===item.chave);
      const scope=item.escopo==='serie'?'série':'item';
      const action=item.acao==='remover'?'remover previsão':'alterar valor';
      return `<li><span>${esc(target?.descricao||item.descricao||sourceDescription(item.origem)||item.chave)} · ${scope} · ${action}</span><span class="inline-actions">${target&&editable(target)?`<button type="button" class="table-action" data-plan-edit="${esc(target.chave)}">Editar</button>`:''}<button type="button" class="table-action" data-plan-remove-rule="${index}">Desfazer regra</button></span></li>`;
    });
    const all=[...additions,...alterations];
    return all.length?`<details class="plan-draft-list panel panel-pad" data-plan-changes><summary>Alterações na simulação (${all.length})</summary><ul>${all.join('')}</ul></details>`:'';
  }
  function draw(error=''){
    if(!ativo||!ctx?.content)return;
    const months=resultado?.meses||[];
    const month=months.find(m=>m.mes===mesAberto)||months[0];
    if(month)mesAberto=month.mes;
    const disabled=ocupadoAgora()?'disabled':'';
    const metricOptions=Object.entries(medidas).map(([key,label])=>`<option value="${key}" ${key===medida?'selected':''}>${label}</option>`).join('');
    const comparisonOpen=ctx.content.querySelector('.plan-compare')?.open;
    ctx.content.innerHTML=`<section class="plan-page">
      ${error?`<p class="plan-error" role="alert">${esc(error)} ${month?'':`<span class="inline-actions"><button type="button" class="table-action" data-plan-retry>Tentar de novo</button>${cenario?'<button type="button" class="table-action" data-plan-scenarios>Abrir cenários</button>':''}</span>`}</p>`:''}
      ${month?`<header class="plan-bar">
        <label class="field"><span>Valores</span><select data-plan-measure ${disabled}>${metricOptions}</select></label>
        <div class="plan-actions">
          <button type="button" class="button quiet" data-plan-scenarios ${disabled}>Cenários</button>
          <button type="button" class="button quiet" data-plan-comparison aria-pressed="${comparar}" ${disabled}>Comparar mudanças</button>
          <button type="button" class="button" data-plan-manage ${disabled}>Alterar previsões</button>
          <button type="button" class="button primary" data-plan-add ${disabled}>Adicionar gasto</button>
        </div>
      </header>
      ${cenario.id||dirty()?`<p class="muted plan-scenario-status">${cenario.id?esc(cenario.nome):'Simulação'}${dirty()?' · mudanças por salvar':''}</p>`:''}
      ${renderBalance(resultado.saldo_projetado,cenario.saldo,ctx,disabled)}${renderForecast(month,months,disabled)}${renderDetails(month)}
      `:!error?'<div class="loading" role="status">Calculando gastos…</div>':''}
      <dialog class="dialog plan-dialog" data-plan-dialog aria-labelledby="plan-dialog-title">
      <form data-plan-form><div class="dialog-head"><h2 id="plan-dialog-title"></h2><button type="button" class="icon-button" data-plan-close aria-label="Fechar">×</button></div>
      <div class="form-fields" data-plan-fields></div><p class="plan-error" data-plan-error role="alert" hidden></p>
      <div class="dialog-actions" data-plan-dialog-actions><button type="button" class="button quiet" data-plan-close>Cancelar</button><button type="submit" class="button primary" data-plan-submit>Salvar</button></div></form></dialog>
    </section>`;
    window.FinancasGraficoMensal.apply(ctx.content);
    if(comparisonOpen&&comparar)ctx.content.querySelector('.plan-compare')?.setAttribute('open','');
    wire();
    if(error&&!month)ctx.content.querySelector(cenario?'[data-plan-scenarios]':'[data-plan-retry]')?.focus({preventScroll:true});
  }

  function changedItem(key){return (resultado?.meses||[]).flatMap(m=>m.itens).find(i=>i.chave===key)}

  function wire(){
    const root=ctx.content;
    const bind=(selector,handler)=>root.querySelector(selector)?.addEventListener('click',handler);
    bind('[data-plan-retry]',listAndDraw);
    bind('[data-plan-scenarios]',openScenarios);
    bind('[data-plan-add]',()=>openAddition());
    bind('[data-plan-balance]',openBalance);
    bind('[data-plan-manage]',()=>openManage());
    bind('[data-plan-comparison]',()=>{comparar=!comparar;draw();root.querySelector('[data-plan-comparison]').focus()});
    bind('[data-plan-all]',()=>{todos=!todos;draw();root.querySelector('[data-plan-all]')?.focus()});
    root.querySelector('[data-plan-measure]')?.addEventListener('change',e=>{
      medida=e.target.value;draw();root.querySelector('[data-plan-measure]').focus();
    });
    wireBalanceChart(root);
    root.querySelectorAll('.monthly-chart-month[data-month]').forEach(button=>button.onclick=()=>{
      mesAberto=button.dataset.month;todos=false;draw();
      root.querySelector(`.monthly-chart-month[data-month="${mesAberto}"]`).focus();
    });
    root.querySelectorAll('[data-plan-close]').forEach(button=>button.onclick=()=>root.querySelector('[data-plan-dialog]').close());
    root.querySelector('[data-plan-form]').onsubmit=submitDialog;
  }

  function wireUndo(root){
    root.querySelectorAll('[data-plan-remove-add]').forEach(button=>button.onclick=()=>removeAt('adicoes',Number(button.dataset.planRemoveAdd)));
    root.querySelectorAll('[data-plan-remove-rule]').forEach(button=>button.onclick=()=>removeAt('alteracoes',Number(button.dataset.planRemoveRule)));
  }

  async function listAndDraw(){
    const request=++versao;
    ctx.content.innerHTML='<div class="loading"><span class="spinner"></span>Carregando cenários…</div>';
    try{
      const data=await ctx.invoke('planejamento',{pedido:{acao:'listar'}});
      if(request!==versao||!ativo)return;
      cenarios=Array.isArray(data?.cenarios)?data.cenarios:[];
      if(!cenario)snapshot(vazio());
      else if(cenario.id){
        const latest=cenarios.find(s=>s.id===cenario.id);
        if(latest&&!dirty())snapshot(latest,true);
      }
      await simulate();
    }catch(e){if(request===versao&&ativo)draw(`Falha ao carregar cenários: ${err(e)}`)}
  }
  async function simulate(next=cenario,editor=null,month=mesAberto){
    if(!ativo||!next||!currentValid(next))return false;
    const request=++versaoSimulacao;
    simulando=true;
    if(!editor)draw();
    try{
      const value=await ctx.invoke('planejamento',{pedido:{acao:'simular',cenario:copiar(next)}});
      if(request!==versaoSimulacao||!ativo)return false;
      cenario=next;resultado=value;simulando=false;
      mesAberto=month;
      draw();
      return true;
    }catch(e){
      if(request!==versaoSimulacao||!ativo)return false;
      simulando=false;
      if(editor)throw e;
      draw(`Falha ao simular: ${err(e)}`);
      return false;
    }
  }
  async function save(nome,dialog){
    const request=versao;
    const saved=await ctx.invoke('planejamento',{pedido:{acao:'salvar',cenario:{...copiar(cenario),nome}}});
    if(request!==versao||!ativo)return;
    const value=saved.cenario||saved;
    cenarios=[value,...cenarios.filter(s=>s.id!==value.id)];
    cenario=copiar(value);referencia=serializar(cenario);ocupado=false;
    dialog.close();draw();ctx.content.querySelector('[data-plan-scenarios]')?.focus();
  }
  async function loadScenario(id){
    if(!id||ocupadoAgora())return;
    if(dirty()&&!confirm('Descartar o rascunho atual e carregar o cenário escolhido?'))return;
    const found=cenarios.find(s=>String(s.id)===id);
    if(!found)return;
    snapshot(found,true);await simulate();
  }
  async function removeScenario(){
    if(!cenario?.id||ocupadoAgora()||!confirm(`Excluir o cenário “${cenario.nome}”?`))return;
    const request=versao,id=cenario.id;
    ocupado=true;draw();
    try{
      await ctx.invoke('planejamento',{pedido:{acao:'excluir',id}});
      ocupado=false;
      if(request!==versao||!ativo)return;
      cenarios=cenarios.filter(s=>s.id!==id);
      snapshot(vazio());await simulate();
    }catch(e){
      ocupado=false;
      if(request===versao&&ativo)draw(`Falha ao excluir o cenário: ${err(e)}`);
    }
  }
  function removeAt(key,index){
    if(ocupadoAgora()||!cenario[key][index])return;
    simulate({...cenario,[key]:cenario[key].filter((_,i)=>i!==index)}).then(applied=>{
      if(applied)ctx.content.querySelector('.plan-month-detail')?.focus({preventScroll:true});
    });
  }
  const field=(label,name,value='',type='text',attrs='')=>`<label class="field"><span>${label}</span><input name="${name}" type="${type}" value="${esc(value)}" ${attrs}></label>`;

  function showDialog(mode,title,html,button='Ver impacto'){
    const dialog=ctx.content.querySelector('[data-plan-dialog]');
    dialog.dataset.mode=mode;
    dialog.querySelector('#plan-dialog-title').textContent=title;
    dialog.querySelector('[data-plan-fields]').innerHTML=html;
    dialog.querySelector('[data-plan-submit]').textContent=button;
    dialog.querySelector('[data-plan-dialog-actions]').hidden=['scenarios','manage'].includes(mode);
    dialog.querySelector('[data-plan-error]').hidden=true;
    if(!dialog.open)dialog.showModal();
    return dialog;
  }

  function openScenarios(){
    const options=cenarios.map(s=>`<option value="${esc(s.id)}" ${s.id===cenario.id?'selected':''}>${esc(s.nome)}</option>`).join('');
    const dialog=showDialog('scenarios','Cenários',`
      ${cenarios.length?`<label class="field"><span>Abrir cenário salvo</span><select data-plan-select><option value="">Escolha um cenário</option>${options}</select></label>`:'<p class="muted">Nenhum cenário salvo.</p>'}
      ${field('Início da projeção','inicio',cenario.inicio,'month',`min="${hojeMes()}"`)}
      <div class="plan-settings-fields span-2">
        ${dirty()?`<button type="button" class="button primary" data-plan-save>Salvar cenário</button>`:''}
        ${cenario.id||dirty()?`<button type="button" class="button" data-plan-new>Nova simulação</button>`:''}
        ${cenario.id?`<button type="button" class="button quiet" data-plan-delete>Excluir cenário</button>`:''}
      </div>
      `);
    dialog.querySelector('[data-plan-save]')?.addEventListener('click',openSave);
    dialog.querySelector('[data-plan-new]')?.addEventListener('click',()=>{
      if(ocupadoAgora()||dirty()&&!confirm('Descartar as mudanças desta simulação?'))return;
      snapshot(vazio());simulate();
    });
    dialog.querySelector('[data-plan-delete]')?.addEventListener('click',removeScenario);
    const select=dialog.querySelector('[data-plan-select]');
    if(select)select.onchange=()=>{const id=select.value;select.value=cenario.id||'';loadScenario(id)};
    const start=dialog.querySelector('[name="inicio"]');
    start.onchange=()=>{
      if(!start.value||!start.checkValidity()){start.reportValidity();start.value=cenario.inicio;return}
      simulate({...cenario,inicio:start.value},null,start.value);
    };
  }

  function openManage(selected=mesAberto){
    const month=resultado.meses.find(m=>m.mes===selected);
    const options=resultado.meses.map(m=>`<option value="${m.mes}" ${m===month?'selected':''}>${esc(mesNome(m.mes))}</option>`).join('');
    const rows=month.itens.filter(editable);
    const dialog=showDialog('manage','Alterar previsões',`
      <label class="field span-2"><span>Mês da previsão</span><select name="mes">${options}</select></label>
      <div class="span-2">${rows.length?`<ul class="plan-list">${rows.map(item=>`<li class="plan-driver-row">
        <div class="plan-entry-name"><strong>${esc(item.descricao)}</strong><small>${esc(ctx.dateLabel(item.data))}</small></div>
        <span class="money">${item.simulado?measure(item.simulado,'pessoal'):'Retirado'}</span>
        <button type="button" class="table-action" data-plan-edit="${esc(item.chave)}" aria-label="Alterar ${esc(item.descricao)}">Alterar</button></li>`).join('')}</ul>`:
        '<p class="muted">Nenhuma previsão editável neste mês.</p>'}</div>
      <div class="span-2">${draftItems()}${semEfeito()}</div>`);
    const select=dialog.querySelector('[name="mes"]');
    select.onchange=()=>openManage(select.value);
    select.focus();
    dialog.querySelectorAll('[data-plan-edit]').forEach(button=>button.onclick=()=>openEdit(button.dataset.planEdit));
    dialog.querySelectorAll('[data-plan-edit-add]').forEach(button=>button.onclick=()=>openAddition(Number(button.dataset.planEditAdd)));
    wireUndo(dialog);
  }

  function openSave(){
    const dialog=showDialog('save','Salvar cenário',field('Nome do cenário','nome',cenario.id?cenario.nome:'','text','required maxlength="100"'),'Salvar');
    dialog.querySelector('[name="nome"]').focus();
  }

  function openBalance(){
    if(ocupadoAgora())return;
    const saldo=cenario.saldo;
    const dialog=showDialog('balance','Saldo e renda da projeção',
      field('Mês inicial','inicio',resultado.meses[0].mes,'month',`required min="${hojeMes()}"`)+
      field('Saldo disponível no 1º dia (R$)','saldo',saldo?.mes===resultado.meses[0].mes?ctx.inputMoney(saldo.inicial_centavos):'','text','required inputmode="decimal"')+
      field('Renda líquida mensal estimada (R$)','renda',saldo?ctx.inputMoney(saldo.renda_mensal_centavos):'','text','required inputmode="decimal"')+
      '<p class="muted span-2">Informe 0 se espera passar o período sem renda. Use o saldo antes dos gastos do primeiro mês. Acertos e aportes ficam fora da projeção.</p>',
      'Calcular saldo');
    const form=dialog.querySelector('form');
    form.elements.inicio.onchange=()=>{
      form.elements.saldo.value=saldo?.mes===form.elements.inicio.value?ctx.inputMoney(saldo.inicial_centavos):'';
    };
  }

  function openEdit(key){
    const item=changedItem(key);
    if(ocupadoAgora()||!item||!editable(item))return;
    const series=changedFor(item,'serie'), single=changedFor(item,'item');
    const rule=single||(series?.chave===key?series:null);
    const repeats=!!series||ctx.state?.registros?.[item.origem]?.tipo==='compromisso'||resultado.meses.some(m=>m.itens.some(row=>row.origem===item.origem&&row.chave!==key));
    const dialog=showDialog('edit',`Alterar ${item.descricao}`,`
      <label class="field"><span>O que você quer testar?</span><select name="acao"><option value="alterar">Mudar o valor</option><option value="remover">Tirar da simulação</option></select></label>
      <label class="field" ${repeats?'':'hidden'}><span>Onde aplicar?</span><select name="escopo"><option value="item">Só esta cobrança</option><option value="serie">A partir desta cobrança</option></select></label>
      ${field('Quanto você paga (R$)','pessoal',ctx.inputMoney(rule?.pessoal),'text','inputmode="decimal" placeholder="Manter valor atual"')}
      ${field('Novo valor total (R$)','integral',ctx.inputMoney(rule?.integral),'text','inputmode="decimal" placeholder="Manter valor atual"')}`);
    dialog.dataset.key=key;
    const form=dialog.querySelector('form');
    const {acao,escopo,pessoal,integral}=form.elements;
    acao.value=rule?.acao||'alterar';escopo.value=rule?.escopo||'item';
    acao.onchange=()=>{pessoal.closest('.field').hidden=integral.closest('.field').hidden=acao.value==='remover'};
    acao.onchange();acao.focus();
  }
  function openAddition(index=null){
    if(ocupadoAgora())return;
    const existing=index===null?null:cenario.adicoes[index];
    const firstDay=`${cenario.inicio}-01`;
    const date=mesAberto===hojeMes()?ctx.localToday():`${mesAberto||cenario.inicio}-01`;
    const dialog=showDialog('add',existing?'Editar gasto':'Adicionar gasto',
      field('Nome do gasto','descricao',existing?.descricao||'','text','required maxlength="120" placeholder="Ex.: academia"')+`<label class="field"><span>Tipo</span><select name="tipo"><option value="pontual" ${existing?.tipo==='pontual'?'selected':''}>Gasto único</option><option value="fatura" ${existing?.tipo==='fatura'?'selected':''}>Gasto na fatura do cartão</option><option value="assinatura" ${existing?.tipo==='assinatura'?'selected':''}>Assinatura</option><option value="parcelado" ${existing?.tipo==='parcelado'?'selected':''}>Compra parcelada</option></select></label>`+
      field('Valor (R$)','integral',existing?ctx.inputMoney(existing.integral):'','text','required inputmode="decimal" placeholder="0,00"')+
      field('Data do gasto','data',existing?.data||date,'date',`required min="${existing?.data<firstDay?existing.data:firstDay}"`)+
      `<label class="field plan-paid-all span-2"><span><input name="pago_tudo" type="checkbox" ${!existing||existing.pessoal===existing.integral?'checked':''}> Eu pago o valor todo</span></label>`+
      field('Quanto você paga (R$)','pessoal',existing?ctx.inputMoney(existing.pessoal):'','text','inputmode="decimal" placeholder="0,00"')+
      `<label class="field plan-extra-field" data-plan-interval><span>Repetir a cada quantos meses?</span><input name="intervalo" type="number" min="1" max="120" value="${existing?.intervalo||1}"></label>`+
      field('Parar a partir de (opcional)','fim',existing?.fim||'','date')+
      field('Número de parcelas','parcelas',existing?.parcelas||2,'number','min="2" max="120" step="1"')+
      `<label class="field" data-plan-method><span>Forma de pagamento</span><select name="meio"><option value="cartao" selected>Cartão</option><option value="direto">Direto</option></select></label>`);
    dialog.dataset.index=index===null?'':String(index);
    const form=dialog.querySelector('form');
    const type=form.elements.tipo,total=form.elements.integral,personal=form.elements.pessoal,paid=form.elements.pago_tudo;
    function updateType(){
      const v=type.value;
      total.previousElementSibling.textContent=({assinatura:'Valor por cobrança (R$)',parcelado:'Valor total da compra (R$)'})[v]||'Valor (R$)';
      form.elements.data.previousElementSibling.textContent=['assinatura','parcelado'].includes(v)?'Data da primeira cobrança':'Data do gasto';
      for(const [name,visible] of Object.entries({intervalo:v==='assinatura',fim:v==='assinatura',parcelas:v==='parcelado',meio:['assinatura','parcelado'].includes(v)})){
        const field=form.elements[name];
        field.closest('.field').hidden=field.disabled=!visible;
      }
    }
    if(existing?.meio==='direto')form.elements.meio.value='direto';
    const syncPaid=()=>{personal.closest('.field').hidden=personal.disabled=paid.checked};
    type.onchange=updateType;paid.onchange=syncPaid;
    updateType();syncPaid();form.elements.descricao.focus();
  }
  async function submitDialog(event){
    event.preventDefault();
    if(ocupadoAgora())return;
    const form=event.currentTarget,dialog=form.closest('dialog'),fd=new FormData(form);
    const mode=dialog.dataset.mode;
    if(['scenarios','manage'].includes(mode))return;
    const error=dialog.querySelector('[data-plan-error]');
    error.hidden=true;
    const buttons=form.querySelectorAll('button');
    buttons.forEach(button=>button.disabled=true);
    if(dialog)dialog.oncancel=event=>event.preventDefault();
    let month=mesAberto;
    try{
      if(mode==='save'){
        const nome=fd.get('nome').trim();
        if(!nome)throw Error('Informe o nome do cenário.');
        ocupado=true;
        await save(nome,dialog);
        return;
      }

      const next=copiar(cenario);
      if(mode==='balance'){
        next.inicio=fd.get('inicio');
        next.saldo={mes:next.inicio,inicial_centavos:ctx.parseMoney(fd.get('saldo'),true),
          renda_mensal_centavos:ctx.parseMoney(fd.get('renda'))};
        month=next.inicio;
      }else if(mode==='edit'){
        const item=changedItem(dialog.dataset.key),scope=fd.get('escopo'),acao=fd.get('acao');
        const change={chave:item.chave,origem:item.origem,mes:item.mes,data:item.data,escopo:scope,acao};
        if(acao==='alterar'){
          const integral=fd.get('integral').trim(),personal=fd.get('pessoal').trim();
          if(!integral&&!personal)throw Error('Informe um novo valor total ou quanto você paga.');
          if(integral)change.integral=ctx.parseMoney(integral);
          if(personal)change.pessoal=ctx.parseMoney(personal);
          const total=change.integral??item.atual.integral;
          const part=change.pessoal??item.atual.pessoal;
          if(total!==null&&part!==null&&part>total)throw Error('Quanto você paga deve ser igual ou menor que o valor total.');
        }
        const previous=changedFor(item,scope);
        next.alteracoes=next.alteracoes.filter(a=>previous?.chave!==a.chave||previous.escopo!==a.escopo);
        next.alteracoes.push(change);
        month=item.mes;
      }else{
        const tipo=fd.get('tipo'),total=ctx.parseMoney(fd.get('integral'));
        const pessoal=fd.has('pago_tudo')?total:ctx.parseMoney(fd.get('pessoal'));
        if(total<=0)throw Error('Informe um valor maior que zero.');
        if(pessoal>total)throw Error('Quanto você paga deve ser igual ou menor que o valor do gasto.');
        const descricao=fd.get('descricao').trim(),data=fd.get('data');
        if(!descricao)throw Error('Informe o nome do gasto.');
        const index=dialog.dataset.index;
        const lastMonth=resultado?.meses.at(-1)?.mes;
        if(data!==next.adicoes[index]?.data&&lastMonth&&data.slice(0,7)>lastMonth)throw Error('Escolha uma data que apareça no período da simulação.');
        const addition={descricao,tipo,data,integral:total,pessoal};
        if(tipo==='assinatura'){
          addition.intervalo=Number(fd.get('intervalo'));
          if(!Number.isInteger(addition.intervalo)||addition.intervalo<1||addition.intervalo>120)throw Error('Informe um intervalo de 1 a 120 meses.');
          if(fd.get('fim')){
            if(fd.get('fim')<=data)throw Error('A assinatura deve acabar depois da primeira cobrança.');
            addition.fim=fd.get('fim');
          }
          addition.meio=fd.get('meio');
        }
        if(tipo==='parcelado'){
          addition.parcelas=Number(fd.get('parcelas'));
          if(!Number.isInteger(addition.parcelas)||addition.parcelas<2||addition.parcelas>120)throw Error('Informe de 2 a 120 parcelas.');
          addition.meio=fd.get('meio');
        }
        if(index==='')next.adicoes.push(addition);
        else next.adicoes[Number(index)]=addition;
        if(data.slice(0,7)>=next.inicio)month=data.slice(0,7);
      }
      if(await simulate(next,dialog,month)){
        ctx.content.querySelector(mode==='balance'?'#plan-balance-title':'.plan-month-detail')?.focus({preventScroll:true});
      }
    }catch(e){
      error.textContent=err(e);
      error.hidden=false;
    }finally{
      if(mode==='save')ocupado=false;
      if(dialog)dialog.oncancel=null;
      buttons.forEach(button=>button.disabled=false);
    }
  }
  function reset(){
    versao++;versaoSimulacao++;cenario=null;referencia=null;cenarios=[];resultado=null;mesAberto='';comparar=false;todos=false;medida='pessoal';simulando=false;
  }
  return {
    renderBalance,
    wireBalanceChart,
    render(value){ctx=value;ativo=true;listAndDraw()},
    deactivate(){ativo=false;comparar=false;versao++;versaoSimulacao++;simulando=false},
    reset
  };
})();
