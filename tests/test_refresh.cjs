// Prova da atualização em uma aba aberta, com consulta pendente e falha de leitura.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(require('node:path').join(__dirname,'../app/ui/app.js'),'utf8');
const code=source.slice(source.indexOf('const monthNumber ='),source.indexOf('function errorText('));
(async()=>{
 const els={refresh:{disabled:false,textContent:'↻ Atualizar dados'},'settlement-count':{},'updated-at':{},retry:{addEventListener(){}}};
 let resolveRead,calls=0,notice='',seenDebt=5333,seenView;
 const ctx={monthInput:{value:'2026-12'},currentView:'settlements',content:{innerHTML:''},state:{acertos:{registros:[{restante_centavos:5333}]}},$:q=>els[q.slice(1)],setNotice:m=>{notice=m},setBaseControls(){},esc:String,dateLabel:String,errorText:String,allRecords:()=>Object.entries(ctx.state.registros||{}).map(([id,r])=>({...r,id})),render:()=>{seenDebt=ctx.state.acertos.registros[0].restante_centavos;seenView=ctx.currentView},invoke:async(cmd,args)=>{calls++;assert.equal(cmd,'consultar');assert.equal(args.mes,'2026-12');return await new Promise(r=>{resolveRead=r})}};
 const update=vm.runInNewContext(code+';atualizarDados()',ctx);
 assert.equal(els.refresh.disabled,true);assert.equal(els.refresh.textContent,'Atualizando…');
 await vm.runInNewContext('atualizarDados()',ctx);assert.equal(calls,1);
 resolveRead({registros:{},acertos:{registros:[{restante_centavos:0}]},atualizado:'2026-11-16'});await update;
 assert.equal(seenDebt,0);assert.equal(seenView,'settlements');assert.equal(ctx.monthInput.value,'2026-12');
 assert.equal(notice,'Dados atualizados.');assert.equal(els.refresh.disabled,false);
 ctx.invoke=async()=>{throw Error('Falha simulada na leitura')};
 await vm.runInNewContext('atualizarDados()',ctx);
 assert.notEqual(notice,'Dados atualizados.');assert.match(ctx.content.innerHTML,/Falha ao consultar os dados/);assert.equal(els.refresh.disabled,false);
 console.log('Atualização recarrega acertos, preserva tela/mês e trata espera/erro: aprovado');
 // Modele a ponte real: por padrão o período começaria no mês solicitado.
 // A navegação precisa enviar o início estável e lidar com respostas fora de ordem.
 const reads=[];
 ctx.currentView='overview';
 ctx.state.inicio_horizonte='2026-12';
 ctx.invoke=(cmd,args)=>new Promise(resolve=>reads.push({args,resolve:()=>resolve({registros:{},acertos:{registros:[{restante_centavos:0}]},mes_selecionado:args.mes,inicio_horizonte:args.inicioHorizonte||args.mes})}));
 const jan=vm.runInNewContext("load('2027-01')",ctx);
 assert.equal(reads[0].args.inicioHorizonte,'2026-12');
 const mar=vm.runInNewContext("load('2027-03')",ctx);
 reads[1].resolve();await mar;
 reads[0].resolve();await jan;
 assert.equal(ctx.monthInput.value,'2027-03');
 for(const [mes,inicio] of [['2026-12','2026-12'],['2026-11','2025-12'],['2026-12','2026-12']]){
   const result=vm.runInNewContext(`load('${mes}')`,ctx);
   assert.equal(reads.at(-1).args.inicioHorizonte,inicio);
   reads.at(-1).resolve();await result;
   assert.equal(ctx.monthInput.value,mes);
 }
 vm.runInNewContext("serviceMonth='2027-02'",ctx);
 const consulta=vm.runInNewContext("load('2026-12')",ctx);
 assert.equal(reads.at(-1).args.mes,'2026-12');
 assert.equal(reads.at(-1).args.mesServicos,'2027-02');
 reads.at(-1).resolve();await consulta;
 assert.equal(ctx.monthInput.value,'2026-12');
 console.log('Seleção preserva os meses anteriores, navega entre períodos e ignora respostas antigas: aprovado');
})().catch(e=>{console.error(e);process.exitCode=1});


{
 const controls=source.slice(source.indexOf('function renderFinancialPeriod('),source.indexOf('  function render() {'));
 const helpers=source.slice(source.indexOf('const monthNumber ='),source.indexOf('let loadSequence ='));
 const button=n=>{const label={};return {dataset:{monthOffset:n},querySelector:()=>label,setAttribute:(_,v)=>{label.pressed=v}}};
 const buttons=[button('0'),button('1')],period={querySelectorAll:()=>buttons};
 const other={selected:false,label:{},classList:{toggle:(_,x)=>{other.selected=x}},querySelector:()=>other.label};
 const ctx={monthInput:{value:'2027-01'},localToday:()=>'2026-12-31',currentView:'overview',
   $:q=>q==='#finance-period'?period:other};
 vm.createContext(ctx);
 vm.runInContext(helpers+controls+';renderFinancialPeriod()',ctx);
 assert.equal(vm.runInContext('financialShortcutMonth(0)',ctx),'2026-12');
 assert.equal(vm.runInContext('financialShortcutMonth(1)',ctx),'2027-01');
 assert.equal(buttons[0].querySelector().pressed,'false');
 assert.equal(buttons[1].querySelector().pressed,'true');
 assert.equal(other.selected,false);
 ctx.monthInput.value='2027-02';vm.runInContext('renderFinancialPeriod()',ctx);
 assert.equal(other.selected,true);assert.match(other.label.textContent,/2027/);
 for(const view of ['lessons','settlements']){
   other.open=true;
   ctx.currentView=view;vm.runInContext('renderFinancialPeriod()',ctx);assert.equal(period.hidden,true);
   assert.equal(other.open,false);
 }
 console.log('Atalhos de mês: virada do ano, seleção e telas com mês independente aprovados');
}
