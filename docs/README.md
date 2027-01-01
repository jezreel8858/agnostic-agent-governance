# Documentação

O AAG aplica governança a operações explícitas e registra a evidência que cada
integração consegue produzir. Esta documentação distingue implementação,
testes disponíveis e homologação operacional. Para a 0.5.0, confira a
[composição do perfil `standard`](how-to/releases.md) e confirme a versão
no canal aprovado antes de instalar.

| Preciso de… | Começar por |
|---|---|
| Começar pelo agente da IDE | [Inicializar o AAG](how-to/initialize-aag.md) e [validar em um chat novo](how-to/onboarding-pilot.md). |
| Um percurso completo executável | [Tutorial de alteração local](tutorials/local-change.md). |
| Coordenar projetos com um servidor MCP | [Tutorial de ecossistemas](tutorials/ecosystem.md). |
| Retomar um plano em outra sessão | [Colaboração por artefatos](tutorials/collaboration.md) e [pilotos em VS Code e IntelliJ](how-to/collaboration-pilots.md). |
| Instalar com uv, pipx, pip ou kit corporativo offline | [Instalação e caminhos](how-to/installation.md). |
| Avaliar o EXE Windows x64 fora do perfil `standard` | [Assistente gráfico](how-to/windows-installer.md) e [piloto corporativo](how-to/onboarding-pilot.md). |
| Qualificar um wheel de desenvolvimento | [AAG Lab opcional](how-to/lab.md), [ambiente Windows isolado](how-to/lab-windows.md) e [matriz de evidências](reference/lab-evidence.md). |
| Homologar o Copilot no IntelliJ IDEA ou no VS Code | [Roteiro de testes](how-to/copilot-homologation.md) e [resultados e limites da campanha #70](reference/homologation-0.5.0-copilot.md). |
| Verificar a instalação e preparar a IDE | [Prontidão operacional](how-to/operational-readiness.md). |
| Descobrir projetos e módulos da IDE | [Configurar uma janela](how-to/workspace-discovery.md). |
| Retomar o contexto após mudar de janela ou anexar projetos | [Observar as mudanças](how-to/workspace-discovery.md) e [validar no cliente](how-to/onboarding-pilot.md). |
| Coordenar demandas e worktrees | [Trabalho paralelo](how-to/parallel-work.md), [worktrees](how-to/worktrees.md) e [planos e integração](how-to/parallel-plans.md). |
| Retomar a entrega após compactação ou troca de modelo | [Continuidade](how-to/session-continuity.md) e [laboratório IntelliJ/Codex](how-to/evolution.md). |
| Usar memória e especificações revisadas | [Documentos revisados](how-to/reviewed-documents.md). |
| Conferir risco, testes e evidências | [Integridade dos testes](how-to/test-integrity.md). |
| Publicar uma versão oficial | [Guia de releases](how-to/releases.md), com autorização e verificação separadas. |
| Preparar uma integração de IDE/CLI | [Bundles de host](how-to/host-bundles.md). |
| Decidir o que pode avançar e o que precisa de reteste | [Estratégia de homologação e revalidação por impacto](explanation/homologation-strategy.md). |
| Avaliar uma skill da comunidade | [Acervo offline](tutorials/skill-library.md), [curadoria e retirada](how-to/skill-imports.md) e [pilotos](how-to/skill-pilots.md). |
| Exercitar uma tarefa em Codex ou IntelliJ | [Roteiro de pilotos](how-to/bounded-change-host-pilot.md), com [resultados e limites por ambiente](roadmap.md#evidências-da-040). |
| Consultar fontes pelo AAG | [Tutorial de consulta governada](tutorials/knowledge-consultation.md), com aprovação e conferência focal. |
| Configurar integrações ou recuperar uma consulta | [Configuração](reference/configuration.md), [fontes e proveniência](reference/knowledge-sources.md) e [operação, recuperação e piloto](how-to/governed-knowledge.md). |
| Consultar NotebookLM diretamente pelo host | [Uso consultivo direto](how-to/notebooklm-consultation.md), fora do percurso AAG. |
| Recuperar uma tentativa interrompida | [Recuperação](how-to/recovery.md). |
| Entender conclusão e revisão de tarefa | [Tarefas bounded-change](explanation/bounded-change.md). |
| Comandos e saídas exatos | [CLI](reference/cli.md), [configuração](reference/configuration.md) e [contratos](reference/contracts.md). |
| Entender garantias e limitações | [Confiança](explanation/trust-boundaries.md), [proporcionalidade](explanation/proportionality.md) e [hosts](reference/host-compatibility.md). |
| Entender organização e decisões | [Arquitetura](explanation/architecture.md), [mapa](architecture/repository-map.md) e [ADRs](architecture/decisions/README.md). |
| Saber o que foi entregue e o que falta comprovar | [Changelog](../CHANGELOG.md) e [estado e roadmap](roadmap.md). |

## Organização

Os [tutoriais](tutorials/README.md) ensinam por um exemplo completo. Os
[how-tos](how-to/README.md) resolvem objetivos operacionais. A
[referência](reference/README.md) descreve contratos e parâmetros. As
[explicações](explanation/README.md) apresentam decisões e limites.

O verificador local de links confere destinos de arquivos, não âncoras nem
disponibilidade de páginas externas. A documentação é revisada junto com
as mudanças de contrato.
