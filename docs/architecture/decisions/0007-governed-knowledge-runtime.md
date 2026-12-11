# ADR 0007 — Consulta governada e conferência focal de fontes externas

**Status:** implementada nesta revisão; pilotos com conta e hosts nativos pendentes.

**Entrega:** [issue #4](https://github.com/jezreel8858/agnostic-agent-governance/issues/4).

## Contexto

O [ADR 0005](0005-external-knowledge-consultation.md) definiu a separação entre
consulta, evidência de código e autoridade. A implementação precisa tornar
essa separação operacional sem reimplementar o sincronizador, criar um
orquestrador genérico ou depender do runtime de tarefas do
[PR #6](https://github.com/jezreel8858/agnostic-agent-governance/pull/6).
O número 0006 pertence à decisão daquela entrega.

Uma pergunta pode transmitir dados, consumir quota e criar histórico no
provider. Publicação confirmada é uma observação anterior; uma resposta
plausível não comprova revisão, cobertura ou correção semântica.

## Decisão

### Um caso de uso, a mesma autorização e o mesmo estado

Representar a consulta como `knowledge.query`, efeito `external_write`,
`targets: []` e escopo `remote` explícito. O serviço deriva conexão, notebook
e fontes da configuração confiável do operador; o pedido público seleciona
aliases e revisões, sem aceitar IDs remotos arbitrários. CLI e MCP delegam
ao mesmo serviço, com os estados de operação existentes e SQLite local.

A preparação congela pergunta, orçamento, conexão, resolução de fontes e
digests. A aprovação existente da CLI vincula o pedido inteiro. Repetir uma
tentativa terminal devolve seu resultado; uma nova pergunta é outro pedido
com aprovação própria. `task_id` e `task_revision` correlacionam a análise;
não criam tarefa, conclusão ou autorização reutilizável.

### Consumir a publicação existente

Ler manifesto, estado ativo e artefatos reais do `notebooklm-codebase-sync`.
Para seleção entre projetos, exigir catálogo e recibo de publicação conjunta
coerentes. Não adicionar exportador, grafo ou descoberta paralela. O
[contrato de fontes](../../reference/knowledge-sources.md) fixa formatos,
referências upstream e limites de leitura.

Revisão desconhecida ou divergente, publicação parcial, fonte sem vínculo e
artefato inválido impedem o envio. Cobertura incompleta ou desconhecida é
registrada como limitação do corpus que ainda pode ser consultado. O modo
`historical` exige a revisão exata selecionada; não aceita divergência livre.

### Adapter opcional e efeito remoto delimitado

O adapter NotebookLM usa o extra MCP e um processo ou serviço instalado
separadamente. Chama apenas `notebook_query_start` e `notebook_query_status`;
não faz login, troca de perfil, upload, descoberta de ferramentas ou exclusão
de fontes. A configuração de conhecimento deve ficar fora do checkout
consumidor. O processo stdio desabilita recuperação headless de autenticação.

O primeiro pedido cria conversa nova. Continuação exige `previous_run_id`
observado, mesma tarefa, revisão, configuração e conjunto de fontes. IDs de
conversa fornecidos livremente pelo modelo não são aceitos.

Start e polling compartilham a sessão. A aplicação persiste reserva de envio,
handle, contadores e prazo. Perder a resposta não autoriza outro start.
Uma sessão stdio encerrada perde o processo que guarda o handle; no HTTP,
reconciliação pode consultar o mesmo handle enquanto ele existir e dentro
do prazo e orçamento originais. Timeout não comprova cancelamento.

### Evidência mecânica e atualidade delimitadas

O relatório conserva `run.result` como resultado histórico. A visão atual
revalida a configuração, as fontes e citações armazenadas, com
`current_verification.kind = "configured_sources_and_cited_files"`.
Regressão de uma citação antes confirmada gera `cited_content_changed`.
Isso não verifica todo o HEAD, todos os arquivos locais ou a semântica.

O contrato qualificado do provider normalmente fornece ID e texto citado,
sem spans estruturados. Essas referências permanecem `unconfirmed`.
`consultation verify` permite propor coordenadas de uma referência observada
e conferir manifesto congelado, hash local e literal. O resultado suplementar
identifica `coordinate_origin: "caller_proposal"`, não altera a resposta
histórica e precisa ser refeito para uma nova observação.

`verified_coordinates` confirma correspondência mecânica; em todos os casos
`semantic_support` permanece `not_evaluated` e a autoridade é
`consultative_only`. A consulta não satisfaz check de software nem autoriza
uma alteração.

### Orçamento e evidência de qualificação

Limitar pergunta, tempo, polls e JSON UTF-8 de resposta mais citações,
inclusive metadados locais adicionados às citações. Truncamento fica
explícito. Esse teto não limita buffers de transporte, memória do SDK ou
tokens faturados. Uso e custo permanecem desconhecidos quando ausentes.

O contrato qualificado é `0.16.9`; a configuração aceita declarações de pacote
`0.16.9` e `0.18.2`. `package_version` é informado pelo operador, enquanto
`server_info` é observado no handshake. Nenhum dos dois certifica o pacote
instalado. Fixtures stdio/HTTP qualificam o percurso implementado; pilotos
reais e economia continuam a exigir observação própria.

## Consequências

O percurso local continua utilizável sem provider ou credenciais. A consulta
tem configuração, aprovação, proveniência e recuperação próprias, reutilizando
o lifecycle existente. O operador precisa manter os arquivos de publicação
e os checkouts correspondentes acessíveis e escolher quais dados pode enviar.

A integração não passa a interceptar ferramentas nativas dos hosts. Uma
consulta feita diretamente por outro MCP permanece fora desse percurso.
O [tutorial](../../tutorials/knowledge-consultation.md) e o
[guia operacional](../../how-to/governed-knowledge.md) descrevem os dois
limites sem declarar homologação ou economia não medidas.
