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
    APP --> PLANS["Plans"]
    PLANS --> OPS
    PLANS --> STORE
    PLANS --> DOMAIN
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

## Papéis e limites

O AAG deve complementar as capacidades do ambiente de desenvolvimento.
O host já conhece a sessão, as ferramentas disponíveis e as opções de
delegação. Duplicar essa coordenação no AAG exigiria sincronizar estados
e acompanhar mudanças de cada host. Isso aumentaria a manutenção sem
garantir controle sobre ações realizadas fora do runtime. O desenvolvedor
deve poder trabalhar na IDE habitual sem conhecer os componentes internos,
selecionar manualmente vários agentes ou administrar fluxos complexos.

| Participante | Responsabilidade |
|---|---|
| Desenvolvedor | Define o objetivo, o escopo e os critérios de aceite. Escolhe IDE, agente e modelos. O operador concede as autorizações exigidas. |
| Host | Gerencia a interação e coordena sessões, modelos e subagentes conforme suas capacidades nativas. |
| Modelos e agentes | Investigam, interpretam a demanda, propõem soluções, implementam o escopo autorizado e exercem julgamento semântico na revisão. |
| Runtime AAG | Aplica política, escopo, autorização e pré-condições. Persiste o estado, verifica a integridade das evidências e conduz a recuperação e a conclusão segundo critérios objetivos. |
| Integrações opcionais | Traduzem contratos para ferramentas externas e informam capacidades, resultados e limites. Podem ser substituídas conforme o [ADR 0007](../architecture/decisions/0007-modular-composition.md). |

### Orientação e portabilidade

Prefira instruções curtas, skills especializadas, contratos explícitos e
critérios de aceite que o agente possa conferir. O [AGENTS.md](../../AGENTS.md)
orienta quem desenvolve o próprio AAG. Nos projetos consumidores, o pack de
engenharia fornece definições reutilizáveis e o manifesto seleciona o contexto
aplicável. As instruções geradas para cada host são projeções identificadas
dessas fontes. Edite a política na fonte canônica.

Quando o host não oferece delegação, o agente principal ou outra sessão
pode assumir o trabalho com os mesmos artefatos. Por exemplo, para retomar
uma alteração, compartilhe o objetivo, a decisão tomada e a revisão da
tarefa. Consulte `task status` para distinguir os checks já executados da
validade atual dos resultados. Reutilize os contratos e o estado existentes
sem tornar o histórico do chat ou uma API específica do host indispensáveis.

Só acrescente coordenação em código quando uma necessidade concreta justificar
o custo. A aprovação conjunta de uma tarefa, por exemplo, permite verificar
que cada operação pertence à revisão autorizada. Já decidir se a alteração
resolve o problema exige julgamento. Um parecer pode apontar um defeito,
mas não comprova que um check foi executado. O
[ADR 0004](../architecture/decisions/0004-evidence-and-proportionality.md)
delimita o que cada evidência sustenta.

## Responsabilidades do runtime

`Plans` guarda um plano imutável por revisão e fatos anexados por versão.
O domínio deriva a próxima pendência e a atualidade do parecer. A composição
fornece a consulta pública de estado de tarefa para aproveitar a verificação
de `bounded-change`. No percurso orientado, a admissão de leitura e o
manifesto cobrem apenas os arquivos declarados. A autoria, o identificador
Git e os testes relatados continuam declarações. Consulte o
[ADR 0009](../architecture/decisions/0009-lightweight-collaboration.md).

As interfaces traduzem argumentos, contratos e respostas. A composição
resolve o workspace e as raízes locais, constrói o banco e o lock e injeta
o executor, a observação do manifesto e os leitores de configuração.
Inicialização, diagnóstico e geração de bundles não exigem abrir o banco.

No [modo ecossistema](../architecture/decisions/0010-multi-project-ecosystem.md),
`Ecosystem` resolve a referência explícita antes de cada chamada. O mesmo
`GovernanceService` continua atendendo uma única raiz. O cadastro local
não participa da seleção de fontes de conhecimento. Incluir um serviço no
TOML não permite enviar seu código a terceiros.

A consulta transversal primeiro confere os planos exatos e as dependências.
Depois consulta a atualidade de cada plano pelo mesmo percurso local.
Um parecer obsoleto no produtor pode bloquear a sugestão de continuar no
consumidor, preservando o que já foi registrado em ambos. O host decide
como retomar e só carrega as instruções dos projetos necessários.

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

## Bibliotecas opcionais

A biblioteca de engenharia oferece investigação, refinamento, desenho e escrita
sob demanda. Um perfil ajuda o host a escolher o especialista. Usar a orientação
diretamente também é possível. Veja o [guia de engenharia](../how-to/engineering.md).

A biblioteca `aag-jira` separa orientação de acesso. O modo do projeto restringe
a configuração do operador. A [decisão 0021](../architecture/decisions/0021-work-item-operations.md)
descreve como as operações sobre itens compartilham a política e o diário com as
demais capacidades. A ausência da integração mantém os fluxos locais disponíveis.

A composição do [ADR 0018](../architecture/decisions/0018-modular-capabilities.md)
carrega orientação declarativa por recurso. A delegação reaproveita as
observações de plano, contexto de trabalho e registros otimistas. O host
decide quando e como invocar o participante. Só o operador local pode
corroborar uma origem com o recibo de revisão do artefato exato.

## Orientação externa

A CLI compõe `SkillImports` somente nas operações de biblioteca ou na seleção
explícita para renderização. `SkillSource` resolve uma seleção e entrega dados.
As decisões ficam no índice local. O mesmo gerador de projeto ou ecossistema
recebe os textos selecionados depois de uma nova conferência, mantendo o lock
até a publicação. O carregador de políticas e workflows continua lendo o pack
interno. O [ADR 0011](../architecture/decisions/0011-governed-skill-imports.md)
delimita essa fronteira e o risco residual de instruções externas.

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

O [ADR 0013](../architecture/decisions/0013-parallel-work.md) separa a
identidade da demanda, o inventário de janelas e a autoridade de cada
workspace. O índice local permite encontrar referências após um reinício.
A participação declarada atravessa sessões sem armazenar uma conversa.
O host continua responsável por escolher o modelo e o editor de destino.

O [ADR 0012](../architecture/decisions/0012-engineering-continuity.md)
explica a identidade local das observações e a extensão de documentos.
A orientação deriva do mesmo histórico observado pelo status. O runtime
reutiliza a observação somente dentro da leitura coerente. A execução
mantém sua própria revalidação. A comparação de testes examina dados
delimitados e informa o risco consultivo. O avaliador de política continua
sendo a autoridade para admitir ou recusar uma operação.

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
