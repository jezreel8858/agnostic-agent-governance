# Arquitetura da base

O AAG reúne uma implementação das decisões e do lifecycle. CLI, MCP e
projeções de host são interfaces desse núcleo. As regras não são copiadas
para cada transporte.

```mermaid
flowchart TD
    CLI["CLI do operador"] --> APP["Casos de uso"]
    MCP["Interface MCP"] --> APP
    APP --> DOMAIN["Política e contratos de domínio"]
    APP --> STORE["Estado SQLite local"]
    APP --> EXEC["Executor local"]
    EXEC --> FILES["Arquivos e processos autorizados"]
    PACK["Pack e manifesto canônicos"] --> DOMAIN
    PACK --> PROJ["Projeções de host"]
```

## Responsabilidades

O domínio trabalha com dados explícitos e decisões verificáveis. A aplicação
coordena autorização, persistência, execução e recuperação. Os adapters
concentram efeitos de filesystem, processos e armazenamento. As interfaces
traduzem entradas e saídas.

O caso de consulta externa também usa essa aplicação, autorização e estado.
O adapter de evidência lê os arquivos existentes do sincronizador; o cliente
MCP opcional consulta o provider com destino e fontes congelados. O domínio
conhece escopo remoto e controles, sem importar o provider. O
[ADR 0007](../architecture/decisions/0007-governed-knowledge-runtime.md)
registra essa divisão.

O pack de engenharia de software fornece definições reutilizáveis. O
manifesto do projeto seleciona o contexto aplicável. Instruções para hosts
são projeções identificadas dessas fontes; não se tornam uma segunda fonte
editável da política.

## Dependências

O pacote usa Python para a base, com contratos JSON incluídos na distribuição.
O transporte MCP é um extra opcional. SDKs de provedores de modelos, uma IDE,
um serviço de nuvem ou um servidor de grafos não são requisitos para a
decisão determinística local.

Uma integração futura deve depender dos contratos do AAG e declarar as
capacidades que consegue aplicar. Não se deve introduzir dependência de um
SDK dentro do domínio para facilitar um único host.

## Estado e portabilidade

A configuração resolve os caminhos locais na entrada. O estado operacional
fica fora do checkout e usa SQLite local. Cache e temporários têm papéis
distintos do estado necessário à recuperação.

O núcleo não administra um cluster, não é um banco de auditoria distribuído
e não promete isolamento físico universal. Veja os
[limites de confiança](trust-boundaries.md), as
[decisões arquiteturais](../architecture/decisions/README.md) e o
[mapa físico](../architecture/repository-map.md).

Checkpoints de consulta guardam o progresso local, não a fila remota.
O resultado original é histórico; a observação atual de fontes e arquivos
citados é recalculada. Coordenadas propostas produzem uma leitura suplementar,
sem uma segunda máquina de estados ou conclusão de tarefa implícita.
