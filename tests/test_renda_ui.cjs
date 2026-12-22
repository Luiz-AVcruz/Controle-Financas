const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const sandbox = { window: {} };
vm.runInNewContext(fs.readFileSync('app/ui/renda.js', 'utf8'), sandbox);
const content = { innerHTML: '', querySelectorAll: () => [] };
sandbox.window.FinancasRenda({
  state: {
    renda: { registros: [{ id: 'r1', descricao: 'Salário', data: '2026-12-01', valor_centavos: 520000 }] },
    destinacao: {
      metas: [{ id: 'm1', mes: '2026-12', natureza: 'investimento', descricao: 'Reserva', valor_centavos: 80000 }],
      aportes: [{ id: 'a1', descricao: 'Aporte', data: '2026-12-10', valor_centavos: 50000 }],
      total_aportes_centavos: 50000,
      meta_investimento_centavos: 80000,
      total_metas_centavos: 80000,
      diferenca_renda_metas_centavos: 440000,
    },
  },
  content,
  monthInput: { value: '2026-12' },
  cents: (n) => `R$ ${n}`,
  esc: String,
  dateLabel: String,
  openFinancialForm: () => {},
  wireEdits: () => {},
});

assert.match(content.innerHTML, /META DE INVESTIMENTO/);
assert.match(content.innerHTML, /APORTES REALIZADOS/);
assert.match(content.innerHTML, /FALTA PARA A META/);
assert.match(content.innerHTML, /R\$ 30000/);
assert.match(content.innerHTML, /não desconta despesas/);
assert.doesNotMatch(content.innerHTML, /data-create-financial="renda"/);
console.log('Renda: meta, aportes e faltante juntos, sem botão de renda duplicado: aprovado');
