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

## Evidência operacional ainda a produzir

- Executar e registrar o CI da revisão integrada em Linux, Windows e macOS.
- Exercitar a instalação e o override de paths na máquina corporativa real.
- Executar uma sessão real de cada host/versão que se queira declarar
  suportado, incluindo comportamento de recusa e controles efetivos.
- Obter baselines de desempenho em condições repetíveis antes de propor
  metas ou alegações de ganho.

Esses itens não são apresentados como testes já executados. A
[matriz de hosts](reference/host-compatibility.md) deve acompanhar qualquer
nova evidência de integração.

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
