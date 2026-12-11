# Agnostic Agent Governance

**Governança local, verificável e independente de fornecedor para operações
de agentes de engenharia de software.**

O AAG conecta políticas, capacidades, autorização e evidências em um único
percurso. Um núcleo Python decide; a aplicação coordena tentativas; adapters
aplicam os efeitos que realmente suportam. CLI e MCP usam as mesmas regras.

[Começar](#começar) · [Documentação](docs/README.md) ·
[Arquitetura](docs/explanation/architecture.md) ·
[Hosts e limites](docs/reference/host-compatibility.md) ·
[Contribuir](CONTRIBUTING.md)

## O que a base oferece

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
| Integração opcional | MCP stdio e bundles para Codex, Claude, Copilot CLI e Copilot no JetBrains. |

A base não exige SDK de IA, credenciais de modelo, IDE ou Docker para executar
o percurso local. A matriz de CI verifica Linux, Windows e macOS com Python
3.12 e 3.13. A configuração dessa matriz não substitui a consulta do resultado
do commit que você pretende utilizar.

## Começar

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

O [benchmark inicial](benchmarks/README.md) mede sete casos sintéticos de
política pura, com amostras, latência e bytes JSON. Não mede comportamento
de LLM nem atribui uma nota global à arquitetura.

O [roadmap](docs/roadmap.md) distingue recursos implementados de evidências
operacionais ainda não obtidas. O [changelog](CHANGELOG.md) registra a
fundação. O repositório não publica pacotes automaticamente em PyPI.

Para apoiar investigações entre projetos, consulte o
[guia de uso consultivo do NotebookLM](docs/how-to/notebooklm-consultation.md).
Ele descreve a consulta direta pelo host e a conferência focal no código atual.
O adaptador governado do AAG está planejado; sua separação de responsabilidades
está registrada no
[ADR 0005](docs/architecture/decisions/0005-external-knowledge-consultation.md).
