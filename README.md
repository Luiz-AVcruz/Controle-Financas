# Finanças

Controle financeiro pessoal para Linux. Veja quanto de cada cobrança cabe a você, acompanhe parcelas e assinaturas e confira o que ainda falta acertar com outras pessoas. A base SQLite e os arquivos importados ficam no computador.

## Primeiros passos

A compilação de desenvolvimento usa Linux, Rust, as bibliotecas do Tauri (GTK 3 e WebKitGTK 4.1) e Python 3.10 ou superior. Na raiz do projeto, execute:

```sh
cargo run --manifest-path app/src-tauri/Cargo.toml
```

Na primeira abertura, escolha **Criar base**. Ela começa vazia no diretório de dados do aplicativo. Para recuperar dados do Finanças, escolha **Restaurar em outra base**. A seção **Dados** mostra a pasta ativa e o local dos backups.

1. Em **Novo registro**, cadastre uma despesa direta ou de cartão. Confirme sua parte, marque **A confirmar** ou registre um rateio. Um acerto só é criado quando você informa a pessoa e o valor.
2. Use **Compromissos** para acompanhar parcelas e cobranças previstas. Quando uma previsão for realizada, registre a cobrança a partir dela em **Lançamentos** ou vincule a linha na importação.
3. Em **Acertos**, consulte o original, o pago ou recebido, o restante e o histórico. Use a data prevista para pagamentos futuros. A quitação exige uma data até hoje. Use **Serviços** para acompanhar sessões, presenças e créditos de aulas.

## Acompanhamento

A tabela mostra 12 meses de custo fixo pessoal equivalente, com os compromissos e as compras recorrentes ativos no fim de cada mês. Aulas ficam fora desse indicador. O disponível desconta da renda recebida as despesas pessoais conhecidas, lançadas ou previstas. Não inclui o saldo inicial, os acertos nem os aportes. Sem renda registrada, o disponível fica sem valor.

No mês selecionado, confira o calendário, os vínculos entre previsão e cobrança e as pendências. A comparação usa os valores pessoais do cronograma atual. Avisos gerais da base também aparecem nessa tela.

Em **Pendências**, use **Marcar como conferido** quando um aviso não exigir correção, como uma diferença de centavos já verificada. Informe o que conferiu. O aviso sai da lista e volta se os valores mudarem. Nenhum lançamento ou total é alterado. Use **Resolver** para encerrar uma pendência. Em **Conferidos e resolvidos**, você pode reabrir os dois. Avisos de dados incompletos só saem quando o registro for corrigido. Quando há várias leituras da mesma fatura, só a mais completa avisa sobre a diferença do total.

## Planejamento

Em **Planejamento**, compare os próximos 12 meses com um cenário. Você pode mudar o preço ou retirar uma previsão, para uma cobrança ou para o restante da série. Também dá para incluir uma despesa pontual, um extra na fatura, uma assinatura ou uma compra parcelada. Os lançamentos já registrados entram nos dois lados da comparação.

Em **Saldo do cenário**, informe o saldo disponível no primeiro dia do mês inicial e a renda líquida estimada por mês. A projeção destaca o primeiro mês que termina no negativo. Os valores informados podem ser guardados junto ao cenário.

A **Visão geral** tem uma projeção de saldo própria para os próximos 12 meses. Nas duas projeções, o saldo aumenta com a renda estimada e os acertos recebidos e diminui com os gastos integrais conhecidos (lançados e previstos, incluindo a parte de terceiros) e os acertos pagos. A parte de terceiros conta como gasto até você dar baixa no acerto. A baixa, mesmo parcial, abate o mês da despesa ligada a ela, ou entra no mês em que foi feita quando for posterior ou não houver despesa ligada. O aplicativo guarda quando o saldo foi informado: baixas feitas até esse momento já devem estar no saldo, e as seguintes entram sozinhas. Mudar só a renda mantém essa data. Acertos em aberto e aportes não aumentam o saldo. O custo pessoal continua separado. Informe renda zero se estiver sem renda e atualize quando esse valor mudar. Se o aplicativo não conseguir ler a configuração do saldo, as outras consultas continuam disponíveis. Use **Informar saldo e renda** para refazer a projeção. O aplicativo verifica um backup antes de substituir a configuração existente.

O valor integral mostra quanto seria cobrado e o custo pessoal mostra quanto cabe a você. A coluna de cartão soma as cobranças identificadas como cartão, incluindo extras no mês do vencimento. Os comparativos indicam quando falta confirmar algum valor.

Em **Simular aulas**, informe por mês o número de avulsas e de pacotes que pretende comprar de cada professor com reposição manual. Um pacote de dez aulas com duas de bônus entra como **1 pacote**. O valor inteiro entra no mês do pagamento. Use **Repetir primeiro mês nos demais** para testar uma rotina e ajuste os meses que forem diferentes. A tabela mostra o custo das aulas, os gastos pessoais conhecidos e, se houver saldo inicial e renda configurados, quanto sobra ao fim de cada mês. **Aplicar à simulação** atualiza apenas o cenário. A agenda, os créditos reais e os gráficos da visão geral permanecem iguais.

Salve cenários com nome para voltar a eles depois. Cada base guarda os próprios cenários, incluídos nos backups. Ao reabrir um cenário, o app refaz a comparação com as previsões atuais.

## Renda e destinação

Em **Renda e destinação**, selecione o mês e registre o valor líquido recebido de cada fonte. No **Plano mensal**, reserve valores para investimentos, lazer, cursos ou outras prioridades. Você pode planejar meses futuros. Vincule uma prioridade a uma categoria para acompanhar os gastos pessoais já lançados e as previsões conhecidas daquela categoria. Uma categoria principal inclui suas subcategorias.

Registre os **Aportes realizados** na data em que ocorreram. Eles aparecem ao lado da meta de investimento, fora dos totais de renda e despesas. A diferença entre renda registrada e metas serve para comparar o plano com o que já entrou. Acertos, transferências entre contas próprias e resgates continuam separados da renda. Atualize o aplicativo e o CLI juntos antes de gravar os novos tipos de registro.

A **Visão geral** mostra a renda recebida menos as despesas pessoais conhecidas do mês inteiro. O cálculo inclui previsões e exclui acertos e aportes. Quando houver itens fora do total, use **Conferir** para abrir a lista. Os filtros alteram a composição dos gastos, mantendo o resumo mensal. Use as setas para navegar e **Este mês** para voltar ao mês atual.

Em **Acertos**, use **Receber** ou **Pagar** na linha para registrar o valor total ou parcial. Na coluna **Liquidado**, clique no valor sublinhado para consultar ou corrigir o histórico. Para quitar um grupo inteiro, confira o nome, a direção e o total no cabeçalho da pessoa e revise os itens antes de salvar. A busca filtra a lista e oculta a ação coletiva. Para consultar os saldos de uma pessoa, abra **Pessoas salvas** e escolha **Ver acertos**.

Em **Novo registro**, alternar o tipo preserva os campos de cada formulário até o fim do cadastro. Em **Lançamentos**, abra **Detalhes** para consultar a origem, a parte de terceiros e o valor integral em janelas menores.

Para compartilhar um acerto, clique em **Mensagem** no grupo da pessoa. A prévia reúne os itens em aberto daquele grupo em todas as páginas e respeita a busca. Em **Escolher itens**, desmarque o que quiser deixar de fora. O total já desconta pagamentos parciais. Confira as descrições e use **Copiar texto** para colar na conversa. O aplicativo não envia a mensagem nem dá baixa nos acertos.

## Importar uma fatura

Em **Lançamentos → Importar**, escolha **Importar fatura**, informe o vencimento e abra o OFX. A versão atual aceita faturas de cartão em BRL no formato UTF-8, com débito negativo e crédito positivo no arquivo, até 16 MiB. Escolha a classificação dos créditos ambíguos e revise a parte pessoal. Pagamento da fatura fica fora de gastos e renda.

Use **Reler arquivo** para conferir novamente a mesma fatura. Para trocar de OFX, feche a revisão e inicie outra importação. O aplicativo confere o conteúdo do arquivo antes de preparar a alteração.

A prévia permite associar linhas a registros manuais e cobranças previstas. O app mostra a soma dos itens e o saldo informado no arquivo. Se houver diferença, revise os itens antes de confirmar a fotografia. Linhas adiadas podem ser reavaliadas selecionando o mesmo arquivo. Cada fotografia guarda sua fonte, e um lançamento presente em mais de uma fotografia entra uma vez nos gastos quando conciliado.

## Importar um extrato de conta

Em **Lançamentos → Importar → Importar extrato**, escolha um OFX de conta em reais, UTF-8, até 16 MiB. Revise cada linha. Quando já existir um lançamento compatível com a data e o valor, use **Vincular a lançamento** e escolha o registro correspondente para evitar duplicação. Informe sua parte nas despesas e nos reembolsos, ou deixe em branco se ainda for desconhecida. Transferências entre contas e pagamentos de fatura ficam fora dos totais.

Quando alguém paga o que deve, ou você paga alguém, use **Dar baixa em acertos** e marque os acertos quitados. Se o valor for menor, o último acerto marcado recebe uma baixa parcial. Se você já deu baixa pelo aplicativo, use **Vincular a baixa já registrada** para não repetir. O aplicativo sugere uma dessas opções quando há uma única correspondência pelo valor, e nada é gravado antes da revisão. **Devolução de dívida, sem dar baixa** apenas identifica o movimento. Nenhuma delas conta como renda ou despesa.

O aplicativo compara o identificador da transação (FITID) dentro da conta, incluindo banco e agência quando informados. Confira arquivos que mudam esses campos. Se data ou valor divergirem para o mesmo identificador, manter o registro preserva o valor anterior. Para retomar linhas pendentes, abra o OFX novamente.

## Corrigir e recuperar

Em **Dados → Histórico de alterações**, pesquise por registro, lote ou motivo e expanda uma versão para conferir as mudanças. O histórico omite os registros de fonte.

Após verificar a restauração de um novo backup automático, o aplicativo conserva os 20 mais recentes por caminho de base, pelo menos um por dia nos últimos 30 dias e um por mês para períodos anteriores, quando disponíveis. A limpeza só considera arquivos automáticos com o novo identificador da base. Backups manuais, arquivos antigos sem identificador e cópias do instalador ficam preservados.

Use **Editar** em um lançamento para corrigir seus campos ou anular o registro. A revisão pede motivo e mostra a alteração antes de salvar. Vínculos ativos podem impedir a anulação. Na **Visão geral**, use **Registrar saldos** para guardar uma fotografia datada dos seus saldos.

Em **Dados**, **Criar backup** gera um arquivo compactado verificado. Alterações financeiras também exigem um backup verificado. A opção **Restaurar em outra base** cria uma base separada. Abra-a em **Outras bases neste computador** para conferi-la e use a mesma lista para retornar à base anterior.

## Desenvolvimento e automação local

O aplicativo usa JavaScript, Tauri e um núcleo Python com SQLite. A interface e o terminal compartilham as validações, os lotes e a auditoria. Para consultas e automação local, inclusive com assistentes, veja o [guia do CLI](docs/CLI.md).

No clone Git, rode `npm ci` para ativar o hook de pré-commit. Ele verifica o diff preparado e roda os testes Python e JavaScript. Rode a suíte Tauri quando mexer no desktop ou na ponte com o núcleo.

```sh
python3 -m unittest discover -s tests -q
node --test tests/*.cjs
cargo test --manifest-path app/src-tauri/Cargo.toml
sh exemplos/testar-isolado.sh
```

Para conferir a formatação, instale as dependências de desenvolvimento em um ambiente virtual e use os scripts do projeto.

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements-dev.txt
npm ci
npm run verificar-formatacao
```

`npm run formatar` aplica Ruff, Prettier e rustfmt. O [MCP local opcional](docs/CLI.md#servidor-mcp-local) tem dependências separadas.

## Demonstração

Use `sh exemplos/testar-isolado.sh --desktop` para abrir o exemplo sintético em uma base temporária no Linux. A demonstração começa com registros de novembro de 2026 e parcelas nos meses seguintes. Ao fechar a janela, a base temporária é descartada.
