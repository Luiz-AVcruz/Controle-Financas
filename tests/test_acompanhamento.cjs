const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');

const sandbox={window:{}};
vm.runInNewContext(fs.readFileSync('app/ui/acompanhamento.js','utf8'),sandbox);
const months=['2026-11','2026-12'];
const state={
  meses:months.map(m=>({mes:m,avisos:m==='2026-12'?['Cobertura declarada incompleta.']:[],recorrentes_referencia_fim_do_mes:[{equivalente_mensal_centavos:m==='2026-11'?5000:6000}]})),
  analises:[
    {mes:'2026-11',total_centavos:5000,itens:[
      {id_registro:'bill-old',descricao:'Internet <plano>',data:'2026-11-09',situacao:'lancado',naturezas:['recorrente'],pessoal_centavos:5000,categoria_id:'c'}
    ],fora_total:[]},
    {mes:'2026-12',total_centavos:6500,itens:[
      {id_registro:'bill',descricao:'Energia',data:'2026-12-10',vencimento:'2026-12-12',situacao:'lancado',naturezas:['recorrente'],pessoal_centavos:6500,categoria_id:null}
    ],fora_total:[{id_registro:'unknown',descricao:'Cartão',motivo:'Responsabilidade pessoal desconhecida.'}]}
  ],
  registros:{
    paycheck:{tipo:'renda',dados:{data:'2026-11-30',valor_centavos:10000}},
    paycheck2:{tipo:'renda',dados:{data:'2026-12-31',valor_centavos:20000}},
    commitment:{tipo:'compromisso',dados:{descricao:'Energia',fases:[{desde:'2026-01-01',pessoal_centavos:6000}]}},
    bill:{tipo:'cobranca',dados:{data:'2026-12-10',pessoal_centavos:6500,compromisso:'commitment',ocorrencia:'2026-12-10'}},
    awaiting:{tipo:'cobranca',dados:{data:'2026-12-15',evidencia:'pendente',pessoal_centavos:1234,previsao:'pending'}},
    pending:{tipo:'previsao',dados:{descricao:'Ainda prevista',pessoal_centavos:1234}},
    unknown:{tipo:'cobranca',dados:{descricao:'Cartão',pessoal_centavos:null}}
  },
  acertos:{registros:[{pessoa:'Rita',descricao:'Devolução',sentido:'a_receber',data_prevista:'2026-12-15',restante_centavos:2500}]},
  pendencias:[{id:'p1',descricao:'Revisar titularidade <fatura>'}],
  posicoes:[{id:'pos',data:'2026-12-01',diferenca_fatura_centavos:1}]
};
const content={innerHTML:'',querySelectorAll:()=>[]};
sandbox.window.FinancasAcompanhamento.render({state,content,mes:'2026-12',esc:s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;'),cents:n=>`R$ ${n}`,dateLabel:s=>s,monthLabel:m=>m});
const html=content.innerHTML;
assert.match(html,/Evolução do custo fixo pessoal/);
assert.match(html,/data-tracking-view="fixos"/);
assert.match(html,/data-tracking-panel="calendario" hidden/);
assert.match(html,/class="selected-month" aria-current="true"/);
assert.match(html,/R\$ 5000/);
assert.match(html,/R\$ 10000/);
assert.match(html,/R\$ 20000/);
assert.match(html,/R\$ 13500/);
assert.match(html,/<td>2026-12-12<\/td>/);
assert.match(html,/Acerto previsto/);
assert.match(html,/Renda recebida/);
assert.doesNotMatch(html,/Até R/);
assert.match(html,/Rita/);
assert.match(html,/Previsto no vínculo/);
assert.match(html,/R\$ 6000/);
assert.match(html,/R\$ 6500/);
assert.match(html,/R\$ 500/);
assert.doesNotMatch(html,/Ainda prevista/);
assert.match(html,/Revisar titularidade &lt;fatura&gt;/);
assert.match(html,/Responsabilidade pessoal desconhecida/);
assert.match(html,/sem categoria/);
assert.match(html,/Cobertura declarada incompleta/);
assert.match(html,/Diferença entre fatura e documento/);
assert.match(html,/Pendências de 2026-12/);
assert.match(html,/Avisos gerais da base/);
assert.match(html,/Calendário financeiro · 2026-12/);
assert.match(html,/Previsão do vínculo e realizado · 2026-12/);
console.log('Acompanhamento: custo, calendário, vínculos e pendências separados: aprovado');
