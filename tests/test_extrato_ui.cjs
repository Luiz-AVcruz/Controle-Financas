// Baixa de acertos na revisão do extrato, com dados sintéticos.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const fonte=fs.readFileSync(require('node:path').join(__dirname,'../app/ui/extrato.js'),'utf8')
  .replace(/window\.FinancasExtrato = \{/,'window.teste = { usar: (d) => { deps = d; }, optionList, settlementFields, debtState };\n  window.FinancasExtrato = {');
const sandbox={window:{},document:{}};
vm.runInNewContext(fonte,sandbox);
const t=sandbox.window.teste;
t.usar({esc:String,cents:String,dateLabel:String});
const base={existente:null,conflito:false,candidatos:[],baixas:[],sugestao_acertos:[],valor_centavos:5000,acertos:[
  {id:'a',pessoa:'Colega',descricao:'Jantar',restante_centavos:3000},
  {id:'b',pessoa:'colega ',descricao:'Cinema',restante_centavos:4000},
  {id:'c',pessoa:'Vizinha',descricao:'Feira',restante_centavos:9000}]};
const escolhido=(l)=>/value="(\w*)" selected/.exec(t.optionList(l))?.[1];
assert.equal(escolhido(base),undefined);
assert.equal(escolhido({...base,sugestao_acertos:['a']}),'acerto');
assert.equal(escolhido({...base,sugestao_acertos:['a'],baixas:[{}]}),'baixa');
assert.equal(escolhido({...base,baixas:[{},{}]}),undefined);
assert.equal(escolhido({...base,existente:'x'}),'manter');
assert.equal(escolhido({...base,existente:'x',conflito:true}),undefined);
assert.doesNotMatch(t.optionList({...base,acertos:[]}),/value="acerto"|value="baixa"/);
assert.match(t.settlementFields({...base,sugestao_acertos:['b']}),/value="b" checked/);
const estado=(...ids)=>t.debtState({querySelectorAll:()=>['a','b','c'].map(value=>({value,checked:ids.includes(value)}))},base);
assert.equal(estado().ok,false);
assert.match(estado('a').texto,/menos que o movimento/);
assert.match(estado('a','c').texto,/uma só pessoa/);
assert.equal(estado('a','b').ok,true);
assert.match(estado('a','b').texto,/Baixa parcial em Cinema.*2000/);
assert.equal(estado('c').ok,true);
console.log('Extrato: sugestões, seleção e baixa parcial de acertos: aprovadas');
