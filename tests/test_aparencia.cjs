// Comportamento da preferência local e do modo que acompanha o sistema.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync('app/ui/aparencia.js','utf8');
const values=new Map();
const localStorage={getItem:k=>values.get(k),setItem:(k,v)=>values.set(k,v)};
function iniciar(dark){
  const dataset={}, seletor={addEventListener:(_,fn)=>seletor.mudar=fn};
  const media={matches:dark,addEventListener:(_,fn)=>media.mudar=fn};
  const document={documentElement:{dataset},getElementById:()=>seletor,addEventListener:(_,fn)=>fn()};
  vm.runInNewContext(source,{window:{matchMedia:()=>media},document,localStorage});
  return {dataset,seletor,media};
}
let app=iniciar(true);
assert.equal(app.seletor.value,'sistema');
assert.equal(app.dataset.theme,'escuro');
app.media.matches=false;app.media.mudar();
assert.equal(app.dataset.theme,'claro');
app.seletor.value='escuro';app.seletor.mudar();
assert.equal(app.dataset.theme,'escuro');
app=iniciar(false);
assert.equal(app.seletor.value,'escuro');
assert.equal(app.dataset.theme,'escuro');
app.seletor.value='claro';app.seletor.mudar();
app.media.matches=true;app.media.mudar();
assert.equal(app.dataset.theme,'claro');
console.log('Aparência: padrão do sistema, mudança imediata e preferência salva aprovados');
