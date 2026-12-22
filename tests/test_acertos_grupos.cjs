const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const elements = {}, scopeButtons = ['pendentes', 'finalizados', 'todos'].map(id => ({dataset:{settlementScope:id}, addEventListener(){}}));
const context = {
  state:{acertos:{registros:[
    {id:'almoco',data:'2026-10-14',data_prevista:'2026-11-12',pessoa:'Lia',chave_pessoa:'lia',descricao:'Almoço',sentido:'a_receber',valor_centavos:4800,valor_original_centavos:4800,liquidado_centavos:1000,restante_centavos:3800,situacao_calculada:'parcial'},
    {id:'mercado',pessoa:'Lia',chave_pessoa:'lia',descricao:'Mercado',sentido:'a_receber',valor_centavos:15900,valor_original_centavos:15900,liquidado_centavos:0,restante_centavos:15900},
    {id:'taxi',pessoa:'Lia',chave_pessoa:'lia',descricao:'Táxi',sentido:'a_pagar',valor_centavos:2500,valor_original_centavos:2500,liquidado_centavos:0,restante_centavos:2500},
  ],pessoas_salvas:[]}},
  content:{innerHTML:''}, cardTitle:()=>'', esc:String, cents:n=>`R$ ${Number(n).toFixed(0)}`,
  dateLabel:String, wireEdits:()=>{}, openSettle(){}, document:{querySelectorAll:()=>[]}, window:{},
};
context.$ = q => elements[q] || (elements[q] = {innerHTML:'',textContent:'',hidden:false,disabled:false,addEventListener(_type,fn){this.listener=fn}});
context.document.querySelectorAll = q => q === '[data-settlement-scope]' ? scopeButtons : [];
vm.runInNewContext(fs.readFileSync('app/ui/acertos.js','utf8'), context);
const render = context.window.FinancasAcertos({...context,getState:()=>context.state});
render();
let html = context.content.innerHTML + elements['#settlement-body'].innerHTML;
assert.ok(html.indexOf('settlement-summary') < html.indexOf('saved-people'), 'saldos aparecem antes das pessoas salvas');
assert.match(html,/A receber <b class="money">R\$ 19700<\/b>/);
assert.match(html,/A pagar <b class="money">R\$ 2500<\/b>/);
assert.equal((html.match(/<th scope="rowgroup"/g)||[]).length,2);
assert.equal((html.match(/class="settlement-row"/g)||[]).length,3);
assert.equal((html.match(/<thead>/g)||[]).length,1, 'as colunas são identificadas uma vez');
assert.match(html,/Receber os 2 acertos de Lia · R\$ 19700/);
assert.match(html,/Pagar 1 acerto de Lia · R\$ 2500/);
assert.match(html,/14\/10\/2026/);
assert.match(html,/Prev\. <time[^>]*>12\/11\/2026/);
assert.match(html,/Original/); assert.match(html,/Liquidado/); assert.match(html,/Restante/);
for (const row of html.matchAll(/<tr class="settlement-row">[\s\S]*?<\/tr>/g)) {
  assert.doesNotMatch(row[0], /data-settle-all=/, 'ação coletiva não fica na linha');
  assert.match(row[0], /data-settle=/);
  assert.match(row[0], /data-edit=/);
}
elements['#settlement-search'].listener({target:{value:'Almo'}});
html = context.content.innerHTML + elements['#settlement-body'].innerHTML;
assert.match(html,/Almoço/); assert.match(html,/R\$ 19700/); assert.doesNotMatch(html,/Mercado/);
assert.doesNotMatch(elements['#settlement-body'].innerHTML,/data-settle-all=/, 'busca esconde ação coletiva');
console.log('Acertos: grupos por pessoa/direção, saldos, busca e ação coletiva: aprovados');

// A mensagem usa o grupo filtrado inteiro, mesmo quando atravessa páginas.
const buttons = [];
context.document.querySelectorAll = q => {
  if (q !== '[data-message]') return [];
  buttons.length = 0;
  for (const [,message] of elements['#settlement-body'].innerHTML.matchAll(/data-message="(\d+)"/g)) {
    buttons.push({dataset:{message}, addEventListener(_,fn){this.click=fn}});
  }
  return buttons;
};
const boxes = [];
context.$('#settlement-message').showModal = () => {};
context.$('#message-choices').querySelectorAll = () => {
  if (!boxes.length) {
    for (const _ of elements['#message-items'].innerHTML.matchAll(/type="checkbox"/g)) boxes.push({checked:true});
  }
  return boxes;
};
const rows = context.state.acertos.registros;
rows[0].contexto='Nota privada';
rows.push({...rows[1],pessoa:'Rui',chave_pessoa:'rui',descricao:'Outra pessoa'},
  {...rows[1],descricao:'Anulado',anulado:true},
  {...rows[1],descricao:'Quitado',situacao_calculada:'acertado',restante_centavos:0});
render();
elements['#settlement-search'].listener({target:{value:'Lia'}});
const preview = () => elements['#message-text'].value;
function message(index) {
  boxes.length=0;
  buttons[index].click();
}
message(1); // A pagar vem antes de a receber.
assert.match(preview(),/Almoço \(14\/10\/2026\) — R\$ 3800 \(já descontei R\$ 1000\)/);
assert.match(preview(),/Sua parte ficou em R\$ 19700/);
assert.doesNotMatch(preview(),/Táxi|Outra pessoa|Quitado|Anulado|Nota privada/);
boxes[1].checked=false;
elements['#message-choices'].onchange();
assert.doesNotMatch(preview(),/Mercado/);
assert.match(preview(),/Sua parte ficou em R\$ 3800/);
boxes[0].checked=false;
elements['#message-choices'].onchange();
assert.equal(preview(),'');
assert.equal(elements['#message-copy'].disabled,true);
message(0);
assert.equal(preview(),'• Táxi — R$ 2500\n\nMinha parte ficou em R$ 2500.');
assert.doesNotMatch(preview(),/Almoço|Mercado/);
rows.push(...Array.from({length:26},(_,i)=>({...rows[1],id:'outro'+i,descricao:'Café '+i,restante_centavos:100,valor_centavos:100,valor_original_centavos:100})));
render();
elements['#settlement-search'].listener({target:{value:'Café'}});
message(0);
assert.equal(boxes.length,26);
assert.match(preview(),/Sua parte ficou em R\$ 2600/);
assert.doesNotMatch(preview(),/Mercado|Almoço/);
console.log('Mensagem: seleção, privacidade, pagamentos parciais, busca e paginação aprovados');
