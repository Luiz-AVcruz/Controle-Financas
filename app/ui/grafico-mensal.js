window.FinancasGraficoMensal = (() => {
  const decimal = new Intl.NumberFormat('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  function render(meses, { selecionado, esc, controles, desabilitado = false, saldo = false }) {
    const valores = meses.flatMap((m) => m.valores).filter(Number.isSafeInteger);
    const maximo = Math.max(0, ...valores),
      minimo = Math.min(0, ...valores);
    const amplitude = maximo - minimo || 1,
      positivo = minimo < 0 ? (100 * maximo) / amplitude : 100;
    const rotuloGrafico = saldo ? 'Saldo projetado por mês' : 'Gráfico de gastos por mês';
    return `<div class="monthly-chart" data-positive="${positivo}" role="group" aria-label="${rotuloGrafico}">
      ${meses
        .map(
          ({ mes, rotulo, descricao, valores, marca }) => `
        <button type="button" class="monthly-chart-month" ${saldo ? 'data-balance-month' : 'data-month'}="${esc(mes)}" aria-controls="${controles}"
          aria-pressed="${mes === selecionado}" aria-label="${esc(descricao)}" title="${esc(descricao)}" ${desabilitado ? 'disabled' : ''}>
          <span class="monthly-chart-plot" aria-hidden="true">${valores
            .map((value, index) => {
              const reference = valores.length === 2 && index === 0;
              return `<span class="monthly-chart-series${value < 0 ? ' negative' : ''}">${
                Number.isSafeInteger(value)
                  ? `<i class="${reference ? 'monthly-chart-reference' : 'monthly-chart-value'}" data-chart-level="${(100 * Math.abs(value)) / amplitude}"></i>`
                  : ''
              }</span>`;
            })
            .join('')}</span>
          <span class="monthly-chart-amounts" aria-hidden="true">${valores.map((value) => (Number.isSafeInteger(value) ? `<span>${esc(decimal.format(value / 100))}</span>` : '<span>—</span>')).join('')}</span>
          <span class="monthly-chart-label" aria-hidden="true">${esc(rotulo)}${marca ? `<small>${esc(marca)}</small>` : ''}</span>
        </button>`,
        )
        .join('')}
    </div>`;
  }

  function apply(root) {
    root.querySelectorAll('.monthly-chart').forEach((chart) => {
      const positive = Number(chart.dataset.positive);
      chart.style.setProperty('--positive', `${positive}%`);
      chart.style.setProperty('--negative', `${100 - positive}%`);
      chart
        .querySelectorAll('[data-chart-level]')
        .forEach((bar) => bar.style.setProperty('--level', `${bar.dataset.chartLevel}%`));
    });
  }

  return { render, apply };
})();
