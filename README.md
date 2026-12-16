# Agnostic Agent Governance

**Uma camada leve, modular e agnóstica de orientação, colaboração e
governança para agentes de engenharia de software.**

Você escolhe a IDE, o agente e o modelo. O AAG complementa os recursos do
host com instruções portáveis e controles determinísticos sobre as operações
que passam pelo runtime. CLI e MCP usam as mesmas regras para decidir o que
pode ser feito, vincular a autorização ao pedido e registrar o resultado.

O objetivo é facilitar entregas de qualidade e operações confiáveis, com
decisões rastreáveis e software fácil de manter. A continuidade entre sessões
e modelos deve favorecer a produtividade e o uso eficiente de IA.

[Começar](#começar) · [Documentação](docs/README.md) ·
[Arquitetura](docs/explanation/architecture.md) ·
[Hosts e limites](docs/reference/host-compatibility.md) ·
[Contribuir](CONTRIBUTING.md)

## O que está disponível hoje

| Capacidade | Comportamento |
|---|---|
| Política determinística | Avalia efeito, capability, alvos, controles e autorização com razões estruturadas. |
| Autorização vinculada | O operador aprova o digest exato de um pedido preparado. |
| Tarefa bounded-change | Uma proposta imutável reúne alteração e checks, com aceite único do conjunto finito de operações. |
| Conclusão verificável | Manifestos vinculam os checks ao conteúdo; a validade atual é separada da conclusão histórica. |
| Executor local | Lê arquivos, aplica conteúdo com pré-condição e executa checks nomeados. |
| Estado recuperável | SQLite por workspace, revisão, idempotência e reconciliação explícita de efeitos incertos. |
| Runtime portátil | Paths resolvidos centralmente, defaults da plataforma e raiz configurável fora do consumidor. |
| Fontes canônicas | Contratos e pack empacotados, com projeções de host identificadas. |
| Colaboração entre sessões | Plano JSON exportável, progresso por tarefa e pareceres vinculados aos arquivos examinados. |
| Integração opcional | MCP stdio e bundles para Codex, Claude, Copilot CLI, VS Code e JetBrains. |
| Skills externas opcionais | Quarentena, curadoria textual e seleção por digest com aprovação e revogação locais. |
| Consulta governada | Pergunta, destino e fontes congelados, aprovação exata e provedor opcional. |
| Proveniência de código | Catálogo independente com revisões, cobertura e conferência focal de referências. |

A base não exige SDK de IA, credenciais de modelo, IDE ou Docker para executar
o percurso local. A matriz de CI verifica Linux, Windows e macOS com Python
3.12 e 3.13. A configuração dessa matriz não substitui a consulta do resultado
do commit que você pretende utilizar.

## Desenvolver em paralelo

Configure a [janela da IDE](docs/how-to/workspace-discovery.md) uma vez.
O AAG agrupa módulos internos e mantém repositórios separados. Uma demanda
pode atravessar sessões, projetos e modelos. Para editar, o operador prepara
uma worktree por demanda e repositório. O índice local coordena os escritores
cooperantes e cada checkout conserva suas evidências. A edição nativa da IDE
precisa de confirmação do destino.

- [Abrir, reservar e retomar uma demanda](docs/how-to/parallel-work.md)
- [Transportar planos e examinar riscos de integração](docs/how-to/parallel-plans.md)
- [Reproduzir o cenário offline](examples/parallel/README.md)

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
com `aag --config D:/aag/config.toml --ecosystem seguros mcp`.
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

## Começar

### Instalar uma vez e usar em vários projetos

Com Python 3.12 ou 3.13, uv e um índice aprovado **que já contenha o
pacote**, execute os comandos abaixo. A primeira publicação no PyPI ainda
precisa ser autorizada e verificada.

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

### Windows corporativo offline

Obtenha o kit Windows x64 do seu Python e perfil. **Antes de executar**,
compare o SHA-256 do ZIP com o digest do canal aprovado independente seguindo
o [procedimento do kit](docs/how-to/installation.md#b-instalar-o-kit-corporativo-offline).
Com Python 3.12 e o kit MCP já verificado, use

~~~powershell
& 'D:/Python aprovado/python.exe' -I -B 'D:/Pacotes/aag-0.2.0-windows-x64-py312-mcp.zip' --home D:/aag
$aag = 'D:\aag\entry\Scripts\aag.exe'
$config = 'D:\aag\config\config.toml'
& $aag --version
& $aag setup --home D:\aag --check
& $aag --config $config doctor --mcp --probe
& $aag self-test --offline
~~~

Depois da [verificação local](docs/how-to/operational-readiness.md), registre
as raízes no TOML, gere o bundle do IntelliJ e teste a
[retomada em outra sessão](docs/how-to/session-continuity.md).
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
