# ADR 0008 — Consulta governada e conferência focal de fontes externas

**Status:** implementada nesta revisão; pilotos com conta e hosts nativos pendentes.

**Entrega:** [issue #4](https://github.com/jezreel8858/agnostic-agent-governance/issues/4).

## Contexto

O [ADR 0005](0005-external-knowledge-consultation.md) definiu a separação entre
consulta, evidência de código e autoridade. A implementação precisa tornar
essa separação operacional conforme o
[ADR 0007](0007-modular-composition.md), preservando a execução local de
[tarefas](0006-bounded-change-tasks.md) mesmo sem as integrações opcionais.

Uma pergunta pode transmitir dados, consumir quota e criar histórico no
provider. Publicação confirmada é uma observação anterior; uma resposta
plausível não comprova revisão, cobertura ou correção semântica.

## Decisão

### Fronteiras independentes

A composição em `application/service.py` escolhe provedor e catálogo
separadamente no arquivo confiável do operador. A ausência de configuração
ou `enabled = false` dispensa SDKs, credenciais e arquivos de publicação.
Cada adaptador valida seus parâmetros e identifica configuração efetiva,
formato de referências e capacidades. O caso de uso exige compatibilidade
dessas referências, fontes explícitas, isolamento do pedido, proveniência,
revisões e verificação. Uma incompatibilidade interrompe a consulta antes
do envio, sem fallback ou ampliação.

- `KnowledgeProvider` valida escopo e orçamento e devolve resposta
  consultiva normalizada. Continuação, observação e recuperação são
  capacidades explícitas. Uma implementação síncrona pode terminar com
  uma única chamada.
- `SourceCatalog` resolve coleção, fontes, identidades e revisões
  observadas e confere citações. Não exige um provedor específico.
  A aplicação compara projetos, revisões e fontes com o pedido. A
  cobertura pode ser desconhecida, com essa limitação visível.

[Os testes](../../../tests/integration/test_consultations.py) trocam cada
implementação isoladamente. A instalação sem adaptadores é exercitada
[em processo separado](../../../tests/integration/test_optional_knowledge.py).

### Um caso de uso, a mesma autorização e o mesmo estado

`Operations` governa `knowledge.query` como `external_write`, com
`targets: []` e `remote` contendo conexão, destino, coleção e fontes
explícitas. A fachada e as entradas genéricas CLI e MCP usam a mesma
admissão, política, aprovação por digest e lifecycle. Cada percurso
declara apenas os controles aplicáveis. A projeção local da política
preserva os digests das propostas anteriores da v2.

A aprovação cobre o pedido inteiro, inclusive dados transmitidos,
parâmetros resolvidos, capacidades, configuração efetiva, orçamento e
proveniência. Mudança do vínculo impede o envio. `task_id` e
`task_revision` servem para correlação. A consulta não cria filhos de
tarefa nem pode comprovar escrita ou execução de checks.

O lock do workspace continua no chamador. Um callback em outra thread
grava progresso, revisão e evento na mesma transação curta no SQLite v2,
sem adquirir novamente o lock. A reserva antecede o efeito. Uma consulta
em `needs_reconciliation` bloqueia novos envios e preserva o trabalho
local independente. Execuções `running` e incertezas locais mantêm o
bloqueio do workspace. A recuperação não repete a pergunta. Revalida
autorização e configuração e exige identificador, prazo e saldo originais.
Uma mudança posterior da publicação afeta a atualidade do resultado.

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

Limitar pergunta, tempo, chamadas e JSON UTF-8 de resposta mais citações,
inclusive metadados locais adicionados às citações. Truncamento fica
explícito. Esse teto não limita buffers de transporte, memória do SDK ou
tokens faturados. Uso e custo permanecem desconhecidos quando ausentes.

O contrato qualificado é `0.16.9`; a configuração aceita declarações de pacote
`0.16.9` e `0.18.2`. `package_version` é informado pelo operador, enquanto
`server_info` é observado no handshake. Nenhum dos dois certifica o pacote
instalado. Fixtures stdio/HTTP qualificam o percurso implementado; pilotos
reais e economia continuam a exigir observação própria.

## Consequências

Os registros experimentais de `d153dcf` permanecem históricos. O
[guia de transição](../../how-to/governed-knowledge.md) descreve como
substituir a configuração sem converter autorizações ou repetir efeitos.
O operador escolhe quais dados pode transmitir e mantém os recursos
necessários aos adaptadores selecionados.

A integração não passa a interceptar ferramentas nativas dos hosts. Uma
consulta feita diretamente por outro MCP permanece fora desse percurso.
O [tutorial](../../tutorials/knowledge-consultation.md) e o
[guia operacional](../../how-to/governed-knowledge.md) descrevem os dois
limites sem declarar homologação ou economia não medidas.
