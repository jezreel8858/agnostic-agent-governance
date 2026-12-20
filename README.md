# Agnostic Agent Governance (AAG)

## Homologar uma instalação

**0.4.0 é uma candidata de desenvolvimento, ainda sem publicação oficial.**
Baixe o wheel testado pelo GitHub Actions depois de conferir a matriz completa.
Siga a [instalação isolada no Windows em CMD ou Git Bash](docs/how-to/lab-windows.md)
para preservar a instalação corporativa.

O [AAG Lab](docs/how-to/lab.md) exercita o wheel instalado com projetos Git
descartáveis. Instale o extra `lab` e rode `aag lab run --suite offline --format human`.
A saída prioriza exceções e a próxima ação. O [relatório de evidências](docs/reference/lab-evidence.md)
separa resultados do produto, de sessões de SDK e de pilotos nativos no IntelliJ IDEA e VS Code.
O uso de modelos exige autorização explícita de gasto.

## Comece pela IDE

Desde a versão 0.3.0, o agente pode preparar o
ambiente sem uma sequência de comandos manuais quando o host e as
permissões permitirem.

Na janela vinculada, pergunte quais projetos estão autorizados. O inventário
configurado não comprova quais estão abertos na IDE. Para consultar o projeto
aberto sem sinal confiável do editor, confirme a janela e o alias. Veja
[como selecionar o alvo](docs/how-to/workspace-discovery.md) e
[como conferir o piloto no IntelliJ](docs/how-to/intellij-read-pilot.md).

No **Windows x64**, o [instalador gráfico em desenvolvimento](docs/how-to/windows-installer.md)
inclui Python privado, AAG, MCP e todas as skills canônicas. Após o download,
a instalação por usuário funciona offline. Escolha a pasta e os clientes no
assistente e comece pelo passo 2. O EXE de teste sem assinatura exige um
ambiente autorizado. A publicação oficial continua pendente.

1. Disponibilize a [skill initialize-aag](docs/how-to/initialize-aag.md) verificada uma vez.
2. Abra o projeto principal na IDE.
3. Invoque `/skill:initialize-aag` se o cliente oferecer esse atalho ou peça ao agente para usar a skill `initialize-aag`.
4. Escolha **Todos** para revisar os adicionais exibidos de uma vez ou selecione individualmente. Confira a lista e as exceções. Autorize a aplicação e a admissão separadamente.
5. Reinicie o MCP se indicado e abra um chat novo para trabalhar.

Em `onboard verify --probe`, confira `mcp_check`, `evidence` e `readiness`.
O teste stdio local deixa a descoberta na IDE pendente. A consulta pode funcionar
com a edição em worktrees bloqueada. Se quiser editar, peça ajuda para
configurar [um diretório externo de worktrees](docs/how-to/initialize-aag.md#prontidão-para-trabalhar).
Em uma janela de ecossistema, a seleção fica limitada aos projetos registrados
e admitidos nessa janela. Mantenha as configurações pessoais e o runtime
fora de todos os repositórios.

Quem ainda usa **0.2.0** pode seguir a [instalação manual](docs/how-to/installation.md).
O [piloto de onboarding](docs/how-to/onboarding-pilot.md) separa o teste
local do transporte das evidências que exigem a IDE.

**Governança local e portátil para engenharia de software assistida por IA.**

Use a IDE, o agente e o modelo de sua escolha. O AAG complementa os recursos
do host com instruções portáveis, continuidade entre sessões e controles
determinísticos sobre as operações integradas. A mesma camada de aplicação
atende à CLI e ao MCP opcional.

O objetivo é reduzir retrabalho e dependência de uma conversa específica:
preservar decisões, autorizações e evidências; retomar o trabalho com
referências verificáveis; e coordenar demandas e projetos sem exigir uma
hierarquia própria de agentes. Os ganhos de custo e produtividade ainda
precisam ser medidos em pilotos reais.

Para instalações publicadas, confira a disponibilidade e a proveniência
nos [GitHub Releases](https://github.com/jezreel8858/agnostic-agent-governance/releases)
e na [página do pacote no PyPI](https://pypi.org/project/agnostic-agent-governance/).
A [documentação completa no GitHub](https://github.com/jezreel8858/agnostic-agent-governance/tree/main/docs)
e o [estado da entrega](docs/roadmap.md) distinguem implementação,
publicação e homologação operacional.

[Começar](#começar) · [Capacidades](#o-que-está-disponível-hoje) ·
[Documentação](docs/README.md) · [Arquitetura](docs/explanation/architecture.md) ·
[Hosts e limites](docs/reference/host-compatibility.md) ·
[Changelog](CHANGELOG.md) · [Contribuir](CONTRIBUTING.md)

## Começar

### Instalar uma vez e usar em vários projetos

Com Python 3.12 ou 3.13, uv e um índice aprovado **que já contenha o
pacote**, execute os comandos abaixo. Confirme primeiro a disponibilidade
da versão no índice aprovado; caso ainda não esteja disponível, utilize a
demonstração no checkout ou um wheel de desenvolvimento verificado.

~~~console
uv tool install "agnostic-agent-governance[mcp]"
aag setup --home D:/aag
aag --config D:/aag/config/config.toml doctor --mcp --probe
aag self-test --offline
~~~

Para a instalação mínima use `uv tool install agnostic-agent-governance`
e omita `--mcp`. `aag distribution` mostra a revisão declarada e a origem
local da instalação quando identificável. O [guia](docs/how-to/installation.md)
inclui pipx, pip em venv, índice corporativo e caminhos sem PATH global.

Para selecionar uma versão específica, use o pin `==0.3.0` após confirmar
que ela está disponível no índice autorizado. O AAG não exige Git para
instalar ou executar o núcleo; worktrees e operações que dependem de Git
exigem o executável Git local.

### Windows corporativo offline

O [guia do instalador](docs/how-to/windows-installer.md) descreve o novo
percurso sem terminal e sem Python prévio. Se a organização distribui o
kit ZIP, siga as instruções abaixo em uma pasta dedicada ao kit.

Obtenha o kit Windows x64 do seu Python e perfil. **Antes de executar**,
compare o SHA-256 do ZIP com o digest do canal aprovado independente seguindo
o [procedimento do kit](docs/how-to/installation.md#b-instalar-o-kit-corporativo-offline).
Com Python 3.12 e o kit MCP já verificado, use

~~~powershell
& 'D:/Python aprovado/python.exe' -I -B 'D:/Pacotes/aag-0.3.0-windows-x64-py312-mcp.zip' --home D:/aag
$aag = 'D:\aag\entry\Scripts\aag.exe'
$config = 'D:\aag\config\config.toml'
& $aag --version
& $aag setup --home D:\aag --check
& $aag --config $config doctor --mcp --probe
& $aag self-test --offline
~~~

Depois da [verificação local](docs/how-to/operational-readiness.md),
configure a [raiz da janela e os módulos](docs/how-to/workspace-discovery.md),
gere o [bundle do host](docs/how-to/host-bundles.md) e exercite a
[retomada em outra sessão](docs/how-to/session-continuity.md).
O cadastro estático de ecossistemas também permanece disponível.
Os pilotos nativos continuam pendentes.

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
Os pilotos nativos continuam pendentes; o perfil `aag-reviewer` é somente de
revisão, não o executor desse percurso.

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
