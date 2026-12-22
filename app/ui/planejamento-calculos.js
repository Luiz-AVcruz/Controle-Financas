/* Cálculos de apresentação compartilhados pelo planejamento. */
window.FinancasPlanejamentoCalculos = (() => {
  let ctx,
    medida = 'pessoal',
    cenario = null;
  const cardMoney = (value) => (Number.isSafeInteger(value) ? ctx.cents(value) : '—');
  const medidas = { pessoal: 'Sua parte', integral: 'Gasto total', cartao_integral: 'No cartão' };
  const measure = (value, key = medida) => cardMoney(value?.[key]);
  const changeAmount = (value, key = medida) => {
    const amount = value?.[key];
    return Number.isSafeInteger(amount) && amount > 0 ? `+${ctx.cents(amount)}` : cardMoney(amount);
  };
  const editable = (item) => item.previsto === true && item.atual;
  function changedFor(item, scope) {
    return cenario.alteracoes.find(
      (a) => a.escopo === scope && (scope === 'serie' ? a.origem === item.origem : a.chave === item.chave),
    );
  }
  const itemMetric = () => (medida === 'cartao_integral' ? 'integral' : medida);
  const relevant = (item) => medida !== 'cartao_integral' || item.meio === 'cartao';
  const known = (month, side) =>
    month.itens.some(
      (item) =>
        relevant(item) &&
        (Number.isSafeInteger(item[side]?.[itemMetric()]) || (side === 'simulado' && item.simulado === null)),
    );
  function configure(state) {
    ({ ctx, medida, cenario } = state);
  }
  return { configure, medidas, measure, changeAmount, editable, changedFor, itemMetric, relevant, known };
})();
