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
const state={registros:{r:{dados:{}}},aulas:{professores:[{id:'r',versao:1,professor:'Sérgio',saldo_inicial:6,saldo_real:6,precisao:'confirmado',inicio:'2026-11-16',dias_semana:[2],pausas:[],proximo_pagamento:{tipo:'pacote',valor_centavos:56000,data:'2026-12-30'}}],sessoes:[{id:'slot-r-2026-11-18',aulas:'r',professor:'Sérgio',data:'2026-11-18',data_original:'2026-11-18',estado:'prevista',extra:false,versao:0,pendente_confirmacao:true}],previsoes:[]}};
state.aulas.sessoes.push({id:'feito',aulas:'r',professor:'Sérgio',data:'2026-11-11',data_original:'2026-11-11',estado:'realizada',extra:false,versao:1});
state.aulas.previsoes.push({aulas:'r',data:'2026-11-25',valor_centavos:32100},{aulas:'r',data:'2026-12-02',valor_centavos:56000},{aulas:'outro',data:'2026-11-25',valor_centavos:100});
state.registros.cobranca={tipo:'cobranca',dados:{valor_centavos:56000}};state.registros.mov={tipo:'movimento_aulas',dados:{aulas:'r',data:'2026-11-10',quantidade:10,natureza:'credito',precisao:'confirmado',cobranca:'cobranca'}};
const ctx={state,mes:'2026-11',content,prepare:async p=>{result=p},cents:v=>String(v),esc:x=>String(x??''),dateLabel:x=>x,parseMoney:x=>Number(String(x).replace(',','.'))*100,setNotice:e=>{throw Error(e)}};
(async()=>{sandbox.window.FinancasAulas.render(ctx);assert.match(content.innerHTML,/Calendário de serviços/);assert.match(content.innerHTML,/Sérgio/);assert.match(content.innerHTML,/Prevista · conferir/);assert.match(content.innerHTML,/56000/);assert.match(content.innerHTML,/Realizadas no mês<\/span><b>1<\/b>/);assert.match(content.innerHTML,/Custo previsto no mês<\/span><b>32100<\/b>/);assert.match(content.innerHTML,/Pagamento: 56000/);assert.equal(state.aulas.professores[0].saldo_real,6);
assert.match(content.innerHTML,/datetime="2026-11-18"/);assert.match(content.innerHTML,/aria-label="[^\"]*2026-11-18[^\"]*Sérgio[^\"]*Prevista/);assert.match(content.innerHTML,/class="lesson-agenda" role="region"/);
assert.match(content.innerHTML,/Reposição ou aula extra/);
assert(content.innerHTML.indexOf('class="lesson-calendar"')<content.innerHTML.indexOf('Professores e créditos'));
assert.match(content.innerHTML,/id="new-service-session" hidden disabled/);
els['#lesson-extra'].onclick();answers={professor:'r',motivo:'Reposição em dia adicional',data:'2026-11-19',estado:'prevista'};await form.onsubmit({preventDefault(){}});assert.equal(result.aulas_id,'r');assert.equal(result.extra,true);assert.equal(result.estado,'prevista');
session.onclick();assert.equal(dialog.open,true);answers={motivo:'Aula confirmada',data:'2026-11-18',estado:'realizada'};await form.onsubmit({preventDefault(){}});assert.equal(result.operacao,'registrar_aula');assert.equal(result.estado,'realizada');assert.equal(result.data_original,'2026-11-18');assert.equal(result.versao_sessao,0);assert.equal(dialog.open,true,'o formulário fica aberto até salvar');dialog.close();
session.onclick();answers={motivo:'Não houve aula',data:'2026-11-25',estado:'nao_aconteceu'};await form.onsubmit({preventDefault(){}});assert.equal(result.data_original,'2026-11-18');assert.equal(result.data,'2026-11-25');assert.equal(result.estado,'nao_aconteceu');
pay.onclick();answers={motivo:'Compra de pacote',data:'2026-11-18',valor:'560,00',quantidade:'10',meio:'direto'};await form.onsubmit({preventDefault(){}});assert.equal(result.operacao,'pagar_aulas');assert.equal(result.valor_centavos,56000);assert.equal(result.quantidade,10);
const proximo=state.aulas.professores[0].proximo_pagamento;
state.aulas.professores[0].proximo_pagamento=null;pay.onclick();
assert.match(fields.innerHTML,/<input[^>]*name="valor"[^>]*value=""/,'sem preço cadastrado, o valor fica em branco');
state.aulas.professores[0].proximo_pagamento=proximo;
agenda.onclick();answers={motivo:'Mudança dos dias',inicio:'2026-11-16',dias:['2'],pausas:'2026-12-28 até 2026-12-31'};await form.onsubmit({preventDefault(){}});assert.equal(result.operacao,'configurar_aulas');assert.equal(result.dias_semana[0],2);assert.equal(result.pausas[0].fim,'2026-12-31');
state.servicos={...state.aulas,servicos:[{id:'f',descricao:'Consultoria',unidade:'sessao',tarifa_centavos:18000}],sessoes_servicos:[
 {id:'consultoria',servico:'f',data:'2026-11-17',estado:'nao_aconteceu',descricao:'Consultoria'}
]};
state.aulas.sessoes.push({id:'extra-feita',aulas:'r',professor:'Sérgio',data:'2026-11-16',data_original:'2026-11-16',estado:'realizada',extra:true,versao:1});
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
assert.equal(dialog.open,true);
assert.equal(result.operacao,'excluir_aula_extra');
assert.equal(result.id_sessao,'extra-feita');
assert.equal(result.versao_sessao,1);
console.log('Calendário: presença, reposição, contagens filtradas e revisão de exclusão aprovadas');})().catch(e=>{console.error(e);process.exitCode=1});

// O cartão de Compromissos deve usar o saldo calculado pelo calendário,
// e rotular o pagamento histórico sem insinuar que ele é o mais recente.
const app=fs.readFileSync('app/ui/app.js','utf8');
const commitmentSource=app.slice(app.indexOf('function commitmentPhase('),app.indexOf('function savedPeople('));
let opened=0,click;
const commitment={state:{aulas:{professores:[{id:'r',saldo_real:4,precisao:'confirmado',dias_semana:[2],proximo_pagamento:{valor_centavos:56000,data:'2026-12-30'}}]}},monthInput:{value:'2026-11'},content:{innerHTML:'',querySelectorAll:()=>[{addEventListener:(ev,cb)=>{if(ev==='click')click=cb}}]},allRecords:()=>[{id:'r',tipo:'aulas',dados:{professor:'Sérgio',saldo_aulas:6,precisao:'confirmado',data:'2026-11-15',frequencia_semanal:1,pagamento_centavos:75000,pagamento_data:'2026-09-10'}}],getMonths:()=>[],cardTitle:()=>'',esc:String,cents:String,dateLabel:String,monthLabel:String,provenance:()=>'',wireEdits:()=>{},showLessons:()=>{opened++}};
const commitmentVm=vm.createContext(commitment);
vm.runInContext(commitmentSource+'\nrenderCommitments();',commitmentVm);
assert.match(commitment.content.innerHTML,/Créditos atuais<\/span><b>4/);
assert.match(commitment.content.innerHTML,/Pagamento de referência/);
assert.doesNotMatch(commitment.content.innerHTML,/Pagamento mais recente/);
assert.match(commitment.content.innerHTML,/56000 · 2026-12-30/);
click();assert.equal(opened,1);
commitment.state.aulas.professores=[];
vm.runInContext('renderCommitments();',commitmentVm);
assert.match(commitment.content.innerHTML,/Saldo de referência \(2026-11-15\)/);
assert.match(commitment.content.innerHTML,/6<\/b>/);
console.log('Compromissos: saldo atualizado, referência histórica e navegação aprovados');

// Parcelas canceladas não mantêm a compra entre as ativas.
const parcelas=['2026-12-09','2027-01-09','2027-02-09'].map(data=>({data,valor_centavos:100}));
commitment.allRecords=()=>[{id:'curso',tipo:'compra',dados:{descricao:'Curso',cronograma:parcelas,valor_centavos:300,pessoal_centavos:300}}];
commitment.detalheCompra=()=>'';
commitment.monthInput.value='2027-01';
for(const [estado,encerrada] of [['prevista',false],['cancelada',true],['lancada',false]]){
  commitment.state.resumos_compras={curso:{parcelas:parcelas.map((p,i)=>({...p,estado:i?estado:'lancada'}))}};
  vm.runInContext('renderCommitments();',commitmentVm);
  assert.equal(/Encerrados em meses anteriores/.test(commitment.content.innerHTML),encerrada,estado);
}
delete commitment.state.resumos_compras;

// Fases e próximas previsões respeitam o mês selecionado e o período ativo.
const phaseCommitment={id:'plan',tipo:'compromisso',dados:{descricao:'Plano',inicio:'2026-12-01',fim:'2027-12-31',periodicidade_meses:1,valor_centavos:1000,pessoal_centavos:800,fases:[
  {desde:'2026-12-01',valor_centavos:1200,pessoal_centavos:900},
  {desde:'2027-03-01',valor_centavos:1800,pessoal_centavos:1500}
]}};
commitment.allRecords=()=>[phaseCommitment];
commitment.getMonths=()=>[
  {mes:'2026-12',previsoes_mes_e_tres_seguintes:[{origem:'plan',data:'2026-12-15',pessoal_centavos:900}]},
  {mes:'2027-01',previsoes_mes_e_tres_seguintes:[{origem:'plan',data:'2027-01-15',pessoal_centavos:900}]},
  {mes:'2027-02',previsoes_mes_e_tres_seguintes:[{origem:'plan',data:'2027-02-15',pessoal_centavos:900}]}
];
commitment.monthInput.value='2027-01';
vm.runInContext('renderCommitments();',commitmentVm);
assert.match(commitment.content.innerHTML,/Valor do ciclo<\/span><b>1200<\/b>/);
assert.match(commitment.content.innerHTML,/Próxima previsão<\/span><b>900 · 2027-01-15<\/b>/);
assert.doesNotMatch(commitment.content.innerHTML,/1200 · 2026-12/);
commitment.monthInput.value='2027-03';
vm.runInContext('renderCommitments();',commitmentVm);
assert.match(commitment.content.innerHTML,/Valor do ciclo<\/span><b>1800<\/b>/);
assert.match(commitment.content.innerHTML,/Sem previsão cadastrada/);
const phase=commitmentVm.commitmentPhase;
const plan={inicio:'2027-04-01',fim:'2027-06-01',pessoal_centavos:650,
  fases:[{desde:'2027-04-01',valor_centavos:900}]};
for(const month of ['2027-03','2027-06','2027-07']){
  assert.equal(phase(plan,month).valor_centavos,null);
  assert.equal(phase(plan,month).pessoal_centavos,null);
}
assert.equal(phase(plan,'2027-04').pessoal_centavos,650);
assert.equal(phase({valor_centavos:700,pessoal_centavos:0},'2027-04').pessoal_centavos,0);
console.log('Compromissos: fase vigente, previsão futura e limites de início/fim aprovados');
