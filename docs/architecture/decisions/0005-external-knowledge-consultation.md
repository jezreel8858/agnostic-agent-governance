# ADR 0005 — Consulta externa com proveniência e uso consultivo

**Status:** aceita; implementação detalhada no
[ADR 0007](0007-governed-knowledge-runtime.md). O contexto abaixo é histórico.

**Data:** 2026-12-11.

**Entrega:** [issue #4](https://github.com/jezreel8858/agnostic-agent-governance/issues/4),
separada da [issue #2](https://github.com/jezreel8858/agnostic-agent-governance/issues/2).

## Contexto

Fontes versionadas de vários projetos podem apoiar consultas sobre arquitetura,
bugs e integrações. NotebookLM será o primeiro candidato a provider consultivo.
A qualidade da resposta depende da cobertura, revisão e atualização das fontes,
além da interpretação do modelo. Delegar consultas a partir de um modelo mais
barato não demonstra, por si só, economia ou correção.

A base em `bd381c95501948733c3d63f8ebfd3cad672d5484` ainda não oferecia essa
integração. Naquela revisão, o
[contrato de pedido](https://github.com/jezreel8858/agnostic-agent-governance/blob/bd381c95501948733c3d63f8ebfd3cad672d5484/src/aag/contracts/v1/operation_request.schema.json)
aceita nomes de capabilities, mas enumera efeitos fechados; a
[política](https://github.com/jezreel8858/agnostic-agent-governance/blob/bd381c95501948733c3d63f8ebfd3cad672d5484/src/aag/domain/policy.py)
interpreta todos os alvos como paths relativos. O
[serviço](https://github.com/jezreel8858/agnostic-agent-governance/blob/bd381c95501948733c3d63f8ebfd3cad672d5484/src/aag/application/service.py)
usa o executor local para leitura, escrita e checks nomeados. A
[interface MCP](https://github.com/jezreel8858/agnostic-agent-governance/blob/bd381c95501948733c3d63f8ebfd3cad672d5484/src/aag/interfaces/mcp.py)
era um servidor de quatro ferramentas, sem cliente MCP remoto. Essas
descrições não representam o runtime de consultas implementado posteriormente.

## Decisão

Introduzir, na issue #4, uma consulta externa delimitada a notebooks e fontes
existentes. A capability será independente do fornecedor; o adapter e suas
dependências serão opcionais, fora do domínio. A aplicação continuará responsável
por autorização, persistência e limites. Não haverá registry universal de
providers, descoberta automática de ferramentas ou callbacks definidos pelo modelo.

O desenho deverá representar explicitamente destino remoto e transmissão de
dados. IDs de notebooks não serão paths fictícios, nem consultas serão disfarçadas
de checks de software. Este ADR não cria schemas, ferramentas ou runtime.

### Responsabilidades

| Componente | Responsabilidade |
|---|---|
| `notebooklm-codebase-sync` | Selecionar e exportar fontes autorizadas, manter identidade de snapshot, geração, cobertura e estado da publicação. |
| Provider e conector | Consultar as fontes selecionadas e devolver resposta, referências e metadados efetivamente disponíveis. |
| AAG | Governar a consulta integrada, registrar sua proveniência e associar seu conteúdo à tarefa sem conceder autoridade à resposta. |

O AAG não substituirá o sincronizador. A consulta inicial não incluirá criação,
alteração ou exclusão de notebooks/fontes, pesquisa de novas fontes ou upload.
Consultar ainda transmite a pergunta e eventual contexto: a autorização deve
cobrir destino, fontes e dados enviados. Uma autorização para consultar não
autoriza sincronizar código, e vice-versa. Mandatos já válidos serão respeitados,
sem aprovações repetidas para o mesmo escopo autorizado; ampliação de escopo
exige avaliação correspondente.

Hoje, o host pode consumir diretamente o conector NotebookLM e o servidor AAG.
Nesse uso, a consulta externa não passa pelo AAG. Experimentos diretos independem
das issues #2 e #4; suas permissões e resultados não serão apresentados como
governança ou homologação do AAG. O procedimento está no
[guia de uso consultivo](../../how-to/notebooklm-consultation.md).

### Proveniência, atualização e cobertura

Registrar tarefa, pergunta e digest, notebook, `source_ids`, identificador de
conversa, versão do conector, horários e resultado observado. Associar fontes a
repositório, revisão, snapshot, geração e trechos do manifesto quando disponíveis.
Dados ausentes permanecem desconhecidos; o provider não confirma automaticamente
que o conteúdo consultado corresponde ao checkout atual.

O sincronizador já representa essas identidades e cobertura no
[manifesto](https://github.com/jezreel8858/notebooklm-codebase-sync/blob/075fd385c523eaeacc08134c2e1230c0900b9192/src/domain/artifact.ts).
Seu [pipeline](https://github.com/jezreel8858/notebooklm-codebase-sync/blob/075fd385c523eaeacc08134c2e1230c0900b9192/src/application/pipeline/pipeline.ts#L328-L388)
registra publicação pendente e só declara o catálogo completo quando todos os
projetos esperados estão confirmados e não há indisponíveis. Estados parciais,
fontes excluídas e divergências de revisão precisam acompanhar a consulta.

O [publicador](https://github.com/jezreel8858/notebooklm-codebase-sync/blob/075fd385c523eaeacc08134c2e1230c0900b9192/src/application/publication/publisher.ts#L450-L606)
confere digest local, identidade remota, prontidão e marcador de transporte.
Esse marcador sustenta correlação; não constitui comparação SHA-256 do corpo
integral indexado remotamente. Publicação confirmada também não comprova cobertura
de arquivos não exportados nem atualização posterior do repositório.

Um corpus incompleto pode orientar investigação, com a limitação explícita.
Não confirma ausência de bugs ou completude de uma integração. A implementação
0007 distingue cobertura limitada de vínculo inválido: publicação parcial,
revisão desconhecida ou divergente impedem a consulta governada. Um snapshot
histórico válido continua consultável com a revisão exata selecionada.

### Conversa e limites operacionais

Selecionar `source_ids` explicitamente. Na primeira consulta de cada tarefa,
usar `new_conversation=true` sem `conversation_id`; continuar apenas a conversa
da mesma tarefa e conjunto de fontes. Em
[v0.16.9](https://github.com/jacob-bd/gemini-notebook-mcp-cli/blob/v0.16.9/src/notebooklm_tools/core/conversation.py#L350-L460),
omitir o ID sem essa opção pode reutilizar a conversa persistente do notebook.

Definir orçamento de consultas, tempo e tamanho da resposta. O
[contrato `notebook_query`](https://github.com/jacob-bd/gemini-notebook-mcp-cli/blob/v0.16.9/src/notebooklm_tools/mcp/tools/chat.py)
oferece timeout, mas não parâmetro de limite rígido de saída. Pedir concisão é
orientação ao modelo; o futuro adapter deverá limitar o que aceita e devolve,
identificando truncamento e referências ausentes. Timeout não comprova cancelamento
remoto. Falhas e respostas incompletas permanecem explícitas. Uso e custo monetário
serão desconhecidos quando não forem informados por fonte verificável; não haverá
estimativa inventada nem meta de economia sem medição.

### Resposta não é autoridade

Separar conteúdo consultivo de evidência de execução. Uma resposta recebida
com sucesso comprova a consulta, não a existência do bug. Achados confirmados
exigem verificação no código da revisão indicada ou observação reproduzível;
inferências e hipóteses permanecem identificadas. Citações ajudam a localizar
fontes, sem substituir essa conferência.

Texto do provider ou das fontes não altera políticas, permissões ou critérios
de conclusão. Não autoriza escrita, não aprova tarefas e não satisfaz sozinho
um check obrigatório, conforme a [ADR 0004](0004-evidence-and-proportionality.md).

## Consequências e sequência

A issue #2 vincula mudança e verificação, distinguindo conteúdo consultivo
de evidência de execução; sua implementação está no
[PR #6](https://github.com/jezreel8858/agnostic-agent-governance/pull/6).
A issue #4 entrega o caso de consulta com contratos, controles, documentação
e evidência próprios. Correlação de tarefa não cria dependência da máquina
de tarefas nem autoriza alterações. O núcleo permanece operável sem provider
externo, e pilotos próprios precisam sustentar alegações de utilidade e custo.
