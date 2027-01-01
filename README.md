# Agnostic Agent Governance (AAG)

O AAG ajuda equipes a planejar, implementar e revisar alterações com agentes
de software. Ele registra decisões, propostas e resultados localmente para
que você possa retomar o trabalho em outra conversa. A CLI e o servidor MCP
opcional usam os mesmos controles de escopo, aprovação e execução.

**AAG 0.5.0 · preparação para distribuição `standard`.** Antes de instalar,
confirme a versão e a procedência no canal aprovado pela sua organização.
Consulte também as [releases no GitHub](https://github.com/jezreel8858/agnostic-agent-governance/releases)
e o [pacote no PyPI](https://pypi.org/project/agnostic-agent-governance/).
A preparação desta versão não garante sua disponibilidade nesses canais.

[Começar](#começar) · [Capacidades](#o-que-está-disponível-hoje) ·
[Documentação completa](https://github.com/jezreel8858/agnostic-agent-governance/tree/main/docs) ·
[Arquitetura](docs/explanation/architecture.md) ·
[Hosts e limites](#hosts-e-compatibilidade) · [Changelog](CHANGELOG.md) ·
[Contribuir](CONTRIBUTING.md)

## Começar

Os guias de instalação abaixo correspondem à versão 0.5.0. Para outra
versão, consulte a documentação da tag instalada.

### Comece pela IDE

1. Obtenha `aag-initialize-skill-0.5.0.zip` no canal aprovado. Confira o
   SHA-256 por uma fonte independente e instale a pasta `initialize-aag`
   com suas referências conforme o [guia da skill][inicializar].
2. Abra a raiz do projeto e peça “Use a skill initialize-aag para configurar
   o AAG neste ambiente”. Se o cliente oferecer o atalho, use `/skill:initialize-aag`.
   A skill pode orientar a instalação antes da primeira conexão MCP.
3. Confira o executável, a janela, os projetos e os arquivos que serão
   alterados. Autorize a aplicação e a admissão dos projetos separadamente.
4. Reinicie o MCP se indicado. Em um chat novo, pergunte quais projetos estão
   autorizados. O inventário informa os projetos autorizados na janela.
   Confirmar quais estão abertos ou qual está em foco exige um sinal confiável
   da IDE. Sem esse sinal, confirme com o usuário [em qual projeto trabalhar][selecionar].

Se preferir preparar o executável manualmente, escolha uma das opções abaixo.
Mantenha a configuração pessoal, os dados do runtime e o
[diretório das worktrees](docs/how-to/initialize-aag.md#prontidão-para-trabalhar)
fora dos projetos. Para a versão 0.2.0, consulte a [instalação manual](docs/how-to/installation.md).

### Instalar uma vez e usar em vários projetos

Com Python 3.12 ou 3.13 e a versão disponível no índice autorizado, escolha
**um** dos comandos para instalar com MCP. Para pip, ative antes um ambiente
virtual dedicado. Para a CLI mínima, remova `[mcp]` e omita `--mcp` no diagnóstico.

~~~console
uv tool install "agnostic-agent-governance[mcp]==0.5.0"
pipx install "agnostic-agent-governance[mcp]==0.5.0"
python -m pip install "agnostic-agent-governance[mcp]==0.5.0"
~~~

Confira o executável selecionado e use uma pasta privada gravável.
O exemplo usa `D:/aag` no Windows. Adapte o caminho ao seu sistema.

~~~console
aag --version
aag distribution
aag setup --home D:/aag
aag --config D:/aag/config/config.toml doctor --mcp --probe
aag self-test --offline
~~~

O teste local de transporte deixa a descoberta na IDE para
[verificação no cliente][prontidao]. Instalar o
núcleo dispensa Git. Para trabalhar com worktrees, tenha Git no PATH.
O [guia de instalação por pip, pipx e uv][instalar] cobre índices internos,
caminhos sem PATH global, atualização e reversão.

### Windows corporativo offline

Obtenha o kit Windows x64 para seu CPython (`py312` ou `py313`) e perfil
(`minimal` ou `mcp`). **Antes de executar**, compare o SHA-256 do ZIP com
a referência independente conforme o [procedimento do kit][kit].
Com Python 3.12 e o kit MCP verificado, use PowerShell.

~~~powershell
& 'D:/Python aprovado/python.exe' -I -B 'D:/Pacotes/aag-0.5.0-windows-x64-py312-mcp.zip' --home D:/aag
$aag = 'D:\aag\entry\Scripts\aag.exe'
$config = 'D:\aag\config\config.toml'
& $aag --version
& $aag setup --home D:\aag --check
& $aag --config $config doctor --mcp --probe
& $aag self-test --offline
~~~

O [instalador gráfico](docs/how-to/windows-installer.md) fica fora do perfil
`standard`. O EXE de desenvolvimento sem assinatura é exclusivo para ensaio.

[inicializar]: https://github.com/jezreel8858/agnostic-agent-governance/blob/fc92990a169359e837522146fcd51466d333429b/docs/how-to/initialize-aag.md
[selecionar]: https://github.com/jezreel8858/agnostic-agent-governance/blob/fc92990a169359e837522146fcd51466d333429b/docs/how-to/workspace-discovery.md
[prontidao]: https://github.com/jezreel8858/agnostic-agent-governance/blob/fc92990a169359e837522146fcd51466d333429b/docs/how-to/operational-readiness.md
[instalar]: https://github.com/jezreel8858/agnostic-agent-governance/blob/fc92990a169359e837522146fcd51466d333429b/docs/how-to/installation.md#a-instalar-pelo-nome-com-conexão
[kit]: https://github.com/jezreel8858/agnostic-agent-governance/blob/fc92990a169359e837522146fcd51466d333429b/docs/how-to/installation.md#b-instalar-o-kit-corporativo-offline

### Do plano à revisão

Peça ao agente um plano com critérios de aceite. Ao implementar, associe a
demanda a uma [worktree reservada](docs/how-to/parallel-work.md) e conserve
as referências para [retomar em outro chat](docs/how-to/session-continuity.md).
Para uma tarefa delimitada, revise as operações e os testes propostos.
A execução governada exige aprovação humana da revisão exata. Na revisão
independente, confira o diff, os resultados e a validade atual das evidências.

### Demonstração no checkout

Use Python 3.12 ou posterior em um ambiente dedicado. Na raiz do checkout:

```console
python -m pip install .
aag --help
python examples/local-change/demo.py --workspace ../aag-demo-workspace --runtime-dir ../aag-demo-runtime
```

A demonstração cria um projeto descartável e prepara uma tarefa de correção
com seu check focal. Ela para antes da escrita e do teste, permitindo revisar
a proposta, os inputs e seu digest. O
[tutorial completo](docs/tutorials/local-change.md) continua com uma aprovação,
execução, conclusão e consulta da validade atual.

Para o transporte MCP, instale `python -m pip install ".[mcp]"`. Para máquinas
com restrições de escrita, escolha um diretório permitido usando
`--runtime-dir`; consulte [instalação e caminhos](docs/how-to/installation.md).
Não é necessário um script `.sh` para operar a CLI no Windows.

## O que está disponível hoje

| Capacidade | Benefício e comportamento |
|---|---|
| Governança determinística | Política compartilhada, avaliação de risco, autorização por digest e razões estruturadas. |
| Tarefa bounded-change | Proposta imutável, aprovação de operações delimitadas, escrita com pré-condição e checks nomeados. |
| Evidências e conclusão | Manifestos vinculam verificações aos inputs; histórico e validade atual são distintos. |
| Estado recuperável | SQLite por workspace, revisão, idempotência, locks e reconciliação sem replay automático de efeitos incertos. |
| Continuidade de engenharia | Planos portáteis, progresso, elegibilidade, handoff, documentos revisados e reaproveitamento de verificações válidas. |
| Vários projetos | Um runtime e MCP opcional, com seleção explícita e autorizações independentes por projeto. |
| Desenvolvimento paralelo | Demandas, worktrees Git, participantes, reservas por geração e análise consultiva de integração. |
| Descoberta de IDE | Comparação sob demanda entre a fonte da janela e os projetos autorizados, com módulos internos e admissão pelo operador. |
| [Módulos opcionais](docs/how-to/modules.md) | O perfil Essencial mantém o núcleo. Ative agentes, roteiros ou prompts por escopo e confira a origem das revisões. |
| Integrações e skills | Projeções para os hosts, pack canônico e importação de skills externas com curadoria por digest. |
| Conhecimento externo | Consulta governada a provedor opcional, fontes e revisões verificáveis, resposta consultiva e conferência focal de citações. |
| Experiência operacional | Doctor, self-test, comparação de bundles, auditoria de skills e métricas locais opcionais. |
| Distribuição | Wheel, instalação por nome, kits offline Windows x64, diagnóstico de origem, atualização e rollback gerenciados. |

A instalação mínima não exige SDK de IA, credenciais de modelo, IDE ou
Docker. A matriz de CI verifica Linux, Windows e macOS com Python 3.12 e
3.13; consulte os resultados da revisão efetivamente utilizada.

## Arquitetura em resumo

~~~mermaid
flowchart TD
    HOST["IDE ou agente: coordenação e escolha do modelo"] --> CLI["CLI aag"]
    HOST --> MCP["MCP stdio opcional"]
    OP["Operador: configuração e decisões autorizadas"] --> CLI
    CLI --> APP["Aplicação: casos de uso e composição"]
    MCP --> APP
    APP --> DOMAIN["Domínio puro: políticas, contratos e transições"]
    APP --> ADAPTERS["Adaptadores locais e integrações opcionais"]
    ADAPTERS --> STATE["Runtime externo: SQLite por workspace e coordenação"]
    ADAPTERS --> PROJECT["Projetos, worktrees e evidências"]
    ADAPTERS --> KNOW["Provedor e catálogo de conhecimento opcionais"]
~~~

O AAG é um monólito modular. O domínio permanece independente de
fornecedores, gerenciadores de pacotes e interfaces. O host coordena as
conversas; o operador conserva a autoridade sobre aprovações e admissões.
Consulte o [mapa do repositório](docs/architecture/repository-map.md) e os
[ADRs](docs/architecture/decisions/README.md).

## Hosts e compatibilidade

| Host | Integração disponível para avaliação |
|---|---|
| GitHub Copilot no IntelliJ IDEA | Bundle revisável, MCP opcional e descoberta JetBrains configurável. |
| GitHub Copilot no VS Code | Bundle revisável, MCP opcional e inventário/roots quando suportados. |
| GitHub Copilot CLI | Projeção de instruções e integração conforme a superfície do host. |
| Codex Desktop no Windows | Uso assistido no cenário da R8, com ressalvas. |
| Codex CLI | Projeção de instruções/skills e MCP opcional. |
| Claude Code | Projeção de instruções/skills e MCP opcional. |

Os mecanismos implementados e os testes de conformidade não equivalem à
homologação de uma sessão nativa. Confira a
[matriz de compatibilidade](docs/reference/host-compatibility.md) antes de
escolher a integração. O AAG não promete interceptar todas as ferramentas
nativas de edição ou execução do host.

O AAG publica as ferramentas do perfil autorizado. O host escolhe quando
mostrar cada contrato ao modelo. Consulte a [descoberta por host e as opções
de retorno ao catálogo completo](docs/reference/host-compatibility.md#descoberta-progressiva-por-host).

No Windows, a [campanha de homologação do Copilot](docs/reference/homologation-0.5.0-copilot.md)
verificou instruções, skills, especialistas e chamadas MCP no IntelliJ IDEA
e no VS Code. O relatório identifica as revisões testadas, inclusive correções
posteriores à 0.5.0. Para conferir sua instalação, siga o
[roteiro de testes nas IDEs](docs/how-to/copilot-homologation.md).

No [piloto do Codex Desktop](https://github.com/jezreel8858/agnostic-agent-governance/issues/49#issuecomment-8018230279),
14 de 15 etapas foram concluídas. A leitura direta cobriu quatro das cinco
skills anunciadas e a seleção automática ficou sem comprovação. O resultado
vale para o ambiente testado. Veja o [estado das demais provas](docs/roadmap.md).

## Homologar uma instalação

O [AAG Lab](docs/how-to/lab.md) é opcional. Para qualificar um wheel de
desenvolvimento do CI, confira a revisão testada e o SHA-256 e siga o
[roteiro isolado no Windows](docs/how-to/lab-windows.md). Em uma venv dedicada
com o extra `lab` e Git, use `aag lab doctor` e `aag lab run --suite offline --format human`.
O Lab usa projetos descartáveis. A [matriz de evidências](docs/reference/lab-evidence.md)
separa as provas offline e do simulador das sessões por SDK e do uso nativo.
Campanhas comerciais permanecem suspensas.

## Percursos de uso

Escolha o guia correspondente à sua necessidade:

| Objetivo | Guia |
|---|---|
| Retomar trabalho em outra sessão ou modelo | [Continuidade](docs/how-to/session-continuity.md) |
| Configurar um ecossistema multiprojeto | [Tutorial](docs/tutorials/ecosystem.md) |
| Trabalhar com demandas paralelas | [Trabalho paralelo](docs/how-to/parallel-work.md) |
| Descobrir projetos e módulos da IDE | [Configurar uma janela](docs/how-to/workspace-discovery.md) |
| Consultar NotebookLM com fontes verificáveis | [Consulta governada](docs/tutorials/knowledge-consultation.md) |
| Importar skills externas com curadoria | [Importação de skills](docs/how-to/skill-imports.md) |
| Diagnosticar instalação e integração | [Prontidão operacional](docs/how-to/operational-readiness.md) |

## Desenvolver em paralelo

Configure a [janela da IDE](docs/how-to/workspace-discovery.md) uma vez.
Em outro chat, peça “analise a integração entre A e D”. O agente pode
recuperar os contextos e as mudanças com `workspace_inventory(observe="auto")`.
Se abrir E, peça “inclua E na análise”. A skill `initialize-aag` orienta
a conferir a fonte e revisar a seleção antes de admitir um novo projeto.
Uma lista explícita continua restrita às pastas escolhidas. Quando faltar
evidência da janela ou do alvo, o agente pede uma seleção assistida.

O AAG agrupa módulos internos e mantém repositórios separados. Uma demanda
pode atravessar sessões, projetos e modelos. Para editar, o operador prepara
uma worktree por demanda e repositório. O índice local coordena os escritores
cooperantes e cada checkout conserva suas evidências. A edição nativa da IDE
precisa de confirmação do destino.

Peça “Implemente a correção do BUG-123 no projeto A, utilizando uma
worktree dedicada”. O agente pode verificar a base local do projeto antes
da preparação pelo operador. A [jornada até a revisão](docs/how-to/parallel-work.md#da-intenção-à-revisão)
inclui preimagens, aprovação local da proposta exata e retomada por evidências.

- [Abrir, reservar e retomar uma demanda](docs/how-to/parallel-work.md)
- [Transportar planos e examinar riscos de integração](docs/how-to/parallel-plans.md)
- [Reproduzir o cenário offline](examples/parallel/README.md)

## Escolher recursos opcionais

Para explicar um fluxo, investigar uma falha, refinar requisitos ou preparar um guia,
consulte os [procedimentos de engenharia e os dez especialistas](docs/how-to/engineering.md).
É possível ler só a orientação necessária, inclusive sem delegação.

Para consultar um ticket ou redigir um card, veja [como selecionar e usar Jira](docs/how-to/work-items.md).
A integração começa desativada. O operador separa a coleta da publicação na
[configuração privada](docs/how-to/jira-stdio.md). Cada envio depende de uma prévia
e de aprovação local específica.

Sem configuração, o perfil Essencial mantém as cinco skills. Peça a
`initialize-aag` apenas os roteiros, um revisor ou uma combinação de recursos.
Consulte o [guia de módulos e delegação](docs/how-to/modules.md) para ver
prévias, importar uma biblioteca privada e voltar ao Essencial.

## Trabalhar entre sessões

Para descobrir o próximo passo, use `aag next ID`. Para explicar um bloqueio,
use `aag explain ID --task-id TAREFA`. As duas consultas preservam o escopo
do projeto selecionado e distinguem progresso relatado de check verificado.
Antes de trocar de modelo ou sessão, gere uma [referência compacta](docs/how-to/session-continuity.md)
com `aag plan status ID --view handoff`. Revalide a referência ao retornar.

O [laboratório com IntelliJ e Codex](docs/how-to/evolution.md) reúne instalação
por Python, dois projetos e atualização de projeções com `host register`,
`host diff` e `skills audit`. Consulte os guias de
[memória e especificações revisadas](docs/how-to/reviewed-documents.md)
e de [integridade dos testes e risco](docs/how-to/test-integrity.md).

Peça ao modelo que investiga a mudança para registrar o plano. Na próxima
sessão, escolha quem vai implementar e peça para retomar o próximo item.
Quando for útil, outra sessão pode revisar a unidade entregue. O AAG confere
se os arquivos continuam iguais aos da implementação examinada. O host
cuida da escolha de modelos e da delegação.

Experimente o [tutorial de colaboração](docs/tutorials/collaboration.md)
sem credenciais ou agentes customizados. Para uma mudança simples, use
diretamente a skill pertinente. As instruções também funcionam sem servidor.

## Trabalhar em vários repositórios

Cadastre as raízes no TOML do operador e conecte a IDE a um único servidor
com `aag --config D:/aag/config/config.toml --ecosystem seguros mcp`.
Use `ecosystem_projects` para obter a referência de cada projeto. Um plano
compartilhado liga tarefas de repositórios distintos, mantendo aprovações,
checks e evidências em cada workspace. O [tutorial com dois serviços e um
frontend](docs/tutorials/ecosystem.md) mostra como retomar a mudança e
identificar uma revisão que perdeu a validade.

## Avaliar uma skill externa

O wheel inclui seis [candidatas para revisão](docs/tutorials/skill-library.md)
de Matt Pocock e Superpowers. Com o runtime fora dos projetos, execute
`aag skills import --source seed --all` para examiná-las offline.
O comando não aprova, instala nem ativa o conteúdo. O
[guia de curadoria](docs/how-to/skill-imports.md) mostra como importar de
um diretório ou commit público, comparar versões e retirar uma distribuição.

## Investigar com fontes externas

O [tutorial de consulta governada](docs/tutorials/knowledge-consultation.md)
mostra como selecionar projetos e revisões, preparar a pergunta, aprovar
seu digest, executar e conferir referências. O operador escolhe provedor
e catálogo de forma independente na [configuração](docs/reference/configuration.md)
fora do checkout consumidor. O AAG recusa combinações incompatíveis antes do
envio. O pedido do modelo não fornece destinos remotos arbitrários.

O exemplo usa NotebookLM com o extra `[mcp]` e um servidor instalado e
autenticado separadamente. O catálogo do exemplo lê os
[arquivos do notebooklm-codebase-sync](docs/reference/knowledge-sources.md).
Ambos os adaptadores são opcionais e substituíveis. Operações e tarefas
locais dispensam esses serviços, credenciais e artefatos.

A resposta é consultiva. `consultation verify` confere coordenadas propostas
de referências observadas, sem transformar essa correspondência em aprovação,
teste executado ou prova da hipótese. A validade atual distingue fontes e
arquivos citados do resultado histórico; não representa uma análise de todo
o HEAD. Consulte o [ADR 0008](docs/architecture/decisions/0008-governed-knowledge-runtime.md).

Os testes de protocolo e aplicação usam fixtures determinísticas. Pilotos com
conta real, Codex ou IntelliJ e economia de créditos permanecem
[pendentes de medição](docs/how-to/governed-knowledge.md). O
[uso direto do NotebookLM pelo host](docs/how-to/notebooklm-consultation.md)
continua sendo um percurso separado, fora da governança AAG.

## Como a operação progride

`evaluate` produz um diagnóstico. `prepare` registra o pedido. Uma leitura
permitida pode ficar pronta diretamente; escrita e execução de comandos
exigem autorização. `execute` revalida os vínculos, registra a tentativa em
curso e recolhe a evidência do efeito. Uma interrupção incerta exige
reconciliação, sem repetição automática.

```mermaid
flowchart TD
    REQUEST["Pedido explícito"] --> POLICY{"Decisão da política"}
    POLICY -->|Negado| DENIED["Razão estruturada"]
    POLICY -->|Leitura permitida| READY["Tentativa pronta"]
    POLICY -->|Aprovação exigida| REVIEW["Operador revisa pedido e digest"]
    REVIEW --> READY
    READY --> RUN["Executor integrado"]
    RUN -->|Resultado observado| FINAL["Estado e evidência"]
    RUN -->|Efeito incerto| RECOVER["Reconciliação"]
    RECOVER --> FINAL
```

O [mapa do repositório](docs/architecture/repository-map.md) mostra as
responsabilidades e as dependências. Os
[ADRs](docs/architecture/decisions/README.md) registram as decisões da fundação.

## Concluir uma tarefa delimitada

`task prepare` congela as operações e os inputs de uma revisão. `task approve`
autoriza somente esse conjunto. `task execute` aplica a alteração e executa
os checks elegíveis usando os mesmos casos de uso de operações. `task status`
retorna os runs, a conclusão histórica e `current_verification`.

O manifesto inclui os arquivos alterados, os inputs declarados dos checks e
a configuração do projeto. Uma edição posterior pode tornar a evidência atual
inválida sem apagar o que foi observado. Falhas e efeitos incertos não são
repetidos automaticamente; uma nova proposta exige a revisão seguinte.

Veja [como a tarefa é verificada](docs/explanation/bounded-change.md) e o
[roteiro de pilotos Codex/Copilot JetBrains](docs/how-to/bounded-change-host-pilot.md).
O perfil `aag-reviewer` serve apenas para revisão. A evidência do Codex
Desktop não se estende ao Copilot nem ao Codex CLI.

## Garantias e limites

Capacidade não é permissão. Uma projeção de instruções não demonstra que o
host impede ferramentas alternativas. Os controles do AAG se aplicam às
operações que passam pelos seus casos de uso e executores integrados.

A aprovação da CLI pressupõe um operador local confiável; não autentica uma
pessoa. Aprovação e resolução manual não são expostas pelo MCP. Um agente com
shell irrestrito e as mesmas permissões ainda pode contornar essa separação.
Comandos configurados herdam permissões do SO e não executam em um sandbox
criado pelo AAG.

A verificação de hash confirma conteúdo. Um teste executado confirma o
comportamento que ele cobre. Nenhum dos dois comprova, isoladamente,
qualidade semântica completa ou homologação de todos os hosts. Consulte o
[modelo de confiança](docs/explanation/trust-boundaries.md), a
[matriz de compatibilidade](docs/reference/host-compatibility.md) e
[SECURITY.md](SECURITY.md).

## Qualidade e evolução

Testes de domínio, contratos, integração e conformidade exercitam operações
permitidas e recusas. O Actions executa a suíte ampla, valida documentação e
instala o wheel fora do checkout. Na implementação local, use somente as
verificações focais relacionadas à mudança.

Os [benchmarks locais](benchmarks/README.md) medem política pura, bytes de
contexto e retomada entre processos. Os [pilotos de IDE](docs/how-to/collaboration-pilots.md)
avaliam separadamente descoberta, comportamento e consumo real e estão pendentes.

O [roadmap](docs/roadmap.md) distingue recursos implementados de evidências
operacionais ainda não obtidas. O [changelog](CHANGELOG.md) registra a
evolução. A [publicação](docs/how-to/releases.md) exige autorização separada.
