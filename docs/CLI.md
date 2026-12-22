# CLI do Finanças

O desktop funciona sozinho. O CLI atende quem prefere terminal ou quer automatizar consultas e preparar lotes localmente. Use Python 3.10 ou superior e passe `--raiz` e `--backups` explicitamente. Consulte os caminhos em **Dados** para trabalhar com a mesma base da janela.

```sh
python3 financeiro.py --raiz /caminho/base --backups /caminho/backups mes 2026-12 --markdown
python3 financeiro.py --raiz /caminho/base --backups /caminho/backups acertos
python3 financeiro.py --raiz /caminho/base --backups /caminho/backups renda 2026-12
python3 financeiro.py --raiz /caminho/base --backups /caminho/backups destinacao 2026-12
python3 financeiro.py --raiz /caminho/base --backups /caminho/backups historico
python3 financeiro.py --raiz /caminho/base --backups /caminho/backups verificar
```

`verificar` lista os avisos ativos em `avisos` e os já conferidos no aplicativo em `avisos_conferidos`. Conferências usam o tipo `conferencia`. Atualize o aplicativo e o CLI juntos antes de registrar a primeira.

Use `--help` para ver as demais consultas e `exportar` para obter os registros e versões atuais. A exportação inclui dados privados e auditoria. Use a consulta específica quando ela já responde à pergunta.

`renda` consulta os recebimentos líquidos por data efetiva e retorna total `null` se nenhum foi registrado no mês. `destinacao` consulta metas e aportes realizados. Prioridades vinculadas a categorias comparam as despesas pessoais lançadas e as previsões conhecidas do mesmo mês. Valores de comparação ausentes são `null`. A diferença entre renda e metas usa apenas o que foi registrado nesses dois conjuntos.

## Alterações assistidas

1. Consulte as fontes e a versão atual do registro. Preserve o arquivo original. Use dados sintéticos apenas em uma base isolada.
2. Monte um lote JSON seguindo o [exemplo sintético](../exemplos/lote-sintetico.json). Uma correção mantém o ID e o tipo, usa `versao_esperada` e inclui `motivo`. Caminhos de fontes documentais são relativos ao arquivo do lote. Para cada fonte documental com `arquivo`, inclua em `sha256` o hash hexadecimal do arquivo revisado, obtido com `sha256sum caminho/do/arquivo`. Se o arquivo mudar, revise a fonte novamente. Use `versao_esperada` apenas em registros existentes. Liquidações exigem uma data efetiva até hoje. Para pagamentos futuros use `data_prevista` no acerto. Valores monetários usam centavos inteiros. Parte pessoal desconhecida é `null`. Zero indica gasto de terceiros.
3. Execute `preparar <lote.json>` com os caminhos da base e dos backups. Apresente o que será criado ou corrigido, as fontes e os avisos. Em uso assistido, confirme a autorização para gravar antes de aplicar.
4. Execute `aplicar <lote.json>` com o arquivo revisado. O núcleo valida as versões, faz o backup e grava com auditoria. Confira o resultado com `verificar` e a consulta correspondente. Use **Atualizar dados** na janela se ela já estiver aberta.

Para montar lotes de renda e destinação, use `renda`, `aporte` ou `meta_destinacao` como tipo de registro. Os três têm `descricao`, `valor_centavos` positivo, `moeda: "BRL"` e `origens`. Recebimentos e aportes exigem `data` efetiva em `AAAA-MM-DD`. Metas usam `mes` em `AAAA-MM` e `natureza` igual a `investimento` ou `prioridade`. Use a descrição `Investimentos` para a meta mensal de investimento. `categoria_id` é opcional para prioridades. Para anular, envie uma correção com `anulado: true`.

O código da ponte do desktop documenta o protocolo usado pela interface. Para integrar uma automação, prefira o CLI como ponto de entrada. Os comandos de importação da ponte usam a mesma validação de lote e a revisão da base para impedir confirmações vencidas.

## Servidor MCP local

Inicie por entrada e saída padrão (stdio) com uma base já criada. O servidor usa os caminhos fixados na inicialização. Conecte somente clientes de confiança, pois as respostas podem conter dados financeiros privados.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-mcp.txt
.venv/bin/python financas_mcp.py --raiz /caminho/base --backups /caminho/backups
```

A ferramenta `consultar` aceita `mes`, `renda` e `destinacao` com um mês em AAAA-MM, além de `acertos` e `verificar`. A ferramenta `previa` recebe um pedido do desktop e retorna alterações propostas e avisos. Exemplo sintético de argumentos para `previa` em uma base de teste:

```json
{"pedido":{"operacao":"criar_categoria","nome":"Demonstração"}}
```

O servidor não oferece aplicação de lotes. Para gravar, revise e confirme no desktop ou siga o fluxo de alterações assistidas.
