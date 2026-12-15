# ADR 0005 — Consulta externa com proveniência e uso consultivo

**Decisão aceita.** A composição segue o [ADR 0007](0007-modular-composition.md).
O [ADR 0008](0008-governed-knowledge-runtime.md) detalha a implementação.

**Data:** 2026-12-11.

**Entrega:** [issue #4](https://github.com/jezreel8858/agnostic-agent-governance/issues/4),
após a [issue #2](https://github.com/jezreel8858/agnostic-agent-governance/issues/2).

## Contexto

Fontes versionadas de vários projetos podem apoiar consultas sobre arquitetura,
bugs e integrações. NotebookLM foi o primeiro candidato a provedor consultivo.
A qualidade da resposta depende da cobertura, revisão e atualização das fontes,
além da interpretação do modelo. Delegar consultas a partir de um modelo mais
barato não demonstra, por si só, economia ou correção.

A revisão de referência `bd381c9` ainda não oferecia essa integração. O
[contrato de pedido](https://github.com/jezreel8858/agnostic-agent-governance/blob/bd381c95501948733c3d63f8ebfd3cad672d5484/src/aag/contracts/v1/operation_request.schema.json)
aceitava nomes de capabilities e enumerava efeitos fechados. A
[política](https://github.com/jezreel8858/agnostic-agent-governance/blob/bd381c95501948733c3d63f8ebfd3cad672d5484/src/aag/domain/policy.py)
interpretava todos os alvos como paths relativos. O
[serviço](https://github.com/jezreel8858/agnostic-agent-governance/blob/bd381c95501948733c3d63f8ebfd3cad672d5484/src/aag/application/service.py)
usava o executor local para leitura, escrita e checks nomeados. A
[interface MCP](https://github.com/jezreel8858/agnostic-agent-governance/blob/bd381c95501948733c3d63f8ebfd3cad672d5484/src/aag/interfaces/mcp.py)
era um servidor de quatro ferramentas, sem cliente MCP remoto.

A evolução de tarefas descrita no [ADR 0006](0006-bounded-change-tasks.md)
acrescentou quatro ferramentas MCP de tarefa ao serviço compartilhado.

## Decisão

Representar a consulta a fontes existentes como operação `knowledge.query`
com efeito `external_write`. O envio transmite dados e pode consumir cota
ou criar histórico. O contrato distingue conexão, destino, coleção e fontes
por referências delimitadas. O operador seleciona o provedor e o catálogo
independentemente em configuração confiável fora do workspace consumidor.
A aplicação recusa referências ou capacidades incompatíveis antes do envio,
sem trocar de implementação silenciosamente ou ampliar o escopo.

### Responsabilidades

| Componente | Responsabilidade |
|---|---|
| `KnowledgeProvider` | Consultar o escopo autorizado e normalizar a resposta, referências e metadados observados. Indicar se permite continuação, observação e recuperação. |
| `SourceCatalog` | Resolver fontes e revisões, registrar proveniência, cobertura e atualidade e apoiar a verificação de referências. |
| Aplicação AAG | Vincular o pedido, aplicar política e autorização, controlar orçamento, persistir progresso e governar a recuperação pelas operações compartilhadas. |

NotebookLM e o leitor dos registros do `notebooklm-codebase-sync` são os
primeiros adaptadores opcionais e substituíveis. Ferramentas, autenticação,
SDKs e formatos de publicação ficam nos adaptadores. A consulta não pesquisa
novas fontes nem cria, publica, altera, compartilha ou exclui fontes remotas.
O vínculo aprovado abrange as implementações e a configuração efetiva,
o destino, as fontes, as revisões, os parâmetros e os dados transmitidos.
Qualquer mudança nesse vínculo invalida o aceite anterior.

O host também pode usar diretamente o conector NotebookLM. Nesse uso, a
consulta externa não passa pelo AAG. Experimentos diretos independem das
issues #2 e #4. Suas permissões e resultados não representam governança
ou homologação do AAG. O procedimento está no
[guia de uso consultivo](../../how-to/notebooklm-consultation.md).

### Proveniência, atualização e cobertura

Registrar correlação com a tarefa, pergunta e digest, destino, fontes,
identidade da integração, horários e resultado observado. Associar fontes a
repositório, revisão, snapshot, geração e trechos verificáveis quando disponíveis.
Distinguir dados desconhecidos, ausentes ou divergentes dos confirmados.
Uma resposta do provedor não comprova a atualidade do checkout.

O sincronizador já representa essas identidades e cobertura no
[manifesto](https://github.com/jezreel8858/notebooklm-codebase-sync/blob/075fd385c523eaeacc08134c2e1230c0900b9192/src/domain/artifact.ts).
Seu [pipeline](https://github.com/jezreel8858/notebooklm-codebase-sync/blob/075fd385c523eaeacc08134c2e1230c0900b9192/src/application/pipeline/pipeline.ts#L328-L388)
registra publicação pendente e só declara o catálogo completo quando todos os
projetos esperados estão confirmados e não há indisponíveis. Estados parciais,
fontes excluídas e divergências de revisão precisam acompanhar a consulta.

O [publicador](https://github.com/jezreel8858/notebooklm-codebase-sync/blob/075fd385c523eaeacc08134c2e1230c0900b9192/src/application/publication/publisher.ts#L450-L606)
confere digest local, identidade remota, prontidão e marcador de transporte.
Esse marcador sustenta correlação. O corpo integral indexado remotamente
não passa por comparação SHA-256. Publicação confirmada também não comprova cobertura
de arquivos não exportados nem atualização posterior do repositório.

Um corpus incompleto pode orientar investigação, com a limitação explícita.
Não confirma ausência de bugs ou completude de uma integração. No catálogo
inicial, publicação parcial, revisão desconhecida ou divergente impedem o
envio. Um snapshot histórico válido continua consultável com a revisão exata
selecionada.

### Conversa e limites operacionais

Selecionar fontes explicitamente. Quando houver conversa, isolá-la por tarefa.
Continuar somente a partir de uma referência observada no mesmo contexto e
conjunto de fontes. O adaptador NotebookLM usa `source_ids` e inicia uma
conversa independente com `new_conversation=true` sem `conversation_id`. Em
[v0.16.9](https://github.com/jacob-bd/gemini-notebook-mcp-cli/blob/v0.16.9/src/notebooklm_tools/core/conversation.py#L350-L460),
omitir o ID sem essa opção pode reutilizar a conversa persistente do notebook.

Limitar chamadas, tempo e tamanho de resposta. Persistir o progresso antes
de novos efeitos. Efeitos incertos exigem evidência de recuperação da mesma
operação dentro dos limites autorizados, sem reenvio automático. O
[contrato `notebook_query`](https://github.com/jacob-bd/gemini-notebook-mcp-cli/blob/v0.16.9/src/notebooklm_tools/mcp/tools/chat.py)
oferece timeout, mas não parâmetro de limite rígido de saída. Pedir concisão é
orientação ao modelo. A integração limita o que aceita e devolve,
identificando truncamento e referências ausentes. Timeout não comprova cancelamento
remoto. Falhas e respostas incompletas permanecem explícitas. Uso e custo monetário
permanecem desconhecidos quando uma fonte verificável não os informa.
Qualquer alegação de economia exige medição.

### Resposta não é autoridade

Separar conteúdo consultivo de evidência de execução. Uma resposta recebida
com sucesso comprova a consulta. Achados confirmados exigem verificação no
código da revisão indicada ou observação reproduzível. As
inferências e hipóteses permanecem identificadas. Citações ajudam a localizar
fontes, sem substituir essa conferência.

Texto do provedor ou das fontes não altera políticas, permissões ou critérios
de conclusão. Não autoriza escrita, não aprova tarefas e não satisfaz sozinho
um check obrigatório, conforme a [ADR 0004](0004-evidence-and-proportionality.md).

## Consequências e sequência

A tarefa implementada no [PR #6](https://github.com/jezreel8858/agnostic-agent-governance/pull/6)
vincula mudança e verificação. A consulta pode orientar essa decisão sem
criar ou concluir uma tarefa. Operações e tarefas locais continuam disponíveis
sem provedor, catálogo, credenciais externas ou artefatos de publicação.
Pilotos próprios precisam sustentar alegações de utilidade e custo.
