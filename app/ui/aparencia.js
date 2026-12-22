(() => {
  const chave = 'financas.aparencia';
  const opcoes = ['claro', 'escuro', 'sistema'];
  const sistema = window.matchMedia('(prefers-color-scheme: dark)');
  let escolha = 'sistema';
  try {
    const salva = localStorage.getItem(chave);
    if (opcoes.includes(salva)) escolha = salva;
  } catch {
    // A aparência ainda pode ser trocada nesta janela.
  }
  const aplicar = () => {
    document.documentElement.dataset.theme =
      escolha === 'sistema' ? (sistema.matches ? 'escuro' : 'claro') : escolha;
  };
  aplicar();
  sistema.addEventListener('change', () => {
    if (escolha === 'sistema') aplicar();
  });
  document.addEventListener('DOMContentLoaded', () => {
    const seletor = document.getElementById('appearance');
    seletor.value = escolha;
    seletor.addEventListener('change', () => {
      if (!opcoes.includes(seletor.value)) return;
      escolha = seletor.value;
      aplicar();
      try {
        localStorage.setItem(chave, escolha);
      } catch {
        /* Sessão local sem armazenamento. */
      }
    });
  });
})();
