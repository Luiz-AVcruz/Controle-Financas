(() => {
  'use strict';
  const invoke = window.__TAURI__?.core?.invoke;
  const $ = (q, root=document) => root.querySelector(q);
  const content=$('#content'), notice=$('#notice'), monthInput=$('#month');
  let state=null, currentView='overview', pendingToken=null, pendingText='', editRecord=null, financialFormKind=null;
  const titles={overview:'Visão geral',income:'Renda e destinação',commitments:'Compromissos',planning:'Planejamento',lessons:'Serviços',settlements:'Acertos',entries:'Lançamentos',data:'Dados'};
  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const cents=n=>Number.isSafeInteger(n)?new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(n/100):'<span class="unknown">não informado</span>';
  const inputMoney=n=>{if(!Number.isSafeInteger(n))return '';const b=BigInt(n),abs=b<0n?-b:b;return `${b<0n?'-':''}${abs/100n},${String(abs%100n).padStart(2,'0')}`};
  function parseMoney(s,signed=false){const t=String(s).trim().replace(/R\$\s*/g,'').replace(/\s/g,'');if(!(signed?/^-?\d+(?:[,.]\d{1,2})?$/:/^\d+(?:[,.]\d{1,2})?$/).test(t))throw Error('Informe um valor em reais, com até duas casas decimais.');const neg=t.startsWith('-'), clean=neg?t.slice(1):t;const [a,b='']=clean.replace(',', '.').split('.');const n=BigInt(a)*100n+BigInt((b+'00').slice(0,2));if(n>BigInt(Number.MAX_SAFE_INTEGER))throw Error('Valor fora do limite seguro.');return Number(neg?-n:n)}
  const dateLabel=s=>s?new Intl.DateTimeFormat('pt-BR',{day:'2-digit',month:'short',year:'numeric',timeZone:'UTC'}).format(new Date(`${s.slice(0,10)}T12:00:00Z`)):'data não informada';
  const localToday=()=>{const d=new Date();return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`};
  const monthLabel=s=>s?new Intl.DateTimeFormat('pt-BR',{month:'long',year:'numeric',timeZone:'UTC'}).format(new Date(`${s}-15T12:00:00Z`)):'mês não informado';
  const allRecords=()=>Object.entries(state?.registros||{}).map(([id,r])=>({...r,id}));
  const record=id=>(state?.registros||{})[id];
  function setNotice(msg,type=''){notice.textContent=msg;notice.className=`notice ${type}`;notice.hidden=!msg;document.querySelectorAll('.dialog-error').forEach(x=>x.remove());if(type==='error'&&msg){const d=[...document.querySelectorAll('dialog[open]')].at(-1);if(d){const el=document.createElement('div');el.className='dialog-error';el.setAttribute('role','alert');el.textContent=msg;d.prepend(el)}}}
  function avisosRecolhidos(avisos,titulo='Ver pendências de conferência'){
    const lista=Array.isArray(avisos)?avisos:[];
    return lista.length?`<details class="notice-details"><summary>${esc(titulo)} (${lista.length})</summary><ul>${lista.map(a=>`<li>${esc(String(a))}</li>`).join('')}</ul></details>`:'';
  }
  function mostrarResultadoGravacao(result){
    const auxiliares=Array.isArray(result?.avisos_operacao)?result.avisos_operacao:[];
    const mensagem=auxiliares.length?'Alteração gravada. Houve uma falha ao salvar arquivos auxiliares; o registro financeiro foi preservado.':result?.reaplicado===false?'Esta alteração já estava registrada.':'Alteração registrada com sucesso.';
    setNotice(mensagem,auxiliares.length?'':'success');
    notice.insertAdjacentHTML('beforeend',avisosRecolhidos(auxiliares,'Ver detalhes da falha')+avisosRecolhidos(result?.avisos));
  }
  const monthNumber=m=>Number(m.slice(0,4))*12+Number(m.slice(5,7))-1;
  const monthFromNumber=n=>`${String(Math.floor(n/12)).padStart(4,'0')}-${String(n%12+1).padStart(2,'0')}`;
  const financialShortcutMonth=offset=>monthFromNumber(monthNumber(localToday().slice(0,7))+offset);
  const shortMonthLabel=m=>new Intl.DateTimeFormat('pt-BR',{month:'short',year:'numeric',timeZone:'UTC'})
    .format(new Date(`${m}-15T12:00:00Z`)).replace('. de ',' ').replace(' de ',' ');
  let loadSequence=0;
  let serviceMonth=null;
  async function load(m=monthInput.value){
    if(!invoke){content.innerHTML='<section class="panel panel-pad"><h2>Não foi possível conectar ao núcleo financeiro</h2><p class="muted">Abra este aplicativo pela janela Tauri compilada para acessar os comandos locais.</p></section>';return false}
    const request=++loadSequence;
    const args={mes:m||''};
    if(serviceMonth)args.mesServicos=serviceMonth;
    const anchor=state?.inicio_horizonte;
    if(m&&anchor){
      const first=monthNumber(anchor);
      const page=Math.floor((monthNumber(m)-first)/12);
      args.inicioHorizonte=monthFromNumber(first+page*12);
    }
    setNotice('');
    if(!state||currentView!=='overview')content.innerHTML='<div class="loading"><span class="spinner"></span>Carregando seus dados…</div>';
    content.setAttribute?.('aria-busy','true');
    try{
      const result=await invoke('consultar',args);
      if(request!==loadSequence)return false;
      content.removeAttribute?.('aria-busy');
      if(result.base_ausente){renderStart();return false}
      state=result;
      setBaseControls(true);
      monthInput.value=result.mes_selecionado||m;
      render();
      const n=allRecords().filter(r=>r.tipo==='acerto'&&!r.dados.anulado&&r.dados.situacao!=='acertado').length;
      $('#settlement-count').textContent=n||'';
      $('#updated-at').textContent=state.atualizado?`Dados atualizados em ${dateLabel(state.atualizado)}`:'Conforme registros locais';
      return true;
    }catch(e){
      if(request!==loadSequence)return false;
      content.removeAttribute?.('aria-busy');
      if(!state)setBaseControls(false);
      content.innerHTML=`<section class="panel panel-pad"><h2>Falha ao consultar os dados</h2><p class="muted">${esc(errorText(e))}</p><div class="inline-actions"><button class="button" id="retry">Tentar novamente</button><button class="button" id="recover-on-error">Restaurar backup</button></div></section>`;
      $('#retry')?.addEventListener('click',()=>load(m));
      $('#recover-on-error')?.addEventListener('click',()=>acessarDados('restaurar'));
      return false;
    }
  }
  async function atualizarDados(){
    const botao=$('#refresh');if(botao.disabled)return;
    botao.disabled=true;botao.textContent='Atualizando…';
    try{if(await load(monthInput.value))setNotice('Dados atualizados.','success')}
    finally{botao.disabled=false;botao.textContent='Atualizar dados'}
  }
  function errorText(e){return typeof e==='string'?e:(e?.message||JSON.stringify(e))}
  function renderFinancialPeriod(){
    const period=$('#finance-period');
    const other=$('#finance-other-month');
    period.hidden=['lessons','settlements','data','planning'].includes(currentView);
    if(period.hidden){other.open=false;return}
    let shortcutSelected=false;
    for(const button of period.querySelectorAll('[data-month-offset]')){
      const mes=financialShortcutMonth(Number(button.dataset.monthOffset));
      const active=monthInput.value===mes;
      button.querySelector('small').textContent=shortMonthLabel(mes);
      button.setAttribute('aria-pressed',String(active));
      shortcutSelected ||= active;
    }
    const otherSelected=!!monthInput.value&&!shortcutSelected;
    other.classList.toggle('selected',otherSelected);
    other.querySelector('small').textContent=otherSelected?shortMonthLabel(monthInput.value):'Selecionar';
  }
  function render(){
    renderFinancialPeriod();
    $('#page-title').textContent=titles[currentView];
    $('#new-entry').textContent=currentView==='income'?'Nova renda':'Novo registro';
    $('#new-entry').hidden=currentView==='planning';
    $('#manage-categories').hidden=currentView==='planning';
    const period=$('#page-period');
    period.hidden=$('#finance-period').hidden||!monthInput.value;
    period.textContent=period.hidden?'':monthLabel(monthInput.value);
    document.querySelectorAll('.nav-item').forEach(button=>{
      const active=button.dataset.view===currentView;
      button.classList.toggle('active',active);
      if(active)button.setAttribute('aria-current','page');
      else button.removeAttribute('aria-current');
    });
    if(currentView==='planning')window.FinancasPlanejamento.render({invoke,content,esc,cents,inputMoney,parseMoney,dateLabel,localToday,setNotice,state});
    else window.FinancasPlanejamento?.deactivate();
    ({overview:renderOverview,income:renderIncome,commitments:renderCommitments,lessons:renderLessons,settlements:renderSettlements,entries:renderEntries,data:renderDados}[currentView])?.();
  }
  function showLessons(){currentView='lessons';render()}
  function renderLessons(){
    window.FinancasAulas.render({state,mes:state.servicos?.mes||monthInput.value,content,prepare,cents,esc,dateLabel,parseMoney,setNotice,categoryOptions,onMonthChange:mes=>{serviceMonth=mes;return load()}});
  }
  function cardTitle(title,desc=''){return `<div class="section-head"><div><h2>${title}</h2>${desc?`<p>${desc}</p>`:''}</div></div>`}
  function referenceMonth(m){return m?.mes||m?.mes_referencia||''}
  function getMonths(){return Array.isArray(state.meses)?state.meses:[]}
  function personalTotal(m){return Number.isSafeInteger(m?.total_conhecido_centavos)?m.total_conhecido_centavos:null}
  function monthStatus(m){return m?.levantamento_completo_declarado?'Cobertura declarada completa':'Levantamento parcial'}
  function provenance(r){const x=r.dados,orig=[...(x.origens||[]),...(x.origens_contexto||[])];return orig.length||x.contexto?`<details class="provenance"><summary>Ver origem e contexto</summary>${x.contexto?`<p>${esc(x.contexto)}</p>`:''}<ul>${orig.map(o=>`<li>${esc(o.fonte)} · ${esc(o.localizador)}</li>`).join('')}</ul></details>`:''}
  function typeLabel(t){return ({compromisso:'Recorrente',compra:'Compra ou plano',cobranca:'Cobrança',ajuste:'Ajuste',acerto:'Acerto',aulas:'Aulas pré-pagas',posicao:'Posição de saldos',pendencia:'Pendência',renda:'Renda',meta_destinacao:'Meta de destinação',aporte:'Aporte'})[t]||t}
  function detalheCompra(id){
    const resumo=state.resumos_compras?.[id];
    if(!resumo)return '';
    const amount=value=>eventAmount(resumo,value);
    const labels={lancada:'Cobrada',prevista:'Prevista',cancelada:'Cancelada',a_confirmar:'Cobrança a confirmar'};
    const rows=[['Cobrado','cobrado'],['Estornos recebidos','estornos'],['Parcelas restantes (previsto)','restante']];
    const subtotal=entry=>`${amount(entry.centavos)}${entry.parcial&&entry.centavos!==null?' (parcial)':''}`;
    const projected=entry=>entry.liquido_previsto_centavos===null?'Em aberto':amount(entry.liquido_previsto_centavos);
    return `<details class="provenance" data-compra="${esc(id)}"><summary>Ver parcelas e estornos</summary>
      <div class="table-wrap"><table aria-label="Resumo da compra"><thead><tr><th scope="col">Movimentos da compra</th><th scope="col" class="numeric">Integral</th><th scope="col" class="numeric">Sua parte</th></tr></thead><tbody>
      ${rows.map(([label,key])=>`<tr><th scope="row">${label}</th><td class="numeric">${subtotal(resumo.integral[key])}</td><td class="numeric">${subtotal(resumo.pessoal[key])}</td></tr>`).join('')}
      <tr><th scope="row">Custo líquido esperado</th><td class="numeric">${projected(resumo.integral)}</td><td class="numeric">${projected(resumo.pessoal)}</td></tr>
      </tbody></table></div>
      ${resumo.integral.liquido_previsto_centavos<0?'<p>Os créditos superam o total cobrado e previsto. Confira o saldo com a operadora.</p>':''}
      ${resumo.parcelas.length?`<ul>${resumo.parcelas.map(p=>`<li>Parcela ${p.parcela} · ${esc(dateLabel(p.data))} · ${amount(p.valor_centavos)} · ${labels[p.estado]}${p.cancelamento_confirmado&&p.estado!=='cancelada'?' · Diverge do cancelamento confirmado':''}</li>`).join('')}</ul>`:'<p>Cronograma em aberto.</p>'}
    </details>`;
  }
  function renderCommitments(){const rs=allRecords().filter(r=>['compromisso','compra','aulas'].includes(r.tipo)&&!r.dados.anulado);const predicts=getMonths().flatMap(m=>m.previsoes_mes_e_tres_seguintes||[]);content.innerHTML=`${cardTitle('Assinaturas, compras parceladas e aulas','Valor por ciclo separado de equivalência mensal. Previsões permanecem estimativas.')}
    <div class="card-list">${rs.length?rs.map(r=>{const d=r.dados;if(r.tipo==='aulas'){const prof=state.aulas?.professores?.find(p=>p.id===r.id),saldo=Number.isSafeInteger(prof?.saldo_real)?prof.saldo_real:null,precisao=prof?.precisao||d.precisao,proximo=prof?.proximo_pagamento;return `<article class="data-card"><div class="data-card-head"><div><h3>${esc(d.professor)} · aulas pré-pagas</h3></div><div class="inline-actions"><span class="tag ${precisao==='confirmado'?'green':'amber'}">Saldo ${esc(precisao)}</span><button class="table-action" data-open-lessons>Ver serviços</button></div></div><div class="data-card-grid"><div class="data-cell"><span>${saldo===null?`Saldo de referência (${esc(dateLabel(d.data))})`:'Créditos atuais'}</span><b>${saldo===null?esc(d.saldo_aulas??'?'):saldo<0?`${Math.abs(saldo)} sem crédito`:saldo}</b></div><div class="data-cell"><span>Frequência habitual</span><b>${prof?.dias_semana?.length?`${prof.dias_semana.length} por semana`:d.frequencia_semanal?`${d.frequencia_semanal} por semana`:'Variável'}</b></div><div class="data-cell"><span>Próximo pagamento previsto</span><b>${proximo?`${cents(proximo.valor_centavos)} · ${esc(dateLabel(proximo.data))}`:'Sem previsão'}</b></div><div class="data-cell"><span>Pagamento de referência</span><b>${cents(d.pagamento_centavos)} · ${esc(d.pagamento_mes||dateLabel(d.pagamento_data))}</b></div></div>${provenance(r)}</article>`}
      const amount=(d.fases||[]).at(-1)?.valor_centavos??d.valor_centavos;const eq=(d.fases||[]).at(-1)?.pessoal_centavos??d.pessoal_centavos;const period=d.periodicidade_meses||1;const monthly=Number.isSafeInteger(eq)?Number((BigInt(eq)+BigInt(period)/2n)/BigInt(period)):null;const future=predicts.filter(p=>p.origem===r.id);const payment=future[0],monthlyPlan=typeof d.mensalidade_no_orcamento==='boolean'?d.mensalidade_no_orcamento:!!d.renovacao_automatica;return `<article class="data-card"><div class="data-card-head"><div><h3>${esc(d.descricao)}</h3>${d.detalhe?`<p>${esc(d.detalhe)}</p>`:''}<p>${r.tipo==='compra'?`${(d.cronograma||[]).length} parcelas · ${monthlyPlan?'assinatura/plano mensal':'compra parcelada'}`:`A cada ${period} ${period===1?'mês':'meses'}`}</p></div><button class="table-action" data-edit="${esc(r.id)}">Editar</button></div><div class="data-card-grid"><div class="data-cell"><span>${r.tipo==='compra'?'Total do cronograma':'Valor do ciclo'}</span><b>${cents(amount)}</b></div><div class="data-cell"><span>Equivalente mensal</span><b>${r.tipo==='compra'?(monthlyPlan?'ver em Assinaturas':'—'):period>1?cents(monthly):'—'}</b></div><div class="data-cell"><span>Próxima previsão</span><b>${payment?`${cents(payment.pessoal_centavos)} · ${esc(monthLabel(payment.data.slice(0,7)))}`:r.tipo==='compra'?'Ver parcelas abaixo':'Sem previsão cadastrada'}</b></div><div class="data-cell"><span>Responsabilidade pessoal</span><b>${eq===null?'<span class="unknown">não informada</span>':cents(eq)}</b></div></div>${r.tipo==='compra'?detalheCompra(r.id):''}${provenance(r)}</article>`}).join(''):'<div class="panel empty">Nenhum compromisso cadastrado.</div>'}</div>`;wireEdits();content.querySelectorAll('[data-open-lessons]').forEach(b=>b.addEventListener('click',showLessons));}
  let settlementScope='pendentes',settlementSearch='',settlementPage=1,settlementPerson='';
  function settlementClosed(a){return (a.situacao_calculada||a.situacao)==='acertado'}
  function savedPeople(){return state?.acertos?.pessoas_salvas||[]}
  function renderSavedPeople(people, selected){
    const rows=people.map(p=>`<tr>
      <th scope="row">${esc(p.nome)}</th>
      <td class="numeric money">${cents(p.a_receber_centavos)}</td>
      <td class="numeric money">${cents(p.a_pagar_centavos)}</td>
      <td><div class="inline-actions">
        <button type="button" class="table-action" data-filter-person="${esc(p.id)}" aria-pressed="${p.id===selected}" aria-label="Ver acertos de ${esc(p.nome)}">Ver acertos</button>
        <button type="button" class="table-action" data-new-with-person="${esc(p.id)}" aria-label="Novo acerto com ${esc(p.nome)}">Novo acerto</button>
        <button type="button" class="table-action" data-remove-person="${esc(p.id)}" aria-label="Tirar ${esc(p.nome)} dos salvos">Remover</button>
      </div></td>
    </tr>`).join('');
    return `<section class="saved-people" aria-labelledby="saved-people-title">
      <div class="section-head"><h2 id="saved-people-title">Pessoas salvas</h2><button type="button" class="button" data-save-person>＋ Salvar pessoa</button></div>
      ${rows?`<div class="panel table-wrap"><table><thead><tr><th>Pessoa</th><th class="numeric">A receber</th><th class="numeric">A pagar</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>`:
        '<p class="muted">Salve quem costuma fazer acertos com você para consultar o saldo em aberto.</p>'}
    </section>`;
  }
  function renderSettlements(){
    const people=savedPeople();
    const selected=people.find(p=>p.id===settlementPerson);
    if(!selected)settlementPerson='';
    const all=(state.acertos?.registros||[]).filter(a=>!a.anulado&&(!selected||a.chave_pessoa===selected.chave));
    const countClosed=all.filter(settlementClosed).length,countOpen=all.length-countClosed;
    const groups=new Map();for(const a of all){const key=a.pessoa.trim().toLocaleLowerCase('pt-BR');const g=groups.get(key)||{pessoa:a.pessoa,receber:0,pagar:0};const left=Number.isSafeInteger(a.restante_centavos)?a.restante_centavos:settlementClosed(a)?0:a.valor_centavos;if(a.sentido==='a_receber')g.receber+=left;else g.pagar+=left;groups.set(key,g)}
    const vals=[...groups.values()];
    const title=settlementScope==='pendentes'?'Acertos pendentes':settlementScope==='finalizados'?'Histórico de acertos finalizados':'Todos os acertos';
    content.innerHTML=`${renderSavedPeople(people,settlementPerson)}
      ${cardTitle(title,selected?`Mostrando acertos de ${esc(selected.nome)}.`:'Consulte o que falta acertar ou o histórico. Devoluções de dívidas permanecem separadas da renda.')}
      ${selected?'<button type="button" class="button" data-filter-person="">Todas as pessoas</button>':''}
      <div class="settlement-summary"><div class="summary-tile"><span>A RECEBER · PENDENTES</span><b>${cents(vals.reduce((s,g)=>s+g.receber,0))}</b></div><div class="summary-tile"><span>A PAGAR · PENDENTES</span><b>${cents(vals.reduce((s,g)=>s+g.pagar,0))}</b></div></div>
      <div class="settlement-tools"><div class="control-group" aria-label="Situação dos acertos">${[['pendentes','Pendentes',countOpen],['finalizados','Finalizados',countClosed],['todos','Todos',all.length]].map(([id,label,n])=>`<button type="button" class="button ${settlementScope===id?'active':''}" data-settlement-scope="${id}" aria-pressed="${settlementScope===id}">${label} (${n})</button>`).join('')}</div><input class="search" id="settlement-search" aria-label="Buscar acertos por pessoa ou descrição" placeholder="Buscar pessoa ou descrição" value="${esc(settlementSearch)}"></div>
      <p class="muted" id="settlement-result-count"></p>
      <div class="panel table-wrap"><table><thead><tr><th>Pessoa / descrição</th><th>Direção</th><th class="numeric">Original</th><th class="numeric">Pago ou recebido</th><th class="numeric">Restante</th><th>Situação</th><th></th></tr></thead><tbody id="settlement-body"></tbody></table></div>
      <div class="settlement-pagination" id="settlement-pagination" hidden><button type="button" class="button" id="settlement-prev">Anterior</button><span id="settlement-page-label"></span><button type="button" class="button" id="settlement-next">Próxima</button></div>
      <p class="muted">Finalizados continuam disponíveis no histórico. Acertos confirmados sem data de pagamento mantêm essa informação em aberto.</p>`;
    function updateRows(){
      const query=settlementSearch.trim().toLocaleLowerCase('pt-BR');
      const list=all.filter(a=>(settlementScope==='todos'||(settlementScope==='finalizados')===settlementClosed(a))&&(!query||`${a.pessoa} ${a.descricao}`.toLocaleLowerCase('pt-BR').includes(query))).sort((a,b)=>Number(settlementClosed(a))-Number(settlementClosed(b))||a.pessoa.localeCompare(b.pessoa,'pt-BR')||a.descricao.localeCompare(b.descricao,'pt-BR'));
      const pages=Math.max(1,Math.ceil(list.length/25));settlementPage=Math.max(1,Math.min(settlementPage,pages));const start=(settlementPage-1)*25,shown=list.slice(start,start+25);
      $('#settlement-result-count').textContent=list.length?`${list.length} acerto(s) encontrado(s)${pages>1?` · exibindo ${start+1} a ${start+shown.length}`:''}`:'Nenhum acerto nesta visão.';
      $('#settlement-body').innerHTML=shown.length?shown.map((a,i)=>{const closed=settlementClosed(a),status=closed?'Finalizado':a.situacao_calculada==='parcial'?'Parcial':'Pendente',history=a.liquidacoes||[],paidDate=closed?history.filter(l=>!l.anulado&&l.data).map(l=>l.data).sort().at(-1):null;return `${settlementScope==='todos'&&closed&&(start+i===0||!settlementClosed(list[start+i-1]))?'<tr class="settlement-divider"><td colspan="7">Finalizados</td></tr>':''}<tr><td><div class="primary-text">${esc(a.pessoa)} · ${esc(a.descricao)}</div><div class="sub-text">${a.data?`Origem: ${esc(dateLabel(a.data))}`:'Data original não informada'}${closed?` · ${paidDate?`Quitado em ${esc(dateLabel(paidDate))}`:'Quitação sem data informada'}`:` · ${a.data_prevista?`Previsto para ${esc(dateLabel(a.data_prevista))}`:'Sem data prevista'}`}</div></td><td class="settlement-direction">${a.sentido==='a_receber'?'A receber':'A pagar'}</td><td class="numeric money">${cents(a.valor_original_centavos??a.valor_centavos)}</td><td class="numeric money">${cents(a.liquidado_centavos??(closed?a.valor_centavos:0))}</td><td class="numeric money">${cents(a.restante_centavos??(closed?0:a.valor_centavos))}</td><td><span class="tag ${closed?'green':status==='Parcial'?'amber':''}">${status}</span></td><td><div class="inline-actions">${!closed?`<button class="table-action" data-settle="${esc(a.id)}">Registrar</button><button class="table-action" data-settle-all="${esc(a.id)}" aria-label="Quitar todos os valores ${a.sentido==='a_receber'?'a receber de':'a pagar a'} ${esc(a.pessoa)}">Quitar tudo</button>`:''}<button class="table-action" data-edit="${esc(a.id)}">Editar</button></div></td></tr>${history.length?`<tr><td colspan="7"><details class="provenance"><summary>Histórico de pagamentos (${history.length})</summary>${history.map(l=>`<div class="settlement-movement"><span>${a.sentido==='a_receber'?'Recebido':'Pago'} · ${esc(dateLabel(l.data))}</span><b class="money">${cents(l.valor_centavos)}</b><span class="tag ${l.anulado?'amber':'green'}">${l.anulado?'Cancelado':'Registrado'}</span>${!l.anulado?`<button class="table-action" data-edit="${esc(l.id)}">Corrigir</button>`:''}</div>`).join('')}</details></td></tr>`:''}`}).join(''):`<tr><td colspan="7" class="empty">${settlementScope==='pendentes'&&!query?'Nenhum acerto pendente. Consulte os finalizados no histórico.':'Nenhum acerto encontrado.'}</td></tr>`;
      $('#settlement-pagination').hidden=pages<=1;$('#settlement-page-label').textContent=`Página ${settlementPage} de ${pages}`;$('#settlement-prev').disabled=settlementPage<=1;$('#settlement-next').disabled=settlementPage>=pages;
      wireEdits();document.querySelectorAll('[data-settle]').forEach(b=>b.addEventListener('click',()=>openSettle(b.dataset.settle)));
      document.querySelectorAll('[data-settle-all]').forEach(b=>b.addEventListener('click',()=>openSettle(b.dataset.settleAll,true)));
    }
    document.querySelectorAll('[data-save-person]').forEach(b=>b.addEventListener('click',()=>{
      $('#person-form').reset();
      $('#person-dialog').showModal();
    }));
    document.querySelectorAll('[data-filter-person]').forEach(b=>b.addEventListener('click',()=>{
      settlementPerson=b.dataset.filterPerson;
      settlementSearch='';settlementPage=1;renderSettlements();
    }));
    document.querySelectorAll('[data-new-with-person]').forEach(b=>b.addEventListener('click',()=>{
      openNewEntry('acerto',people.find(p=>p.id===b.dataset.newWithPerson).nome);
    }));
    document.querySelectorAll('[data-remove-person]').forEach(b=>b.addEventListener('click',async()=>{
      const p=people.find(p=>p.id===b.dataset.removePerson);
      try{
        await prepare({operacao:'remover_pessoa_acerto',id:p.id,versao:p.versao},`Tirar ${p.nome} dos salvos`);
      }catch(err){setNotice(errorText(err),'error')}
    }));
    document.querySelectorAll('[data-settlement-scope]').forEach(b=>b.addEventListener('click',()=>{settlementScope=b.dataset.settlementScope;settlementPage=1;renderSettlements()}));
    $('#settlement-search').addEventListener('input',e=>{settlementSearch=e.target.value;settlementPage=1;updateRows()});
    $('#settlement-prev').addEventListener('click',()=>{settlementPage--;updateRows()});$('#settlement-next').addEventListener('click',()=>{settlementPage++;updateRows()});
    updateRows();
  }

  function renderIncome(){
    const renda=state.renda||{},dest=state.destinacao||{},records=(renda.registros||[]).filter(r=>!r.anulado),metas=(dest.metas||[]).filter(m=>m.mes===monthInput.value&&!m.anulado),aportes=(dest.aportes||[]).filter(a=>!a.anulado);
    const investments=metas.filter(m=>m.natureza==='investimento');
    const incomeTotal=records.length?cents(renda.total_centavos):'Sem renda registrada';
    const incomeMetaDifference=records.length&&metas.length&&Number.isSafeInteger(dest.diferenca_renda_metas_centavos)?`<div class="summary-tile"><span>RENDA RECEBIDA − METAS PLANEJADAS</span><b>${cents(dest.diferenca_renda_metas_centavos)}</b></div>`:'';
    const metaRows=metas.map(m=>`<tr><th scope="row"><div class="primary-text">${esc(m.descricao)}</div>${m.natureza==='prioridade'?`<div class="sub-text">${esc(m.categoria_nome||'Sem categoria')}</div>`:'<div class="sub-text">Meta de investimento</div>'}</th><td class="numeric money">${cents(m.valor_centavos)}</td><td class="numeric money">${m.categoria_id?knownFinancialValue(m.lancado_centavos):'—'}</td><td class="numeric money">${m.categoria_id?knownFinancialValue(m.previsto_centavos):'—'}</td><td><button type="button" class="table-action" data-edit="${esc(m.id)}" aria-label="Editar meta: ${esc(m.descricao)}">Editar</button></td></tr>`).join('');
    const investment=investments[0],aportTotal=cents(dest.total_aportes_centavos??0),investmentGoal=Number.isSafeInteger(dest.meta_investimento_centavos)?cents(dest.meta_investimento_centavos):'Sem meta definida';
    content.innerHTML=`<p class="muted income-intro">Renda recebida, metas e aportes ficam separados. Acertos com outras pessoas não são renda.</p>
      <div class="settlement-summary income-summary"><div class="summary-tile"><span>RENDA LÍQUIDA RECEBIDA</span><b>${incomeTotal}</b></div><div class="summary-tile"><span>METAS PLANEJADAS</span><b>${metas.length?cents(dest.total_metas_centavos):'Nenhuma meta planejada'}</b></div>${incomeMetaDifference}</div>
      <section><div class="section-head"><div><h2>Renda líquida recebida</h2><p>Registre o valor recebido e sua fonte.</p></div><button type="button" class="button" data-create-financial="renda">＋ Registrar renda</button></div>
        ${records.length?`<div class="panel table-wrap"><table aria-label="Renda líquida recebida"><thead><tr><th>Fonte</th><th>Data</th><th class="numeric">Valor</th><th></th></tr></thead><tbody>${records.map(r=>`<tr><th scope="row">${esc(r.descricao)}</th><td>${esc(dateLabel(r.data))}</td><td class="numeric money">${cents(r.valor_centavos)}</td><td><button type="button" class="table-action" data-edit="${esc(r.id)}" aria-label="Editar renda: ${esc(r.descricao)}">Editar</button></td></tr>`).join('')}</tbody></table></div>`:'<div class="panel empty">Sem renda registrada</div>'}
      </section>
      <section><div class="section-head income-plan-head"><div><h2>Plano mensal</h2><p>Gastos lançados e previsão conhecida consideram valores pessoais, em colunas separadas.</p></div><div class="inline-actions">${investment?'':'<button type="button" class="button" data-create-financial="meta-investimento">＋ Meta de investimento</button>'}<button type="button" class="button" data-create-financial="meta-prioridade">＋ Prioridade</button></div></div>
        ${metas.length?`<div class="panel table-wrap"><table aria-label="Plano mensal"><thead><tr><th>Meta</th><th class="numeric">Planejado</th><th class="numeric">Líquido lançado</th><th class="numeric">Previsão conhecida</th><th></th></tr></thead><tbody>${metaRows}</tbody><tfoot><tr><th scope="row">Total das metas</th><td class="numeric money">${cents(dest.total_metas_centavos)}</td><td></td><td></td><td></td></tr></tfoot></table></div>`:'<div class="panel empty">Nenhuma meta planejada para este mês.</div>'}
      </section>
      <section><div class="section-head"><div><h2>Aportes realizados</h2><p>Compare o total aportado com a meta de investimento.</p></div><button type="button" class="button" data-create-financial="aporte">＋ Registrar aporte</button></div>
        <div class="settlement-summary income-summary"><div class="summary-tile"><span>APORTES REGISTRADOS</span><b>${aportTotal}</b></div><div class="summary-tile"><span>META DE INVESTIMENTO</span><b>${investmentGoal}</b></div></div>
        ${aportes.length?`<div class="panel table-wrap"><table aria-label="Aportes realizados"><thead><tr><th>Destino</th><th>Data</th><th class="numeric">Valor</th><th></th></tr></thead><tbody>${aportes.map(a=>`<tr><th scope="row">${esc(a.descricao)}</th><td>${esc(dateLabel(a.data))}</td><td class="numeric money">${cents(a.valor_centavos)}</td><td><button type="button" class="table-action" data-edit="${esc(a.id)}" aria-label="Editar aporte: ${esc(a.descricao)}">Editar</button></td></tr>`).join('')}</tbody></table></div>`:'<div class="panel empty">Nenhum aporte registrado neste mês.</div>'}
      </section>`;
    content.querySelectorAll('[data-create-financial]').forEach(b=>b.addEventListener('click',()=>openFinancialForm(b.dataset.createFinancial)));
    wireEdits();
  }
  const knownFinancialValue=value=>Number.isSafeInteger(value)?cents(value):'<span class="unknown">não conhecido</span>';

  function wireEdits(){document.querySelectorAll('[data-edit]').forEach(b=>b.addEventListener('click',()=>openEdit(b.dataset.edit)))}
  function field(label,name,value,type='text',span=false,placeholder=''){return `<label class="field ${span?'span-2':''}"><span>${label}</span><input name="${name}" type="${type}" value="${esc(value??'')}" ${placeholder?`placeholder="${esc(placeholder)}"`:''}></label>`}
  function moneyValue(n){return n===null||n===undefined?'':inputMoney(n)}
  function openFinancialForm(kind){
    financialFormKind=kind;
    const form=$('#financial-form'),month=monthInput.value||localToday().slice(0,7),date=month===localToday().slice(0,7)?localToday():'';
    form.reset();
    const investment=kind==='meta-investimento';
    $('#financial-dialog-title').textContent=({renda:'Registrar renda recebida','meta-investimento':'Definir meta de investimento','meta-prioridade':'Adicionar prioridade',aporte:'Registrar aporte'})[kind];
    let fields='';
    if(kind==='renda')fields=field('Fonte de renda','descricao','','text',true)+field('Data de recebimento','data',date,'date')+field('Valor recebido','valor','','text',false,'Ex.: 250,00');
    else if(kind==='aporte')fields=field('Destino do aporte','descricao','','text',true)+field('Data','data',date,'date')+field('Valor','valor','','text',false,'Ex.: 250,00');
    else fields=(investment?'<div class="field span-2"><span>Meta de investimento</span><b>Investimentos</b></div>':field('Descrição da prioridade','descricao','','text',true))+field('Mês','mes',month,'month')+field('Valor planejado','valor','','text',false,'Ex.: 250,00')+(investment?'':`<label class="field"><span>Categoria ou subcategoria (opcional)</span><select name="categoria_id">${categoryOptions()}</select></label>`);
    $('#financial-fields').innerHTML=fields;
    for(const input of $('#financial-fields').querySelectorAll('input'))input.required=true;
    const amount=form.elements.valor;
    if(amount)amount.inputMode='decimal';
    if(form.elements.data)form.elements.data.max=localToday();
    $('#financial-dialog').showModal();
  }
  async function submitFinancial(e){
    e.preventDefault();
    try{
      const fd=new FormData(e.currentTarget),kind=financialFormKind,amount=parseMoney(fd.get('valor'));
      if(amount<=0)throw Error('O valor deve ser maior que zero.');
      let pedido,label;
      if(kind==='renda'){
        const descricao=fd.get('descricao').trim();if(!descricao)throw Error('Informe a fonte da renda.');
        pedido={operacao:'criar_renda',descricao,data:fd.get('data'),valor_centavos:amount};label=`Registrar renda de ${descricao}`;
      }else if(kind==='aporte'){
        const descricao=fd.get('descricao').trim();if(!descricao)throw Error('Informe o destino do aporte.');
        pedido={operacao:'criar_aporte',descricao,data:fd.get('data'),valor_centavos:amount};label=`Registrar aporte em ${descricao}`;
      }else{
        const investment=kind==='meta-investimento',descricao=investment?'Investimentos':fd.get('descricao').trim();
        if(!descricao)throw Error('Informe a prioridade.');
        pedido={operacao:'criar_meta_destinacao',descricao,mes:fd.get('mes'),valor_centavos:amount,natureza:investment?'investimento':'prioridade'};
        if(!investment&&fd.get('categoria_id'))pedido.categoria_id=fd.get('categoria_id');
        label=`Definir ${investment?'meta de investimento':'prioridade'}: ${descricao}`;
      }
      await prepare(pedido,label);
      $('#financial-dialog').close();
    }catch(err){setNotice(errorText(err),'error')}
  }
  function openEdit(id){let r=record(id);if(r?.tipo==='aulas'){showLessons();return}if(!r){for(const a of state.acertos?.registros||[])for(const l of a.liquidacoes||[])if(l.id===id)r={tipo:'liquidacao_acerto',versao:l.versao,dados:l.dados||l};}if(!r)return;editRecord={id,...r};$('#dialog-title').textContent=`Editar ${typeLabel(r.tipo).toLocaleLowerCase('pt-BR')}`;const d=r.dados;let fields='';
    if(['cobranca','ajuste','compra'].includes(r.tipo)){fields=field(r.tipo==='compra'?'Nome na fatura':'Descrição','descricao',d.descricao,'text',true)+field('Data','data',d.data,'date')+(d.vencimento?field('Vencimento da fatura','vencimento',d.vencimento,'date'):'')+field('Valor integral','valor_centavos',moneyValue(d.valor_centavos),'text',false,'Ex.: 35,90')+field('Sua parte','pessoal_centavos',moneyValue(d.pessoal_centavos),'text',false,'Deixe vazio se desconhecido')+`<label class="field span-2"><span>Contexto da divisão ou correção</span><textarea name="contexto" rows="2">${esc(d.contexto||'')}</textarea></label>`}
    else if(r.tipo==='acerto'){fields=field('Pessoa','pessoa',d.pessoa)+field('Valor original','valor_centavos',moneyValue(d.valor_centavos),'text')+field('Descrição','descricao',d.descricao,'text',true)+`<div class="field"><span>Direção</span><b>${d.sentido==='a_receber'?'A receber':'A pagar'}</b></div>`+field('Data original','data',d.data,'date')+field('Data prevista (opcional)','data_prevista',d.data_prevista,'date')}
    else if(r.tipo==='liquidacao_acerto'){fields=field('Valor recebido ou pago','valor_centavos',moneyValue(d.valor_centavos),'text')+field('Data','data',d.data,'date')+`<label class="field"><span>Cancelar esta movimentação</span><select name="anulado"><option value="false">Não</option><option value="true" ${d.anulado?'selected':''}>Sim</option></select></label>`}
    else if(r.tipo==='compromisso'){fields=field('Nome na fatura','descricao',d.descricao,'text',true)+field('Início','inicio',d.inicio,'date')+field('Fim (opcional)','fim',d.fim,'date')+field('Periodicidade em meses','periodicidade_meses',d.periodicidade_meses,'number')+field('Sua parte por ocorrência','pessoal_centavos',moneyValue(d.pessoal_centavos),'text',false,'Deixe vazio se desconhecido')+`<label class="field span-2"><span>Contexto</span><textarea name="contexto" rows="2">${esc(d.contexto||'')}</textarea></label>${scheduleEditor('Fases de preço','fases',d.fases||[],'fase')}`}
    else if(r.tipo==='aulas'){fields=`<div class="field"><span>Professor</span><b>${esc(d.professor)}</b></div>`+field('Saldo de aulas','saldo_aulas',d.saldo_aulas,'number')+(d.total_aulas!==undefined?field('Total de aulas do pacote','total_aulas',d.total_aulas,'number'):'')+(d.realizadas!==undefined?field('Aulas realizadas','realizadas',d.realizadas,'number'):'')+field('Mensalidade','mensalidade_centavos',moneyValue(d.mensalidade_centavos),'text')+field('Precisão','precisao',d.precisao)+`<label class="field span-2"><span>Contexto</span><textarea name="contexto" rows="3">${esc(d.contexto||'')}</textarea></label>`}
    else if(r.tipo==='posicao'){fields=field('Data da fotografia','data',d.data,'date')+field('Descrição','descricao',d.descricao)+positionFields(d,false)}
    else if(r.tipo==='renda'||r.tipo==='aporte'){fields=field(r.tipo==='renda'?'Fonte de renda':'Destino do aporte','descricao',d.descricao,'text',true)+field('Data','data',d.data,'date')+field('Valor','valor_centavos',moneyValue(d.valor_centavos),'text',false,'Ex.: 250,00')}
    else if(r.tipo==='meta_destinacao'){fields=(d.natureza==='prioridade'?field('Descrição','descricao',d.descricao,'text',true):'<div class="field span-2"><span>Meta de investimento</span><b>Investimentos</b></div>')+field('Mês','mes',d.mes,'month')+field('Valor planejado','valor_centavos',moneyValue(d.valor_centavos),'text',false,'Ex.: 250,00')+(d.natureza==='prioridade'?`<label class="field"><span>Categoria ou subcategoria (opcional)</span><select name="categoria_id">${categoryOptions(d.categoria_id||'',true)}</select></label>`:'')}
    else {setNotice('Este tipo de registro ainda não pode ser editado nesta tela.','error');return}
    if(r.tipo==='compra'){const mensal=typeof d.mensalidade_no_orcamento==='boolean'?d.mensalidade_no_orcamento:!!d.renovacao_automatica;fields+=monthlyNatureField(mensal);fields+=scheduleEditor('Parcelas do cronograma','cronograma',d.cronograma||[],'parcela')}
    if(['compra','compromisso'].includes(r.tipo))fields+=field('Detalhe (opcional)','detalhe',d.detalhe,'text',true);
    $('#edit-fields').innerHTML=fields;
    if(['renda','aporte','meta_destinacao'].includes(r.tipo)){
      for(const name of ['descricao','data','mes','valor_centavos']){
        const input=$('#edit-fields').querySelector(`[name="${name}"]`);
        if(input)input.required=true;
      }
      const date=$('#edit-fields').querySelector('[name="data"]');if(date)date.max=localToday();
    }
    $('#review-annul').hidden=!['cobranca','ajuste','renda','meta_destinacao','aporte'].includes(r.tipo);
    $('#edit-form').elements.motivo.value='';
    if(r.tipo==='posicao')bindAssetRows($('#edit-form'));
    $('#edit-dialog').showModal();
    $('#edit-fields').querySelector('[data-add-phase]')?.addEventListener('click',()=>{const rows=$('[data-list="fases"]');const prev=(editRecord.dados.fases||[]).at(-1)||{};const row=document.createElement('div');row.className='schedule-row';row.innerHTML=`<input data-key="data" type="date" aria-label="Início da fase"><input data-key="valor" inputmode="decimal" value="${esc(moneyValue(prev.valor_centavos))}" aria-label="Valor do ciclo"><input data-key="pessoal" inputmode="decimal" value="${esc(moneyValue(prev.pessoal_centavos))}" placeholder="pessoal?" aria-label="Parte pessoal">`;rows.append(row)});
  }
  function scheduleEditor(label,name,rows,kind){return `<div class="field span-2"><span>${label}${kind==='fase'?' <button class="table-action" type="button" data-add-phase>＋ Nova fase</button>':''}</span><div class="schedule-list" data-list="${name}" data-kind="${kind}">${rows.map((x,i)=>`<div class="schedule-row" data-index="${i}">${kind==='ativo'?`<input data-key="nome" value="${esc(x.nome)}" aria-label="Nome do ativo">`:`<input data-key="data" type="date" value="${esc(kind==='fase'?x.desde:x.data)}" aria-label="Data">`}${kind==='fase'?`<input data-key="valor" inputmode="decimal" value="${esc(moneyValue(x.valor_centavos))}" aria-label="Valor do ciclo">`:`<input data-key="valor" inputmode="decimal" value="${esc(moneyValue(x.valor_centavos))}" aria-label="Valor">`}${kind==='fase'?`<input data-key="pessoal" inputmode="decimal" value="${esc(moneyValue(x.pessoal_centavos))}" placeholder="pessoal?" aria-label="Parte pessoal">`:kind==='parcela'?`<input data-key="pessoal" inputmode="decimal" value="${esc(moneyValue(x.pessoal_centavos))}" placeholder="pessoal?" aria-label="Parte pessoal">`:''}</div>`).join('')}</div><small class="muted">${rows.length} item(ns) registrados. Edite os valores mantendo a ordem.</small></div>`}
  function changedPatch(form){const fd=new FormData(form),d=editRecord.dados,patch={};const set=(k,v)=>{if(v===null&&d[k]===undefined)return;if(JSON.stringify(v)!==JSON.stringify(d[k]))patch[k]=v};for(const k of ['descricao','data','data_prevista','vencimento','inicio','fim','mes','contexto','observacao','precisao','pessoa','detalhe'])if(fd.has(k))set(k,fd.get(k).trim()||null);for(const k of ['periodicidade_meses','saldo_aulas','total_aulas','realizadas'])if(fd.has(k))set(k,Number(fd.get(k)));for(const k of ['valor_centavos','pessoal_centavos','mensalidade_centavos','fatura_informada_centavos'])if(fd.has(k)){const v=fd.get(k).trim(),parsed=v===''?null:parseMoney(v,editRecord.tipo==='ajuste');if(['renda','meta_destinacao','aporte'].includes(editRecord.tipo)&&k==='valor_centavos'&&parsed!==null&&parsed<=0)throw Error('O valor deve ser maior que zero.');set(k,parsed)}if(fd.has('categoria_id'))set('categoria_id',fd.get('categoria_id')||null);if(fd.has('anulado'))set('anulado',fd.get('anulado')==='true');if(fd.has('mensalidade_no_orcamento'))set('mensalidade_no_orcamento',fd.get('mensalidade_no_orcamento')==='true');
    if(editRecord.tipo==='posicao')set('ativos',readAssets(form));
    for(const name of ['fases','cronograma']){const list=$(`[data-list="${name}"]`,form);if(!list)continue;const kind=list.dataset.kind;const before=d[name]||[];const rows=[...list.querySelectorAll('.schedule-row')].map((row,i)=>{const original=before[i]||(kind==='fase'?before.at(-1):{})||{};const get=k=>row.querySelector(`[data-key="${k}"]`)?.value??'';const out={...original};if(kind==='ativo'){out.nome=get('nome').trim();out.valor_centavos=parseMoney(get('valor'))}else{const date=get('data');if(kind==='fase')out.desde=date;else out.data=date;out.valor_centavos=get('valor').trim()===''?null:parseMoney(get('valor'));if(row.querySelector('[data-key="pessoal"]')){const v=get('pessoal').trim();out.pessoal_centavos=v===''?null:parseMoney(v)}}return out});set(name,rows)}return patch}
  $('#edit-form').addEventListener('submit',async e=>{e.preventDefault();if(!editRecord)return;try{const patch=changedPatch(e.currentTarget);const motivo=new FormData(e.currentTarget).get('motivo').trim();if(!motivo)throw Error('Informe o motivo da alteração.');if(!Object.keys(patch).length)throw Error('Nenhum campo foi alterado.');await prepare({operacao:'editar',id:editRecord.id,versao:editRecord.versao,patch,motivo},`Corrigir ${typeLabel(editRecord.tipo).toLocaleLowerCase('pt-BR')}: ${editRecord.dados.descricao||editRecord.dados.professor||editRecord.id}`);$('#edit-dialog').close()}catch(err){setNotice(errorText(err),'error')}});
  $('#review-annul').addEventListener('click',async()=>{
    const motivo=$('#edit-form').elements.motivo.value.trim();
    try{
      if(!motivo)throw Error('Informe o motivo da anulação.');
      await prepare({operacao:'anular',id:editRecord.id,versao:editRecord.versao,motivo},`Anular ${editRecord.dados.descricao}`);
      $('#edit-dialog').close();
    }catch(err){setNotice(errorText(err),'error')}
  });
  function openSettle(id,all=false){
    const records=state.acertos?.registros||[], a=records.find(x=>x.id===id);
    if(!a)return;
    const pending=all?records.filter(x=>x.chave_pessoa===a.chave_pessoa&&x.sentido===a.sentido&&x.restante_centavos>0):[];
    editRecord={...a,pending};
    const incoming=a.sentido==='a_receber';
    $('#settle-title').textContent=all?(incoming?'Quitar tudo a receber':'Quitar tudo a pagar'):(incoming?'Registrar recebimento':'Registrar pagamento');
    const form=$('#settle-form');
    form.reset();
    form.elements.data.value=localToday();
    form.elements.valor.readOnly=all;
    const amount=all?pending.reduce((sum,x)=>sum+x.restante_centavos,0):a.restante_centavos??a.valor_centavos;
    form.elements.valor.value=all?inputMoney(amount):'';
    $('#settle-balance').textContent=all?`${a.pessoa} · ${pending.length} acerto(s) · ${cents(amount)}`:`${a.pessoa} · saldo restante ${cents(amount)}`;
    $('#settle-dialog').showModal();
  }
  $('#settle-form').addEventListener('submit',async e=>{
    e.preventDefault();
    try{
      const fd=new FormData(e.currentTarget), a=editRecord, amount=parseMoney(fd.get('valor'));
      if(amount<=0)throw Error('O valor deve ser maior que zero.');
      const request={data:fd.get('data'),motivo:fd.get('motivo').trim()};
      const action=a.sentido==='a_receber'?'Receber de':'Pagar a';
      if(a.pending.length){
        Object.assign(request,{operacao:'liquidar_todos',pessoa:a.pessoa,sentido:a.sentido,
          versoes:Object.fromEntries(a.pending.map(x=>[x.id,x.versao]))});
      }else{
        Object.assign(request,{operacao:'liquidar',id:a.id,versao:a.versao,valor_centavos:amount});
      }
      await prepare(request,`${action} ${a.pessoa}${a.pending.length?` · ${a.pending.length} acerto(s)`:''}: ${cents(amount)}`);
      $('#settle-dialog').close();
    }catch(err){setNotice(errorText(err),'error')}
  });
  function humanPreview(value,completo=false){
    const labels={subtotal_centavos:'Soma dos itens',linhas_pendentes:'Linhas pendentes',quantidade_lancamentos:'Lançamentos conciliados',fatura_informada_centavos:'Valor informado da fatura',tarifa_centavos:'Tarifa',unidade:'Cobrança por',minutos:'Duração em minutos',profissional:'Profissional',id:'Registro',tipo:'Tipo',versao:'Versão',novo:'Novo registro',antes:'Antes',depois:'Depois',nome:'Nome',ativa:'Ativa',pai_id:'Categoria principal',descricao:'Descrição',detalhe:'Detalhe',pessoa:'Pessoa',valor_centavos:'Valor',pessoal_centavos:'Sua parte',data:'Data',inicio:'Início',fim:'Término',vencimento:'Vencimento',desde:'A partir de',periodicidade_meses:'Intervalo em meses',cronograma:'Parcelas',fases:'Preços',sentido:'Direção',situacao:'Situação',anulado:'Cancelado',motivo:'Motivo',categoria_id:'Categoria',mensalidade_no_orcamento:'Considerar como assinatura/plano mensal',contexto:'Contexto',meio:'Pagamento',data_original:'Data original',data_prevista:'Data prevista',estado:'Situação da aula',extra:'Aula extra',quantidade:'Quantidade de aulas',natureza:'Natureza',precisao:'Precisão',competencia:'Mês de referência',mes:'Mês de referência',dias_semana:'Dias habituais',pausas:'Pausas'};
    const technical=new Set(['origens','origens_contexto','origens_classificacao','moeda','evidencia','compra','compromisso','cobranca','aulas','acerto','previsao','servico','sessao_servico']);
    const lines=[];
    function walk(v,k='',depth=0){
      if(!completo&&technical.has(k))return;
      const prefix='  '.repeat(depth),label=labels[k]||k;
      if(v===null){lines.push(`${prefix}${label}: ${k==='categoria_id'?'Sem categoria':'não informado'}`);return}
      if(Array.isArray(v)){if(k)lines.push(`${prefix}${label}:`);v.forEach((x,i)=>{if(k==='cronograma')lines.push(`${prefix}  Parcela ${i+1}`);walk(x,'',depth+1)});return}
      if(v&&typeof v==='object'){if(k)lines.push(`${prefix}${label}:`);for(const [key,val] of Object.entries(v))walk(val,key,depth+(k?1:0));return}
      let shown=String(v);
      if(k==='categoria_id'||k==='pai_id'){const c=categories().find(c=>c.id===v),pai=categories().find(p=>p.id===c?.pai_id);shown=c?(pai?`${pai.nome} › ${c.nome}`:c.nome):'Categoria indisponível'}
      else if(k.endsWith('_centavos')&&Number.isSafeInteger(v))shown=cents(v);
      else if(['data','data_prevista','inicio','fim','vencimento','desde'].includes(k)&&typeof v==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(v))shown=dateLabel(v);
      else if(k==='mes'&&typeof v==='string'&&/^\d{4}-\d{2}$/.test(v))shown=monthLabel(v);
      else if(typeof v==='boolean')shown=v?'Sim':'Não';
      else shown=({cartao:'Cartão',direto:'Pagamento direto',a_receber:'A receber',a_pagar:'A pagar',pendente:'Pendente',acertado:'Acertado',sessao:'Sessão',hora:'Hora',prevista:'Prevista',realizada:'Realizada',nao_aconteceu:'Não aconteceu',credito:'Crédito',ajuste:'Ajuste',estimado:'Estimado',confirmado:'Confirmado',investimento:'Investimento',prioridade:'Prioridade'})[v]||shown;
      lines.push(`${prefix}${label}: ${shown}`);
    }
    walk(value);return lines.join('\n');
  }
  function resumirPrevia(previa){return (previa||[]).map(v=>{
    const antes=v.antes||{},depois=v.depois||{};
    const chaves=[...new Set([...Object.keys(antes),...Object.keys(depois)])].filter(k=>!['origens','origens_contexto','origens_classificacao'].includes(k)&&JSON.stringify(antes[k])!==JSON.stringify(depois[k]));
    if(v.antes==null)return {novo:Object.fromEntries(chaves.filter(k=>k!=='contexto').map(k=>[k,depois[k]??null]))};
    return {antes:Object.fromEntries(chaves.map(k=>[k,antes[k]??null])),depois:Object.fromEntries(chaves.map(k=>[k,depois[k]??null]))};
  })}
  function showReview(r,label){
    pendingToken=r.token;
    pendingText=`${label}\n\n${humanPreview(r.resumo||resumirPrevia(r.previa))}`;
    $('#review-content').innerHTML=`<div class="review-box">${esc(pendingText)}</div>${avisosRecolhidos(r.avisos)}<details class="provenance"><summary>Ver registro completo e fontes</summary><pre>${esc(humanPreview(r.previa||[],true))}</pre></details>`;
    $('#review-dialog').showModal();
    setNotice('');
  }
  async function prepare(pedido,label){
    setNotice('Preparando revisão…');
    try{showReview(await invoke('preparar',{pedido}),label)}
    catch(e){setNotice(errorText(e),'error');throw e}
  }
  $('#close-review').addEventListener('click',()=>$('#review-dialog').close());
  $('#back-review').addEventListener('click',()=>$('#review-dialog').close());
  $('#confirm-save').addEventListener('click',async()=>{
    if(!pendingToken)return;
    const b=$('#confirm-save');b.disabled=true;b.textContent='Salvando…';
    try{
      const result=await invoke('aplicar',{token:pendingToken});
      pendingToken=null;$('#review-dialog').close();
      const dialogo=$('#import-dialog');
      const mes=dialogo.open?importacao?.vencimento.slice(0,7):monthInput.value;
      if(dialogo.open)dialogo.close();
      await load(mes);
      mostrarResultadoGravacao(result);
    }catch(e){setNotice(errorText(e),'error')}
    finally{b.disabled=false;b.textContent='Salvar'}
  });
  const filters={natureza:'',categoria:'',situacao:'',busca:'',visaoGrupos:null,visaoCategorias:null,visaoCategoriaExata:false};
  let categoryMeasure='total_centavos', categoryLevel='principais';
  const overviewGroups=[['mensalidades','Assinaturas e mensalidades'],['parcelas','Compras parceladas'],['periodicos','Cobranças periódicas'],['pontuais','Pontuais e ajustes']];
  const overviewPrefs=(()=>{try{const saved=JSON.parse(localStorage.getItem('financas.visao-geral.filtros.v1')||'{}');return {groups:Array.isArray(saved.groups)?saved.groups:[],categories:Array.isArray(saved.categories)?saved.categories:[]}}catch{return {groups:[],categories:[]}}})();
  const hiddenOverviewGroups=new Set(overviewPrefs.groups.filter(x=>overviewGroups.some(g=>g[0]===x))), hiddenOverviewCategories=new Set(overviewPrefs.categories);
  let overviewFiltersOpen=false;
  let selectedItems=[], registerItem=null;
  const analyses=()=>Array.isArray(state?.analises)?state.analises:[];
  const selectedAnalysis=()=>analyses().find(a=>a.mes===monthInput.value);
  const hasKnownAmounts=a=>!!a&&(a.itens?.some(x=>Number.isSafeInteger(x.pessoal_centavos))||a.aulas_centavos>0);
  const categories=()=>Array.isArray(state?.categorias)?state.categorias:[];
  function categoryOptions(selected='',includeInactive=false){const active=c=>c.ativa&&(!c.pai_id||categories().some(p=>p.id===c.pai_id&&p.ativa));const options=categories().filter(active);if(includeInactive&&selected&&!options.some(c=>c.id===selected)){const current=categories().find(c=>c.id===selected);if(current)options.push(current)}return `<option value="">Sem categoria</option>`+options.map(c=>{const parent=categories().find(p=>p.id===c.pai_id),inactive=!active(c);return `<option value="${esc(c.id)}" ${c.id===selected?'selected':''}>${esc(parent?`${parent.nome} › ${c.nome}`:c.nome)}${inactive?' · inativa':''}</option>`}).join('')}
  const natureLabel=n=>({recorrente:'Recorrente',periodico:'Periódico',parcelado:'Compra parcelada',pontual:'Pontual'})[n]||n;
  function overviewGroup(item){const n=item.naturezas||[];return n.includes('parcelado')?'parcelas':n.includes('periodico')?'periodicos':n.includes('recorrente')?'mensalidades':'pontuais'}
  function overviewCategoryVisible(id){return !hiddenOverviewCategories.has(id==null?'__none__':String(id))}
  function overviewItemVisible(item){return !hiddenOverviewGroups.has(overviewGroup(item))&&overviewCategoryVisible(item.categoria_id)}
  function overviewAnalysis(a){
    const items=(a?.itens||[]).filter(item=>Number.isSafeInteger(item.pessoal_centavos)&&overviewItemVisible(item)), result={mes:a?.mes,items,realizado_centavos:0,previsto_centavos:0,total_centavos:0,aulas_centavos:0,gastos:0,estornos:0,outros_ajustes:0,tem_outros_ajustes:false,categorias:[],categorias_principais:[]};
    const details=new Map(), roots=new Map();
    for(const item of items){
      const value=item.pessoal_centavos, launched=item.situacao==='lancado';
      result.total_centavos+=value;
      if(launched){
        result.realizado_centavos+=value;
        if(item.tipo_movimento==='estorno')result.estornos+=value;
        else if(!item.tipo_movimento||item.tipo_movimento==='cobranca')result.gastos+=value;
        else {result.outros_ajustes+=value;result.tem_outros_ajustes=true}
      }else result.previsto_centavos+=value;
      if(item.tipo_aulas)result.aulas_centavos+=value;
      // Fatias representam gastos. Créditos continuam no líquido e na lista.
      if(value<=0)continue;
      const key=item.categoria_id??'__none__', parent=item.categoria_pai_id?categories().find(c=>c.id===item.categoria_pai_id):null, category=details.get(key)||{id:item.categoria_id??null,nome:item.categoria_nome||'Sem categoria',pai_id:item.categoria_pai_id??null,pai_nome:parent?.nome||null,realizado_centavos:0,previsto_centavos:0,aulas_centavos:0,total_centavos:0};
      category.total_centavos+=value; category[launched?'realizado_centavos':'previsto_centavos']+=value; if(item.tipo_aulas)category.aulas_centavos+=value; details.set(key,category);
      const rootId=category.pai_id||category.id, rootName=parent?.nome||category.nome;
      const root=roots.get(rootId??'__none__')||{id:rootId??null,nome:rootName,pai_id:null,pai_nome:null,realizado_centavos:0,previsto_centavos:0,aulas_centavos:0,total_centavos:0};
      root.total_centavos+=value; root[launched?'realizado_centavos':'previsto_centavos']+=value; if(item.tipo_aulas)root.aulas_centavos+=value; roots.set(rootId??'__none__',root);
    }
    result.categorias=[...details.values()].sort((x,y)=>(x.pai_nome||'').localeCompare(y.pai_nome||'','pt-BR')||x.nome.localeCompare(y.nome,'pt-BR'));
    result.categorias_principais=[...roots.values()].sort((x,y)=>x.nome.localeCompare(y.nome,'pt-BR'));
    return result;
  }
  function overviewFilterMarkup(){
    const list=categories();
    const hiddenCount=list.filter(c=>!overviewCategoryVisible(c.id)).length+Number(!overviewCategoryVisible(null));
    const hiddenTypes=hiddenOverviewGroups.size;
    const recorte=[hiddenTypes?`${hiddenTypes} ${hiddenTypes===1?'tipo oculto':'tipos ocultos'}`:'',hiddenCount?`${hiddenCount} ${hiddenCount===1?'categoria oculta':'categorias ocultas'}`:''].filter(Boolean).join(' · ');
    const compras=list.find(c=>!c.pai_id&&c.ativa&&c.nome.toLocaleLowerCase('pt-BR')==='compras');
    const option=(id,label)=>`<label class="overview-filter-option"><input type="checkbox" data-overview-category="${esc(id??'__none__')}" ${overviewCategoryVisible(id)?'checked':''}> <span>${esc(label)}</span></label>`;
    return `<div class="overview-filters">
      <div class="overview-scope"><span class="overview-filter-summary">${recorte||'Todos os gastos'}</span>
        ${recorte?'<button type="button" class="button quiet" id="reset-overview-filters">Limpar filtros</button>':''}
      </div>
      <div class="overview-filter-actions">
      ${compras?`<button type="button" class="button" data-compras="${esc(compras.id)}">Compras</button>`:''}
      <details class="overview-filter-details" ${overviewFiltersOpen?'open':''}>
        <summary>Filtros</summary>
        <div class="overview-filter-panel">
          <fieldset><legend>Tipo de gasto</legend>
            ${overviewGroups.map(([key,label])=>`<label class="overview-filter-option"><input type="checkbox" data-overview-group="${key}" ${hiddenOverviewGroups.has(key)?'':'checked'}> <span>${label}</span></label>`).join('')}
          </fieldset>
          <fieldset><legend>Categoria</legend>
            <div class="overview-selection"><button type="button" class="button" data-category-selection="all">Marcar todas</button><button type="button" class="button" data-category-selection="none">Desmarcar todas</button></div>
            <div class="overview-category-list">
              ${list.filter(c=>!c.pai_id).map(root=>{
                const children=list.filter(c=>c.pai_id===root.id);
                return children.length
                  ? `<div class="overview-category-group"><label class="overview-filter-option"><input type="checkbox" data-category-root> <strong>${esc(root.nome)}</strong></label><div class="overview-category-children">${option(root.id,'Sem subcategoria')}${children.map(c=>option(c.id,c.nome)).join('')}</div></div>`
                  : option(root.id,root.nome);
              }).join('')}
              ${option(null,'Sem categoria')}
            </div>
          </fieldset>
        </div>
      </details>
      </div>
    </div>`;
  }
  function updateOverviewFilters(focusSelector, categoryScroll=0){
    try {
      localStorage.setItem('financas.visao-geral.filtros.v1',JSON.stringify({
        groups:[...hiddenOverviewGroups], categories:[...hiddenOverviewCategories]
      }));
    } catch { /* Os filtros continuam ativos nesta janela. */ }
    renderOverview();
    const list=$('.overview-category-list',content);
    if(list)list.scrollTop=categoryScroll;
    if(focusSelector)$(focusSelector,content)?.focus({preventScroll:true});
  }
  function monthlyNatureField(selected=false){return `<label class="field span-2"><span>Como entra no mês?</span><select name="mensalidade_no_orcamento"><option value="false" ${selected?'':'selected'}>Compra parcelada, não recorrente</option><option value="true" ${selected?'selected':''}>Assinatura ou plano mensal</option></select><small class="muted">Planos mensais contam como custo no mês de cada parcela conhecida. Não criam parcelas futuras além do cronograma.</small></label>`}
  function subscriptionsTable(rows){
    if(!rows.length)return '<div class="panel empty">Nenhuma assinatura ou plano mensal conhecido neste mês.</div>';
    const items=rows.map(x=>{const d=record(x.id)?.dados||{},category=categories().find(c=>c.id===d.categoria_id),parent=categories().find(c=>c.id===category?.pai_id);return {name:d.descricao||x.descricao||'Plano sem nome',detail:d.detalhe,category:category?(parent?`${parent.nome} › ${category.nome}`:category.nome):'Sem categoria',amount:x.equivalente_mensal_centavos}}).sort((a,b)=>a.category.localeCompare(b.category,'pt-BR')||a.name.localeCompare(b.name,'pt-BR'));
    return `<div class="panel table-wrap"><table aria-label="Assinaturas e planos mensais por categoria"><thead><tr><th>Categoria</th><th>Assinatura ou plano</th><th class="numeric">No mês</th></tr></thead><tbody>${items.map(x=>`<tr><td>${esc(x.category)}</td><td>${esc(x.name)}${x.detail?`<div class="sub-text">${esc(x.detail)}</div>`:''}</td><td class="numeric money">${cents(x.amount)}</td></tr>`).join('')}</tbody></table></div>`;
  }

  function renderPositions(){
    const fotos=state.posicoes||[];
    return `${cardTitle('Posição registrada','Saldos declarados em uma data.')}
      <div class="panel panel-pad">
        <button id="new-position" type="button" class="button">Registrar saldos</button>
        ${fotos.length?fotos.map((foto,i)=>`<details class="provenance" ${i===0?'open':''}>
          <summary>${esc(dateLabel(foto.data))} · ${esc(foto.descricao)} · ${cents(foto.total_ativos_centavos)}</summary>
          <div class="plain-list">${foto.ativos.map(x=>`<div class="notice-row"><span>${esc(x.nome)}</span><b class="money">${cents(x.valor_centavos)}</b></div>`).join('')}</div>
          ${Number.isSafeInteger(foto.fatura_informada_centavos)?`<p class="muted">Fatura informada: ${cents(foto.fatura_informada_centavos)} · Saldos menos fatura: ${cents(foto.ativos_menos_fatura_informada_centavos)}</p>`:''}
          <p class="muted">${esc(foto.observacao)}</p>
          <button class="table-action" data-edit="${esc(foto.id)}">Corrigir fotografia</button>
        </details>`).join(''):'<p class="muted">Nenhuma fotografia de saldos registrada.</p>'}
      </div>`;
  }
  function overviewMonthlyChart(months, totals){
    const points=months.map((month,i)=>{
      const filtered=totals[i];
      const amount=filtered.items.length&&Number.isSafeInteger(filtered.total_centavos)?filtered.total_centavos:null;
      const description=amount!==null?cents(amount):hasKnownAmounts(month)?'Nada visível com os filtros':'Sem registros conhecidos';
      const label=monthLabel(month.mes);
      return {mes:month.mes,rotulo:label.slice(0,3).toLocaleLowerCase('pt-BR'),descricao:`${label}: ${description}`,valores:[amount],marca:amount===null?'—':''};
    });
    const selected=points.find(p=>p.mes===monthInput.value);
    return `${window.FinancasGraficoMensal.render(points,{selecionado:monthInput.value,esc,controles:'month-statement'})}
      <p class="horizon-chart-summary">${selected?`<strong>${esc(selected.descricao)}</strong>`:''}
        ${points.some(p=>p.marca)?'<span>— Sem valor no recorte</span>':''}</p>`;
  }

  function openBaseBalance(){
    const form=$('#base-balance-form'), parametros=state.saldo_base.parametros;
    const mesAtual=localToday().slice(0,7);
    form.elements.inicio.min=mesAtual;
    form.elements.inicio.value=parametros?.mes>=mesAtual?parametros.mes:
      monthInput.value>mesAtual?monthInput.value:mesAtual;
    form.elements.renda.value=inputMoney(parametros?.renda_mensal_centavos??0);
    form.elements.inicio.onchange=()=>{
      form.elements.saldo.value=form.elements.inicio.value===parametros?.mes?inputMoney(parametros.inicial_centavos):'';
    };
    form.elements.inicio.onchange();
    $('#base-balance-dialog').showModal();
  }

  $('#base-balance-form').addEventListener('submit',async event=>{
    event.preventDefault();
    const form=event.currentTarget, submit=form.querySelector('[type="submit"]');
    if(submit.disabled)return;
    submit.disabled=true;
    try{
      const saldo={mes:form.elements.inicio.value,
        inicial_centavos:parseMoney(form.elements.saldo.value,true),
        renda_mensal_centavos:parseMoney(form.elements.renda.value)};
      const atual=state;
      const resultado=await invoke('planejamento',{pedido:{acao:'salvar_saldo_base',saldo}});
      $('#base-balance-dialog').close();
      if(state===atual){
        state.saldo_base=resultado;
        if(currentView==='overview'){
          renderOverview();
          $('#plan-balance-title',content)?.focus({preventScroll:true});
        }
      }
    }catch(error){setNotice(errorText(error),'error')}
    finally{submit.disabled=false}
  });

  function renderOverview(){
    const source=selectedAnalysis(), months=analyses(), a=overviewAnalysis(source), monthTotals=months.map(overviewAnalysis);
    const settlement=state.acertos?.registros||[];
    const pendingReceipts=settlement.filter(x=>x.sentido==='a_receber'&&Number.isSafeInteger(x.restante_centavos)&&x.restante_centavos>0);
    const owing=pendingReceipts.reduce((sum,x)=>sum+x.restante_centavos,0);
    const expectedReceipts=pendingReceipts.filter(x=>x.data_prevista?.slice(0,7)===monthInput.value)
      .reduce((sum,x)=>sum+x.restante_centavos,0);
    const selected=getMonths().find(m=>referenceMonth(m)===monthInput.value)||{}, subscriptionRows=selected.recorrentes_referencia_fim_do_mes||[];
    const knownSubscriptions=subscriptionRows.filter(x=>Number.isSafeInteger(x.equivalente_mensal_centavos));
    const recurring=knownSubscriptions.length?knownSubscriptions.reduce((s,x)=>s+x.equivalente_mensal_centavos,0):null;
    const partialSubscriptions=knownSubscriptions.length<subscriptionRows.length;
    const subscriptionAmount=recurring===null?'<span class="unknown">em aberto</span>':cents(recurring);
    const main=categoryLevel==='principais';
    const chartRows=(main?a.categorias_principais:a.categorias)
      .filter(row=>row[categoryMeasure]>0);
    const fullEstimate=hasKnownAmounts(source)?source.itens.reduce((sum,item)=>sum+(item.pessoal_centavos??0),0):null;
    const hasLaunched=a.items.some(item=>item.situacao==='lancado');
    const showOtherAdjustments=monthTotals.some(m=>m.tem_outros_ajustes);
    const hasForecast=a.items.some(item=>item.situacao==='previsto');
    content.innerHTML=`${overviewFilterMarkup()}<div class="month-spread">
      <section id="month-statement" class="month-statement" aria-labelledby="month-statement-title">
        <h2 id="month-statement-title">Resumo do mês</h2>
        ${fullEstimate!==null?`<dl class="statement-net"><dt>Gasto previsto no mês</dt><dd>${cents(fullEstimate)}</dd></dl><p class="sub-text">Mês inteiro · lançado e a lançar</p>`:''}
        ${hasLaunched?'':hasForecast?'<p class="statement-status">Há previsões, mas ainda não há cobranças pessoais conhecidas.</p>':
          hasKnownAmounts(source)?'<p class="statement-status">Nenhum gasto neste recorte. Use os filtros para mudar a seleção.</p>':
          '<p class="statement-status">Sem valores pessoais conhecidos para este mês.</p>'}
        <dl class="statement-lines">
          ${a.items.length?`<div><dt>Gastos cobrados</dt><dd>${hasLaunched?cents(a.gastos):'—'}</dd></div>`:''}
          <div class="statement-secondary"><dt>Total integral das cobranças <small>Mês inteiro</small></dt><dd>${selected.tem_cobrancas_integrais_conhecidas?cents(selected.gastos_brutos_integral_centavos):'—'}</dd></div>
          ${a.items.length?`
          <div><dt>Estornos</dt><dd class="${a.estornos<0?'amount-credit':''}">${hasLaunched?cents(a.estornos):'—'}</dd></div>
          ${a.tem_outros_ajustes?`<div><dt>Outros ajustes</dt><dd>${cents(a.outros_ajustes)}</dd></div>`:''}
          <div><dt>Lançado líquido</dt><dd>${hasLaunched?cents(a.realizado_centavos):'—'}</dd></div>
          <div><dt>A lançar</dt><dd>${hasForecast?cents(a.previsto_centavos):'—'}</dd></div>
          ${hiddenOverviewGroups.size||hiddenOverviewCategories.size?`<div class="statement-total"><dt>Total no recorte</dt><dd>${cents(a.total_centavos)}</dd></div>`:''}`:''}
        </dl>
        <div class="statement-references">
          <button class="statement-action" id="open-subscriptions" type="button" aria-haspopup="dialog">
            <span>Assinaturas: base mensal<span class="statement-chevron" aria-hidden="true">›</span>${partialSubscriptions?'<small>Total parcial</small>':''}</span>
            <span class="money">${subscriptionAmount}</span>
          </button>
          <dl class="statement-lines"><div class="statement-secondary"><dt>Recebimentos previstos no mês</dt><dd>${cents(expectedReceipts)}</dd></div><div><dt>Acertos a receber <small>Todos os meses</small></dt><dd>${cents(owing)}</dd></div></dl>
        </div>
      </section>
      <section class="category-chart-panel" aria-labelledby="category-report-title">
        <div class="chart-heading"><h2 id="category-report-title">Gastos por categoria</h2><p>Valores pessoais antes dos créditos</p></div>
        <div class='analysis-controls' aria-label='Opções do gráfico'><div class='control-group' aria-label='Valores do gráfico'><button class='button ${categoryMeasure==='realizado_centavos'?'active':''}' data-measure='realizado_centavos' aria-pressed='${categoryMeasure==='realizado_centavos'}'>Já lançado</button><button class='button ${categoryMeasure==='total_centavos'?'active':''}' data-measure='total_centavos' aria-pressed='${categoryMeasure==='total_centavos'}'>Lançado + previsto</button></div><div class='control-group' aria-label='Nível das categorias'><button class='button ${categoryLevel==='principais'?'active':''}' data-level='principais' aria-pressed='${categoryLevel==='principais'}'>Categorias</button><button class='button ${categoryLevel==='detalhe'?'active':''}' data-level='detalhe' aria-pressed='${categoryLevel==='detalhe'}'>Detalhar</button></div></div>
        ${chartRows.length?categoryBreakdown(chartRows):'<div class="empty category-empty">Sem gastos conhecidos para esta seleção.</div>'}
      </section></div>
      ${state.saldo_base?window.FinancasPlanejamento.renderBalance(state.saldo_base.projecao,state.saldo_base.parametros,{esc,cents},'',true):''}
      <section class='horizon-section' aria-label='Gastos por mês'>
        <div class='section-head horizon-heading'><div><h2>Gastos por mês</h2><p>${months.length?`Total pessoal conhecido · ${esc(monthLabel(months[0].mes))} a ${esc(monthLabel(months.at(-1).mes))}`:''}</p></div>${months.length?`<div class='horizon-controls' aria-label='Navegar entre períodos'><button type='button' class='button' data-month='${esc(monthFromNumber(monthNumber(months[0].mes)-1))}' aria-label='Ver 12 meses anteriores'>‹ Anteriores</button><button type='button' class='button' data-month='${esc(monthFromNumber(monthNumber(months.at(-1).mes)+1))}' aria-label='Ver 12 meses seguintes'>Seguintes ›</button></div>`:''}</div>
        ${months.length?overviewMonthlyChart(months,monthTotals):''}
        ${months.length?`<div class='panel table-wrap horizon' tabindex='0' role='region' aria-label='Tabela de gastos por mês'><table aria-label='Valores conhecidos por mês'><thead><tr><th scope='col'>Mês</th><th scope='col' class='numeric'>Gastos cobrados</th><th scope='col' class='numeric'>Estornos</th>${showOtherAdjustments?"<th scope='col' class='numeric'>Outros ajustes</th>":''}<th scope='col' class='numeric'>Lançado líquido</th><th scope='col' class='numeric'>A lançar</th><th scope='col' class='numeric'>Total conhecido</th></tr></thead><tbody>${monthTotals.map((filtered,i)=>{const m=months[i],active=m.mes===monthInput.value,known=hasKnownAmounts(m),launched=filtered.items.some(x=>x.situacao==='lancado');return `<tr class='${active?'selected':''}'><th scope='row'><button type='button' class='horizon-month ${active?'selected':''}' data-month='${esc(m.mes)}' aria-pressed='${active}'>${esc(monthLabel(m.mes))}</button></th>${filtered.items.length?`<td class='numeric'>${launched?cents(filtered.gastos):'—'}</td><td class='numeric'>${filtered.estornos?cents(filtered.estornos):'—'}</td>${showOtherAdjustments?`<td class='numeric'>${filtered.tem_outros_ajustes?cents(filtered.outros_ajustes):'—'}</td>`:''}<td class='numeric'>${launched?cents(filtered.realizado_centavos):'—'}</td><td class='numeric'>${filtered.items.some(x=>x.situacao==='previsto')?cents(filtered.previsto_centavos):'—'}</td><td class='numeric horizon-total'>${cents(filtered.total_centavos)}</td>`:known?`<td colspan='${showOtherAdjustments?6:5}' class='numeric muted'>Nada visível com os filtros</td>`:`<td colspan='${showOtherAdjustments?6:5}' class='numeric muted'>Sem registros conhecidos</td>`}</tr>`}).join('')}</tbody></table></div>`:'<div class="panel empty">Análise ainda não disponível.</div>'}
        <p class='horizon-note muted'>A lançar inclui previsões e aulas. Ausência de registros conhecidos ou filtros sem resultado não confirma ausência de gastos.</p>
      </section>
      <details class='panel agenda-details'><summary>Agenda de referências (${(state.agenda||[]).length})</summary><p class='muted'>Datas de serviço e previsões para consulta; esta lista não é uma soma adicional de gastos.</p>${(state.agenda||[]).length?`<ul>${state.agenda.map(x=>`<li><b>${esc(x.descricao)}</b> · ${esc(x.data?dateLabel(x.data):monthLabel(x.mes))} · ${x.referencia==='financeira'?'Referência financeira':'Referência de serviço'}${Number.isSafeInteger(x.valor_centavos)?` · integral ${cents(x.valor_centavos)}`:''}${Number.isSafeInteger(x.pessoal_centavos)?` · pessoal ${cents(x.pessoal_centavos)}`:''} · ${esc(x.precisao||'precisão não informada')}</li>`).join('')}</ul>`:'<p class="muted">Nenhuma referência registrada.</p>'}</details>
      <div class='split'><section>${cardTitle('Conferências e planejamento','Informações para revisar e premissas das previsões.')}<div class='panel panel-pad'>${avisosRecolhidos([...(state.pendencias||[]).filter(p=>p.classe!=='planejamento').map(p=>p.descricao||p.texto||'Pendência registrada'),...(selected.pessoal_indefinido||[]).map(p=>`${p.descricao||'Lançamento'}: parte pessoal a conferir`)],'A conciliar')}${avisosRecolhidos((state.pendencias||[]).filter(p=>p.classe==='planejamento').map(p=>p.descricao||p.texto||'Premissa registrada'),'Premissas de planejamento')}${!(state.pendencias||[]).length&&!(selected.pessoal_indefinido||[]).length?'<div class="empty">Nenhuma conferência ou premissa registrada.</div>':''}</div></section><section>${renderPositions()}</section></div>`;

    window.FinancasGraficoMensal.apply(content);
    $('[data-plan-balance]',content)?.addEventListener('click',openBaseBalance);
    if(state.saldo_base)window.FinancasPlanejamento.wireBalanceChart(content);
    const details=$('.overview-filter-details',content);
    details.addEventListener('toggle',()=>{if(details.isConnected)overviewFiltersOpen=details.open});
    details.addEventListener('keydown',event=>{
      if(event.key!=='Escape'||!details.open)return;
      details.open=false;overviewFiltersOpen=false;
      $('summary',details).focus();
    });
    const filterInputSelector='[data-overview-group], [data-overview-category], [data-category-root]';
    const filterInputs=[...content.querySelectorAll(filterInputSelector)];
    const hidden=(set,key,checked)=>checked?set.delete(key):set.add(key);
    filterInputs.forEach((input,index)=>{
      if(input.hasAttribute('data-category-root')){
        const children=[...input.closest('.overview-category-group').querySelectorAll('[data-overview-category]')];
        input.checked=children.every(child=>child.checked);
        input.indeterminate=!input.checked&&children.some(child=>child.checked);
        input.addEventListener('change',()=>{
          for(const child of children)hidden(hiddenOverviewCategories,child.dataset.overviewCategory,input.checked);
          refreshFilter(index);
        });
      }else if(input.dataset.overviewGroup){
        input.addEventListener('change',()=>{
          hidden(hiddenOverviewGroups,input.dataset.overviewGroup,input.checked);
          refreshFilter(index);
        });
      }else{
        input.addEventListener('change',()=>{
          hidden(hiddenOverviewCategories,input.dataset.overviewCategory,input.checked);
          refreshFilter(index);
        });
      }
    });
    function refreshFilter(index){
      overviewFiltersOpen=details.open;
      updateOverviewFilters(null,$('.overview-category-list',content).scrollTop);
      content.querySelectorAll(filterInputSelector)[index]?.focus({preventScroll:true});
    }
    $('#open-subscriptions',content)?.addEventListener('click',()=>{
      const dialog=$('#subscriptions-dialog');
      $('#subscriptions-month').textContent=monthLabel(monthInput.value);
      $('#subscriptions-total').innerHTML=`${partialSubscriptions?'Total pessoal conhecido (parcial)':'Base mensal pessoal'} <strong>${subscriptionAmount}</strong>`;
      $('#subscriptions-content').innerHTML=subscriptionsTable(subscriptionRows);
      dialog.addEventListener('close',()=>$('#open-subscriptions',content)?.focus(),{once:true});
      dialog.showModal();
    });
    $('[data-compras]',content)?.addEventListener('click',event=>abrirCategoria(event.currentTarget.dataset.compras,true));
    content.querySelectorAll('[data-category-selection]').forEach(button=>button.addEventListener('click',()=>{
      overviewFiltersOpen=true;
      const mode=button.dataset.categorySelection;
      hiddenOverviewCategories.clear();
      if(mode==='none')for(const input of content.querySelectorAll('[data-overview-category]'))hiddenOverviewCategories.add(input.dataset.overviewCategory);
      updateOverviewFilters(`[data-category-selection="${mode}"]`);
    }));
    $('#reset-overview-filters')?.addEventListener('click',()=>{
      hiddenOverviewGroups.clear();
      hiddenOverviewCategories.clear();
      updateOverviewFilters('.overview-filter-details > summary');
    });
    content.querySelectorAll('[data-measure]').forEach(b=>b.addEventListener('click',()=>{categoryMeasure=b.dataset.measure;renderOverview();content.querySelector(`[data-measure='${categoryMeasure}']`)?.focus()}));content.querySelectorAll('[data-level]').forEach(b=>b.addEventListener('click',()=>{categoryLevel=b.dataset.level;renderOverview();content.querySelector(`[data-level='${categoryLevel}']`)?.focus()}));
    content.querySelectorAll('[data-month]').forEach(button=>button.addEventListener('click',async()=>{
      const mes=button.dataset.month;
      if(mes===monthInput.value&&content.getAttribute('aria-busy')!=='true')return;
      const selector=button.classList.contains('monthly-chart-month')?'.monthly-chart-month':'.horizon-month';
      if(await load(mes)&&currentView==='overview')content.querySelector(`${selector}[data-month='${mes}']`)?.focus({preventScroll:true});
    }));
    $('#new-position').addEventListener('click',()=>openNewEntry('posicao'));
    content.querySelectorAll('[data-category]').forEach(b=>b.addEventListener('click',()=>abrirCategoria(b.dataset.category)));wireEdits();
  }
  function abrirCategoria(id, apenasCategoria=false){
    Object.assign(filters,{
      categoria:id,visaoCategoriaExata:!apenasCategoria&&categoryLevel==='detalhe',natureza:'',busca:'',
      situacao:!apenasCategoria&&categoryMeasure==='realizado_centavos'?'lancado':'',
      visaoGrupos:!apenasCategoria&&hiddenOverviewGroups.size?[...hiddenOverviewGroups]:null,
      visaoCategorias:!apenasCategoria&&hiddenOverviewCategories.size?[...hiddenOverviewCategories]:null
    });
    currentView='entries';render();
    document.querySelector('#page-title')?.focus?.();
  }

  function categoryBreakdown(rows){
    const value=row=>row[categoryMeasure];
    const ranked=rows.filter(row=>value(row)>0).sort((a,b)=>value(b)-value(a));
    const total=ranked.reduce((sum,row)=>sum+value(row),0);
    if(!total)return '';
    const percent=new Intl.NumberFormat('pt-BR',{style:'percent',maximumFractionDigits:1});
    const share=amount=>amount/total<0.0005?'&lt;0,1%':percent.format(amount/total);
    const columns=(name,amount)=>`
      <span class="category-name">${name}</span>
      <meter class="category-share" max="${total}" value="${amount}" aria-hidden="true"></meter>
      <b class="money">${cents(amount)}</b><span class="category-percent">${share(amount)}</span>`;
    const rowButton=row=>{
      const name=row.pai_nome?`${row.pai_nome} › ${row.nome}`:row.nome;
      return `<button type="button" class="category-breakdown-row" data-category="${esc(row.id??'__none__')}" title="Ver lançamentos da categoria, incluindo créditos">${columns(esc(name),value(row))}</button>`;
    };
    const remaining=ranked.slice(6);
    return `<div class="category-breakdown">
      <div class="category-chart-total"><span>Antes dos créditos</span><strong class="money">${cents(total)}</strong></div>
      ${ranked.slice(0,6).map(rowButton).join('')}
      ${remaining.length?`<details class="category-remaining"><summary class="category-breakdown-row">${columns(`Demais categorias (${remaining.length})`,remaining.reduce((sum,row)=>sum+value(row),0))}</summary>${remaining.map(rowButton).join('')}</details>`:''}
    </div>`;
  }
  function eventAmount(x,n){return x.moeda&&x.moeda!=='BRL'?(Number.isSafeInteger(n)?esc(`${inputMoney(n)} ${x.moeda}`):'<span class="unknown">não informado</span>'):cents(n)}
  function linksCompra(item){
    const r=record(item.id_registro), d=r?.dados;
    const id=r?.tipo==='compra'?item.id_registro:d?.compra||(r?.tipo==='ajuste'?record(d.cobranca)?.dados?.compra:null);
    return id&&state.resumos_compras?.[id]?`<button class="table-action" data-ver-compra="${esc(id)}">Ver compra</button>`:'';
  }
  function abrirCompra(id){
    currentView='commitments';render();
    const detail=[...content.querySelectorAll('[data-compra]')].find(el=>el.dataset.compra===id);
    if(detail){detail.open=true;detail.querySelector('summary')?.focus();detail.scrollIntoView({block:'nearest'})}
  }
  function renderEntries(){const a=selectedAnalysis();const known=Array.isArray(a?.itens)?a.itens:[];const outside=(a?.fora_total||[]).filter(x=>x.id_registro&&!known.some(i=>i.id_registro===x.id_registro&&i.data===x.data)).map(x=>{const r=record(x.id_registro),c=categories().find(c=>c.id===x.categoria_id);return {...x,id:`fora:${x.id_registro}:${x.data||''}`,fora_total:true,categoria_nome:c?.nome||'Sem categoria',categoria_pai_id:c?.pai_id||null,naturezas:[],situacao:['cobranca','ajuste'].includes(r?.tipo)?'lancado':'previsto'}});const items=[...known,...outside];
    content.innerHTML=`${cardTitle('Eventos do mês','Cartão por vencimento; pagamentos diretos pela data. Cobranças e previsões aparecem separadas.')}
      <div class="entry-actions"><button class="button" type="button" id="import-entry">Importar fatura</button></div>
      ${faturasDoMes()}
      ${filters.visaoGrupos||filters.visaoCategorias||filters.visaoCategoriaExata?`<div class='entry-actions overview-drilldown'><span class='muted'>Recorte da Visão geral</span><button type='button' class='button' id='clear-overview-drilldown'>Limpar filtros da Visão geral</button></div>`:''}
      <div class="filter-grid"><label class="field"><span>Natureza</span><select id="filter-nature"><option value="">Todas</option>${['recorrente','periodico','parcelado','pontual'].map(n=>`<option value="${n}" ${filters.natureza===n?'selected':''}>${natureLabel(n)}</option>`).join('')}</select></label><label class="field"><span>Categoria</span><select id="filter-category"><option value="">Todas</option><option value="__none__" ${filters.categoria==='__none__'?'selected':''}>Sem categoria</option>${categories().map(c=>`<option value="${esc(c.id)}" ${filters.categoria===c.id?'selected':''}>${esc(c.nome)}</option>`).join('')}</select></label><label class="field"><span>Situação</span><select id="filter-status"><option value="">Todas</option><option value="lancado" ${filters.situacao==='lancado'?'selected':''}>Lançado</option><option value="previsto" ${filters.situacao==='previsto'?'selected':''}>Previsto</option></select></label><label class="field"><span>Busca</span><input id="filter-search" value="${esc(filters.busca)}" placeholder="Descrição"></label></div>
      <div class="entry-actions"><span id="entry-count" class="muted"></span><button class="button" id="classify-selected" disabled>Classificar selecionados</button></div><div class="panel table-wrap"><table><thead><tr><th><input id="select-all" type="checkbox" aria-label="Selecionar eventos visíveis"></th><th>Data / descrição</th><th>Natureza</th><th>Categoria</th><th>Situação</th><th class="numeric">Integral</th><th class="numeric">Sua parte</th><th class="numeric">Terceiros</th><th></th></tr></thead><tbody id="events-body"></tbody></table></div><p class="muted">Valores sem responsabilidade definida permanecem fora dos totais. Acertos são consultados separadamente.</p>`;
    $('#import-entry').addEventListener('click',openImport);
    const update=()=>{const list=items.filter(x=>(!filters.natureza||x.naturezas?.includes(filters.natureza))&&(x.fora_total||!filters.visaoGrupos||!filters.visaoGrupos.includes(overviewGroup(x)))&&(x.fora_total||!filters.visaoCategorias||!filters.visaoCategorias.includes(String(x.categoria_id??'__none__')))&&(!filters.categoria||(filters.categoria==='__none__'?x.categoria_id==null:x.categoria_id===filters.categoria||(!filters.visaoCategoriaExata&&x.categoria_pai_id===filters.categoria)))&&(!filters.situacao||x.situacao===filters.situacao)&&(!filters.busca||String(x.descricao||'').toLocaleLowerCase('pt-BR').includes(filters.busca.toLocaleLowerCase('pt-BR'))));selectedItems=[];$('#select-all').checked=false;$('#classify-selected').disabled=true;$('#entry-count').textContent=`${list.length} evento(s)`;$('#events-body').innerHTML=list.length?list.map((x,i)=>`<tr><td><input type="checkbox" data-event-index="${i}" aria-label="Selecionar ${esc(x.descricao)}"></td><td><div class="primary-text">${esc(x.descricao)}</div><div class="sub-text">${esc(dateLabel(x.data))}${x.fora_total?` · ${esc(x.motivo||'Fora do total')}`:''}</div></td><td>${esc((x.naturezas||[]).map(natureLabel).join(' · ')||'Não informada')}</td><td>${esc(x.categoria_nome||'Sem categoria')}</td><td><span class="tag ${x.situacao==='previsto'?'amber':'green'}">${x.situacao==='previsto'?'Previsto':'Lançado'}</span>${record(x.id_registro)?.dados?.natureza==='estorno'?'<div class="sub-text">Estorno</div>':''}${x.fora_total?'<div class="sub-text">Fora do total</div>':''}</td><td class="numeric money">${eventAmount(x,x.valor_integral_centavos)}</td><td class="numeric money">${eventAmount(x,x.pessoal_centavos)}</td><td class="numeric money">${Number.isSafeInteger(x.valor_integral_centavos)&&Number.isSafeInteger(x.pessoal_centavos)?eventAmount(x,x.valor_integral_centavos-x.pessoal_centavos):'<span class="unknown">não informado</span>'}</td><td><div class="inline-actions">${x.situacao==='previsto'&&(x.parcela!=null||x.ocorrencia||['previsao','aulas','sessao_servico'].includes(record(x.id_registro)?.tipo))?`<button class="table-action" data-register-index="${i}">Registrar cobrança</button>`:''}${x.situacao==='lancado'&&record(x.id_registro)?`<button class="table-action" data-edit="${esc(x.id_registro)}">Editar</button>`:''}</div>${linksCompra(x)}${record(x.id_registro)?provenance(record(x.id_registro)):''}</td></tr>`).join(''):'<tr><td colspan="9" class="empty">Nenhum evento conhecido para os filtros. A ausência de registros não confirma zero gastos.</td></tr>';
      const selection=()=>{selectedItems=[...content.querySelectorAll('[data-event-index]:checked')].map(b=>list[Number(b.dataset.eventIndex)]);$('#classify-selected').disabled=!selectedItems.length};content.querySelectorAll('[data-event-index]').forEach(b=>b.addEventListener('change',selection));$('#select-all').onchange=e=>{content.querySelectorAll('[data-event-index]').forEach(b=>b.checked=e.target.checked);selection()};content.querySelectorAll('[data-register-index]').forEach(b=>b.addEventListener('click',()=>openRegister(list[Number(b.dataset.registerIndex)])));content.querySelectorAll('[data-ver-compra]').forEach(b=>b.addEventListener('click',()=>abrirCompra(b.dataset.verCompra)));wireEdits()};
    for(const [id,key] of [['filter-nature','natureza'],['filter-category','categoria'],['filter-status','situacao'],['filter-search','busca']])$(`#${id}`).addEventListener(id==='filter-search'?'input':'change',e=>{filters[key]=e.target.value;if(key==='categoria')filters.visaoCategoriaExata=false;update()});$('#classify-selected').addEventListener('click',openClassify);$('#clear-overview-drilldown')?.addEventListener('click',()=>{filters.visaoGrupos=null;filters.visaoCategorias=null;filters.visaoCategoriaExata=false;filters.categoria='';filters.natureza='';filters.situacao='';filters.busca='';renderEntries()});update();
  }
  function openClassify(){if(!selectedItems.length)return;const onlyOrigin=selectedItems.some(x=>x.situacao==='previsto'&&['compra','compromisso','aulas'].includes(record(x.id_registro)?.tipo));$('#classify-count').textContent=`${selectedItems.length} evento(s) selecionado(s). A origem altera também eventos relacionados sem classificação própria.${onlyOrigin?' Previsões de compra, compromisso ou aulas são classificadas pela origem; uma cobrança pode receber categoria própria depois.':''}`;const scope=$('#classify-form').elements.escopo;scope.value='origem';scope.options[1].disabled=onlyOrigin;$('#classify-form').elements.categoria_id.innerHTML=categoryOptions();$('#classify-dialog').showModal()}
  async function submitClassify(e){e.preventDefault();try{const fd=new FormData(e.currentTarget),scope=fd.get('escopo');const ids=[...new Set(selectedItems.map(x=>x.id_registro))];const versions={};for(const id of ids){const r=record(id);if(!r||!Number.isInteger(r.versao))throw Error('Registro ou versão indisponível. Atualize os dados antes de classificar.');versions[id]=r.versao}await prepare({operacao:'classificar',ids,versoes:versions,categoria_id:fd.get('categoria_id')||null,escopo:scope,motivo:'Classificação escolhida no aplicativo'},`Classificar ${ids.length} registro(s)`);$('#classify-dialog').close()}catch(err){setNotice(errorText(err),'error')}}
  async function openRegister(item){
    if(record(item.id_registro)?.tipo==='sessao_servico'){
      serviceMonth=item.data.slice(0,7);
      showLessons();
      if(await load()&&currentView==='lessons')window.FinancasServicos.openCharge(item.id_registro);
      return;
    }
    if(record(item.id_registro)?.tipo==='aulas'&&state.aulas?.professores?.some(p=>p.id===item.id_registro)){showLessons();window.FinancasAulas.openPayment(item.id_registro,item.ocorrencia_mes||item.mes,item.ciclo,item.data);return}registerItem=item;$('#register-description').textContent=`${item.descricao} · ${item.parcela!=null?`parcela ${item.parcela}`:item.ocorrencia?`ocorrência ${dateLabel(item.ocorrencia)}`:record(item.id_registro)?.tipo==='aulas'?`mensalidade de ${monthLabel(item.mes)}`:'previsão avulsa'}`;$('#register-fields').innerHTML=field('Data da cobrança','data',localToday(),'date')+field('Vencimento da fatura (cartão)','vencimento',item.data||'','date')+field('Valor integral','valor',moneyValue(item.valor_integral_centavos))+field('Sua parte','pessoal',moneyValue(item.pessoal_centavos))+`<label class="field"><span>Meio</span><select name="meio"><option value="direto" ${record(item.id_registro)?.tipo==='aulas'?'selected':''}>Direto</option><option value="cartao" ${record(item.id_registro)?.tipo!=='aulas'?'selected':''}>Cartão</option></select></label>`;$('#register-dialog').showModal()}
  async function submitRegister(e){e.preventDefault();try{const fd=new FormData(e.currentTarget),x=registerItem,id=x.id_registro,r=record(id);if(!r||!Number.isInteger(r.versao))throw Error('Versão da origem indisponível. Atualize os dados.');const pedido={operacao:'registrar_previsao',id,versao:r.versao,data:fd.get('data'),meio:fd.get('meio'),valor_centavos:parseMoney(fd.get('valor')),pessoal_centavos:fd.get('pessoal').trim()?parseMoney(fd.get('pessoal')):null};if(pedido.meio==='cartao')pedido.vencimento=fd.get('vencimento');if(x.parcela!=null)pedido.parcela=x.parcela;else if(x.ocorrencia)pedido.ocorrencia=x.ocorrencia;else if(r.tipo==='aulas')pedido.ocorrencia_mes=x.mes;await prepare(pedido,`Registrar cobrança: ${x.descricao}`);$('#register-dialog').close()}catch(err){setNotice(errorText(err),'error')}}
  let categoryEditing=null;
  function renderCategoryManager(){
    categoryEditing=null;const list=categories(),form=$('#category-form');form.reset();form.elements.pai_id.disabled=false;form.querySelector('[type="submit"]').textContent='Criar';$('#category-cancel-edit').hidden=true;
    $('#categories-content').innerHTML=list.length?`<div class="category-list">${list.map(c=>{const p=list.find(x=>x.id===c.pai_id);return `<div class="category-row"><span>${esc(p?`${p.nome} › ${c.nome}`:c.nome)} ${c.ativa?'':'(inativa)'}</span><button class="table-action" data-rename-category="${esc(c.id)}">Renomear</button><button class="table-action" data-toggle-category="${esc(c.id)}">${c.ativa?'Desativar':'Ativar'}</button></div>`}).join('')}</div>`:'<p class="muted">Nenhuma categoria cadastrada.</p>';
    form.elements.pai_id.innerHTML='<option value="">Categoria principal</option>'+list.filter(c=>c.ativa&&!c.pai_id).map(c=>`<option value="${esc(c.id)}">${esc(c.nome)}</option>`).join('');
    $('#categories-content').querySelectorAll('[data-rename-category]').forEach(b=>b.addEventListener('click',()=>{const c=list.find(x=>x.id===b.dataset.renameCategory);categoryEditing=c;form.elements.nome.value=c.nome;form.elements.pai_id.value=c.pai_id||'';form.elements.pai_id.disabled=true;form.querySelector('[type="submit"]').textContent='Revisar nome';$('#category-cancel-edit').hidden=false;form.elements.nome.focus()}));
    $('#categories-content').querySelectorAll('[data-toggle-category]').forEach(b=>b.addEventListener('click',async()=>{const c=list.find(x=>x.id===b.dataset.toggleCategory);try{await prepare({operacao:'editar_categoria',id:c.id,versao:c.versao,ativa:!c.ativa},`${c.ativa?'Desativar':'Ativar'} categoria ${c.nome}`);$('#categories-dialog').close()}catch(err){setNotice(errorText(err),'error')}}));
  }
  const selectField=(label,name,options)=>`<label class="field"><span>${label}</span><select name="${name}">${options}</select></label>`;
  function savedPersonPicker(){
    const people=savedPeople();
    if(!people.length)return '';
    return `<select data-pick-person aria-label="Usar pessoa salva"><option value="">Usar pessoa salva…</option>${people.map(p=>`<option value="${esc(p.nome)}">${esc(p.nome)}</option>`).join('')}</select>`;
  }
  function bindSavedPerson(container, input){
    const picker=container.querySelector('[data-pick-person]');
    picker?.addEventListener('change',()=>{
      if(picker.value)input.value=picker.value;
      picker.value='';
      input.focus();
    });
  }
  function openNewEntry(type, person=''){
    const form=$('#new-form');
    form.reset();
    if(type)form.elements.tipo.value=type;
    renderNewFields();
    if(person)form.elements.pessoa.value=person;
    $('#new-dialog').showModal();
  }
  function assetRow(ativo={}){
    return `<div class="schedule-row asset-row">
      <input data-asset="nome" aria-label="Nome do saldo" placeholder="Ex.: Conta corrente" value="${esc(ativo.nome)}" required>
      <input data-asset="valor" inputmode="decimal" aria-label="Valor do saldo" placeholder="0,00" value="${esc(moneyValue(ativo.valor_centavos))}" required>
      <button type="button" class="table-action" data-remove-asset>Remover</button>
    </div>`;
  }
  function positionFields(d={},newPosition=true){
    const faturas=allRecords().filter(r=>r.tipo==='fatura'&&!r.dados.anulado);
    const opcoes=faturas.map(r=>`<option value="${esc(r.id)}">${esc(r.dados.descricao)} · ${esc(dateLabel(r.dados.vencimento))} · ${cents(r.dados.total_centavos)}</option>`).join('');
    return field('Valor informado da fatura (opcional)','fatura_informada_centavos',moneyValue(d.fatura_informada_centavos))+
      (newPosition&&faturas.length?selectField('Vincular fatura (opcional)','fatura','<option value="">Sem vínculo</option>'+opcoes):'')+
      `<label class="field span-2"><span>Observação (opcional)</span><textarea name="observacao" rows="2">${esc(d.observacao)}</textarea></label>
      <div class="span-2"><span>Ativos e saldos</span><div class="schedule-list" data-assets>${(d.ativos||[{}]).map(assetRow).join('')}</div>
      <button type="button" class="table-action" data-add-asset>Adicionar saldo</button></div>`;
  }
  function bindAssetRows(form){
    const list=$('[data-assets]',form);
    $('[data-add-asset]',form).onclick=()=>{
      list.insertAdjacentHTML('beforeend',assetRow());
      list.lastElementChild.querySelector('input').focus();
    };
    list.onclick=e=>{
      if(e.target.matches('[data-remove-asset]'))e.target.closest('.asset-row').remove();
    };
  }
  function readAssets(form){
    const rows=[...form.querySelectorAll('.asset-row')];
    if(!rows.length)throw Error('Informe ao menos um saldo.');
    return rows.map(row=>({nome:$('[data-asset="nome"]',row).value.trim(),valor_centavos:parseMoney($('[data-asset="valor"]',row).value)}));
  }
  function cobrancasOptions(){
    return allRecords().filter(r=>r.tipo==='cobranca'&&!r.dados.anulado).map(r=>
      `<option value="${esc(r.id)}">${esc(r.dados.descricao)} · ${esc(dateLabel(r.dados.data))} · ${cents(r.dados.valor_centavos)}</option>`).join('');
  }
  function renderNewFields(){const f=$('#new-form'),type=f.elements.tipo.value;let h=['acerto','posicao','ajuste'].includes(type)?'':'<p class="muted span-2">Para despesas já previstas, use Registrar cobrança no evento correspondente.</p>';const plano=['compra','compromisso'].includes(type);h+=field(plano?'Nome na fatura':'Descrição','descricao','','text',true);if(plano)h+=field('Detalhe (opcional)','detalhe','','text',true);if(type==='acerto'){h+=`<div class="field" id="new-person-field">${field('Pessoa','pessoa','')}${savedPersonPicker()}</div>`+field('Valor','valor','')+selectField('Direção','sentido','<option value="a_receber">A receber</option><option value="a_pagar">A pagar</option>')+field('Data original (opcional)','data','','date')+field('Data prevista (opcional)','data_prevista','','date');}
    else if(type==='posicao'){h+=field('Data da fotografia','data',localToday(),'date')+positionFields()}
    else {h+=field(type==='ajuste'?'Data do movimento':type==='compromisso'?'Primeiro vencimento conhecido':'Data da compra','data',localToday(),'date')+field(type==='compra'?'Valor total da compra':'Valor integral','valor','')+selectField('Responsabilidade','responsabilidade','<option value="">Selecione</option><option value="meu">Tudo meu</option><option value="terceiros">Tudo de terceiros</option><option value="dividido">Dividido</option><option value="indefinida">A confirmar</option>')+field(type==='compra'?'Minha parte no total':'Minha parte','pessoal','')+selectField('Categoria','categoria_id',categoryOptions());
      if(type==='compromisso')h+=field('Periodicidade em meses','periodicidade_meses','1','number')+field('Fim (opcional)','fim','','date')+'<p class="muted span-2">Este cadastro gera previsões. Registre a cobrança quando ela ocorrer.</p>';
      if(type==='ajuste')h+=selectField('Natureza','natureza','<option value="estorno">Estorno</option><option value="desconto">Desconto</option><option value="juros">Juros</option><option value="outro">Outro acréscimo</option>')+selectField('Cobrança relacionada (opcional)','cobranca','<option value="">Sem vínculo</option>'+cobrancasOptions());
      if(type==='despesa'||type==='ajuste')h+=selectField('Meio','meio','<option value="cartao">Cartão</option><option value="direto">Direto</option>')+field('Vencimento da fatura (cartão)','vencimento','','date');
      if(type==='compra')h+=monthlyNatureField()+selectField('Meio da primeira cobrança, se já cobrada','meio','<option value="">Selecione se já foi cobrada</option><option value="cartao">Cartão</option><option value="direto">Direto</option>')+field('Número de parcelas','parcelas','2','number')+field('Primeiro vencimento','primeiro_vencimento','','date')+'<label class="field span-2"><span><input type="checkbox" name="cobrar_primeira" class="inline-check"> A primeira parcela já foi cobrada</span></label><div class="span-2"><button type="button" class="button" id="make-schedule">Distribuir e revisar parcelas</button><p class="muted">Confira datas e valores. A parte pessoal dividida exige distribuição explícita em cada parcela.</p><div id="new-schedule" class="schedule-list"></div></div>';
      if(type==='despesa'||type==='compra')h+='<details class="span-2 provenance"><summary>Adicionar acertos informados (opcional)</summary><p class="muted">A parte de terceiros não cria automaticamente uma dívida.</p><div id="new-acertos" class="schedule-list"></div><button type="button" class="table-action" id="add-acerto">＋ Pessoa e valor</button></details>';
    }
    const fields=$('#new-fields');
    fields.innerHTML=h;
    if(type==='posicao')bindAssetRows(f);
    if(type==='acerto')bindSavedPerson($('#new-person-field'),f.elements.pessoa);
    const responsibility=f.elements.responsabilidade,amount=f.elements.valor,part=f.elements.pessoal;
    const sync=()=>{if(!part)return;part.readOnly=responsibility.value!=='dividido';if(responsibility.value==='meu')part.value=amount.value;else if(responsibility.value==='terceiros')part.value='0,00';else if(responsibility.value!=='dividido')part.value='';};responsibility?.addEventListener('change',sync);amount?.addEventListener('input',sync);sync();
    $('#add-acerto')?.addEventListener('click',()=>{
      const row=document.createElement('div');
      row.className='schedule-row acerto-row';
      row.innerHTML=`<div class="field"><input data-key="pessoa" placeholder="Pessoa" aria-label="Pessoa">${savedPersonPicker()}</div><input data-key="valor" inputmode="decimal" placeholder="Valor" aria-label="Valor do acerto"><label class="field"><span>Data prevista (opcional)</span><input data-key="data-prevista" type="date"></label><button type="button" class="table-action">Remover</button>`;
      bindSavedPerson(row,row.querySelector('[data-key="pessoa"]'));
      row.querySelector('button').onclick=()=>row.remove();
      $('#new-acertos').append(row);
    });
    $('#make-schedule')?.addEventListener('click',()=>{try{const total=parseMoney(amount.value),personal=responsibility.value==='indefinida'?null:parseMoney(part.value),count=Number(f.elements.parcelas.value),first=f.elements.primeiro_vencimento.value;if(!Number.isInteger(count)||count<1||count>120||!first)throw Error('Informe quantidade e primeiro vencimento válidos.');const split=n=>Array.from({length:count},(_,i)=>Math.floor(n/count)+(i<n%count?1:0)),values=split(total),parts=personal===null?values.map(()=>null):split(personal),[year,month,day]=first.split('-').map(Number);$('#new-schedule').innerHTML=values.map((v,i)=>{const firstDay=new Date(Date.UTC(year,month-1+i,1)),last=new Date(Date.UTC(firstDay.getUTCFullYear(),firstDay.getUTCMonth()+1,0)).getUTCDate(),date=`${firstDay.getUTCFullYear()}-${String(firstDay.getUTCMonth()+1).padStart(2,'0')}-${String(Math.min(day,last)).padStart(2,'0')}`;return `<div class="schedule-row"><label class="field"><span>Parcela ${i+1} · vencimento</span><input data-key="data" type="date" value="${date}"></label><label class="field"><span>Integral</span><input data-key="valor" value="${inputMoney(v)}"></label><label class="field"><span>Sua parte</span><input data-key="pessoal" value="${inputMoney(parts[i])}" ${personal===null?'readonly':''}></label></div>`}).join('');$('#new-schedule').dataset.signature=[total,personal,count,first].join('|')}catch(err){setNotice(errorText(err),'error')}});
  }
  async function submitNew(e){e.preventDefault();try{const f=e.currentTarget,fd=new FormData(f),type=fd.get('tipo'),description=fd.get('descricao').trim();if(!description)throw Error('Informe a descrição.');let pedido={operacao:`criar_${type}`,descricao:description};if(fd.get('detalhe')?.trim())pedido.detalhe=fd.get('detalhe').trim();if(type==='acerto'){pedido.pessoa=fd.get('pessoa').trim();pedido.valor_centavos=parseMoney(fd.get('valor'));pedido.sentido=fd.get('sentido');if(fd.get('data'))pedido.data=fd.get('data');if(fd.get('data_prevista'))pedido.data_prevista=fd.get('data_prevista')}
    else if(type==='posicao'){
      pedido.data=fd.get('data');pedido.ativos=readAssets(f);pedido.observacao=fd.get('observacao').trim();
      if(fd.get('fatura'))pedido.fatura=fd.get('fatura');
      if(fd.get('fatura_informada_centavos').trim())pedido.fatura_informada_centavos=parseMoney(fd.get('fatura_informada_centavos'));
    }
    else{pedido.valor_centavos=parseMoney(fd.get('valor'));if(!fd.get('responsabilidade'))throw Error('Escolha a responsabilidade pelo valor.');pedido.pessoal_centavos=fd.get('responsabilidade')==='indefinida'?null:parseMoney(fd.get('pessoal'));if(pedido.pessoal_centavos>pedido.valor_centavos)throw Error('Sua parte não pode exceder o valor integral.');pedido.categoria_id=fd.get('categoria_id')||null;if(type==='compromisso'){pedido.inicio=fd.get('data');pedido.periodicidade_meses=Number(fd.get('periodicidade_meses'));if(fd.get('fim'))pedido.fim=fd.get('fim')}
      else {pedido.data=fd.get('data');const acertos=[...f.querySelectorAll('.acerto-row')].map(row=>({pessoa:row.querySelector('[data-key="pessoa"]').value.trim(),valor_centavos:parseMoney(row.querySelector('[data-key="valor"]').value),data_prevista:row.querySelector('[data-key="data-prevista"]').value||undefined}));if(acertos.length)pedido.acertos=acertos;if(type==='despesa'||type==='ajuste'){if(type==='ajuste'){pedido.natureza=fd.get('natureza');if(fd.get('cobranca'))pedido.cobranca=fd.get('cobranca')}pedido.meio=fd.get('meio');if(pedido.meio==='cartao')pedido.vencimento=fd.get('vencimento')}
      else{pedido.mensalidade_no_orcamento=fd.get('mensalidade_no_orcamento')==='true';pedido.parcelas=Number(fd.get('parcelas'));pedido.primeiro_vencimento=fd.get('primeiro_vencimento');pedido.cobrar_primeira=fd.has('cobrar_primeira');if(pedido.cobrar_primeira){if(!fd.get('meio'))throw Error('Escolha o meio da primeira cobrança.');pedido.meio=fd.get('meio')}const signature=[pedido.valor_centavos,pedido.pessoal_centavos,pedido.parcelas,pedido.primeiro_vencimento].join('|'),schedule=$('#new-schedule');if(schedule.dataset.signature!==signature)throw Error('Distribua e confira o cronograma antes de revisar.');pedido.cronograma=[...schedule.querySelectorAll('.schedule-row')].map(row=>({data:row.querySelector('[data-key="data"]').value,valor_centavos:parseMoney(row.querySelector('[data-key="valor"]').value),pessoal_centavos:pedido.pessoal_centavos===null?null:parseMoney(row.querySelector('[data-key="pessoal"]').value)}));if(pedido.cronograma.reduce((s,x)=>s+x.valor_centavos,0)!==pedido.valor_centavos||(pedido.pessoal_centavos!==null&&pedido.cronograma.reduce((s,x)=>s+x.pessoal_centavos,0)!==pedido.pessoal_centavos))throw Error('Os valores das parcelas precisam fechar os totais integral e pessoal.');}}
    }await prepare(pedido,`Cadastrar ${description}`);$('#new-dialog').close()}catch(err){setNotice(errorText(err),'error')}}
  function setBaseControls(ready){
    for(const id of ['#new-entry','#manage-categories','#refresh'])$(id).disabled=!ready;
    document.querySelectorAll('.nav-item').forEach(b=>{b.disabled=!ready&&b.dataset.view!=='data'});
  }
  function renderStart(){
    state=null;
    setBaseControls(false);
    $('#finance-period').hidden=true;
    $('#page-period').hidden=true;
    $('#updated-at').textContent='';
    $('#page-title').textContent='Começar';
    content.innerHTML=`<section class="panel panel-pad">
      <h2>Comece sua base local</h2>
      <p class="muted">Crie uma base vazia ou recupere um backup do Finanças neste computador.</p>
      <div class="inline-actions">
        <button class="button primary" data-dados="iniciar">Criar base</button>
        <button class="button" data-dados="restaurar">Restaurar backup</button>
      </div>
    </section>`;
    bindDados();
  }
  function bindDados(){
    content.querySelectorAll('[data-dados]').forEach(button=>{
      button.addEventListener('click',()=>acessarDados(button.dataset.dados,button.dataset.base));
    });
  }
  async function renderDados(){
    content.innerHTML='<div class="loading"><span class="spinner"></span>Consultando bases locais…</div>';
    try{
      const dados=await invoke('dados',{acao:'local'});
      if(currentView!=='data')return;
      content.innerHTML=`<section class="panel panel-pad">
        <h2>Base ativa</h2><p class="muted data-path">${esc(dados.raiz)}</p>
        <h3>Backups</h3><p class="muted data-path">${esc(dados.backups)}</p>
        <div class="inline-actions">
          ${state?'<button class="button" data-dados="backup">Criar backup</button>':dados.base_existe?'':'<button class="button" data-dados="iniciar">Criar base</button>'}
          <button class="button" data-dados="restaurar">Restaurar backup</button>
        </div>
        ${dados.bases.length?`<h3>Outras bases neste computador</h3><div class="plain-list">${dados.bases.map(base=>`
          <div class="notice-row"><span class="data-path">${base.id==='inicial'?'Base inicial':'Base recuperada'} · ${esc(base.raiz)}</span>
          <button class="table-action" data-dados="abrir" data-base="${esc(base.id)}">Abrir base</button></div>`).join('')}</div>`:''}
      </section>`;
      bindDados();
    }catch(err){if(currentView==='data')setNotice(errorText(err),'error')}
  }
  let dadosOcupados=false;
  async function acessarDados(acao,base){
    if(dadosOcupados)return;
    dadosOcupados=true;
    try{
      setNotice(acao==='backup'?'Criando e verificando backup…':acao==='restaurar'?'Escolha o backup a recuperar.':'Processando…');
      const resultado=await invoke('dados',{acao,base});
      if(resultado.cancelado){setNotice('');return}
      if(acao==='backup'){
        setNotice(`Backup verificado em ${resultado.arquivo}`,'success');
      }else if(acao==='restaurar'){
        currentView='data';
        render();
        setNotice('Backup verificado. A cópia está disponível em Outras bases neste computador.','success');
      }else{
        window.FinancasPlanejamento?.reset();
        state=null;pendingToken=null;serviceMonth=null;monthInput.value='';
        Object.assign(filters,{natureza:'',categoria:'',situacao:'',busca:'',visaoGrupos:null,visaoCategorias:null,visaoCategoriaExata:false});
        currentView='overview';
        if(await load(''))setNotice(acao==='abrir'?'Base aberta.':'Base criada.','success');
      }
    }catch(err){setNotice(errorText(err),'error')}
    finally{dadosOcupados=false}
  }

  function faturasDoMes(){
    const faturas=allRecords().filter(r=>r.tipo==='fatura'&&!r.dados.anulado&&r.dados.vencimento.startsWith(monthInput.value));
    if(!faturas.length)return '';
    return `<details class="panel panel-pad provenance"><summary>Faturas registradas no mês (${faturas.length})</summary>
      ${faturas.map(r=>{
        const arquivo=r.dados.origens.map(o=>record(o.fonte)?.dados.nome).find(Boolean);
        return `<div class="notice-row"><span>${esc(dateLabel(r.dados.vencimento))} · ${esc(arquivo||r.dados.descricao)}
        ${r.dados.linhas_pendentes?`<br><small>${r.dados.linhas_pendentes} linha(s) pendente(s). Importe o mesmo arquivo para continuar.</small>`:''}</span>
        <b>${cents(r.dados.total_centavos)}</b></div>`;
      }).join('')}
    </details>`;
  }
  let importacao=null;
  function openImport(){
    importacao=null;
    $('#import-file-form').reset();
    $('#import-file-form').hidden=false;
    $('#import-review-form').hidden=true;
    $('#import-dialog').showModal();
  }
  const acoesOfx={cobranca:'Cobrança',estorno:'Estorno',desconto:'Desconto',juros:'Juros',ajuste:'Outro ajuste',
    pagamento:'Pagamento da fatura',pendente:'Revisar depois',manter:'Manter lançamento registrado',vincular:'Conciliar com lançamento registrado'};
  const ofxOption=(value,label,selected=false)=>`<option value="${esc(value)}" ${selected?'selected':''}>${esc(label)}</option>`;
  function renderImport(){
    const {arquivo,linhas,previsoes} = importacao;
    $('#import-filename').textContent=`${arquivo} · vencimento ${dateLabel(importacao.vencimento)}`;
    $('#import-rows').innerHTML=linhas.map((linha,i)=>{
      const valor=linha.valor_integral_centavos;
      const acoes=linha.existente?(linha.conflito?['pendente']:['manter']):valor>0?['cobranca','juros','ajuste']:valor<0?['estorno','desconto','ajuste','pagamento']:[];
      if(!linha.existente){
        if(linha.candidatos.length)acoes.push('vincular');
        acoes.push('pendente');
      }
      const atual=linha.existente&&!linha.conflito?'manter':linha.sugestao;
      const registros=linha.candidatos.map(c=>ofxOption(c.id,c.descricao));
      const previstas=previsoes.map((p,n)=>ofxOption(n,`${p.descricao}${p.parcela?` · parcela ${p.parcela}`:''}${p.data?` · ${dateLabel(p.data)}`:''} · ${Number.isSafeInteger(p.valor_integral_centavos)?inputMoney(p.valor_integral_centavos):'valor a confirmar'}`));
      return `<section class="import-row" data-ofx-row="${i}" aria-labelledby="ofx-item-${i}">
        <h3 id="ofx-item-${i}">${esc(linha.descricao)}</h3><p class="muted">${esc(dateLabel(linha.data))} · ${cents(valor)}</p>
        ${linha.conflito?'<p class="muted">O valor difere do já registrado. Confira o lançamento antes de conciliar.</p>':''}
        ${linha.revisar_fitid?`<p class="muted">Já existe outra linha com o mesmo identificador neste cartão. Confira se é uma correção ou uma cobrança diferente antes de classificar.</p>
          ${linha.registros_fitid_suspeitos?.length?`<ul class="muted">${linha.registros_fitid_suspeitos.map(r=>`<li>${esc(r.descricao)} · ${esc(dateLabel(r.data))} · ${cents(r.valor_centavos)}</li>`).join('')}</ul>`:''}`:''}
        <div class="form-fields">
          <label class="field"><span>Classificação</span><select data-ofx="acao" required>
            ${ofxOption('','Escolha')}${acoes.map(a=>ofxOption(a,acoesOfx[a],a===atual)).join('')}
          </select></label>
          ${linha.existente?`<div class="field"><span>Sua parte registrada</span><b>${cents(linha.pessoal_centavos)}</b></div>`:
            `<label class="field" data-ofx-field="pessoal" hidden><span>Sua parte em reais</span><input data-ofx="pessoal" inputmode="decimal" placeholder="A confirmar"></label>`}
          ${registros.length?`<label class="field span-2" data-ofx-field="registro" hidden><span>Lançamento existente</span><select data-ofx="registro">${ofxOption('','Escolha o registro')}${registros.join('')}</select></label>`:''}
          ${previstas.length?`<label class="field span-2" data-ofx-field="previsao" hidden><span>Previsão relacionada (opcional)</span><select data-ofx="previsao">${ofxOption('','Sem vínculo')}${previstas.join('')}</select></label>`:''}
        </div>
      </section>`;
    }).join('');
    $('#import-review-form').hidden=false;
    updateImport();
  }
  function updateImport(){
    if(!importacao)return;
    let subtotal=0,pendentes=0;
    for(const row of $('#import-rows').querySelectorAll('[data-ofx-row]')){
      const linha=importacao.linhas[Number(row.dataset.ofxRow)];
      const acao=$('[data-ofx="acao"]',row).value;
      const ativo={pessoal:['cobranca','estorno','desconto','juros','ajuste'].includes(acao),
        registro:acao==='vincular',previsao:acao==='cobranca'};
      for(const field of row.querySelectorAll('[data-ofx-field]')){
        field.hidden=!ativo[field.dataset.ofxField];
        const input=field.querySelector('select,input');
        input.disabled=field.hidden;
        input.required=!field.hidden&&field.dataset.ofxField==='registro';
      }
      if(acao&&acao!=='pendente'&&acao!=='pagamento')subtotal+=linha.valor_integral_centavos;
      if(acao==='pendente')pendentes++;
    }
    const diferenca=importacao.saldo_centavos-subtotal;
    $('#import-totals').textContent=`Itens conciliados: ${inputMoney(subtotal)} · Saldo do OFX: ${inputMoney(importacao.saldo_centavos)}${diferenca?` · Diferença: ${inputMoney(diferenca)}`:''}${pendentes?` · Linhas pendentes: ${pendentes}`:''}`;
    $('#import-difference').hidden=!diferenca;
    const aceite=$('#import-review-form').elements.aceitar_diferenca;
    aceite.required=!!diferenca;
    aceite.checked=false;
  }
  let importando=false;
  async function readImport(acao){
    if(importando)return;
    importando=true;
    try{
      const vencimento=$('#import-file-form').elements.vencimento.value;
      const res=await invoke('importar_ofx',{acao,pedido:{vencimento}});
      if(res.cancelado)return;
      if(res.ja_importado){
        $('#import-dialog').close();
        setNotice('Este OFX já está registrado.');
        return;
      }
      importacao={...res,vencimento};
      renderImport();
      setNotice('');
    }catch(err){setNotice(errorText(err),'error')}
    finally{importando=false}
  }
  async function submitImport(e){
    e.preventDefault();
    if(!importacao||importando)return;
    importando=true;
    try{
      const form=e.currentTarget;
      const linhas=[...form.querySelectorAll('[data-ofx-row]')].map(row=>{
        const acao=$('[data-ofx="acao"]',row).value;
        const escolha={acao};
        for(const [nome,prop] of [['pessoal','pessoal_centavos'],['registro','registro'],['previsao','previsao']]){
          const input=$(`[data-ofx="${nome}"]`,row);
          if(input&&!input.disabled&&input.value.trim()){
            escolha[prop]=nome==='pessoal'?parseMoney(input.value):nome==='previsao'?Number(input.value):input.value;
          }
        }
        return escolha;
      });
      const {vencimento,revisao}=importacao;
      if($('#import-file-form').elements.vencimento.value!==vencimento)throw Error('O vencimento mudou. Releia o arquivo.');
      const pedido={vencimento,revisao,linhas,aceitar_diferenca:form.elements.aceitar_diferenca.checked};
      showReview(await invoke('importar_ofx',{acao:'preparar',pedido}),`Importar ${importacao.arquivo}`);
    }catch(err){setNotice(errorText(err),'error')}
    finally{importando=false}
  }
  function setupImport(){
    $('#import-file-form').addEventListener('submit',e=>{e.preventDefault();readImport('escolher')});
    $('#reread-import').addEventListener('click',()=>readImport('reler'));
    $('#import-rows').addEventListener('change',e=>{if(e.target.matches('[data-ofx="acao"]'))updateImport()});
    $('#import-review-form').addEventListener('submit',submitImport);
    $('#import-dialog').addEventListener('close',()=>invoke?.('importar_ofx',{acao:'cancelar',pedido:{}}).catch(()=>{}));
  }

  function setupNewFlows(){
    $('#new-entry').addEventListener('click',()=>currentView==='income'?openFinancialForm('renda'):openNewEntry(currentView==='settlements'?'acerto':undefined));
    $('#new-form').elements.tipo.addEventListener('change',renderNewFields);
    $('#new-form').addEventListener('submit',submitNew);
    $('#financial-form').addEventListener('submit',submitFinancial);
    $('#person-form').addEventListener('submit',async e=>{
      e.preventDefault();
      const nome=e.currentTarget.elements.nome.value.trim();
      try{
        await prepare({operacao:'salvar_pessoa_acerto',nome},`Salvar ${nome} em Pessoas salvas`);
        $('#person-dialog').close();
      }catch(err){setNotice(errorText(err),'error')}
    });
    $('#manage-categories').addEventListener('click',()=>{renderCategoryManager();$('#categories-dialog').showModal()});$('#category-form').addEventListener('submit',async e=>{e.preventDefault();try{const fd=new FormData(e.currentTarget),pedido=categoryEditing?{operacao:'editar_categoria',id:categoryEditing.id,versao:categoryEditing.versao,nome:fd.get('nome').trim()}:{operacao:'criar_categoria',nome:fd.get('nome').trim()};if(!categoryEditing&&fd.get('pai_id'))pedido.pai_id=fd.get('pai_id');await prepare(pedido,`${categoryEditing?'Renomear':'Criar'} categoria ${pedido.nome}`);$('#categories-dialog').close()}catch(err){setNotice(errorText(err),'error')}});
    $('#category-cancel-edit').addEventListener('click',renderCategoryManager);
    $('#classify-form').addEventListener('submit',submitClassify);$('#register-form').addEventListener('submit',submitRegister);
  }

  setupNewFlows();
  setupImport();
  setBaseControls(false);
  document.querySelectorAll('[data-close]').forEach(b=>b.addEventListener('click',()=>document.getElementById(b.dataset.close)?.close()));document.querySelectorAll('.nav-item').forEach(b=>b.addEventListener('click',()=>{if(!state&&b.dataset.view!=='data')return;currentView=b.dataset.view;render()}));
  const otherMonth=$('#finance-other-month');
  otherMonth.addEventListener('keydown',event=>{
    if(event.key!=='Escape'||!otherMonth.open||event.defaultPrevented)return;
    otherMonth.open=false;
    $('summary',otherMonth).focus();
  });
  monthInput.addEventListener('change',()=>{
    if(otherMonth.open){
      otherMonth.open=false;
      $('summary',otherMonth).focus();
    }
    if(monthInput.value)load(monthInput.value);
    else monthInput.value=state?.mes_selecionado||'';
  });
  document.querySelectorAll('[data-month-offset]').forEach(button=>button.addEventListener('click',()=>{
    otherMonth.open=false;
    load(financialShortcutMonth(Number(button.dataset.monthOffset)));
  }));
  $('#refresh').addEventListener('click',atualizarDados);
  load('');
})();
