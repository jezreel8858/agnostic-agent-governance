# Estado da fundação e evolução

Este documento registra o escopo implementado na base `0.1.0` e as evidências
que ainda precisam ser obtidas. A presença de código ou de um workflow de CI
não equivale, por si só, a um resultado aprovado.

## Disponível na base

| Área | Implementação | Limite de evidência |
|---|---|---|
| Núcleo | Contratos, política pura e transições compartilhadas. | Decisões objetivas, sem julgamento semântico de código. |
| Operação local | Leitura, escrita com pré-condição e checks nomeados. | Processos herdam permissões do SO; não há sandbox universal. |
| Autorização | Aprovação de digest pela CLI do operador. | Confiança local, sem autenticação de identidade humana. |
| Persistência | SQLite por workspace, revisão e recuperação explícita. | Coordenação local; efeitos externos podem ficar incertos. |
| Paths | Defaults da plataforma e override explícito de runtime. | Permissões do ambiente continuam necessárias. |
| Pack | Engenharia de software, workflows e skills declarativos. | Não é um orquestrador de modelos ou scheduler distribuído. |
| MCP | Transporte stdio opcional dos casos de uso permitidos. | Não concede ao AAG controle sobre ferramentas externas ao transporte. |
| Hosts | Bundles revisáveis e normalização delimitada de eventos. | Sessões nativas reais permanecem sem homologação geral. |
| Qualidade | Corpus de contratos, integração local, testes e matriz de CI. | Resultados devem ser consultados no commit correspondente. |
| Benchmark | Sete casos sintéticos de decisão de política. | Não mede comportamento de LLM, startup ou integração completa. |

## Evidência registrada da fundação

A fundação foi integrada em `develop` pelo
[PR #1](https://github.com/jezreel8858/agnostic-agent-governance/pull/1) e em `main`
pelo [PR #3](https://github.com/jezreel8858/agnostic-agent-governance/pull/3).
O [CI de main@7d501bf](https://github.com/jezreel8858/agnostic-agent-governance/actions/runs/48712325998)
concluiu com sucesso os seis jobs de Linux, Windows e macOS com Python 3.12 e
3.13. Essa evidência pertence à revisão identificada e não homologa sessões
nativas dos hosts.

## Evidência operacional ainda a produzir

- Exercitar a instalação e o override de paths na máquina corporativa real.
- Executar uma sessão real de cada host/versão que se queira declarar
  suportado, incluindo comportamento de recusa e controles efetivos.
- Obter baselines de desempenho em condições repetíveis antes de propor
  metas ou alegações de ganho.

Esses itens não são apresentados como testes já executados. A
[matriz de hosts](reference/host-compatibility.md) deve acompanhar qualquer
nova evidência de integração.

## Próximas features

| Ordem | Entrega | Situação |
|---|---|---|
| 1 | [Tarefas governadas com conclusão verificável — issue #2](https://github.com/jezreel8858/agnostic-agent-governance/issues/2). | Planejada; tornar o `bounded-change` executável e vincular a conclusão ao conteúdo verificado. |
| 2 | [Consulta governada de conhecimento externo — issue #4](https://github.com/jezreel8858/agnostic-agent-governance/issues/4). | Planejada; primeiro adaptador opcional para NotebookLM, com fontes e revisões explícitas. |

A ordem é uma decisão de produto. Experimentos consultivos podem ocorrer desde
já pelo MCP do host, fora do runtime AAG. O
[guia de uso](how-to/notebooklm-consultation.md) descreve esse percurso e o
[ADR 0005](architecture/decisions/0005-external-knowledge-consultation.md) registra
as decisões para a integração futura. Nenhum desses documentos implementa uma
nova capability, cliente MCP ou schema executável.

Na issue #2, material consultivo pode orientar a alteração, mas não satisfaz
automaticamente autorização, escrita observada ou checks de conclusão. O
adaptador da issue #4 permanece uma entrega própria.

## Evoluir por demanda

| Possível feature | Condição para priorizar |
|---|---|
| Adapter nativo preventivo de um host | Consumidor real e API que permita impor o controle requerido. |
| Mais packs ou seleção de workflow | Segundo cenário concreto que não caiba nos contratos atuais. |
| Benchmark de integração | Pergunta de desempenho ou confiabilidade que a medição pura não responda. |
| Avaliação comportamental com LLM | Corpus, autorização e critérios de avaliação explícitos. |
| Distribuição autossuficiente | Instalação Python comprovadamente inviável para usuários prioritários. |
| Serviço compartilhado | Necessidade real de coordenação entre máquinas ou identidades. |

UI, marketplace, broker, banco remoto e autenticação distribuída não fazem
parte da primeira entrega. Cada nova feature deve chegar completa, com seu
caso de uso, documentação e evidência proporcional; não é necessário criar
camadas vazias para antecipá-la.
