const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const code=fs.readFileSync('app/ui/aulas.js','utf8');
const dialog={showModal(){this.open=true},close(){this.open=false}};
let remover;
const fields={innerHTML:'',querySelector:q=>q==='#remove-extra'&&fields.innerHTML.includes('id="remove-extra"')?{addEventListener:(_,h)=>{remover=h}}:null};
const form={reset(){},elements:{competencia:{value:''}}};
const els={'#lesson-dialog':dialog,'#lesson-form':form,'#lesson-fields':fields,'#lesson-form-title':{},'#lesson-filter':{},'#lesson-extra':{},'#lesson-close':{},'#lesson-cancel':{}};
const session={dataset:{session:'slot-r-2026-11-18'}},agenda={dataset:{lessonAction:'agenda',id:'r'}},pay={dataset:{lessonAction:'pagar',id:'r'}};
const content={innerHTML:'',querySelector:q=>els[q],querySelectorAll:q=>({'[data-session]':[session],'[data-lesson-action]':[agenda,pay],'[data-movement]':[]}[q]||[])};
let answers={},result;
class FakeFormData{get(k){return answers[k]??null}getAll(k){return answers[k]||[]}}
const sandbox={window:{},Date,FormData:FakeFormData};vm.runInNewContext(code,sandbox);
const state={registros:{r:{dados:{}}},aulas:{professores:[{id:'r',versao:1,professor:'Rogério',saldo_inicial:6,saldo_real:6,precisao:'confirmado',inicio:'2026-11-16',dias_semana:[2],pausas:[],proximo_pagamento:{tipo:'pacote',valor_centavos:48000,data:'2026-12-30'}}],sessoes:[{id:'slot-r-2026-11-18',aulas:'r',professor:'Rogério',data:'2026-11-18',data_original:'2026-11-18',estado:'prevista',extra:false,versao:0,pendente_confirmacao:true}],previsoes:[]}};
state.aulas.sessoes.push({id:'feito',aulas:'r',professor:'Rogério',data:'2026-11-11',data_original:'2026-11-11',estado:'realizada',extra:false,versao:1});
state.aulas.previsoes.push({aulas:'r',data:'2026-11-25',valor_centavos:32100},{aulas:'r',data:'2026-12-02',valor_centavos:48000},{aulas:'outro',data:'2026-11-25',valor_centavos:100});
state.registros.cobranca={tipo:'cobranca',dados:{valor_centavos:48000}};state.registros.mov={tipo:'movimento_aulas',dados:{aulas:'r',data:'2026-11-10',quantidade:10,natureza:'credito',precisao:'confirmado',cobranca:'cobranca'}};
const ctx={state,mes:'2026-11',content,prepare:async p=>{result=p},cents:v=>String(v),esc:x=>String(x??''),dateLabel:x=>x,parseMoney:x=>Number(String(x).replace(',','.'))*100,setNotice:e=>{throw Error(e)}};
(async()=>{sandbox.window.FinancasAulas.render(ctx);assert.match(content.innerHTML,/Calendário de serviços/);assert.match(content.innerHTML,/Rogério/);assert.match(content.innerHTML,/Prevista · conferir/);assert.match(content.innerHTML,/48000/);assert.match(content.innerHTML,/Realizadas no mês<\/span><b>1<\/b>/);assert.match(content.innerHTML,/Custo previsto no mês<\/span><b>32100<\/b>/);assert.match(content.innerHTML,/Pagamento: 48000/);assert.equal(state.aulas.professores[0].saldo_real,6);
assert.match(content.innerHTML,/Reposição ou aula extra/);
assert(content.innerHTML.indexOf('class="lesson-calendar"')<content.innerHTML.indexOf('Professores e créditos'));
assert.match(content.innerHTML,/id="new-service-session" hidden disabled/);
els['#lesson-extra'].onclick();answers={professor:'r',motivo:'Reposição em dia adicional',data:'2026-11-19',estado:'prevista'};await form.onsubmit({preventDefault(){}});assert.equal(result.aulas_id,'r');assert.equal(result.extra,true);assert.equal(result.estado,'prevista');
session.onclick();assert.equal(dialog.open,true);answers={motivo:'Aula confirmada',data:'2026-11-18',estado:'realizada'};await form.onsubmit({preventDefault(){}});assert.equal(result.operacao,'registrar_aula');assert.equal(result.estado,'realizada');assert.equal(result.data_original,'2026-11-18');assert.equal(result.versao_sessao,0);assert.equal(dialog.open,false);
session.onclick();answers={motivo:'Não houve aula',data:'2026-11-25',estado:'nao_aconteceu'};await form.onsubmit({preventDefault(){}});assert.equal(result.data_original,'2026-11-18');assert.equal(result.data,'2026-11-25');assert.equal(result.estado,'nao_aconteceu');
pay.onclick();answers={motivo:'Compra de pacote',data:'2026-11-18',valor:'480,00',quantidade:'10',meio:'direto'};await form.onsubmit({preventDefault(){}});assert.equal(result.operacao,'pagar_aulas');assert.equal(result.valor_centavos,48000);assert.equal(result.quantidade,10);
agenda.onclick();answers={motivo:'Mudança dos dias',inicio:'2026-11-16',dias:['2'],pausas:'2026-12-28 até 2026-12-31'};await form.onsubmit({preventDefault(){}});assert.equal(result.operacao,'configurar_aulas');assert.equal(result.dias_semana[0],2);assert.equal(result.pausas[0].fim,'2026-12-31');
state.servicos={...state.aulas,servicos:[{id:'f',descricao:'Fisioterapia',unidade:'sessao',tarifa_centavos:18000}],sessoes_servicos:[
 {id:'fisio',servico:'f',data:'2026-11-17',estado:'nao_aconteceu',descricao:'Fisioterapia'}
]};
state.aulas.sessoes.push({id:'extra-feita',aulas:'r',professor:'Rogério',data:'2026-11-16',data_original:'2026-11-16',estado:'realizada',extra:true,versao:1});
sandbox.window.FinancasAulas.render(ctx);
assert.match(content.innerHTML,/id="new-service-session"\s*>Agendar sessão/);
assert.match(content.innerHTML,/<dt>Realizadas<\/dt><dd>2<\/dd>/);
assert.match(content.innerHTML,/<dt>Extras realizadas<\/dt><dd>1<\/dd>/);
assert.match(content.innerHTML,/<dt>Não aconteceram<\/dt><dd>1<\/dd>/);
els['#lesson-filter'].onchange({target:{value:'r'}});
assert.match(content.innerHTML,/<dt>Não aconteceram<\/dt><dd>0<\/dd>/);
session.dataset.session='extra-feita';
session.onclick();
await remover();
assert.equal(result.operacao,'excluir_aula_extra');
assert.equal(result.id_sessao,'extra-feita');
assert.equal(result.versao_sessao,1);
console.log('Calendário: presença, reposição, contagens filtradas e revisão de exclusão aprovadas');})().catch(e=>{console.error(e);process.exitCode=1});

// O cartão de Compromissos deve usar o saldo calculado pelo calendário,
// e rotular o pagamento histórico sem insinuar que ele é o mais recente.
const app=fs.readFileSync('app/ui/app.js','utf8');
const commitmentSource=app.slice(app.indexOf('function renderCommitments()'),app.indexOf('let settlementScope='));
let opened=0,click;
const commitment={state:{aulas:{professores:[{id:'r',saldo_real:4,precisao:'confirmado',dias_semana:[2],proximo_pagamento:{valor_centavos:48000,data:'2026-12-30'}}]}},content:{innerHTML:'',querySelectorAll:()=>[{addEventListener:(ev,cb)=>{if(ev==='click')click=cb}}]},allRecords:()=>[{id:'r',tipo:'aulas',dados:{professor:'Rogério',saldo_aulas:6,precisao:'confirmado',data:'2026-11-15',frequencia_semanal:1,pagamento_centavos:66000,pagamento_data:'2026-09-18'}}],getMonths:()=>[],cardTitle:()=>'',esc:String,cents:String,dateLabel:String,monthLabel:String,provenance:()=>'',wireEdits:()=>{},showLessons:()=>{opened++}};
vm.runInNewContext(commitmentSource+'\nrenderCommitments();',commitment);
assert.match(commitment.content.innerHTML,/Créditos atuais<\/span><b>4/);
assert.match(commitment.content.innerHTML,/Pagamento de referência/);
assert.doesNotMatch(commitment.content.innerHTML,/Pagamento mais recente/);
assert.match(commitment.content.innerHTML,/48000 · 2026-12-30/);
click();assert.equal(opened,1);
commitment.state.aulas.professores=[];
vm.runInNewContext('renderCommitments();',vm.createContext(commitment));
assert.match(commitment.content.innerHTML,/Saldo de referência \(2026-11-15\)/);
assert.match(commitment.content.innerHTML,/6<\/b>/);
console.log('Compromissos: saldo atualizado, referência histórica e navegação aprovados');
