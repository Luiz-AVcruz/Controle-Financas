window.FinancasGraficoMensal = (() => {
  function render(meses, {selecionado, esc, controles, desabilitado=false}){
    const valores=meses.flatMap(m=>m.valores).filter(Number.isSafeInteger);
    const maximo=Math.max(0,...valores), minimo=Math.min(0,...valores);
    const amplitude=maximo-minimo||1, positivo=minimo<0?100*maximo/amplitude:100;
    return `<div class="monthly-chart" data-positive="${positivo}" role="group" aria-label="Gráfico de gastos por mês">
      ${meses.map(({mes,rotulo,descricao,valores,marca})=>`
        <button type="button" class="monthly-chart-month" data-month="${esc(mes)}" aria-controls="${controles}"
          aria-pressed="${mes===selecionado}" aria-label="${esc(descricao)}" title="${esc(descricao)}" ${desabilitado?'disabled':''}>
          <span class="monthly-chart-plot" aria-hidden="true">${valores.map((value,index)=>{
            const reference=valores.length===2&&index===0;
            return `<span class="monthly-chart-series${value<0?' negative':''}">${Number.isSafeInteger(value)?
              `<i class="${reference?'monthly-chart-reference':'monthly-chart-value'}" data-chart-level="${100*Math.abs(value)/amplitude}"></i>`:''}</span>`;
          }).join('')}</span>
          <span class="monthly-chart-label" aria-hidden="true">${esc(rotulo)}${marca?`<small>${esc(marca)}</small>`:''}</span>
        </button>`).join('')}
    </div>`;
  }

  function apply(root){
    const chart=root.querySelector('.monthly-chart');
    if(!chart)return;
    const positive=Number(chart.dataset.positive);
    chart.style.setProperty('--positive',`${positive}%`);
    chart.style.setProperty('--negative',`${100-positive}%`);
    chart.querySelectorAll('[data-chart-level]').forEach(bar=>bar.style.setProperty('--level',`${bar.dataset.chartLevel}%`));
  }

  return {render,apply};
})();
