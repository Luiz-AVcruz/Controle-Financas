# Finanças

Controle financeiro pessoal para Linux. Veja quanto de cada cobrança cabe a você, acompanhe parcelas e assinaturas e confira o que ainda falta acertar com outras pessoas. A base SQLite e os arquivos importados ficam no computador.

## Primeiros passos

A compilação de desenvolvimento usa Linux, Rust, as bibliotecas do Tauri (GTK 3 e WebKitGTK 4.1) e Python 3.10 ou superior. Na raiz do projeto, execute:

```sh
cargo run --manifest-path app/src-tauri/Cargo.toml
```

Na primeira abertura, escolha **Criar base**. Ela começa vazia no diretório de dados do aplicativo. Para recuperar dados do Finanças, escolha **Restaurar backup**. A seção **Dados** mostra a pasta ativa e o local dos backups.

1. Em **Novo registro**, cadastre uma despesa direta ou de cartão. Confirme sua parte, marque **A confirmar** ou registre um rateio. Um acerto só é criado quando você informa a pessoa e o valor.
2. Use **Compromissos** para acompanhar parcelas e cobranças previstas. Quando uma previsão for realizada, registre a cobrança a partir dela em **Lançamentos** ou vincule a linha na importação.
3. Em **Acertos**, consulte o original, o pago ou recebido, o restante e o histórico. Use **Serviços** para acompanhar sessões, presenças e créditos de aulas.

## Planejamento

Em **Planejamento**, compare os próximos 12 meses com um cenário. Você pode mudar o preço ou retirar uma previsão, para uma cobrança ou para o restante da série. Também dá para incluir uma despesa pontual, um extra na fatura, uma assinatura ou uma compra parcelada. Os lançamentos já registrados entram nos dois lados da comparação.

Em **Saldo projetado**, informe o saldo disponível no primeiro dia do mês inicial e a renda líquida estimada por mês. A projeção usa o gasto pessoal do cenário e destaca o primeiro mês que termina no negativo. Os valores informados podem ser guardados junto ao cenário.

A **Visão geral** tem uma projeção de saldo própria para os próximos 12 meses. Ela usa os gastos conhecidos da base. Informe renda zero se estiver sem renda e atualize quando esse valor mudar.

O valor integral mostra quanto seria cobrado e o custo pessoal mostra quanto cabe a você. A coluna de cartão soma as cobranças identificadas como cartão, incluindo extras no mês do vencimento. Os comparativos indicam quando falta confirmar algum valor.

Salve cenários com nome para voltar a eles depois. Cada base guarda os próprios cenários, incluídos nos backups. Ao reabrir um cenário, o app refaz a comparação com as previsões atuais.

## Renda e destinação

Em **Renda e destinação**, selecione o mês e registre o valor líquido recebido de cada fonte. No **Plano mensal**, reserve valores para investimentos, lazer, cursos ou outras prioridades. Você pode planejar meses futuros. Vincule uma prioridade a uma categoria para acompanhar os gastos pessoais já lançados e as previsões conhecidas daquela categoria. Uma categoria principal inclui suas subcategorias.

Registre os **Aportes realizados** na data em que ocorreram. Eles aparecem ao lado da meta de investimento, fora dos totais de renda e despesas. A diferença entre renda registrada e metas serve para comparar o plano com o que já entrou. Acertos, transferências entre contas próprias e resgates continuam separados da renda. Atualize o aplicativo e o CLI juntos antes de gravar os novos tipos de registro.

Em **Visão geral → Resumo do mês**, **Gasto previsto no mês** mostra o gasto pessoal já lançado mais o que ainda está previsto para o mês inteiro. Em **Acertos**, use **Quitar tudo** em um registro pendente para revisar o saldo de todos os acertos da mesma pessoa e direção.

## Importar uma fatura

Em **Lançamentos**, escolha **Importar fatura**, informe o vencimento e abra o OFX. A versão atual aceita faturas de cartão em BRL no formato UTF-8, com débito negativo e crédito positivo no arquivo, até 16 MiB. Escolha a classificação dos créditos ambíguos e revise a parte pessoal. Pagamento da fatura fica fora de gastos e renda.

A prévia permite associar linhas a registros manuais e cobranças previstas. O app mostra a soma dos itens e o saldo informado no arquivo. Se houver diferença, revise os itens antes de confirmar a fotografia. Linhas adiadas podem ser reavaliadas selecionando o mesmo arquivo. Cada fotografia guarda sua fonte, e um lançamento presente em mais de uma fotografia entra uma vez nos gastos quando conciliado.

## Corrigir e recuperar

Use **Editar** em um lançamento para corrigir seus campos ou anular o registro. A revisão pede motivo e mostra a alteração antes de salvar. Vínculos ativos podem impedir a anulação. Na **Visão geral**, use **Registrar saldos** para guardar uma fotografia datada dos seus saldos.

Em **Dados**, **Criar backup** gera um arquivo compactado verificado. Alterações financeiras também exigem um backup verificado. A opção **Restaurar backup** cria uma base separada. Abra-a em **Outras bases neste computador** para conferi-la e use a mesma lista para retornar à base anterior.

## Desenvolvimento e automação local

O aplicativo usa JavaScript, Tauri e um núcleo Python com SQLite. A interface e o terminal compartilham as validações, os lotes e a auditoria. Para consultas e automação local, inclusive com assistentes, veja o [guia do CLI](docs/CLI.md).

No clone Git, rode `npm ci` para ativar o hook de pré-commit. Ele verifica o diff preparado e roda os testes Python e JavaScript. Rode a suíte Tauri quando mexer no desktop ou na ponte com o núcleo.

```sh
python3 -m unittest discover -s tests -q
node --test tests/*.cjs
cargo test --manifest-path app/src-tauri/Cargo.toml
sh exemplos/testar-isolado.sh
```

## Backlog

- Importação de extratos de conta com classificação explícita de transferências, pagamentos e devoluções.
- MCP local para consultar a base e preparar prévias. Qualquer gravação deve exigir confirmação humana e usar o fluxo de lotes, backup e auditoria.
- Validação de compatibilidade e pacotes por sistema após fechar os fluxos do aplicativo.
