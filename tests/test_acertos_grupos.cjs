const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const elements = {}, scopeButtons = ['pendentes', 'finalizados', 'todos'].map(id => ({dataset:{settlementScope:id}, addEventListener(){}}));
const context = {
  state:{acertos:{registros:[
    {id:'almoco',pessoa:'Lia',chave_pessoa:'lia',descricao:'Almoço',sentido:'a_receber',valor_centavos:4800,valor_original_centavos:4800,liquidado_centavos:1000,restante_centavos:3800,situacao_calculada:'parcial'},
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
assert.match(html,/Totais gerais de acertos pendentes; a busca filtra apenas a listagem/);
assert.match(html,/Receber os 2 acertos de Lia · R\$ 19700/);
assert.match(html,/Pagar 1 acerto de Lia · R\$ 2500/);
assert.match(html,/Original/); assert.match(html,/Recebido/); assert.match(html,/Restante/);
assert.doesNotMatch(elements['#settlement-body'].innerHTML.match(/<article class=\"settlement-row\">[\s\S]*?<\/article>/g).join(''),/data-settle-all=/, 'ação coletiva não fica na linha');
elements['#settlement-search'].listener({target:{value:'Almo'}});
html = context.content.innerHTML + elements['#settlement-body'].innerHTML;
assert.match(html,/Almoço/); assert.doesNotMatch(html,/Mercado/);
assert.doesNotMatch(elements['#settlement-body'].innerHTML,/data-settle-all=/, 'busca esconde ação coletiva');
console.log('Acertos: grupos por pessoa/direção, saldos, busca e ação coletiva: aprovados');
