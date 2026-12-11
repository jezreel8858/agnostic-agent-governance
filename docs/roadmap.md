# Estado e evolução

Este documento registra o escopo implementado e as evidências
que ainda precisam ser obtidas. A presença de código ou de um workflow de CI
não equivale, por si só, a um resultado aprovado.

A versão do pacote Python permanece `0.1.0`. O pack de engenharia de software
passa a `1.1.0` nesta revisão pela capability adicional. Use o commit para
distinguir a fundação da entrega de consultas.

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
| Consulta externa | Preparação, aprovação exata, NotebookLM opcional, checkpoints e relatório consultivo. | Não instala/autentica provider, publica fontes ou comprova qualidade semântica. |
| Fontes e citações | Consome os formatos reais do sync, vincula revisões e verifica coordenadas propostas. | Confirmação mecânica e atualidade delimitada, sem analisar todo o HEAD ou corpus ausente. |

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

## Features em evolução

| Ordem | Entrega | Situação |
|---|---|---|
| 1 | [Tarefas governadas com conclusão verificável — issue #2](https://github.com/jezreel8858/agnostic-agent-governance/issues/2). | Implementação separada no [PR #6](https://github.com/jezreel8858/agnostic-agent-governance/pull/6), ainda não incorporada nesta revisão; pilotos nativos têm evidência própria. |
| 2 | [Consulta governada de conhecimento externo — issue #4](https://github.com/jezreel8858/agnostic-agent-governance/issues/4). | Implementada nesta revisão, com fixtures de fontes, aplicação e protocolo; conta real, pilotos de host e economia ainda pendentes. |

A ordem é uma decisão de produto, sem dependência artificial entre runtimes.
`task_id` e `task_revision` da consulta são correlação; não criam uma tarefa.
O [tutorial](tutorials/knowledge-consultation.md) mostra o fluxo governado e o
[ADR 0007](architecture/decisions/0007-governed-knowledge-runtime.md) detalha a
implementação da decisão registrada no ADR 0005. O
[uso direto do provider pelo host](how-to/notebooklm-consultation.md) continua
fora do runtime AAG.

Na issue #2, material consultivo pode orientar a alteração, mas não satisfaz
automaticamente autorização, escrita observada ou checks de conclusão. O
adaptador da issue #4 permanece uma entrega própria.

## O que a entrega de consulta comprova

Os testes determinísticos exercitam autorização, fontes/revisões, publicação
parcial, arquivos locais, formatos MCP, início/polling, orçamento, histórico
e recuperação. O cliente de protocolo real usa servidores controlados nos
testes; isso qualifica a implementação do transporte, não uma conta Google.

O [roteiro operacional](how-to/governed-knowledge.md) deixa explícitos os
pilotos pendentes em Codex e Copilot no IntelliJ. A entrega não possui medição
real de créditos, tokens faturados, qualidade semântica ou redução de
retrabalho. A evidência de CI da fundação acima não aprova automaticamente
o commit desta feature.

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
