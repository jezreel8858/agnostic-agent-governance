# Arquitetura da base

O AAG é um monólito modular local. CLI e MCP usam a mesma fachada e o
mesmo lifecycle. O diagrama acompanha as chamadas do runtime. O
[mapa do repositório](../architecture/repository-map.md) registra quais
módulos podem importar uns aos outros.

```mermaid
flowchart TD
    CLI["CLI do operador"] --> APP["Composição e fachada em service.py"]
    MCP["Interface MCP"] --> APP
    APP --> TASK["BoundedChange"]
    APP --> OPS["Operations"]
    TASK --> OPS
    TASK --> DOMAIN["Regras puras do domínio"]
    OPS --> DOMAIN
    TASK --> STORE["RunStore e lock do workspace"]
    OPS --> STORE
    OPS --> QUERY["Consultations"]
    QUERY --> PROVIDER["KnowledgeProvider"]
    QUERY --> CATALOG["SourceCatalog"]
    OPS --> EXEC["Executor local"]
    EXEC --> FILES["Arquivos e processos autorizados"]
    APP --> PACK["Pack e configuração local"]
    APP --> PROJ["Projeções de host"]
    PROJ --> PACK
```

## Responsabilidades

As interfaces traduzem argumentos, contratos e respostas. A composição
resolve o workspace e as raízes locais, constrói o banco e o lock e injeta
o executor, a observação do manifesto e os leitores de configuração.
Inicialização, diagnóstico e geração de bundles não exigem abrir o banco.

`Operations` usa a política do domínio tanto no diagnóstico quanto na
preparação. Uma leitura de configuração fornece o digest do projeto, os
checks resolvidos e a política de uma proposta. Os filhos compartilham
essa leitura. Aprovar e executar exigem nova conferência dos vínculos.
Se a política armazenada divergir do digest registrado, a operação para
com `stored_policy_mismatch`. A reavaliação usa a política atual conferida.
O executor valida a operação concreta e informa a origem da evidência.

`BoundedChange` prepara os filhos sem gravá-los isoladamente. O banco insere
a proposta e seus runs em conjunto. A aprovação de todos os filhos também é
atômica. Cada execução confere a tarefa e a revisão proprietárias. A tarefa
observa os inputs e o domínio calcula a conclusão e a validade atual.
Veja [tarefas delimitadas](bounded-change.md).

A fachada compõe `Consultations` com um leitor de runs e uma função
que resolve a conexão do operador. `Operations` recebe esse colaborador
para vincular e executar a consulta. A aprovação e as transições ficam em
`Operations`. O catálogo resolve a seleção e confere referências. O
provedor traduz o pedido delimitado e normaliza a resposta. Os dois são
substituíveis de forma independente conforme o
[ADR 0008](../architecture/decisions/0008-governed-knowledge-runtime.md).

O pack de engenharia de software fornece definições reutilizáveis. O
manifesto do projeto seleciona o contexto aplicável. Instruções para hosts
são projeções identificadas dessas fontes; não se tornam uma segunda fonte
editável da política.

## Dependências

O pacote usa Python para a base, com contratos JSON incluídos na distribuição.
O transporte MCP é um extra opcional. SDKs de provedores de modelos, uma IDE,
um serviço de nuvem ou um servidor de grafos não são requisitos para a
decisão determinística local.

Uma mudança no formato de um host pertence ao adaptador. A lista de opções
de projeção da CLI vem do próprio adaptador. Uma nova integração deve
declarar suas capacidades e preservar as decisões comuns. O
[ADR 0007](../architecture/decisions/0007-modular-composition.md) descreve
a composição e a direção dessas dependências.

## Estado e portabilidade

A configuração resolve os caminhos locais na entrada. O estado operacional
fica fora do checkout e usa SQLite local. Cache e temporários têm papéis
distintos do estado necessário à recuperação.

Um lock entre processos no mesmo runtime protege o intervalo de efeitos e
observações do workspace. SQLite continua responsável por transações e
revisões dos registros. A coordenação não abrange ferramentas externas nem
transforma arquivos e banco em uma única transação.

O núcleo não administra um cluster, não é um banco de auditoria distribuído
e não promete isolamento físico universal. Veja os
[limites de confiança](trust-boundaries.md), as
[decisões arquiteturais](../architecture/decisions/README.md) e o
[mapa físico](../architecture/repository-map.md).

Checkpoints de consulta guardam o progresso local, não a fila remota.
O resultado original é histórico; a observação atual de fontes e arquivos
citados é recalculada. Coordenadas propostas produzem uma leitura suplementar,
sem uma segunda máquina de estados ou conclusão de tarefa implícita.
