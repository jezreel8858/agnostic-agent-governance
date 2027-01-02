# Estado e evolução

## 0.5.0 — Engenharia e Jira

Os [perfis e procedimentos de engenharia](how-to/engineering.md) e a
[integração opcional com Jira](how-to/work-items.md) foram integrados
nos PRs [#66](https://github.com/jezreel8858/agnostic-agent-governance/pull/66)
e [#67](https://github.com/jezreel8858/agnostic-agent-governance/pull/67).
Os ensaios com dados sintéticos cobrem os controles de leitura e publicação.
A qualidade das perguntas de refinamento e dos documentos gerados ainda
depende de avaliação humana.

A [campanha #70](reference/homologation-0.5.0-copilot.md) verificou o
Copilot no IntelliJ IDEA e no VS Code, com escopos diferentes. A campanha
incluiu correções posteriores à 0.5.0. Para adotar outra revisão, confira
o artefato e [revalide os fluxos afetados](explanation/homologation-strategy.md#o-que-revalidar).
Para comparar a qualidade das respostas entre IDEs, ainda é preciso
exercitar o mesmo conjunto de casos de engenharia no VS Code. Um piloto
com Jira real exige autorização e evidências próprias.

## 0.4.0 — Preparação para distribuição standard

**Implementado.** O [épico #42](https://github.com/jezreel8858/agnostic-agent-governance/issues/42)
incorporou as melhorias da #41 para seleção, observação e isolamento entre
janelas. A rodada anterior de MAI Code 2 (#39 e #40) teve aprovação parcial.
O [épico #43](https://github.com/jezreel8858/agnostic-agent-governance/issues/43)
introduziu o [Lab](how-to/lab.md). A avaliação híbrida e os
[contratos da Bridge](reference/lab-evidence.md#contratos-da-bridge) delimitam
o que cada campanha pode demonstrar. O comando `aag lab insights` disponibiliza
uma projeção local dos resultados das campanhas, preparada para futura
integração com o [AAG Insights (#18)](https://github.com/jezreel8858/agnostic-agent-governance/issues/18).

### Evidências da 0.4.0

| Prova | Resultado e alcance |
| --- | --- |
| [#47 · Offline e simulador](https://github.com/jezreel8858/agnostic-agent-governance/issues/47) | Encerrada com PASS nos casos aplicáveis do ambiente avaliado. Incluiu detecção de falha, recuperação e simulador. O resultado não comprova sessões reais de modelo ou uso nativo. |
| [#48 · Codex SDK](https://github.com/jezreel8858/agnostic-agent-governance/issues/48#issuecomment-7970563297) | Aberta, com aceite parcial. C01-R8 aprovada. C02/C03-R8 autorizadas somente para preparação offline. Campanhas comerciais suspensas. |
| [#49 · Codex Desktop no Windows](https://github.com/jezreel8858/agnostic-agent-governance/issues/49#issuecomment-8018230279) | Encerrada com ressalvas. Uso assistido aceito no cenário da R8. Das 15 etapas, 14 foram concluídas. Na W04, houve anúncio de cinco skills e leitura direta de quatro. A seleção automática permanece sem comprovação integral. |

No piloto nativo houve persistência do plano, recuperação do trabalho,
recusa de execução sem aprovação humana e execução governada após aprovação.
Observou-se retomada sem repetição de efeitos. Em concorrência, houve recusa
de uma reserva conflitante e, depois, liberação administrativa pelo titular.
Permanecem as ressalvas de procedimento, do launcher no Windows e da
atualização do catálogo MCP registradas no parecer.

**Ainda por validar.** O aceite da R8 (`a1eb595`) limita-se à revisão e ao
ambiente observados. Outros clientes, modelos, sistemas operacionais e ambientes
corporativos exigem evidências próprias. Não há medição comparável da redução
de intervenções humanas.

A [revalidação por impacto](explanation/homologation-strategy.md) preserva os
relatórios originais. A orientação de `homologate-aag` mudou após a R8 e o
README integra os metadados do wheel. Confira novamente o pacote, os recursos
e a instalação de cada novo artefato. A [publicação oficial](how-to/releases.md)
depende de revisão e autorização próprias.

## Versão 0.3.0 — Preparação e uso na IDE

A versão 0.3.0 reúne a inicialização guiada, os contratos e diagnósticos
MCP, o trabalho em worktrees e os módulos opcionais. Consulte o
[changelog](../CHANGELOG.md) para as mudanças e o [guia de release](how-to/releases.md)
para as etapas de publicação. Confirme a disponibilidade da versão no
canal aprovado antes de iniciar o piloto.

A experiência começa com uma skill autônoma.
O [ADR 0015](architecture/decisions/0015-onboarding.md) separa interação,
prévia determinística, projeções e contexto persistente. O [piloto real](how-to/onboarding-pilot.md)
deve medir intervenções manuais, descoberta pelo cliente e retomada em chat
novo no IntelliJ e VS Code. Uma prova sintética por stdio cobre a instalação
local e o contrato de transporte. A validação de cada superfície permanece pendente.

A F10 acrescenta o [instalador por usuário para Windows x64](how-to/windows-installer.md).
O [ADR 0016](architecture/decisions/0016-windows-installer.md) complementa o
ADR 0014 com o runtime privado, o custo de manter o interpretador e a
política de assinatura. O teste do EXE no Actions, o ensaio em VM limpa, o
piloto com políticas corporativas e a promoção assinada produzem evidências
distintas. A distribuição por wheel e kits continua independente da
disponibilidade da assinatura Windows.

A F11 permite [observar mudanças da janela](how-to/workspace-discovery.md)
e retomar o contexto em outra conversa. O [ADR 0017](architecture/decisions/0017-workspace-observation.md)
registra os limites de cobertura e a separação entre descoberta e admissão.

Este documento distingue funcionalidades implementadas, evidências de teste,
publicação oficial e homologação operacional. A presença de código ou de um
workflow de CI não comprova seu resultado. Identifique a revisão e os artefatos
pelos commits e digests efetivamente conferidos.

## Desenvolvimento governado de ponta a ponta

A [issue #27](https://github.com/jezreel8858/agnostic-agent-governance/issues/27)
reúne a prontidão focal, a tarefa delimitada em worktree e a retomada entre
participantes. O [laboratório local](../examples/parallel/README.md) cobre Git,
SQLite, CLI e MCP stdio. Na [homologação por IDE](how-to/parallel-work.md#piloto-com-copilot),
duas conversas disputaram a mesma reserva em cada host. Os pilotos
de [IntelliJ IDEA](https://github.com/jezreel8858/agnostic-agent-governance/issues/27#issuecomment-8297656753) e
[VS Code](https://github.com/jezreel8858/agnostic-agent-governance/issues/27#issuecomment-8298130511) confirmaram separadamente o destino
da edição nativa do operador. Houve intervenção na retomada no VS Code.

## Descoberta progressiva de ferramentas

A [issue #30](https://github.com/jezreel8858/agnostic-agent-governance/issues/30)
preserva o catálogo MCP autorizado e prioriza a seleção nativa de cada host.
O [cliente de referência](../benchmarks/README.md#descoberta-progressiva-por-stdio)
compara a entrega integral com contratos sob demanda na mesma jornada.
A seleção é opcional e fica fora do runtime. O custo de transporte permanece
e a vantagem para o consumidor depende do perfil. Os
[pilotos separados do Copilot](reference/host-compatibility.md#pilotos-de-descoberta-no-copilot)
no IntelliJ IDEA e no VS Code confirmaram a jornada de leitura com o catálogo
integral. O contexto real do modelo e a economia de tokens continuam sem medição.

## Bibliotecas e delegação

Os épicos [#64](https://github.com/jezreel8858/agnostic-agent-governance/issues/64)
e [#65](https://github.com/jezreel8858/agnostic-agent-governance/issues/65)
acrescentam [investigação e especialização](how-to/engineering.md) e uma
[integração opcional com Jira](how-to/work-items.md). A validação sintética cobre
os contratos do runtime. A seleção natural no cliente e as garantias de cada servidor
dependem de pilotos separados.

A [issue #32](https://github.com/jezreel8858/agnostic-agent-governance/issues/32)
acrescenta [módulos opcionais](how-to/modules.md), seleção por escopo e
continuidade por artefato. O custo local e os pilotos de modelos têm
[protocolos separados](../benchmarks/README.md). Permanecem pendentes as
sessões reais dos cinco hosts, a cobertura corporativa e a comparação de
qualidade com telemetria dos provedores.

## Situação da versão 0.2.0

A versão 0.2.0 reúne a fundação e as entregas abaixo, já integradas em
`develop` e promovidas a `main` pelo
[PR #20](https://github.com/jezreel8858/agnostic-agent-governance/pull/20).
A [matriz Foundation quality de main@d9928f5](https://github.com/jezreel8858/agnostic-agent-governance/actions/runs/49730981278)
passou nos seis jobs. Essa evidência pertence a essa revisão, não a commits
posteriores nem a uma publicação oficial.

| Entrega | Estado e referência |
|---|---|
| Fundação, tarefas delimitadas, colaboração, ecossistemas, conhecimento e skills | Implementados; consultar [changelog](../CHANGELOG.md), [tutoriais](tutorials/README.md) e [ADRs](architecture/decisions/README.md). |
| AAG-DX | Integrado ([PR #14](https://github.com/jezreel8858/agnostic-agent-governance/pull/14)); [prontidão operacional](how-to/operational-readiness.md). |
| AAG-Evolution | Integrado ([PR #15](https://github.com/jezreel8858/agnostic-agent-governance/pull/15)); [continuidade de engenharia](how-to/evolution.md). |
| AAG-Parallel | Integrado ([PR #17](https://github.com/jezreel8858/agnostic-agent-governance/pull/17)); [demandas e worktrees](how-to/parallel-work.md). |
| AAG-Distribution | Integrado ([PR #19](https://github.com/jezreel8858/agnostic-agent-governance/pull/19)); [instalação e kits](how-to/installation.md). |
| Primeira release oficial | A [v0.2.0](https://github.com/jezreel8858/agnostic-agent-governance/releases/tag/v0.2.0) teve os 11 jobs de [publicação](https://github.com/jezreel8858/agnostic-agent-governance/actions/runs/49742647116) aprovados, incluindo PyPI e GitHub Releases. |
| Piloto corporativo | Pendente: instalação real, Copilot IntelliJ/VS Code, descoberta, retomada e destino da edição nativa. |
| AAG-Insights | Proposta ainda não implementada ([issue #18](https://github.com/jezreel8858/agnostic-agent-governance/issues/18)); priorizar com base nas evidências do piloto. |

A distribuição inclui provas por índice local e ZIPs Windows x64 com CPython
3.12/3.13. A configuração administrativa deve ser conferida antes de cada
release. O [ADR 0014](architecture/decisions/0014-python-distribution.md)
registra os critérios que orientaram a escolha dos kits para 0.2.0.

## Disponível na base

O [percurso de engenharia](how-to/evolution.md) conecta orientação de risco,
elegibilidade por dependências, retomada após compactação, referências a
documentos revisados e verificação de evidências. Os fluxos de distribuição
incluem comparação entre base, instalação e candidato e auditoria de cópias
de skills. O [avaliador offline](../benchmarks/README.md) permite conferir
mudanças de comportamento em fixtures. Permanecem pendentes os
[pilotos com ferramentas e modelos reais](how-to/collaboration-pilots.md).

| Área | Implementação | Limite de evidência |
|---|---|---|
| Núcleo | Contratos, política pura e transições compartilhadas. | Decisões objetivas, sem julgamento semântico de código. |
| Operação local | Leitura, escrita com pré-condição e checks nomeados. | Processos herdam permissões do SO; não há sandbox universal. |
| Tarefa bounded-change | Proposta imutável, aprovação finita, runs vinculados e retomada pelo serviço compartilhado. | Falhas não autorizam replay automático; efeitos incertos exigem reconciliação. |
| Conclusão | Checks vinculados ao manifesto unido e verificação atual separada do histórico. | Inputs têm cobertura declarada; testes não comprovam qualidade semântica completa. |
| Autorização | Aprovação de digest pela CLI do operador. | Confiança local, sem autenticação de identidade humana. |
| Persistência | SQLite por workspace, revisão, lock entre processos e recuperação explícita. | Coordenação cooperativa local; efeitos externos podem ficar incertos. |
| Paths | Defaults da plataforma e override explícito de runtime. | Permissões do ambiente continuam necessárias. |
| Pack | Engenharia de software 1.7.0 na base 0.2.0. A evolução 1.8.0 inclui inicialização, planejamento, implementação, revisão e `bounded-change`. | Descoberta e adesão dependem do host e do modelo. |
| AAG-DX | [Diagnóstico, instalação e self-test](how-to/operational-readiness.md), comparação de bundles e métricas locais opcionais. | A experiência corporativa ainda requer piloto no ambiente escolhido. |
| AAG-Evolution | [Retomada](how-to/session-continuity.md), [documentos revisados](how-to/reviewed-documents.md), [integridade dos testes](how-to/test-integrity.md) e verificação de evidências. | Resultados consultivos e cobertura declarada não provam julgamento semântico. |
| AAG-Distribution | [Wheel e kits offline](how-to/installation.md), proveniência declarada, publicação protegida e lifecycle local. | A publicação de cada versão e a disponibilidade no espelho corporativo exigem verificações próprias. |
| AAG-Parallel | [Demandas e worktrees](how-to/parallel-work.md), descoberta opcional por janela e retomada por referência. | Pilotos Local em projetos sintéticos. O AAG controla suas operações. O roteamento nativo depende da IDE. |
| Skills externas | [Seis candidatas offline](tutorials/skill-library.md), importação local ou GitHub e distribuição seletiva. | Aprovação local pendente por versão. [Pilotos](how-to/skill-pilots.md) e comportamento de modelos pendentes. |
| Ecossistemas | Um servidor MCP local, seleção explícita por projeto e [progresso transversal](tutorials/ecosystem.md). | Sem execução coletiva ou visão atômica. Pilotos nativos de múltiplas raízes em IntelliJ e VS Code pendentes. |
| Colaboração | Planos e fatos locais por revisão, exportação e verificação focal. | Sem autenticação de agentes, autorização implícita ou controle de edições nativas. |
| MCP | Transporte stdio opcional dos casos de uso permitidos. | Não concede ao AAG controle sobre ferramentas externas ao transporte. |
| Hosts | Bundles revisáveis e normalização delimitada de eventos. | Sessões nativas reais permanecem sem homologação geral. |
| Qualidade | Corpus de contratos, integração local, testes e matriz de CI. | Resultados devem ser consultados no commit correspondente. |
| Benchmark | Política pura e [colaboração local](../benchmarks/README.md), incluindo retomada em outro processo. | Comportamento de modelos e custo real exigem campanhas próprias. |
| Consulta externa | Provedor opcional, aprovação exata, checkpoints e relatório consultivo. | [Piloto no IntelliJ](https://github.com/jezreel8858/agnostic-agent-governance/issues/4#issuecomment-8296904114) com duas fontes públicas. Instalação, autenticação e publicação são externas. A confirmação das citações é mecânica. |
| Fontes e citações | Catálogo independente para resolver fontes, vincular revisões e conferir referências. | Confirmação mecânica e atualidade delimitada, sem analisar todo o HEAD ou corpus ausente. |

A [preparação operacional](how-to/operational-readiness.md) inclui instalação
offline, upgrade e reversão do executável, inspeção de propostas, diagnóstico
de identidade, manutenção de bundles, métricas locais opcionais e self-test.
A [continuidade](how-to/session-continuity.md) usa seleção explícita e SQLite v4.
O [benchmark](../benchmarks/README.md) mede volumes e processos sintéticos.
A próxima evidência depende do piloto corporativo no IntelliJ com Copilot,
inclusive reinício do MCP, proxy, PATH restrito, troca de projeto e retomada
em outra sessão. Registre as versões e os limites também nos demais hosts.

## Evidência registrada da fundação

A fundação foi integrada em `develop` pelo
[PR #1](https://github.com/jezreel8858/agnostic-agent-governance/pull/1) e em `main`
pelo [PR #3](https://github.com/jezreel8858/agnostic-agent-governance/pull/3).
O [CI de main@7d501bf](https://github.com/jezreel8858/agnostic-agent-governance/actions/runs/48712325998)
concluiu com sucesso os seis jobs de Linux, Windows e macOS com Python 3.12 e
3.13. Essa evidência pertence à revisão identificada e não homologa sessões
nativas dos hosts.

## Evidência operacional ainda a produzir

- Validar a instalação da versão selecionada em ambiente limpo, conferindo
  a procedência e os digests da [publicação autorizada](how-to/releases.md).
- Exercitar a instalação e o override de paths na máquina corporativa real.
- Executar uma sessão real de cada host/versão que se queira declarar
  suportado, incluindo comportamento de recusa e controles efetivos.
- Obter baselines de desempenho em condições repetíveis antes de propor
  metas ou alegações de ganho.

Esses itens não são apresentados como testes já executados. A
[matriz de hosts](reference/host-compatibility.md) deve acompanhar qualquer
nova evidência de integração.

## Estado da issue #2

O runtime da [issue #2](https://github.com/jezreel8858/agnostic-agent-governance/issues/2)
implementa o percurso local de tarefa, com
[tutorial executável](tutorials/local-change.md),
[recuperação](how-to/recovery.md) e [contratos](reference/contracts.md).
A [ADR 0006](architecture/decisions/0006-bounded-change-tasks.md) registra suas
decisões. As evidências desta revisão devem ser consultadas no CI do
commit correspondente.

Os dois pilotos de tarefa da #2 foram concluídos. O
[Codex Desktop na R8](https://github.com/jezreel8858/agnostic-agent-governance/issues/2#issuecomment-8298914870)
e o [Copilot Local no IntelliJ IDEA](https://github.com/jezreel8858/agnostic-agent-governance/issues/2#issuecomment-8296527234)
demonstraram recusa sem aprovação, execução autorizada, divergência antes
da escrita, falha de teste sem conclusão e retomada. A
[matriz](reference/host-compatibility.md#escopo-da-próxima-homologação)
separa as versões e os limites de cada ensaio. O Codex CLI continua com
[validação própria pendente](how-to/bounded-change-host-pilot.md).

## Estado da issue #4

A [consulta governada](https://github.com/jezreel8858/agnostic-agent-governance/issues/4)
usa as operações compartilhadas do [ADR 0007](architecture/decisions/0007-modular-composition.md).
O [tutorial](tutorials/knowledge-consultation.md) mostra o fluxo e o
[ADR 0008](architecture/decisions/0008-governed-knowledge-runtime.md) detalha
a implementação do [ADR 0005](architecture/decisions/0005-external-knowledge-consultation.md).
Os campos `task_id` e `task_revision` permitem correlacionar a análise com
uma tarefa. A consulta não a cria, concede aprovação ou comprova escrita
e execução de checks. O [uso direto pelo host](how-to/notebooklm-consultation.md)
continua fora do runtime AAG.

NotebookLM e o catálogo do `notebooklm-codebase-sync` são adaptadores
opcionais. Testes focais usam doubles para substituir cada um separadamente.
Os testes determinísticos cobrem autorização, fontes e revisões, publicação
parcial, arquivos locais, orçamento, histórico e recuperação. Servidores
controlados exercitam as chamadas MCP sem usar uma conta Google.

O [roteiro operacional](how-to/governed-knowledge.md) deixa explícitos os
pilotos pendentes em Codex e Copilot no IntelliJ. A entrega não possui medição
real de créditos, tokens faturados, qualidade semântica ou redução de
retrabalho. A evidência de CI da fundação acima não aprova automaticamente
o commit desta feature.

## Como priorizar propostas

Toda proposta com impacto arquitetural deve considerar as perguntas abaixo.
Elas orientam a escolha da menor solução completa, sem exigir formulário,
etapa de aprovação ou documento adicional.

| Aspecto | Perguntas para decidir |
|---|---|
| Necessidade | Qual problema concreto a mudança resolve? Como facilita o trabalho do desenvolvedor na IDE e com o agente que ele já usa? |
| Recursos disponíveis | Que capacidades nativas do host podemos aproveitar? Instruções, uma skill especializada ou um artefato compartilhado seriam suficientes? |
| Reuso | Que mecanismos do AAG podemos reutilizar? A solução preserva a modularidade e o baixo acoplamento? |
| Portabilidade | As integrações continuam substituíveis? É possível dispensar novas dependências obrigatórias? |
| Custo e simplicidade | A proposta reduz o custo operacional ou demonstra um benefício que o justifique? Há solução mais simples que atenda a toda a necessidade? |

Considere tokens e contexto, créditos de IA, latência, chamadas MCP, volume
transmitido, operações de leitura e escrita, retrabalho e manutenção.
Carregue apenas o contexto e as skills pertinentes e reutilize resultados
ainda válidos. Alegações de economia, desempenho ou qualidade exigem medições
compatíveis com o cenário.

Durante a homologação, use a [estratégia de revalidação por impacto](explanation/homologation-strategy.md)
para decidir se uma correção precisa anteceder a próxima operação. Uma melhoria
no laboratório pode aguardar enquanto o piloto independente avança.

## Colaboração leve

O [tutorial](tutorials/collaboration.md) exercita o plano portátil e a retomada
local. Os [pilotos de Copilot no VS Code e IntelliJ](how-to/collaboration-pilots.md)
continuam pendentes. A renderização dos bundles não homologa as IDEs.

Em uma experiência com GitHub Copilot, o mantenedor
escolheu um modelo com maior capacidade de raciocínio para investigar a
demanda e registrar um plano. Em outra sessão, um modelo mais econômico
executou o plano. Subagentes nativos revisaram as tarefas e os defeitos
foram corrigidos antes de prosseguir. Essa experiência ilustra o fluxo,
sem medir ganhos de qualidade, custo ou produtividade.

Um único agente pode assumir as três responsabilidades. A revisão também
pode ocorrer em outra sessão ou com outro fornecedor.

| Responsabilidade | O que permite continuar o trabalho |
|---|---|
| Planejar | A partir da demanda, registrar um plano proporcional com escopo, decisões, tarefas e critérios de aceite quando isso ajudar a execução. |
| Implementar | Executar o escopo autorizado, validar a mudança e registrar a revisão do código, o estado da tarefa e as evidências. |
| Revisar e concluir | Quando o risco justificar, revisar a unidade funcional, registrar achados, corrigir e revalidar o que mudou. Sustentar a conclusão com evidências e limites explícitos. |

O desenvolvedor pode escolher modelos conforme a dificuldade, o custo e as
capacidades disponíveis. A coordenação cabe ao host. Subagentes são opcionais
e dependem do suporte nativo. Essa direção dispensa hierarquias fixas,
especialistas obrigatórios e roteadores próprios de agentes ou modelos.

Para afirmar que houve revisão independente, é preciso evidência da origem
da revisão, do que foi examinado e do parecer. O relato do implementador
de que chamou outro agente, por si só, é insuficiente.

Para explicar um trecho de código, uma resposta direta pode bastar. Uma
migração pode exigir plano e revisão por unidade funcional. Evite impor a
cada pequena edição novos planos, aprovações, chamadas ou checkpoints.
Preserve sempre as autorizações e os controles aplicáveis ao efeito.

## Evoluir por demanda

As possibilidades abaixo dependem de demanda comprovada, sem compromisso
de entrega ou prazo.

| Possível feature | Condição para priorizar |
|---|---|
| Adapter nativo preventivo de um host | Consumidor real e API que permita impor o controle requerido. |
| Mais packs ou seleção de workflow | Segundo cenário concreto que não caiba nos contratos atuais. |
| Medição adicional de integração | Pergunta de desempenho ou confiabilidade que os ensaios atuais não respondam. |
| Avaliação comportamental com LLM | Corpus, autorização e critérios de avaliação explícitos. |
| Distribuição autossuficiente em outra plataforma | Demanda comprovada e capacidade de manter e validar o runtime privado dessa plataforma. |
| Serviço compartilhado | Necessidade real de coordenação entre máquinas ou identidades. |

UI, marketplace, broker, banco remoto e autenticação distribuída não fazem
parte da primeira entrega. Cada nova funcionalidade deve chegar completa,
com seu caso de uso, documentação e evidência proporcional. Evite criar
camadas vazias para antecipá-la.
