# Referência da CLI

```console
aag [--workspace PATH] [--runtime-dir PATH] [--config PATH] COMMAND
```

Forneça as opções globais antes do comando. `--workspace` identifica a raiz
consumidora; para um percurso reproduzível, passe esse valor explicitamente.
`--runtime-dir` e `--config` seguem a
[precedência de configuração](configuration.md).

As operações retornam JSON em stdout. Erros de aplicação retornam JSON em
stderr. A ajuda e os erros de sintaxe de argumentos são texto do parser.
Um JSON de estado deve ser interpretado pelo seu `status` e `result`; a
presença de uma resposta não significa que o efeito terminou com sucesso.

| Saída | Significado |
|---|---|
| `0` | Comando concluído; em `evaluate`, a decisão continua sendo apenas diagnóstica e pode ser `deny`. |
| `1` | Resultado com estado `failed` ou `needs_reconciliation`, ou conflito de projeção. |
| `2` | Erro de contrato, configuração, operação ou sintaxe de argumentos. |

| Comando | Argumentos | Resultado e efeito |
|---|---|---|
| `init` | `--project-id ID` opcional | Cria o manifesto; preserva um manifesto existente. |
| `doctor` | `--probe` opcional | Mostra configuração/capacidades; probe exercita escrita e limpeza nos destinos locais. |
| `validate` | `--kind KIND --file PATH` | Valida um documento contra o schema empacotado. |
| `evaluate` | `--file PATH` | Retorna decisão diagnóstica, pedido normalizado e digests; não reserva execução. |
| `prepare` | `--file PATH` | Persiste uma tentativa, pronta ou aguardando aprovação. |
| `approve` | `RUN_ID --digest DIGEST` | Registra autorização no contexto local do operador. |
| `execute` | `RUN_ID` | Executa uma tentativa autorizada; retorna resultado/evidência. |
| `status` | `RUN_ID` | Consulta a tentativa e seu histórico de eventos. |
| `reconcile` | `RUN_ID` | Observa uma operação incerta sem repetir o efeito. |
| `resolve` | `RUN_ID --digest DIGEST --outcome failed\|succeeded --note TEXT` | Registra uma resolução explícita do operador. |
| `consultation prepare` | `--file PATH` | Resolve fontes locais e prepara a consulta; não chama o provider. |
| `consultation execute` | `RUN_ID` | Revalida e envia a consulta aprovada, dentro do orçamento congelado. |
| `consultation status` | `RUN_ID` | Preserva histórico e observa a validade atual de fontes e citações armazenadas. |
| `consultation reconcile` | `RUN_ID` | Tenta observar o envio incerto sem outro start; retomada depende do transporte, handle e orçamento. |
| `consultation verify` | `RUN_ID --file PATH` | Confere coordenadas propostas de referências observadas; resultado suplementar somente leitura. |
| `render` | `--host HOST --output PATH`, `--host-version VERSION` opcional | Gera a projeção declarada para um host, preservando arquivos existentes conforme seu contrato. |
| `mcp` | Sem argumentos próprios | Inicia o transporte stdio opcional. |

Os nomes disponíveis de host e os limites de cada projeção estão na
[matriz de compatibilidade](host-compatibility.md). Para `validate`, os kinds
incluem `request`, `operation_request`, `policy`, `host`, `host_capabilities`,
`authorization`, `decision`, `pack_manifest`, `workflow`, `run` e
`operation_result`, `consultation_request`, `consultation_report`,
`citation_proposals` e `citation_report`. Os schemas disponíveis são a fonte
exata desses contratos. `doctor` não faz probe de autenticação ou consulta
NotebookLM; suas capacidades e probes são locais.

## Preparação e aprovação

`prepare` retorna `run_id`, `request_digest`, `policy_digest`, `status`,
`revision`, o pedido normalizado e sua decisão. Revise o pedido preparado;
para comandos, ele inclui a configuração efetiva que será executada.

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME prepare --file request.json
aag --workspace WORKSPACE --runtime-dir RUNTIME approve RUN_ID --digest DIGEST
aag --workspace WORKSPACE --runtime-dir RUNTIME execute RUN_ID
aag --workspace WORKSPACE --runtime-dir RUNTIME status RUN_ID
```

Substitua os termos em maiúsculas pelos valores do seu caso. Não gere o digest
de aprovação a partir de um arquivo diferente do pedido preparado.

`evaluate` não emite uma autorização nem cria uma reserva executável. Os
comandos `approve` e `resolve` pertencem à superfície do operador e não são
ferramentas MCP. Isso pressupõe um contexto local confiável, conforme o
[modelo de segurança](../../SECURITY.md).

## Estados

Consultas externas reutilizam estes estados; não têm um lifecycle paralelo.

| Estado | Significado |
|---|---|
| `pending_approval` | Pedido persistido que aguarda autorização. |
| `ready` | Tentativa elegível para execução após revalidar seus vínculos. |
| `running` | Reserva persistida antes de iniciar o efeito. |
| `succeeded` | Resultado final de sucesso segundo a evidência declarada. |
| `failed` | Resultado final de falha. |
| `needs_reconciliation` | O efeito não pode ser concluído com a evidência disponível. |

`succeeded` e `failed` são terminais. Repetir `execute` nesses estados retorna
o resultado existente, sem repetir a operação. Uma tentativa incerta não
volta automaticamente a `ready`. Consulte o
[guia de recuperação](../how-to/recovery.md).

## Consultas e citações

`consultation prepare` retorna um envelope com `status`, `run` e
`consultation`. Use **`run.run_id` e `run.request_digest`** na aprovação
existente, sem um comando de aprovação específico por provider:

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG consultation prepare --file consultation.json
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG approve RUN_ID --digest REQUEST_DIGEST
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG consultation execute RUN_ID
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG consultation verify RUN_ID --file citations.json
```

`CONFIG` deve apontar para configuração de conhecimento fora do consumidor.
O [tutorial](../tutorials/knowledge-consultation.md) contém os dois payloads.
A conferência exige resposta observada `succeeded`; `operator_report` não a
substitui. Ela retorna `proposal_digest`, citações com origem das coordenadas,
`truncated` e `citations_omitted`, sem alterar o run original.

Um comando válido de conferência pode retornar `unconfirmed`: saída zero
não significa que todas as referências foram confirmadas. Para recuperação
de transporte e medição, consulte o [guia operacional](../how-to/governed-knowledge.md).
