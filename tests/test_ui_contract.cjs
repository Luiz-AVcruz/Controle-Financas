// Executa o renderizador real com o contrato plano retornado por Base._acertos.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(require('node:path').join(__dirname,'../app/ui/app.js'),'utf8');
const render=fs.readFileSync('app/ui/acertos.js','utf8');
const context={state:{acertos:{registros:[{id:'a',pessoa:'Pessoa teste',descricao:'Compra partilhada',sentido:'a_receber',valor_original_centavos:3600,liquidado_centavos:1000,restante_centavos:2600,situacao_calculada:'parcial',liquidacoes:[{id:'l',data:'2026-11-16',valor_centavos:1000},{id:'cancelada',data:'2026-11-15',valor_centavos:500,anulado:true}]}]}},content:{innerHTML:''},cardTitle:()=>'',esc:String,cents:n=>Number.isInteger(n)?String(n):'NÃO INFORMADO',typeLabel:String,dateLabel:String,wireEdits:()=>{},document:{querySelectorAll:()=>[]}};
const settlementElements={},scopeButtons=['pendentes','finalizados','todos'].map(id=>({dataset:{settlementScope:id},listeners:{},addEventListener(e,fn){this.listeners[e]=fn}}));
context.$=q=>settlementElements[q]||(settlementElements[q]={innerHTML:'',textContent:'',listeners:{},addEventListener(e,fn){this.listeners[e]=fn}});
context.document.querySelectorAll=q=>q==='[data-settlement-scope]'?scopeButtons:[];
context.window={};
vm.runInNewContext(render,context);
const renderSettlements=context.window.FinancasAcertos({...context,getState:()=>context.state});
renderSettlements();
const settlementHTML=()=>context.content.innerHTML+settlementElements['#settlement-body'].innerHTML;

assert.match(settlementHTML(),/Recebido · 2026-11-16/);
assert.match(settlementHTML(),/1000/);
assert.match(settlementHTML(),/2600/);
assert.match(settlementHTML(),/Cancelado/);
assert.doesNotMatch(settlementHTML(),/NÃO INFORMADO/);
console.log('Contrato do histórico de acertos: aprovado');
context.state.acertos.registros.push({id:'quitado',pessoa:'Quitado teste',descricao:'Dívida finalizada',valor_centavos:5333,valor_original_centavos:5333,liquidado_centavos:5333,restante_centavos:0,situacao:'acertado',sentido:'a_receber',liquidacoes:[]});
renderSettlements();
assert.doesNotMatch(settlementElements['#settlement-body'].innerHTML,/Quitado teste/);
assert.match(settlementElements['#settlement-body'].innerHTML,/Pessoa teste/);
assert.match(settlementHTML(), /aria-expanded="false" aria-controls="history-a"/);
assert.match(settlementHTML(), /id="history-a" hidden/);
assert.match(settlementHTML(), /data-edit="l"/);
assert.doesNotMatch(settlementHTML(), /data-edit="cancelada"/);
scopeButtons[1].listeners.click();
assert.match(settlementElements['#settlement-body'].innerHTML,/Quitado teste/);
assert.match(settlementElements['#settlement-body'].innerHTML,/Quitação sem data informada/);
assert.match(settlementElements['#settlement-body'].innerHTML,/Recebido/);
assert.doesNotMatch(settlementElements['#settlement-body'].innerHTML,/A receber|data-settle=/);
assert.doesNotMatch(settlementElements['#settlement-body'].innerHTML,/Pessoa teste/);
assert.match(context.content.innerHTML,/Saldos pendentes/);
assert.match(context.content.innerHTML,/>2600</);
scopeButtons[2].listeners.click();
assert.match(settlementElements['#settlement-body'].innerHTML,/Quitado teste/);
assert.match(settlementElements['#settlement-body'].innerHTML,/Pessoa teste/);
settlementElements['#settlement-search'].listeners.input({target:{value:'Quitado'}});
assert.doesNotMatch(settlementElements['#settlement-body'].innerHTML,/Pessoa teste/);
context.state.acertos.registros=Array.from({length:26},(_,i)=>({id:'pendente-'+i,pessoa:'Pessoa '+String(i).padStart(2,'0'),descricao:'Acerto teste',valor_centavos:100,restante_centavos:100,situacao_calculada:'pendente',sentido:'a_receber'}));
scopeButtons[0].listeners.click();settlementElements['#settlement-search'].listeners.input({target:{value:''}});
assert.equal((settlementElements['#settlement-body'].innerHTML.match(/class="primary-text"/g)||[]).length,25);
assert.equal(settlementElements['#settlement-pagination'].hidden,false);
settlementElements['#settlement-next'].listeners.click();
assert.equal((settlementElements['#settlement-body'].innerHTML.match(/class="primary-text"/g)||[]).length,1);
assert.equal(settlementElements['#settlement-page-label'].textContent,'Página 2 de 2');
context.state.acertos.registros=[];renderSettlements();
assert.equal(settlementElements['#settlement-pagination'].hidden,true);
assert.match(settlementElements['#settlement-body'].innerHTML,/Nenhum acerto pendente/);
console.log('Acertos: pendentes/finalizados/todos, busca, histórico recolhido e paginação: aprovados');


// Pendências extensas ficam disponíveis em detalhes fechados, fora da confirmação.
const helpers=source.slice(source.indexOf('function avisosRecolhidos('),source.indexOf('async function load('));
const escDeclaration=source.slice(source.indexOf('const esc ='),source.indexOf('const cents ='));
const feedback={resultado:{avisos:Array.from({length:6},(_,i)=>`pendencia-${i}: ${'contexto '.repeat(300)}`)},notice:{textContent:'',html:'',insertAdjacentHTML(_,html){this.html+=html}},setNotice(msg,type){this.notice.textContent=msg;this.notice.type=type;this.notice.html=''}};
// O código real usa setNotice no escopo léxico, sem depender de this.
feedback.setNotice=(msg,type)=>{feedback.notice.textContent=msg;feedback.notice.type=type;feedback.notice.html=''};
vm.runInNewContext(escDeclaration+helpers+';mostrarResultadoGravacao(resultado)',feedback);
assert.equal(feedback.notice.textContent,'Alteração registrada com sucesso.');
assert.match(feedback.notice.html,/Ver pendências de conferência \(6\)/);
assert.match(feedback.notice.html,/pendencia-5/);
assert.doesNotMatch(feedback.notice.html,/<details[^>]*\bopen\b/);
feedback.resultado={avisos_operacao:['Erro auxiliar <script>'],avisos:['Pendência anterior']};
vm.runInNewContext('mostrarResultadoGravacao(resultado)',feedback);
assert.match(feedback.notice.textContent,/registro financeiro foi preservado/);
assert.notEqual(feedback.notice.type,'success');
assert.match(feedback.notice.html,/&lt;script&gt;/);
feedback.resultado={reaplicado:false};
vm.runInNewContext('mostrarResultadoGravacao(resultado)',feedback);
assert.equal(feedback.notice.textContent,'Esta alteração já estava registrada.');
console.log('Confirmação curta, pendências recolhidas e falha auxiliar destacada: aprovado');

// Os formulários constroem pedidos completos, inclusive responsabilidade e vínculos.
const moneyCode=source.slice(source.indexOf('function parseMoney('),source.indexOf('  const dateLabel ='));
const {validOfxShare}=vm.runInNewContext(moneyCode+';({validOfxShare})');
const parseMoney=vm.runInNewContext(moneyCode+';parseMoney');
for(const [texto,esperado] of [['1234,56',123456],['1.234,56',123456],['R$ 1.234.567,8',123456780],['1.234.567',123456700],['12.5',1250]])
  assert.equal(parseMoney(texto),esperado,texto);
assert.equal(parseMoney('-1.234,56',true),-123456);
for(const texto of ['1.234','12.34,56','1.23,45','1234.567,00','-5','1,234','']) assert.throws(()=>parseMoney(texto),/como 1234,56/,texto);

// O sinal de estornos e descontos vem da natureza, mesmo quando é omitido.
const patchCode=source.slice(source.indexOf('function changedPatch('),source.indexOf("$('#edit-form').addEventListener"));
const patchDe=(natureza,valor,campos)=>{
  const sandbox={BigInt,Number,Math,JSON,Object,Error,editRecord:{tipo:'ajuste',dados:{natureza,valor_centavos:valor,pessoal_centavos:null}},
    FormData:class{constructor(f){this.d=f}has(k){return k in this.d}get(k){return this.d[k]}},$:()=>null,readAssets(){}};
  vm.runInNewContext(moneyCode+patchCode+';this.f=changedPatch',sandbox);
  return JSON.parse(JSON.stringify(sandbox.f(campos)));
};
assert.deepEqual(patchDe('estorno',-9000,{pessoal_centavos:'90,00'}),{pessoal_centavos:-9000});
assert.deepEqual(patchDe('estorno',-9000,{pessoal_centavos:'-45,00'}),{pessoal_centavos:-4500});
assert.deepEqual(patchDe('desconto',-9000,{valor_centavos:'80,00',pessoal_centavos:'0'}),{valor_centavos:-8000,pessoal_centavos:0});
assert.deepEqual(patchDe('juros',200,{pessoal_centavos:'2,00'}),{pessoal_centavos:200});
assert.deepEqual(patchDe('outro',-500,{pessoal_centavos:'5,00'}),{pessoal_centavos:-500});
assert.deepEqual(patchDe('outro',-500,{valor_centavos:'7,00',pessoal_centavos:'-7,00'}),{valor_centavos:700,pessoal_centavos:700});
console.log('Valores com milhar e sinal dos ajustes: aprovados');
const share={setCustomValidity(message){this.message=message}};
for(const [value,valid] of [['',true],['0',true],['12,34',true],['12,35',false],['-1',false],['1,234',false]]){
  share.value=value;
  assert.equal(validOfxShare(share,-1234),valid);
  assert.equal(!share.message,valid);
}
share.disabled=true;
assert.equal(validOfxShare(share,1234),true);
assert.equal(share.message,'');
const newCode=source.slice(source.indexOf('async function submitNew('),source.indexOf('  function setupNewFlows()'));
const classifyCode=source.slice(source.indexOf('async function submitClassify('),source.indexOf('  async function openRegister('));
const registerCode=source.slice(source.indexOf('async function submitRegister('),source.indexOf('  function renderCategoryManager('));
class FakeFormData {constructor(form){this.data=form.data}get(k){return this.data[k]??null}has(k){return Object.hasOwn(this.data,k)}}
(async()=>{
  let sent, failure;
  const dialog={close(){}};
  const schedule={dataset:{signature:'10001|5000|2|2026-12-09'},querySelectorAll(){return [
    {querySelector(q){return {value:{'[data-key="data"]':'2026-12-09','[data-key="valor"]':'50,01','[data-key="pessoal"]':'25,00'}[q]}}},
    {querySelector(q){return {value:{'[data-key="data"]':'2027-01-09','[data-key="valor"]':'50,00','[data-key="pessoal"]':'25,00'}[q]}}}
  ]}};
  const context={FormData:FakeFormData,Number,BigInt,Object,Array,Set,String,Error,Math,selectedItems:[],registerItem:null,
    record:id=>({versao:3,tipo:id==='prev'?'previsao':id==='aula'?'aulas':'compra'}),prepare:async p=>{sent=p},setNotice:m=>{failure=m},errorText:e=>e.message,
    $:q=>q==='#new-schedule'?schedule:dialog};
  vm.createContext(context);vm.runInContext(moneyCode+newCode+classifyCode+registerCode,context);
  const event=data=>({preventDefault(){},currentTarget:{data,querySelectorAll(){return []}}});
  await context.submitNew(event({tipo:'despesa',descricao:'Teste',data:'2026-11-16',valor:'80,00',responsabilidade:'dividido',pessoal:'30,00',categoria_id:'cat',meio:'cartao',vencimento:'2026-12-09'}));
  assert.equal(failure,undefined);assert.equal(sent.operacao,'criar_despesa');assert.equal(sent.pessoal_centavos,3000);assert.equal(sent.vencimento,'2026-12-09');assert.equal(sent.categoria_id,'cat');
  await context.submitNew(event({tipo:'compra',descricao:'Parcelada',data:'2026-11-16',valor:'100,01',responsabilidade:'dividido',pessoal:'50,00',categoria_id:'',parcelas:'2',primeiro_vencimento:'2026-12-09'}));
  assert.equal(failure,undefined);assert.equal(sent.operacao,'criar_compra');assert.equal(sent.cronograma.length,2);assert.equal(sent.cronograma[0].valor_centavos,5001);assert.equal(sent.cronograma[1].pessoal_centavos,2500);assert.equal(sent.cobrar_primeira,false);
  sent=undefined;failure=undefined;await context.submitNew(event({tipo:'despesa',descricao:'Sem divisão',data:'2026-11-16',valor:'80,00',responsabilidade:'',pessoal:'',categoria_id:'',meio:'direto'}));assert.equal(sent,undefined);assert.match(failure,/responsabilidade/);failure=undefined;
  sent=undefined;await context.submitNew(event({tipo:'compra',descricao:'Sem revisão',data:'2026-11-16',valor:'101,01',responsabilidade:'meu',pessoal:'101,01',categoria_id:'',parcelas:'2',primeiro_vencimento:'2026-12-09'}));assert.equal(sent,undefined);assert.match(failure,/cronograma/);failure=undefined;
  context.selectedItems=[{id_registro:'compra'},{id_registro:'compra'}];await context.submitClassify(event({escopo:'origem',categoria_id:''}));assert.equal(sent.operacao,'classificar');assert.equal(sent.ids.length,1);assert.equal(sent.versoes.compra,3);assert.equal(sent.categoria_id,null);
  context.registerItem={id_registro:'compra',descricao:'Teste',parcela:2};await context.submitRegister(event({data:'2026-11-16',meio:'cartao',vencimento:'2026-12-09',valor:'50,00',pessoal:'25,00'}));assert.equal(sent.operacao,'registrar_previsao');assert.equal(sent.id,'compra');assert.equal(sent.parcela,2);assert.equal(sent.versao,3);
  context.registerItem={id_registro:'prev',descricao:'Avulsa'};await context.submitRegister(event({data:'2026-11-16',meio:'direto',valor:'50,00',pessoal:'25,00'}));assert.equal(sent.id,'prev');assert.equal('ocorrencia' in sent,false);
  context.registerItem={id_registro:'aula',descricao:'Aulas',mes:'2027-01'};await context.submitRegister(event({data:'2027-01-10',meio:'direto',valor:'440,00',pessoal:'440,00'}));assert.equal(sent.id,'aula');assert.equal(sent.ocorrencia_mes,'2027-01');assert.equal(sent.meio,'direto');
  console.log('Pedidos de cadastro, classificação e cobrança prevista: aprovados');
})().catch(e=>{console.error(e);process.exitCode=1});

// Horizonte e categorias refletem a análise recebida, inclusive meses sem dados.
const monthHelpers=source.slice(source.indexOf('const monthNumber ='),source.indexOf('let loadSequence ='));
const overviewCode=monthHelpers+source.slice(source.indexOf('  const filters ='),source.indexOf('  function renderEntries() {'));
const analysisMonths=Array.from({length:12},(_,i)=>({mes:`2027-${String(i+1).padStart(2,'0')}`,itens:i===0?[
  {categoria_id:'cat',categoria_nome:'Cursos',situacao:'lancado',naturezas:['recorrente'],pessoal_centavos:1000},
  {categoria_id:'cat',categoria_nome:'Cursos',situacao:'previsto',naturezas:['pontual'],pessoal_centavos:234}
]:[]}));
const overviewElements={};
const overview={
  state:{analises:analysisMonths,categorias:[{id:'cat',nome:'Cursos'},{id:'cat-compras',nome:'Compras',ativa:true}],posicoes:[],acertos:{registros:[
    {sentido:'a_receber',data_prevista:'2027-01-15',valor_original_centavos:650,restante_centavos:250},
    {sentido:'a_receber',data_prevista:'2027-02-01',restante_centavos:700},
    {sentido:'a_receber',restante_centavos:500},
    {sentido:'a_receber',data_prevista:'2027-01-20',restante_centavos:0},
    {sentido:'a_pagar',data_prevista:'2027-01-16',restante_centavos:350}
  ]},pendencias:[]},
  window:{},monthInput:{value:'2027-01'},content:{innerHTML:'',querySelector:()=>null,querySelectorAll:()=>[]},
  $:q=>overviewElements[q]??={listeners:{},addEventListener(event,fn){this.listeners[event]=fn},showModal(){this.open=true},focus(){this.focused=true}},
  localStorage:{getItem:()=>null},
  getMonths:()=>[{mes:'2027-01',tem_cobrancas_integrais_conhecidas:true,gastos_brutos_integral_centavos:1850,recorrentes_referencia_fim_do_mes:[
    {id:'curso',descricao:'Curso mensal',equivalente_mensal_centavos:1000},
    {id:'incerto',descricao:'Plano a conferir',equivalente_mensal_centavos:null}
  ]}],record:id=>id==='curso'?{dados:{categoria_id:'cat',descricao:'CURSO FATURA',detalhe:'Curso mensal'}}:null,referenceMonth:x=>x.mes,
  cents:String,esc:String,monthLabel:String,cardTitle:(...x)=>x.join(' '),avisosRecolhidos:()=>'',wireEdits:()=>{}
};
vm.createContext(overview);
const renderOverviewInFixture=code=>vm.runInContext(code,overview);
renderOverviewInFixture(fs.readFileSync(require('node:path').join(__dirname,'../app/ui/grafico-mensal.js'),'utf8')+overviewCode+';renderOverview()');
const overviewHTML=()=>overview.content.innerHTML;
assert.match(overviewHTML(),/Recebimentos previstos no mês<\/dt><dd>250<\/dd>/);
assert.match(overviewHTML(),/Acertos a receber <small>Todos os meses<\/small><\/dt><dd>1450<\/dd>/);
assert.equal((overviewHTML().match(/class='horizon-month /g)||[]).length,12);
assert.equal((overviewHTML().match(/class="monthly-chart-month"/g)||[]).length,12);
assert.match(overviewHTML(),/aria-pressed="true" aria-label="2027-01: 1234"/);
assert.match(overviewHTML(),/aria-label="2027-03: Sem registros conhecidos"/);
assert.match(overviewHTML(),/Sem registros conhecidos/);
assert.match(overviewHTML(),/data-month='2027-01' aria-pressed='true'/);
assert.match(overviewHTML(),/data-month='2026-12' aria-label='Ver 12 meses anteriores'/);
assert.match(overviewHTML(),/data-month='2028-01' aria-label='Ver 12 meses seguintes'/);
assert.match(overviewHTML(),/data-category="cat"/);
assert.match(overviewHTML(),/data-compras="cat-compras"/);
assert.match(overviewHTML(),/class="category-breakdown"/);
assert.match(overviewHTML(),/100\s?%/);
const composition=renderOverviewInFixture(`categoryBreakdown([
  {id:'a',nome:'A',total_centavos:300},
  {id:'b',nome:'B',total_centavos:100},
  {id:'c',nome:'Estorno',total_centavos:-25}
])`);
assert.equal((composition.match(/<meter /g)||[]).length,2);
assert.match(composition,/75\s?%/);
assert.match(composition,/25\s?%/);
assert.match(composition,/Antes dos créditos/);
assert.doesNotMatch(composition,/data-category="c"/);
assert.doesNotMatch(renderOverviewInFixture(`categoryBreakdown([{id:'c',nome:'Estorno',total_centavos:-25}])`),/<meter/);
const grouped=renderOverviewInFixture(`categoryBreakdown(Array.from({length:8},(_,i)=>({id:'c'+i,nome:'Categoria '+i,total_centavos:100})))`);
assert.equal((grouped.match(/<meter /g)||[]).length,9);
assert.match(grouped,/Demais categorias \(2\)/);
assert.match(grouped,/data-category="c7"/);
const credit={...analysisMonths[0].itens[0],tipo_movimento:'estorno',pessoal_centavos:-3000};
analysisMonths[0].itens.push(credit);
analysisMonths[1].itens.push(credit);
renderOverviewInFixture("categoryMeasure='realizado_centavos';renderOverview()");
assert.match(overviewHTML(),/<meter class="category-share" max="1000" value="1000"/);
assert.match(overviewHTML(),/<dt>Estornos<\/dt><dd class="amount-credit">-3000<\/dd>/);
assert.match(overviewHTML(),/<dt>Gasto pessoal conhecido<\/dt><dd>-1766<\/dd>/);
assert.match(overviewHTML(),/aria-label="2027-01: -1766"/);
assert.match(overviewHTML(),/monthly-chart-series negative"><i [^>]*data-chart-level=/);
overview.monthInput.value='2027-02';
renderOverviewInFixture('renderOverview()');
assert.match(overviewHTML(),/Recebimentos previstos no mês<\/dt><dd>700<\/dd>/);
assert.doesNotMatch(overviewHTML(),/class="category-breakdown"/);
assert.match(overviewHTML(),/<dt>Gasto pessoal conhecido<\/dt><dd>-3000<\/dd>/);
overview.monthInput.value='2027-01';
analysisMonths[0].itens.pop();
analysisMonths[1].itens.pop();
renderOverviewInFixture("categoryMeasure='total_centavos';renderOverview()");
renderOverviewInFixture("hiddenOverviewGroups.add('pontuais');renderOverview()");
assert.equal(renderOverviewInFixture('overviewAnalysis(selectedAnalysis()).total_centavos'),1000);
assert.match(overviewHTML(),/100\s?%/);
renderOverviewInFixture("hiddenOverviewCategories.add('cat');renderOverview()");
assert.match(overviewHTML(),/Total integral das cobranças <small>Mês inteiro<\/small><\/dt><dd>1850<\/dd>/);
assert.match(overviewHTML(),/Recebimentos previstos no mês<\/dt><dd>250<\/dd>/);
assert.match(overviewHTML(),/aria-label="2027-01: Nada visível com os filtros"/);
assert.doesNotMatch(overviewHTML(),/data-chart-level=/);
assert.doesNotMatch(overviewHTML(),/class="category-breakdown"/);
assert.match(overviewHTML(),/<dt>Gasto pessoal conhecido<\/dt><dd>1234<\/dd>/);
assert.match(overviewHTML(),/1 tipo oculto · 1 categoria oculta/);
assert.match(overviewHTML(),/Assinaturas: base mensal.*<small>Total parcial<\/small>/);
overviewElements['#open-subscriptions'].listeners.click();
assert.equal(overviewElements['#subscriptions-dialog'].open,true);
assert.match(overviewElements['#subscriptions-total'].innerHTML,/parcial.*1000/);
assert.match(overviewElements['#subscriptions-content'].innerHTML,/CURSO FATURA<div class="sub-text">Curso mensal<\/div>/);
assert.match(overviewElements['#subscriptions-content'].innerHTML,/Plano a conferir/);
overviewElements['#subscriptions-dialog'].listeners.close();
assert.equal(overviewElements['#open-subscriptions'].focused,true);
renderOverviewInFixture('hiddenOverviewGroups.clear();hiddenOverviewCategories.clear()');
overview.monthInput.value='2027-03';
renderOverviewInFixture('renderOverview()');
assert.match(overviewHTML(),/Total integral das cobranças <small>Mês inteiro<\/small><\/dt><dd>—<\/dd>/);
assert.match(overviewHTML(),/Recebimentos previstos no mês<\/dt><dd>0<\/dd>/);
assert.match(overviewHTML(),/data-month='2027-01' aria-pressed='false'/);
assert.match(overviewHTML(),/data-month='2027-03' aria-pressed='true'/);
assert.match(overviewHTML(),/data-compras="cat-compras"/);
assert.match(overviewHTML(),/Sem valores pessoais conhecidos para este mês/);
assert.doesNotMatch(overviewHTML(),/<dl class="statement-net">/);
analysisMonths[2].itens.push({categoria_id:'cat',categoria_nome:'Cursos',situacao:'previsto',pessoal_centavos:234});
renderOverviewInFixture('renderOverview()');
assert.match(overviewHTML(),/Há previsões, mas ainda não há cobranças pessoais conhecidas/);
assert.match(overviewHTML(),/<dt>A lançar<\/dt><dd>234<\/dd>/);
console.log('Horizonte de 12 meses e distribuição por categoria: aprovados');

const previewCode=source.slice(source.indexOf('function humanPreview('),source.indexOf('async function prepare('));
const previewContext={categories:()=>[{id:'cat',nome:'Educação'}],cents:n=>`R$ ${n}`,dateLabel:String};
vm.runInNewContext(previewCode+`;var texto=humanPreview(resumirPrevia([{antes:null,depois:{descricao:'Compra nova',valor_centavos:1000,pessoal_centavos:1000,categoria_id:'cat',moeda:'BRL',evidencia:'informada',contexto:'1000 centavos',origens:[{fonte:'id-tecnico'}]}}]));`,previewContext);
assert.match(previewContext.texto,/Novo registro/);
assert.match(previewContext.texto,/Descrição: Compra nova/);
assert.match(previewContext.texto,/Categoria: Educação/);
assert.doesNotMatch(previewContext.texto,/não informado|evidencia|origens|id-tecnico|centavos|Antes/);
vm.runInNewContext(`var correcao=humanPreview(resumirPrevia([{antes:{valor_centavos:1000},depois:{valor_centavos:2000}}]));`,previewContext);
assert.match(previewContext.correcao,/Antes:/);assert.match(previewContext.correcao,/Depois:/);
console.log('Revisão de novos registros e correções sem metadados técnicos: aprovada');

const drillCode=source.slice(source.indexOf('function abrirCategoria('),source.indexOf('function categoryBreakdown('));
const drill={categoryLevel:'principais',hiddenOverviewGroups:new Set(),hiddenOverviewCategories:new Set(),filters:{categoria:'antiga',natureza:'parcelado',busca:'busca anterior',situacao:'previsto'},categoryMeasure:'realizado_centavos',document:{querySelector:()=>({classList:{remove(){},add(){}}})},render(){}};
vm.runInNewContext(drillCode+`;abrirCategoria('categoria-clicada')`,drill);
assert.equal(drill.filters.categoria,'categoria-clicada');assert.equal(drill.filters.situacao,'lancado');
assert.equal(drill.filters.natureza,'');assert.equal(drill.filters.busca,'');
drill.categoryMeasure='total_centavos';vm.runInNewContext(`abrirCategoria('categoria-clicada')`,drill);assert.equal(drill.filters.situacao,'');
drill.categoryMeasure='realizado_centavos';drill.categoryLevel='detalhe';
drill.hiddenOverviewGroups.add('parcelas');drill.hiddenOverviewCategories.add('cat-compras');
vm.runInNewContext(`abrirCategoria('cat-compras',true)`,drill);
assert.equal(drill.filters.categoria,'cat-compras');
assert.equal(drill.filters.situacao,'');
assert.equal(drill.filters.visaoCategoriaExata,false);
assert.equal(drill.filters.visaoCategorias,null);
assert.equal(drill.filters.visaoGrupos,null);
console.log('Barra abre exatamente a categoria e situação exibidas, limpando filtros antigos: aprovado');
// O resumo mensal permanece independente dos filtros, dos acertos e dos aportes.
overview.monthInput.value='2027-01';
overview.state.renda={total_centavos:5000};
overview.state.destinacao={meta_investimento_centavos:1000,total_aportes_centavos:300};
analysisMonths[0].fora_total=[{id_registro:'a-conferir'}];
renderOverviewInFixture("hiddenOverviewGroups.add('pontuais');renderOverview()");
assert.match(overviewHTML(),/hero-number [^>]*>3766</);
assert.match(overviewHTML(),/Falta para a meta<\/dt><dd>700</);
assert.match(overviewHTML(),/Conferir 1 item fora do total/);
assert.match(overviewHTML(),/Cobertura do mês não declarada/);
overview.state.renda.total_centavos=null;
renderOverviewInFixture('renderOverview()');
assert.match(overviewHTML(),/Sem renda registrada/);
