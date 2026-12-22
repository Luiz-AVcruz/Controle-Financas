const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync('app/ui/planejamento.js','utf8');
const calculos=fs.readFileSync('app/ui/planejamento-calculos.js','utf8');
const apresentacao=fs.readFileSync('app/ui/planejamento-apresentacao.js','utf8');

const meses=Array.from({length:12},(_,i)=>({
  mes:`${2026+Math.floor((11+i)/12)}-${String((11+i)%12+1).padStart(2,'0')}`,itens:[],
  atual:{integral:0,pessoal:0,cartao_integral:0,parcial:false},
  simulado:{integral:0,pessoal:0,cartao_integral:0,parcial:false},
  diferenca:{integral:0,pessoal:0,cartao_integral:0,parcial:false}
}));
meses[0].itens.push({descricao:'Plano',data:'2026-12-01',atual:{pessoal:4000},simulado:{pessoal:4000}});
meses[0].atual.pessoal=meses[0].simulado.pessoal=4000;
const resultado={meses,sem_efeito:[],acumulado:{
  atual:{integral:0,pessoal:0,cartao_integral:0,parcial:false},
  simulado:{integral:0,pessoal:0,cartao_integral:0,parcial:false},
  diferenca:{integral:0,pessoal:0,cartao_integral:0,parcial:false}
}};
const salvo={id:'salvo',nome:'Cenário anterior',inicio:'2026-12',alteracoes:[{
  escopo:'item',acao:'alterar',integral:10000,pessoal:12000
}],adicoes:[]};
let onOpenScenarios, onNewScenario, focused='';
const fields={innerHTML:''};
const scenarioSelect={value:'',onchange:null};
const element=(selector)=>({
  value:'',focus(){focused=selector},
  addEventListener(type,handler){
    if(selector==='[data-plan-scenarios]'&&type==='click')onOpenScenarios=handler;
    if(selector==='[data-plan-new]'&&type==='click')onNewScenario=handler;
  }
});
const dialog={dataset:{},open:false,showModal(){this.open=true},close(){this.open=false},querySelector(selector){
  if(selector==='#plan-dialog-title')return {textContent:''};
  if(selector==='[data-plan-fields]')return fields;
  if(['[data-plan-submit]','[data-plan-dialog-actions]','[data-plan-error]'].includes(selector))return {};
  if(selector==='[data-plan-select]')return scenarioSelect;
  if(selector==='[name="inicio"]')return {value:'',checkValidity:()=>true,reportValidity(){}};
  if(selector==='[data-plan-new]')return element(selector);
  return null;
}};
const content={innerHTML:'',querySelector(selector){
  if(selector==='.plan-compare')return null;
  if(selector==='[data-plan-dialog]')return dialog;
  if(selector==='[data-plan-scenarios]')return element(selector);
  return element(selector);
},querySelectorAll(){return []}};
let attempts=0;
const ctx={content,state:{registros:{}},localToday:()=> '2026-11-29',esc:String,cents:String,
  inputMoney:String,parseMoney:Number,dateLabel:String,setNotice(){},async invoke(_name,{pedido}){
    if(pedido.acao==='listar')return {cenarios:[salvo]};
    if(pedido.acao==='simular'){
      attempts++;
      if(pedido.cenario.id)throw Error('A parte pessoal supera o valor integral.');
      return resultado;
    }
    throw Error(`Ação inesperada: ${pedido.acao}`);
  }};
const sandbox={window:{FinancasGraficoMensal:{render:()=>'<div class="monthly-chart"></div>',apply(){}}},confirm:()=>true};
vm.runInNewContext(calculos,sandbox);
vm.runInNewContext(apresentacao,sandbox);
vm.runInNewContext(source,sandbox);
vm.runInNewContext(fs.readFileSync('app/ui/grafico-mensal.js','utf8'),sandbox);
const renderSaldo=valores=>sandbox.window.FinancasPlanejamento.renderBalance({
  inicial_centavos:100, renda_mensal_centavos:0,
  primeiro_negativo:valores[1]<0?'2027-02':null,
  meses:valores.map((saldo,i)=>({
    mes:`2027-0${i+1}`,saldo_centavos:saldo,gasto_centavos:50,recebido_centavos:25,pago_centavos:10
  }))
},null,ctx);
const aviso='Arquivo de saldo-base inválido; informe saldo e renda para reconfigurar.';
const renderComAviso=sandbox.window.FinancasPlanejamento.renderBalance(null,null,ctx,'',true,[aviso]);
assert.match(renderComAviso,/Arquivo de saldo-base inválido/);
assert.match(renderComAviso,/data-plan-balance/);
assert.doesNotMatch(renderSaldo([50,0]),/negativo/i);
assert.match(renderSaldo([50,0]),/Gastos integrais/);
assert.match(renderSaldo([50,0]),/Acertos recebidos/);
assert.match(renderSaldo([50,0]),/Acertos pagos/);
assert.match(renderSaldo([50,0]),/<td class="numeric money">25<\/td>/);
assert.match(renderSaldo([50,-10]),/Primeiro mês no negativo: fevereiro de 2027/);
assert.match(renderSaldo([50,-10]),/data-balance-month="2027-02"/);
assert.doesNotMatch(renderSaldo([50,-10]),/data-month=/);
const pausa=()=>new Promise(resolve=>setImmediate(resolve));

(async()=>{
  sandbox.window.FinancasPlanejamento.render(ctx);
  await pausa();
  onOpenScenarios();
  scenarioSelect.value='salvo';
  scenarioSelect.onchange();
  await pausa();

  assert.match(content.innerHTML,/data-plan-scenarios/);
  assert.equal(focused,'[data-plan-scenarios]');
  assert.equal(attempts,2);

  onOpenScenarios();
  assert.match(fields.innerHTML,/value="salvo"/);
  assert.match(fields.innerHTML,/data-plan-new/);
  onNewScenario();
  await pausa();
  assert.match(content.innerHTML,/Gastos na simulação/);
  assert.match(content.innerHTML,/Saldo do cenário/);
  assert.match(content.innerHTML,/Simulação/);
  assert.equal(attempts,3);
  console.log('Planejamento UI: cenário inválido oferece escape, foco e nova simulação: aprovado');
})().catch(error=>{console.error(error);process.exitCode=1});

const {lessonPlan}=sandbox.window.FinancasPlanejamentoCalculos;
const rates=[
  {professor:'prof1',nome:'Curso A',pacote:false,unitario:7000,creditos:1},
  {professor:'prof1',nome:'Curso A',pacote:true,unitario:56000,creditos:10},
  {professor:'prof2',nome:'Curso B',pacote:false,unitario:5500,creditos:1},
];
const period=meses.slice(0,2);
const projected={meses:[{saldo_centavos:70000},{saldo_centavos:90000}]};
const lessons=lessonPlan(period,projected,rates,[[],[]],[[0,1,2],[3,0,0]]);
assert.equal(lessons[0].cost,67000);
assert.equal(lessons[0].credits,12);
assert.equal(lessons[0].total,71000);
assert.equal(lessons[0].balance,3000);
assert.equal(lessons[1].balance,2000);
assert.equal(lessons[0].items.length,2);
assert.equal(lessons[0].items[0].aula.quantidade,1);
const edited=lessonPlan(period,projected,rates,[[null,lessons[0].items[0]],[]],[[0,1,0],[0,0,0]]);
assert.equal(edited[0].balance,70000);
assert.equal(edited[1].balance,90000);
assert.equal(lessonPlan(period,null,rates,[[],[]],[[0,0,0],[0,0,0]])[0].balance,null);

const comData=sandbox.window.FinancasPlanejamento.renderBalance({
  inicial_centavos:100,renda_mensal_centavos:0,informado_em:'2026-12-10T15:00:00+00:00',a_receber_centavos:777,
  meses:[{mes:'2027-01',saldo_centavos:50,gasto_centavos:50,recebido_centavos:25,pago_centavos:0}]
},{},ctx);
assert.match(comData,/informado em 10\/12\/2026/);
assert.match(comData,/Ainda falta receber 777/);
assert.doesNotMatch(renderSaldo([50,0]),/Ainda falta receber|informado em/);
console.log('Saldo: data informada e valor ainda a receber: aprovados');
