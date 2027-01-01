# Mapa do repositório

## Laboratório opcional

O [ADR 0019](decisions/0019-lab.md) separa as decisões em `domain/lab.py`, a rodada
MAI em `domain/lab_evidence.py`, a prova das leituras MCP em
`domain/lab_observation.py`, o confronto de respostas com fatos em
`domain/lab_semantics.py` e a validação do histórico em `domain/lab_history.py`
das campanhas em `application/lab.py`. A composição em `application/service.py`
seleciona os adaptadores de `adapters/lab/`. Os comandos, provas instaladas e
pilotos ficam em `interfaces/lab*.py`. Os recursos de `packs/lab/` são dados.
O [ADR 0020](decisions/0020-hybrid-evaluation.md) situa as rubricas e recibos
em `domain/lab_review.py`, o canal e a interface privada em
`adapters/lab/private.py` e `terminal.py` e o transporte opcional em
`adapters/lab/judge.py`. A calibração reúne exemplos do pack em
`packs/lab_calibration.py`, mede em `domain/lab_calibration.py` e coordena
a rotulagem e a comparação em `application/lab_calibration.py`.

Consulte a [rastreabilidade por feature](../reference/lab-evidence.md).
No [CI](../../.github/workflows/ci.yml), `scripts/ci_tests.py` mede o pytest e
particiona o Windows. `scripts/ci_metrics.py` confere os jobs da tentativa e
`scripts/ci.py` verifica as seleções e os wheels. Só então
[`scripts/lab_candidate.py`](../../scripts/lab_candidate.py) confere o hash
instalado e gera os metadados de homologação.
Consulte o [guia do CI](../how-to/ci.md) para diagnosticar uma falha.

## Critério de organização

O AAG é um monólito modular em um pacote Python. Altere o componente responsável pelo comportamento e preserve os contratos dos demais. A [decisão de composição](decisions/0007-modular-composition.md) explica as fronteiras.

| Caminho | Responsabilidade |
|---|---|
| `src/aag/domain/` | Regras puras, tipos e decisões de governança. Sem filesystem, rede, SDKs ou dependências de interfaces. |
| `src/aag/application/service.py` | Composição manual, fachada compatível e entradas locais de diagnóstico, inicialização e projeção. |
| `src/aag/application/operations.py` | Contexto de configuração, admissão, autorização, execução e recuperação de runs. |
| `src/aag/application/consultations.py` | Fronteiras `KnowledgeProvider` e `SourceCatalog`, vínculo da consulta, orçamento e evidências consultivas. |
| `src/aag/application/tasks.py` | Proposta, aprovação conjunta, coordenação dos filhos e coleta de evidências atuais. |
| `src/aag/application/plans.py` | Registro, observação e recuperação focal dos artefatos de colaboração. Regras puras em `domain/plans.py`. |
| `src/aag/application/project.py` | Leitura e inicialização do YAML local, validação e resolução de checks nomeados. |
| `src/aag/application/windows.py` e `parallel.py` | Admissão, seleção de janela, demanda, reserva e validação de destinos. |
| `src/aag/domain/discovery.py` e `src/aag/interfaces/discovery_cache.py` | Reconciliação determinística e cache por conexão, respectivamente. Ver [ADR 0017](decisions/0017-workspace-observation.md). |
| `src/aag/application/portability.py` | Transporte de planos, retomada e inspeção de integração. |
| `src/aag/domain/work.py`, `discovery.py` e `portability.py` | Transições, identidade do lote de descoberta, remapeamentos e riscos. |
| `src/aag/adapters/worktrees.py` e `discovery/` | Git local, descritor, arquivos de inventário, roots e cliente JetBrains opcional. |
| `src/aag/adapters/git_process.py` e `windows_git.py` | Prazo e limite do stdout de Git, grupo POSIX e Job Object privado no Windows. |
| `src/aag/adapters/storage/coordination.py` | Índice de coordenação do runtime, separado dos bancos v4. |
| `src/aag/interfaces/` | Interfaces de entrada CLI e MCP. Traduzem entradas e saídas sem duplicar regras. |
| `src/aag/adapters/hosts/` | Projeções e tradução de eventos por host. Compatibilidade declarada por operação e controle. |
| `src/aag/adapters/evidence/` | Observação de arquivos e manifestos locais. Catálogo opcional do sincronizador e verificação mecânica de referências. |
| `src/aag/adapters/knowledge/` | Configuração confiável e cliente MCP opcional do provider, com orçamento, checkpoints e resultados consultivos. |
| `src/aag/adapters/execution/` | Execução de referência e limites efetivamente aplicados às operações. |
| `src/aag/adapters/storage/` | Persistência SQLite e resolução centralizada dos caminhos locais. |
| `src/aag/application/skill_imports.py` | Contrato estrutural `SkillSource`, aquisição, curadoria, decisões e seleção da biblioteca. |
| `src/aag/domain/skill*.py` | Inventário, caminhos, validação do subconjunto textual, scanner e identidades. |
| `src/aag/adapters/skills/` | Aquisição GitHub e local, JSON do acervo offline em `seeds/`, objetos e índice local. |
| `src/aag/contracts/` | Contratos públicos JSON Schema versionados, incluídos no pacote distribuído. |
| `src/aag/packs/software-engineering/` | Workflows e skills canônicos do domínio de engenharia de software. |
| `docs/tutorials/` | Aprendizado guiado com exemplos executáveis do início ao fim. |
| `docs/how-to/` | Guias para objetivos concretos de instalação, operação, integração e recuperação. |
| `docs/reference/` | Referência exata de comandos, contratos, configuração e compatibilidade. |
| `docs/explanation/` | Explicações sobre decisões, limites, confiança e proporcionalidade. |
| `docs/architecture/decisions/` | Registros curtos de decisões arquiteturais, contexto, consequência e status. |
| `examples/` | Projetos pequenos, sem credenciais, que demonstram operações permitidas e negadas. |
| `benchmarks/` | Medições reproduzíveis do núcleo, separadas de avaliações comportamentais de modelos. |
| `benchmarks/copilot_usage.py` | Conferência offline de consumo em sessões explícitas do Copilot, com saída exclusivamente numérica por amostra. |
| `benchmarks/startup.py`, `startup_phases.py`, `schema_cost.py`, `context_matrix.py` e `mcp_agents.py` | Partida stdio, fases instrumentadas, comparação pareada de contratos, matriz de contexto e registros anônimos de avaliação. |
| `benchmarks/progressive_client.py` e `progressive.py` | Consumidor sintético e comparação de descoberta por conexão MCP stdio, sem dependência no runtime. |
| `scripts/` | Ferramentas de manutenção do repositório. Nenhuma lógica de runtime indispensável deve ficar aqui. |
| `scripts/release.py` e `scripts/publish.py` | Identidade, conferência e promoção em `.github/workflows/release.yml`. Política no [guia de release](../how-to/releases.md). |
| `scripts/build_offline_kit.py` e `scripts/install.py` | Preparação dos ZIPs e bootstrap autônomo. `scripts/distribution_check.py` e `install_check.py` exercitam artefatos fora do checkout. |
| `packaging/windows/` | Assistente Inno Setup, launcher estável e versões e digests do runtime privado. Decisão no [ADR 0016](decisions/0016-windows-installer.md). |
| `scripts/build_windows_installer.py` e `scripts/windows_runtime.py` | Preparação do instalador a partir do wheel candidato. `windows_installer_check.py` e `windows_runtime_check.py` exercitam a instalação e o isolamento. |
| `src/aag/adapters/standalone.py` e `standalone_files.py` | Ciclo da instalação privada, inventário, ativação, migração, recuperação e remoção por propriedade. |
| `src/aag/adapters/hosts/standalone.py` | Prepara perfis pessoais selecionados com as projeções e os recibos do onboarding antes da primeira janela. |
| `src/aag/contracts/distribution.py` | Identidade local e recurso de proveniência gerado no build oficial. |
| `src/aag/adapters/installation_files.py` e `adapters/storage/schema.py` | Inventário dos ambientes e estruturas SQLite compartilhadas com a inspeção de compatibilidade. |

O [percurso de operação local](../how-to/operational-readiness.md) parte de
`scripts/install.ps1` e `install.py`. O adaptador `adapters/installation.py`
prepara ambientes, valida candidatos e ativa versões. Em `adapters/storage/`,
`preflight.py` inspeciona recursos, `observability.py` mantém métricas opcionais
e `discovery.py` consulta referências de trabalho. `adapters/hosts/inspection.py`
compara projeções. `application/views.py` concentra resumos de consultas.
O inventário de ferramentas em `contracts/capabilities.py` serve ao transporte,
ao diagnóstico e à projeção. `interfaces/self_test.py` exercita a distribuição
com dados descartáveis. `benchmarks/experience.py` mede a operação offline.

## Direção das dependências

| Responsabilidade | Pontos de manutenção em `src/aag/` |
| --- | --- |
| Orientação e continuidade | `domain/guidance.py`, `domain/plans.py`, `application/plans.py`, `application/views.py` |
| Memória e especificações | `domain/documents.py`, `application/documents.py`, `adapters/storage/documents.py`, `interfaces/documents.py` |
| Risco e revisão estática | `domain/risk.py`, `adapters/evidence/review.py`, `adapters/evidence/python_tests.py` |
| Distribuição e auditoria | `domain/projections.py`, `domain/skill_audit.py`, `adapters/hosts/inventory.py`, `adapters/hosts/skill_audit.py`, `application/skill_imports.py` |

As provas entre processos e a instrumentação de leitura ficam em
[`benchmarks/`](../../benchmarks/README.md), fora da aplicação instalada.

Esta matriz descreve imports diretos. Cada linha inclui os módulos do próprio pacote quando aplicável. Uma seta no fluxo de execução pode representar uma chamada a um colaborador recebido pela composição.

| Origem | Dependências permitidas |
|---|---|
| `__main__` | CLI. |
| `interfaces` | Fachada em `application.service`, contratos, erros, modelos e limite da revisão de tarefa. O transporte MCP carrega seus extras sob demanda. |
| `application.service` | Aplicação, adaptadores, packs, contratos e domínio. É o ponto de escolha das implementações. |
| `application.ecosystem_plans` | Contratos e domínio. Recebe da composição a resolução de cada serviço local. |
| `application.project` | Domínio, YAML e acesso delimitado a arquivos em `adapters.evidence.filesystem`. |
| `application.tasks`, `application.consultations`, `application.plans` e novos coordenadores | Operações compartilhadas, domínio e contratos. Sem dependência da fachada ou de outro coordenador. |
| `application.operations` | Domínio e contratos. Recebe o efeito de consulta por protocolo estrutural. |
| `adapters` | Adaptadores, domínio, contratos e packs. `platformdirs` pertence à resolução de caminhos. O descritor usa YAML. Os clientes NotebookLM e JetBrains importam MCP e HTTPX sob demanda. |
| `packs` | Contratos e domínio. |
| `contracts` | Domínio e bibliotecas de validação de schemas locais. |
| `domain` | Domínio e biblioteca padrão para cálculo puro, sem I/O. |

Operações, tarefas e planos podem anotar `RunStore` sob `TYPE_CHECKING`. A composição fornece a instância real. Essa permissão de tipagem é específica e não se estende a SDKs ou à fachada.

[O teste de arquitetura](../../tests/unit/test_architecture.py) resolve imports estáticos locais, relativos e de pacotes, confere a matriz também nas anotações e procura ciclos de execução. A biblioteca padrão é permitida fora do domínio. A análise de imports não demonstra ausência de I/O dinâmico nem isolamento de processos.

## Módulos e delegação

Os [procedimentos de engenharia](../how-to/engineering.md) usam os recursos versionados de
`src/aag/packs/modules/`. A seleção de Jira é separada. Para acompanhar um pedido de
publicação, comece em `interfaces/work_items.py`, siga a composição em `application/service.py`
e confira a [decisão 0021](decisions/0021-work-item-operations.md).

| Caminho em `src/aag/` | Responsabilidade |
| --- | --- |
| `domain/work_items.py` | Porta, escopo e restrições dos itens. |
| `domain/evidence.py` | Origem, leitura e validade das evidências externas. |
| `application/work_items.py` | Prévia, comparação de revisões e efeito observado por Operations. |
| `adapters/jira/` | Configuração, MCP stdio, pesquisa delimitada, metadados e verificação. |

O [ADR 0018](decisions/0018-modular-capabilities.md) delimita as responsabilidades.

| Local | Responsabilidade |
|---|---|
| `src/aag/packs/modules.py` e `src/aag/packs/modules/` | Índices oficiais fixados e corpos JSON. |
| `src/aag/domain/modules.py` e `src/aag/domain/delegation.py` | Fechamento de dependências, substituição e correspondência de resultados. |
| `src/aag/application/modules.py` e `src/aag/application/delegation.py` | Prévia, publicação, consultas e retomada. |
| `src/aag/adapters/storage/modules.py` e `src/aag/adapters/hosts/agents.py` | Aquisição local e materialização de perfis. |
| `src/aag/interfaces/modules.py`, `cli.py` e `mcp.py` | Tradução dos comandos e leitura opcional. |
| `benchmarks/modules.py` e `benchmarks/delegation.py` | Catálogos, custos de contexto e ensaios separados de qualidade. |

## Fontes canônicas

O [onboarding](decisions/0015-onboarding.md) entra por `interfaces/onboarding.py`.
`application/service.py` fornece a `application/onboarding.py` a leitura de
ambiente de `adapters/onboarding.py`, o ciclo de janela e a seleção da biblioteca.
`adapters/hosts/onboarding.py`, `managed_instructions.py` e `mcp_config.py`
preparam bytes para um destino. `adapters/storage/paths.py` verifica os
destinos privados, `adapters/storage/preflight.py` inspeciona pré-requisitos
e `adapters/storage/onboarding.py` publica arquivos e registra a recuperação.
O pack deriva nomes
e orientação de seu manifesto. `scripts/build_skills.py` empacota os recursos
do wheel e `scripts/onboarding_check.py` exercita o consumidor instalado.

- Ecossistemas locais: `adapters/storage/ecosystems.py` lê o cadastro confiável. `Ecosystem` em `application/service.py` valida o destino e compõe o serviço sob demanda. Consulte o [ADR 0010](decisions/0010-multi-project-ecosystem.md).
- Contratos: `src/aag/contracts/`.
- Biblioteca opcional: [ADR 0011](decisions/0011-governed-skill-imports.md). O catálogo por runtime separa decisões do operador e recursos imutáveis. Apenas a seleção exata entra na projeção.
- Políticas e workflows: `src/aag/packs/`.
- Instruções por host: projeções dos packs e do manifesto do projeto.
- Estado operacional: SQLite no diretório local resolvido, nunca no código-fonte.

## Documentação

Tutoriais ensinam um percurso; how-tos resolvem objetivos; referência descreve interfaces; explicações discutem decisões e limites. ADRs registram decisões arquiteturais materiais.
