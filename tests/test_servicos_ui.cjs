const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync('app/ui/servicos.js','utf8');

(async()=>{
  const output={};
  const field=(value='')=>({value,closest:()=>({})});
  const inputs={servico:field('f'),unidade:field('hora'),valor:field('100,01'),horas:field('1'),minutos:field('30'),
    cobranca_id:field(''),meio:field('direto'),vencimento:field()};
  const form={elements:inputs};
  const fields={innerHTML:'',querySelector:q=>({
    '.service-duration':{querySelectorAll:()=>[inputs.horas,inputs.minutos]},
    '#service-estimate':output,
    '#service-charge-fields':{querySelectorAll:()=>[inputs.valor,inputs.meio,inputs.vencimento]},
  })[q]};
  const title={}, btnClose={}, btnCancel={};
  const dialog={open:false,showModal(){this.open=true},close(){this.open=false},querySelector:q=>
    ({form,'#service-fields':fields,h2:title,'#service-close':btnClose,'#service-cancel':btnCancel})[q]};
  const novo={}, agendar={};
  const content={querySelector:q=>({'#service-dialog':dialog,'#new-service':novo,'#new-service-session':agendar})[q],
    querySelectorAll:()=>[]};
  const perfis=[{id:'f',descricao:'Serviço de teste',unidade:'hora',tarifa_centavos:10001}];
  const sessoes=[{id:'s',versao:3,servico:'f',descricao:'Serviço de teste',valor_centavos:15002}];
  const state={registros:{c:{tipo:'cobranca',versao:2,dados:{descricao:'Já lançado',data:'2026-11-18',
    moeda:'BRL',evidencia:'informada',valor_centavos:16000,pessoal_centavos:16000}}}};
  let response, dados;
  const sandbox={window:{}, FormData:class{get(k){return dados[k]??null}}};
  vm.runInNewContext(source,sandbox);
  const ui=sandbox.window.FinancasServicos;
  ui.wire({state,content,mes:'2026-11',esc:String,cents:String,dateLabel:String,categoryOptions:()=>'<option value="">Sem categoria</option>',
    prepare:async p=>{response=p},setNotice:e=>{throw Error(e)},parseMoney:x=>Math.round(Number(x.replace(',','.'))*100)},perfis,sessoes,'');
  novo.onclick();
  dados={descricao:'Serviço de teste',profissional:'',unidade:'hora',valor:'100,01'};
  await form.onsubmit({preventDefault(){}});
  assert.equal(response.operacao,'salvar_servico');
  assert.equal(response.tarifa_centavos,10001);
  assert.equal(dialog.open,true,'o formulário fica aberto até salvar');
  agendar.onclick();
  assert.match(output.textContent,/15002/);
  dados={servico:'f',data:'2026-11-18',estado:'prevista',unidade:'hora',valor:'100,01',horas:'1',minutos:'30'};
  await form.onsubmit({preventDefault(){}});
  assert.equal(response.operacao,'salvar_sessao_servico');
  assert.equal(response.minutos,90);
  ui.openCharge('s');
  assert.match(fields.innerHTML,/Já lançado/);
  dados={cobranca_id:'c'};
  await form.onsubmit({preventDefault(){}});
  assert.equal(response.operacao,'cobrar_sessao_servico');
  assert.equal(response.versao,3);
  assert.equal(response.cobranca_versao,2);
  assert(!('valor_centavos' in response));
  console.log('Serviços: cadastro, duração, estimativa e vínculo de cobrança aprovados');
})().catch(e=>{console.error(e);process.exitCode=1});
