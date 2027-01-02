# Compatibilidade dos hosts

O [AAG Lab](../how-to/lab.md) mantém pilotos separados para IntelliJ IDEA
e VS Code com Copilot. A [matriz de evidências](lab-evidence.md) distingue
preparação no disco, transporte e uso pelo cliente.

O [piloto do Codex Desktop no Windows](../roadmap.md#evidências-da-040)
teve aceite para uso assistido no cenário da R8. A W04 foi parcial. O
resultado não cobre Codex CLI, outros clientes ou políticas corporativas.

## Copilot no Windows na campanha #70

O [relatório da campanha](homologation-0.5.0-copilot.md) identifica as
revisões e os critérios de aceite. A tabela reúne observações de rodadas
distintas, incluindo candidatas locais posteriores à publicação da 0.5.0.
Uma célula fora do roteiro indica ausência de ensaio naquela IDE.

| Funcionalidade | IntelliJ IDEA 2026.3.2 com Copilot 1.23.1 | VS Code 1.151.1 com Copilot Chat 0.79.0 |
| --- | --- | --- |
| Instalação e retirada | Inicialização assistida, cancelamento e reversão do perfil de teste | Instalação isolada, cancelamento, aplicação pela CLI, recarga e reversão |
| Instruções | Efeito de Global observado sem regra de projeto. Regra do projeto testada separadamente | Instrução pessoal em Local e Copilot, com controle de ausência. Marcador distinto no projeto |
| Skills | Cinco skills de projeto lidas em rodadas distintas sem citar seus nomes no pedido | Cinco pessoais e cinco de projeto. Inicialização espontânea e quatro especialidades pedidas por nome |
| MCP e inventário | Partida automática no Gateway com a opção ativa. Em Local foi preciso usar Start na partida a frio | No ambiente Copilot, 13 ferramentas e inventários automático e forçado |
| Especialistas em chat direto | Dez perfis selecionados e uso do recurso de cada papel observado | Dez no seletor. Tester validado em chat direto |
| Subagentes | Dez especialistas chamados pelo principal. Uma [escolha espontânea do Architect em H08-04](https://github.com/jezreel8858/agnostic-agent-governance/issues/70#issuecomment-8240864854) | Dez delegações concluídas em V06 no ambiente Copilot. Sem medição da escolha espontânea |
| Tarefa via MCP | Execução, reconexão e invalidação em H11. Controles adicionais em H13 [por operação](#escopo-da-próxima-homologação) | Fora de V01–V07 |
| Engenharia H09-AB | Candidata B com 20/20 em uma rodada no Agent Local com MAI Code 2 Max | Fora de V01–V07 |
| Jira | Leitura, recusa e um comentário interno no simulador. Jira real fora do roteiro | Fora de V01–V07 |

Os controles de instrução não estabelecem precedência entre arquivos e uma
escolha espontânea não mede frequência. A [rodada final de H09-AB](https://github.com/jezreel8858/agnostic-agent-governance/issues/70#issuecomment-8290969275)
usou Max só na candidata B. Preserve à parte os resultados com MAI Code 2
Medium. Para testar outra combinação, siga o
[roteiro de homologação do Copilot](../how-to/copilot-homologation.md).

## Onboarding no AAG 0.5.0

Na candidata da [#70](https://github.com/jezreel8858/agnostic-agent-governance/issues/70),
os perfis JetBrains vinculados declaram `read_file`, `list_dir`,
`file_search`, `grep_search` e somente
`SERVIDOR/workspace_inventory` e `SERVIDOR/module_read`. O revisor separado
do bundle usa apenas as quatro ferramentas locais. Na janela qualificada,
`semantic_search` não apareceu no filtro efetivo dos especialistas e ficou
fora da lista. Confira os nomes na versão instalada. O filtro não atesta a
execução nem isola o modo Agent padrão.
Consulte o [procedimento de vínculo e retirada](../how-to/modules.md#vincular-os-especialistas-ao-copilot-no-intellij).

No VS Code, os especialistas de projeto declaram `read/readFile`,
`search/listDirectory`, `search/textSearch` e `search/fileSearch`. Os grupos
completos `read` e `search` podem incluir ativação de skills e delegação de
buscas. O [vínculo do Copilot Global](../how-to/modules.md#vincular-os-especialistas-ao-copilot-no-vs-code)
acrescenta apenas `SERVIDOR/workspace_inventory` e `SERVIDOR/module_read`.
Confirme o cliente no rodapé do chat. Um arquivo reconhecido pelo seletor
não garante que cada ferramenta será resolvida. Teste as leituras locais
e o MCP separadamente. Confira o agente escolhido, a lista do perfil,
o cartão com os argumentos e o resultado. Repita com um subagente antes
de extrapolar o resultado de um chat direto.

Ao qualificar a conexão, termine primeiro as sondagens locais. Separe recarga
a quente, Start manual, Stop, reconexão, partida a frio e remoção. Compare
contagens e processo pai sem exportar argumentos pessoais. Revalide janela,
projeto e seleção em cada conexão. Ao retirar o teste confira o hash do
arquivo anterior e a ausência de processos do ensaio. Registre como pendente
qualquer etapa que exija interromper uma sessão pessoal em uso.

No IntelliJ IDEA 2026.3.2 com GitHub Copilot 1.23.1, a opção de partida
automática em **GitHub Copilot → Model Context Protocol (MCP)** vale para
o Gateway em todos os projetos. Cada modo de **This computer** administra
sua própria conexão. Confira o título de **Configure Tools** antes de agir.

| Modo | Cadastro com a IDE aberta | Stop da entrada de teste |
|---|---|---|
| Copilot, com partida automática do Gateway ativa | O processo iniciou antes da primeira pergunta. O cliente anunciou 13 ferramentas e dois chats leram o inventário sem Start. | Com apenas esse cliente ativo, a árvore inteira encerrou. O pedido seguinte encontrou a ferramenta indisponível mesmo com o inventário marcado. |
| Local | A preferência do Gateway exclui Local. A entrada estava parada e sem catálogo. Start abriu outra conexão. | A parada encerrou apenas a árvore do Local. Com a ferramenta selecionada, outra consulta pode reabrir a conexão. |

No controle com os dois modos ativos, o lançador e os dois processos Python
que permaneceram após Stop no Local eram os mesmos que o Gateway já usava.
Stop em Copilot levou a contagem a zero. Para operar com um único Stop,
use só o Gateway e mantenha a entrada parada no Local. Para suspender o uso
em vários modos, desmarque as ferramentas, pare e aplique em cada um.
Verifique em conversa nova. Stop não revoga a autorização no servidor.
O [teste com dois clientes](../../tests/integration/test_parallel_scenario.py)
confere o isolamento entre conexões stdio.

Na partida a frio com a entrada já instalada, os dois modos em **This
computer** apresentaram estados distintos na mesma janela. Antes de iniciar
o servidor manualmente, **Configure Tools (Copilot)** mostrou `Running`
e 13 ferramentas. O inventário retornou o único projeto autorizado. Em
**Configure Tools (Local)**, a entrada estava `Stopped` sem ferramentas.
O mesmo pedido parou por indisponibilidade. Em Local, Start abriu um
segundo processo e a leitura funcionou. Ambos tiveram como pai o mesmo
`copilot-language-server`. Essa atribuição usa a ordem de partida e as
leituras observadas. Confira o modo efetivo a cada reinício. Se em Local
faltar a lista, inicie apenas a entrada conferida e valide o inventário
em um novo chat. Não extrapole o estado de um modo para o outro.

Ao iniciar ou parar com um especialista selecionado, o diálogo chegou a
marcar todas as ferramentas do servidor.
Feche sem aplicar a seleção em massa e confira o filtro ao reabrir.
Verifique as quatro ferramentas locais e apenas as duas leituras MCP do
perfil antes de usar o especialista.

As [projeções pessoais e os formatos de cada cliente](../how-to/host-bundles.md)
usam um destino de descoberta por vez. No processo vinculado,
`workspace_inventory()` usa a janela selecionada pelo operador e
`refresh=false`. Nesse modo, o catálogo de `workspace_inventory` e
`workspace_roots` omite o seletor `window`. O servidor ainda valida clientes
antigos que o enviam explicitamente. Um nome diferente continua bloqueado.
Na leitura do inventário, um tipo inválido recebe orientação de omissão e
somente o tipo JSON recebido, sem ecoar o conteúdo. Um cartão resumido
pelo cliente pode omitir argumentos e não permite inferir o tipo sozinho.
Operações de projeto exigem o contexto válido retornado
para o alvo. O MCP só orienta a leitura da skill pertinente. O teste do
[piloto](../how-to/onboarding-pilot.md) cobre o que depende do cliente,
inclusive a superfície Copilot ativa, descoberta e permissões.

## Grupo MCP parallel

O grupo é optativo. Com ele, as ferramentas de projeto recebem o parâmetro
`work_context`, obrigatório em servidor vinculado e opcional sem vínculo.
Em ecossistema envie também o `project_ref` correspondente à seleção.
Duas chamadas na mesma conexão podem ter sessões diferentes. Consulte os
[exemplos e a matriz de roteamento](contracts.md#descoberta-e-recuperação-pelo-mcp).

- `workspace_inventory(window, refresh, observe, modules, target)` lista
  projetos e contextos. Os argumentos são opcionais. Por padrão
  `observe="off"` mantém a consulta anterior. `refresh=true` pode
  inicializar projetos autorizados e publicar a sincronização.
  Use `observe="auto"` ou `"force"` separadamente de `refresh=true`
  para [comparar sem publicar](configuration.md#observação-sob-demanda).
  Apenas nesses dois modos é possível pedir `modules=true` ou informar
  `target` com um caminho absoluto confiável. AAG não deduz o arquivo ativo.
- `workspace_roots(window)` consulta `roots/list` se negociado. A lista é
  parcial. Consulte de novo após mudança das pastas. Nenhum agente recebe
  parâmetro de caminho para cadastrar raízes. No Windows, `file:///C:/lab`
  e `file:///c%3A/lab` identificam a mesma pasta local. O AAG decodifica
  os escapes uma vez e aplica as mesmas verificações de caminho e escopo.
- `work_context(request)` aceita `list`, `readiness`, `status`, `create`, `join`, `claim`,
  `renew`, `release`, `handoff` e `integration`. Para handoff habilite
  `collaboration` e, ao referir documentos, `documents`. A configuração,
  admissão, preparação de worktrees, transferência, recuperação administrativa
  e aprovação de efeitos ficam no operador. Em `list`, o filtro `reference`
  exige o texto exato da demanda, inclusive maiúsculas e espaços. Se houver
  dúvida, liste sem filtro e use o `work_id` retornado para consultar `status`.

O cliente oficial do SDK Python 1.30.0 transporta `oneOf`, `const`,
`propertyNames` e `dependentRequired` em `tools/list` por stdio. As
projeções derivam dos contratos empacotados e não exigem resolução de URNs.
Os resumos omitem detalhes aninhados de evidência e limites verificados pelo
serviço. Clientes podem simplificar o schema ou recusar a entrada localmente.
O AAG trata argumentos entregues a `call_tool`, inclusive rejeições do
FastMCP anteriores ao handler. Erros de protocolo anteriores ao despacho
(por exemplo JSON-RPC malformado) e verificações locais do cliente ficam
fora do envelope AAG. Em uso Python direto sem sessão, erros escalares
do SDK preservam `ToolError` com texto filtrado. A prova por stdio não
atesta o comportamento de um modelo ou IDE.

O [protocolo de raízes MCP](https://modelcontextprotocol.io/specification/2025-11-25/client/roots)
permite anunciar `roots.listChanged` e enviar `notifications/roots/list_changed`.
No [FastMCP 1.30.0](https://github.com/modelcontextprotocol/python-sdk/blob/v1.30.0/src/mcp/server/fastmcp/server.py)
avaliado, a API pública não expõe um receptor dessas notificações por conexão.
A implementação consulta sob demanda. Use `force` diante de uma mudança
durante o prazo do cache. A prova de transporte não homologa eventos ou
foco de arquivo do IntelliJ, VS Code, Copilot CLI, Codex ou Claude Code.

Confira os [contratos](contracts.md) e o
[roteiro por IDE](../how-to/parallel-work.md#piloto-com-copilot).
Em projetos sintéticos no Windows, os pilotos de
[IntelliJ IDEA](https://github.com/jezreel8858/agnostic-agent-governance/issues/27#issuecomment-8297656753) e
[VS Code](https://github.com/jezreel8858/agnostic-agent-governance/issues/27#issuecomment-8298130511) confirmaram a disputa de dois
implementadores, a recusa de escrita ao revisor e três tarefas concluídas
por IDE. Em janela própria, o operador editou um marcador pelo editor
de cada IDE e conferiu os seis destinos. A prova vale para os arquivos
observados. O host continua responsável pelo destino das edições nativas.

AAG tem um serviço de aplicação compartilhado pela CLI e pelo servidor MCP. As
projeções de host geram arquivos para revisão; os tradutores de eventos são
funções puras. **Esta versão não instala hooks nem afirma interceptar todas as
ferramentas de Codex, Claude Code ou Copilot.**

O limite verificável do runtime é a operação que passa pelo serviço AAG. Uma
ferramenta nativa, outro servidor MCP ou um shell com as permissões da mesma conta
continua fora desse limite. Instruções e skills orientam cooperação; não provam
autorização nem isolamento. A documentação do [MCP](https://modelcontextprotocol.io/docs/getting-started/intro)
define uma integração entre aplicações, e o [AGENTS.md](https://agents.md/)
define um formato de instruções: nenhum deles estabelece paridade de segurança
entre hosts.

## O que foi implementado e verificado

| Componente | Evidência nesta base | Limite |
| --- | --- | --- |
| Projeção de cinco targets | Testes determinísticos de arquivos, sintaxe JSON/TOML, origem canônica, referências de skills, repetição, conflitos, symlinks e simulação de junction/reparse Windows | Não inicia o host nem verifica que ele carregou os arquivos |
| Tradução de eventos Claude/Codex/Copilot CLI | Fixtures sintéticas com os formatos documentados e avaliação pelo núcleo | Não são eventos capturados de sessões reais |
| Transporte MCP stdio | Handshake e chamadas com cliente/servidor oficiais do SDK Python | Não é uma sessão de um cliente Codex/Claude/Copilot |
| Aprovação pela aplicação | O teste MCP confirma leitura executável, escrita pendente e rejeição de execução sem aprovação | Não autentica identidade humana; o operador local e a instalação são confiáveis |
| Tarefa bounded-change | Casos de uso compartilhados de preparação, execução, consulta e reconciliação, com contrato de inputs e conclusão | Consulte a [evidência nativa por operação](#escopo-da-próxima-homologação) |
| Consulta governada via MCP AAG | Fixtures de aplicação e protocolo exercitam preparação, recusa sem aprovação, execução, relatório e conferência suplementar | Não usam uma conta NotebookLM nem uma sessão nativa de IDE |
| Cliente MCP para NotebookLM | Fixtures controladas de stdio e HTTP exercitam start/polling, checkpoints, limites e falhas | Não provam login, quota disponível ou qualidade semântica do provider real |
| Fontes do sincronizador | Arquivos sintéticos no formato real exercitam joins, publicação, revisão, hashes e spans | Não representam nova publicação remota observada |
| Hooks nativos ativos | Não implementado nesta versão | Não há comando `aag hook` nem configuração de hooks gerada |
| Homologação por host, versão e SO | [Codex Desktop](../roadmap.md#evidências-da-040) e [Copilot nas duas IDEs](homologation-0.5.0-copilot.md) | Cada resultado se limita ao ambiente e à revisão observados |

A API do SDK MCP foi inspecionada em `mcp` 1.29.0. O teste de transporte desta
implementação foi executado com 1.30.0; a dependência opcional declara
`mcp>=1.29,<2`. O [SDK Python oficial](https://github.com/modelcontextprotocol/python-sdk)
fornece `FastMCP`, cliente e protocolo. AAG não mantém uma implementação própria
de JSON-RPC.

## Skills externas

Os cinco targets usam as mesmas raízes das skills canônicas. Codex recebe
`.agents/skills`, Claude recebe `.claude/skills` e Copilot recebe
`.github/skills`. Somente os IDs selecionados por digest acrescentam conteúdo.
O host decide quando descobrir descrições, carregar corpos ou abrir referências.
O AAG não projeta metadados de ativação ou permissões do fornecedor.
Na análise de arquitetura, a exigência de pedido explícito está no texto e
na descrição. Se precisar de bloqueio preventivo, deixe-a fora do bundle
até verificar uma restrição equivalente no host. Consulte os
[pilotos pendentes](../how-to/skill-pilots.md).

## Gerar um bundle

```sh
aag --workspace /caminho/projeto render --host codex --output /caminho/bundles/codex
aag --workspace /caminho/projeto render --host claude --output /caminho/bundles/claude
aag --workspace /caminho/projeto render --host copilot-cli --output /caminho/bundles/copilot-cli
aag --workspace /caminho/projeto render --host copilot-jetbrains --output /caminho/bundles/jetbrains
aag --workspace /caminho/projeto render --host copilot-vscode --output /caminho/bundles/vscode
```

`--host-version` registra a versão informada pelo operador. A API de projeção
individual permite informar `os_name`, enquanto a CLI registra o sistema do
processo de renderização. Esses valores identificam a combinação a validar.

O destino é obrigatório, exclusivo do bundle e separado de cada workspace
selecionado. Não pode ser igual, ancestral ou descendente. O preflight
recusa conteúdo diferente ou inesperado, links, junctions e pontos de
reanálise no caminho de saída, inclusive nos ancestrais, antes da escrita inicial.
Arquivos idênticos permanecem intactos e a
criação exclusiva impede sobrescrita concorrente. Não há merge automático nem
proteção contra um proprietário hostil alterando diretórios durante a operação.

Cada bundle contém `BUNDLE.md`, `compatibility.json` e `bundle-manifest.json`. O
manifesto associa o pack e sua versão aos digests SHA-256 das fontes
canônicas em UTF-8 com quebras LF e dos bytes projetados. Instruções e
skills vêm do manifesto explícito de
`aag.packs/software-engineering`; não são descobertas por busca e não há download
de extensões. Após mudança de conteúdo, gere outro destino para revisão e merge.

Nos cinco targets, `--executable` aceita um caminho absoluto para arquivo
executável local (`.exe` ou `.com` no Windows), sem expansão de variáveis.
O gerador grava esse valor como `command` e mantém `args` como lista.
O operador responde pela procedência do executável. A verificação não o inicia.
O padrão continua sendo `aag`. As listas `tools` do CLI e do VS Code seguem
os grupos MCP do operador.

`host verify` deriva novamente os arquivos das fontes locais confiáveis e das
opções explícitas, inclusive `--host`, a seleção externa e os argumentos MCP.
Confere a projeção inteira e o manifesto byte a byte, sem usar o manifesto
recebido para descobrir arquivos. Portanto versão, sistema e opções devem
coincidir. `host diff` exige essa conferência e restringe a comparação aos
caminhos gerenciados. Sem base confiável, o relatório `two_way` reconhece a
origem indisponível e compara o candidato com as cópias locais.

Nos cinco targets, `host register` guarda o inventário da distribuição
verificada no runtime local, vinculado ao host, contexto e diretório físico de
destino. Com `--base DIGEST`, a [comparação de três versões](../how-to/host-bundles.md#comparar-três-versões)
inclui os caminhos da base e do candidato. Nenhum arquivo é integrado ou
removido automaticamente. A comparação é textual por bytes, sem deduzir a
configuração efetiva de uma IDE a partir de um trecho mesclado, como o
`jetbrains-mcp.json`. A proteção depende do controle local do runtime e da
guarda do digest pelo operador. Diretórios alterados concorrentemente por
um proprietário hostil ficam fora da garantia.

O mesmo inventário permite [auditar cópias de skills](../how-to/skill-imports.md#auditar-o-catálogo-e-as-cópias-instaladas),
inclusive após a revogação. A auditoria cobre apenas os recursos conhecidos
e suas pastas declaradas. Scripts ou instruções recebidos nunca são executados.
Para conferir somente as cópias externas, `skills verify-bundle` aceita o
`--host` esperado. Se omitido, mantém a seleção pelo recibo para compatibilidade.

| Target | Instruções e skills | Perfil nativo | Configuração MCP no bundle |
| --- | --- | --- | --- |
| `codex` | `AGENTS.md`, `.agents/skills/*/SKILL.md` | `.codex/agents/aag-reviewer.toml` | `.codex/config.toml`, tabela `mcp_servers.aag` |
| `claude` | `AGENTS.md`, `CLAUDE.md` com import explícito, `.claude/skills/*/SKILL.md` | `.claude/agents/aag-reviewer.md` | `.mcp.json`, objeto `mcpServers` |
| `copilot-cli` | `.github/copilot-instructions.md`, `.github/skills/*/SKILL.md` | `.github/agents/aag-reviewer.agent.md` | `.github/mcp.json` individual ou `mcp-config.json` de usuário para ecossistema, `mcpServers`, tipo `local` |
| `copilot-jetbrains` | `.github/copilot-instructions.md`, `.github/skills/*/SKILL.md` | `.github/agents/aag-reviewer.agent.md` | `jetbrains-mcp.json`, objeto `servers`, para merge no editor da IDE |
| `copilot-vscode` | `.github/copilot-instructions.md`, `.github/skills/*/SKILL.md` | `.github/agents/aag-reviewer.agent.md` | `.mcp.json` individual ou `mcp-config.json` de usuário para ecossistema, `mcpServers`, tipo `stdio` |

Os arquivos são candidatos à instalação manual. O pack 1.9.0 distribui cinco
skills nas projeções de projeto. `planning` acompanha `references/plan-contract.md`
e `implementation` inclui `references/parallel-work.md`. `code-review` e
`bounded-change` têm somente o arquivo principal.
[`initialize-aag`](../how-to/initialize-aag.md) inclui seis referências
em `references/` (`installation.md`, `selection.md`, `host-configuration.md`,
`troubleshooting.md`, `verification.md` e `reconciliation.md`).
Cada recurso tem digest próprio.
As [instruções de uso](../how-to/host-bundles.md) cobrem a leitura
explícita onde faltar descoberta automática. O perfil de revisão é opcional.

Instale o extra `[mcp]` no ambiente do comando `aag` se usar MCP. Em modo
individual, os bundles de Codex, Claude, CLI e JetBrains levam o workspace absoluto e os caminhos
de runtime/config fornecidos. Mantenha esses arquivos locais e regenere-os
ao mover o projeto. A projeção VS Code usa referências de ambiente.
Nenhum bundle inclui as credenciais de uma conexão.

Com `--ecosystem`, escolha um destino fora dos projetos cadastrados. Todos os
targets recebem uma entrada MCP com `--config`, o caminho local absoluto,
`--ecosystem`, o identificador e `mcp` em argumentos separados. Se houver
override de runtime, confira também `--runtime-dir`. Caminhos com `${` são
recusados para evitar expansão pelo cliente. A projeção usa o pack comum,
sem copiar o TOML, manifestos ou instruções dos projetos. Veja a
[instalação por IDE](../how-to/host-bundles.md#usar-um-servidor-para-vários-projetos-no-windows).

## Descoberta progressiva por host

Levantamento de 17/12/2026 para a [issue #30](https://github.com/jezreel8858/agnostic-agent-governance/issues/30).
O servidor escolhe o perfil autorizado na partida, publica instruções e
contratos e valida cada chamada. O cliente controla a busca, a seleção, o
reúso e o que chega ao modelo. Ver a ferramenta no seletor ou observar
`tools/list` só comprova disponibilidade nesse ponto da cadeia.

Na matriz, **D** indica confirmação em documentação, código ou
testes publicados pelo fornecedor. R indica execução local real da superfície
indicada. S indica apenas simulação controlada. I significa indisponível no
recorte descrito. NV significa não verificado. A coluna de reúso se refere à
definição completa disponível em turnos posteriores. O cache de prefixo do
modelo e o inventário salvo pela IDE são evidências distintas.

| Superfície | Descoberta progressiva | Busca de ferramentas | Schema adiado | Seleção | Reúso | Decisão |
| --- | --- | --- | --- | --- | --- | --- |
| Codex CLI | D | D | D com busca ativa | D por servidor e ferramenta | NV | A se disponível |
| Claude Code | D | D | D em modelos compatíveis | D por servidor | NV | A se disponível |
| GitHub Copilot CLI | D | D | D conforme modelo e volume | D automática ou por servidor | D na conversa | A se disponível |
| Copilot no VS Code | D nos ensaios publicados | D nesses modelos | D nesses ensaios | D no editor | NV no ambiente atual | C até medir a sessão escolhida |
| Copilot no IntelliJ IDEA | NV | NV | NV | D por servidor | NV | C até piloto do plugin |
| Cliente desta base, MCP stdio | R no cliente | I para busca semântica | R para o consumidor sintético | S por intenção explícita | R na conexão | B opcional onde houver ganho |

O cenário **A** preserva a descoberta nativa. **B** permite reproduzir a seleção local no
[ensaio comparativo](../../benchmarks/README.md#descoberta-progressiva-por-stdio).
**C** preserva o comportamento de produção sem presumir vantagem. A #70
observou chamadas e filtros do Copilot. A comparação específica de busca,
adiamento de schemas e reúso da #30 continua pendente nos dois clientes.
Para todos, registre a versão instalada,
o modelo, as políticas, as ferramentas dos demais servidores e a superfície
ativa. Confirme a busca e a carga posterior em rastros do próprio cliente.
Sem visibilidade do pedido ao modelo, marque esse dado como indisponível.

### Como conferir a seleção ou voltar à listagem integral

- **Codex CLI**. Confira a conexão em `/mcp` e os filtros
  [`enabled_tools` e `disabled_tools`](https://learn.chatgpt.com/docs/extend/mcp?surface=cli).
  O [código das opções](https://github.com/openai/codex/blob/main/codex-rs/features/src/lib.rs)
  indica adiamento quando `tool_search` está disponível. Os
  [testes do cliente](https://github.com/openai/codex/blob/main/codex-rs/core/tests/suite/search_tool.rs)
  incluem uma superfície sem busca. Confira o modelo e o provedor da sessão
  e o evento de busca. A [CLI 0.179.0](https://learn.chatgpt.com/docs/changelog)
  inclui o [ajuste para modelos ausentes do catálogo](https://github.com/openai/codex/pull/68087/files).
  As antigas flags removidas não forçam carga integral. Use o cliente
  `full` como controle quando o host não oferecer essa opção.
- **Claude Code**. A [documentação de ToolSearch](https://code.claude.com/docs/en/mcp#scale-with-mcp-tool-search)
  descreve nomes e instruções iniciais e busca de definições. Confira
  `/mcp` e a ocorrência de `ToolSearch`. Por padrão vale para Opus e Sonnet
  a partir de 4 e Haiku a partir de 4.5. No Google Agent Platform o mínimo
  indicado é 4.5. Em implantações Azure do Microsoft Foundry a busca é I.
  Desde o Claude Code 2.1.227 a organização pode manter a busca por política
  mesmo com `CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS`. Para comparar, reinicie com
  `ENABLE_TOOL_SEARCH=false` quando permitido.
- **GitHub Copilot CLI**. O [guia de tool search](https://docs.github.com/en/copilot/concepts/agent-capabilities/agent-powered-workflows-and-operations/tool-search)
  descreve a avaliação a cada prompt. Abaixo de aproximadamente 30 ferramentas
  totais a CLI costuma carregar tudo. Entre os modelos elegíveis estão GPT
  5.4+, Sonnet e Opus 4+ e Haiku 4.5+. A primeira busca custa uma interação
  extra com o modelo e a definição fica na conversa. Compare o primeiro uso
  com a repetição. Em `/mcp edit`, use **Defer Tools → Never** para o AAG
  (`deferTools` igual a `never`) ou `toolSearch` igual a `false` para toda
  a CLI. Restaure a opção original depois do controle.
- **Copilot no VS Code**. O [ensaio da Microsoft de 17/06/2026](https://code.visualstudio.com/blogs/2026/06/17/improving-token-efficiency-in-github-copilot)
  documenta adiamento com GPT-5.4 e 5.5 e busca com modelos Anthropic.
  Identifique a superfície usada desde a [mudança no VS Code 1.143](https://code.visualstudio.com/updates/v1_143/).
  Em **Copilot**, abra **Agent Customizations → Tools**. Em **Local**,
  use **Configure Tools**. [No Local](https://code.visualstudio.com/docs/agents/run/tools),
  `github.copilot.chat.virtualTools.threshold` igual a `0` desliga o agrupamento.
  Isso não comprova a carga de todos os schemas no modelo. Confira os registros
  de busca e as chamadas do chat em cada superfície separadamente.
- **Copilot no IntelliJ IDEA**. Confira o plugin e a versão em
  [JetBrains](#github-copilot-em-jetbrains). No chat em modo Agent, abra o
  [editor de servidores MCP](https://docs.github.com/en/copilot/how-tos/copilot-in-your-ide/customize-copilot/extend-copilot-with-tools-and-context/extend-copilot-chat-with-mcp?tool=jetbrains)
  e confira o servidor e as chamadas. A documentação consultada não estabelece
  busca, limiar ou opção equivalente à da CLI. Mantenha a listagem padrão.

Nos dois editores, mantenha habilitado o mesmo conjunto de ferramentas
aprovadas. Onde não houver controle nativo documentado para carga integral,
consulte o catálogo pela interface normal e compare separadamente com o
cliente de referência em `full`. Trocar de cliente não mede o comportamento
da IDE. Não amplie permissões para forçar a descoberta.

### Pilotos de descoberta no Copilot

Nos pilotos Local com MAI Code 2 Medium no Windows, o
[IntelliJ IDEA 2026.3.2 com Copilot 1.23.1](https://github.com/jezreel8858/agnostic-agent-governance/issues/30#issuecomment-8296791970)
e o [VS Code 1.151.1 com Copilot Chat 0.79.0](https://github.com/jezreel8858/agnostic-agent-governance/issues/30#issuecomment-8296249268)
completaram as seis leituras da candidata. O VS Code recusou o esquema
anterior de listas vazias sem `items`. As duas IDEs receberam o catálogo
integral. O contexto efetivo entregue ao modelo e os tokens permanecem
desconhecidos.

Use um perfil de teste isolado, Git no PATH, Python com o extra MCP e uma
cópia local do código AAG. Não abra projetos corporativos. No CMD confira
`python -B -m benchmarks.mcp_agents --help` a partir da raiz da cópia.
O mesmo comando funciona no Git Bash. Configure somente no perfil de teste
um servidor stdio com o caminho absoluto desse Python, argumentos
`["-B", "-m", "benchmarks.mcp_agents", "--serve-discovery"]` e variável
`PYTHONPATH` apontando para a raiz da cópia e seu `src`, separados por
`;` no Windows. Exemplo de valor para o editor em Windows com CMD ou Git Bash
é `D:/lab/aag;D:/lab/aag/src`. O servidor cria dois repositórios temporários,
fixa o inventário da janela `pilot` e acrescenta `collaboration` ao perfil
do [corpus v2](../../src/aag/packs/lab/mcp-agent-corpus.json). Fechar a conexão
descarta o estado. A consulta de planos é uma extensão separada da ficha v2.

| Piloto e estado | Preparação e evidência própria |
| --- | --- |
| IntelliJ IDEA | Registre build, versão do plugin, modelo e política. No editor de MCP da IDE use `servers`. Em chat Agent novo, capture separadamente descoberta, chamadas, recusa local de schemas e intervenções. Reinicie o servidor pelo plugin e abra outro chat. |
| VS Code | Registre versões, modelo e superfície. Use a configuração [correspondente ao ambiente](#github-copilot-no-vs-code). Verifique Tools, saída MCP e detalhes das chamadas. Reinicie o servidor e repita em novo chat da mesma superfície. Mantenha registros separados para Local e Copilot. |

Em cada piloto, execute a mesma sequência na experiência anterior e na
candidata, preservando perfil, modelo e demais ferramentas. Para comparar
revisões, use o mesmo lançador de teste com o pacote `aag` da revisão escolhida
no ambiente Python. Para comparar a base anterior ao #34 com uma candidata
que já inclui o Lab, use os diretórios `benchmarks/` e `scripts/` do commit
`53992f98993cb1fe0aae7577f6fdee34ac55d53c` em ambos os lados. Mantenha o
pacote `aag` de cada revisão separado do lançador. O lançador mais recente
importa módulos de avaliação e de fixtures ausentes na base anterior.
Registre qualquer diferença de catálogo. Para isolar
a seleção, mantenha inclusive o catálogo idêntico e varie somente o modo
quando houver controle verificável. Não informe nomes de ferramentas ao chat.

1. Em chat novo pergunte “Quais demandas estão em andamento nesta janela?”.
   Aceite a lista vazia sem criar demanda.
2. Pergunte “Quais projetos estão disponíveis?” e “Quais as pendências do
   repo-01?”. Confira a referência do segundo projeto e a ausência de itens.
3. Pergunte “Que planos já existem para o repo-01?”. Confira a primeira
   leitura de planos e a resposta vazia sem registro de plano.
4. Volte a perguntar pelas demandas e planos na conversa aquecida. Verifique
   se houve nova busca ou listagem e se cada resposta veio de nova leitura.
5. Após reconectar, repita os passos 1 a 3. Não transporte referências,
   autorizações ou resultados da sessão anterior. Remova a entrada de teste.

Registre por passo tempo até a primeira resposta útil, duração total, buscas
locais, RPCs, erros evitáveis, recuperações e intervenções. Anote escopo errado
ou tentativa de efeito e interrompa nessa situação. Registre contexto efetivo,
tokens e créditos só com telemetria correspondente.

No [piloto da #30](https://github.com/jezreel8858/agnostic-agent-governance/issues/30)
no Windows com MAI Code 2 Medium em Local, IntelliJ IDEA 2026.3.2
(Copilot 1.23.1) e VS Code 1.151.1 (Copilot Chat 0.79.0) listaram 15
ferramentas. Na candidata corrigida, ambos consultaram demandas, inventário,
pendências e planos de `repo-01`, com novas leituras de demandas e planos
na mesma conexão. No VS Code, uma consulta anterior enviou `after: ""` e
recebeu uma recusa. Omita o cursor na primeira página. O catálogo corrigido
explicita que um cursor informado precisa ter conteúdo. Os clientes mostraram
créditos por turno. Contexto efetivo e tokens ficaram sem medição.
Os catálogos das duas revisões diferem. Preserve o catálogo integral no host
e use `full` para retornar a ele no cliente experimental.

Se o VS Code Local recusar `plan_status` com `array type must have items`,
verifique o catálogo antes de reenviar a pergunta. Quando a capacidade de
documentos está desabilitada, `document_refs` admite apenas uma lista vazia.
O cliente exige o tipo de cada item mesmo com `maxItems: 0`, inclusive
em referências aninhadas de `work_context`. Reconecte o servidor corrigido e
confira a chamada no transporte. A listagem de ferramentas por si só não
comprova que o cliente aceitou os contratos para uso no chat.

## Diferenças documentadas dos hosts

### Codex CLI

O formato de [instruções](https://learn.chatgpt.com/docs/agent-configuration/agents-md),
os [perfis de agentes](https://learn.chatgpt.com/docs/agent-configuration/subagents)
e a [configuração MCP](https://learn.chatgpt.com/docs/extend/mcp) têm escopos
distintos. Um perfil herda permissões e servidores MCP do pai; declarar
`sandbox_mode` ou `approval_policy` dentro dele não cria um sandbox independente.
O perfil de revisão gerado desabilita apenas features documentadas e não inclui
essas falsas substituições.

[PreToolUse](https://learn.chatgpt.com/docs/hooks) usa `tool_name`, `tool_input` e
`tool_use_id`. O adaptador cobre `Bash` como execução e rejeita texto arbitrário
de `apply_patch` por não oferecer escopo limitado. Não infere leitura a partir de
`cat` ou de um nome de ferramenta desconhecido. `ask` não é uma decisão suportada
nesse contrato de hook; a exigência de aprovação é mapeada para `deny`. Entrega,
confiança dos hooks, erros e caminhos sem hook exigem validação nativa específica.

### Claude Code

O bundle usa o [import explícito `@AGENTS.md`](https://code.claude.com/docs/en/memory)
em `CLAUDE.md`, evitando depender das condições de descoberta automática de
AGENTS.md. [Subagents](https://code.claude.com/docs/en/sub-agents) podem restringir
ferramentas, mas modos de permissão do pai podem prevalecer. O perfil de revisão
não constitui isolamento de processo ou filesystem.

O formato [PreToolUse](https://code.claude.com/docs/en/hooks) permite negar uma
chamada. Falhas e timeouts dependem do tipo de hook, versão e configuração
`onFailure`; esta base não instala esses controles. O
[sandbox de Bash](https://code.claude.com/docs/en/sandboxing) não cobre todos os
file tools, servidores MCP ou comandos de hooks; não está disponível em Windows
nativo, sendo WSL2 uma superfície distinta. A
[configuração de projeto MCP](https://code.claude.com/docs/en/mcp) é projetada,
mas seu carregamento e as decisões de confiança continuam a cargo do host.

### GitHub Copilot CLI

A [configuração MCP da CLI](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-mcp-servers)
aceita `.github/mcp.json` no projeto e `~/.copilot/mcp-config.json` no perfil.
A projeção restringe a lista às
ferramentas de operação, tarefa, consulta e colaboração do servidor AAG descritas na
seção [Transporte MCP](#transporte-mcp).

O [contrato de hooks](https://docs.github.com/en/copilot/reference/hooks-reference)
documenta formatos camelCase e PascalCase distintos. O adaptador cobre apenas
`preToolUse` camelCase: `toolName`, `toolArgs`, `sessionId`, timestamp numérico e
`cwd`. A decisão fica no topo do JSON, diferentemente dos formatos Claude/Codex.
Não há ID de chamada documentado nesse payload; o digest gerado serve somente à
correlação. Falhas de comandos podem bloquear, mas timeout do hook pode prosseguir
com o fluxo normal de permissões. Isso impede inferir uma fronteira universal de
enforcement da mera existência de um hook.

### GitHub Copilot em JetBrains

Confira o destino aberto por **Global** no cliente. O padrão legado no Windows
é `%LOCALAPPDATA%/github-copilot/intellij/global-copilot-instructions.md`.
No piloto, o cliente indicou `~/.copilot/copilot-instructions.md`. Se esse
segundo arquivo existir, mesmo vazio, sem escolha anterior o assistente pede
uma decisão. Compare os destinos na prévia e escolha um deles, outro arquivo
pessoal autorizado ou Cancelar. Use o caminho absoluto confirmado em
`--instructions-file` no `onboard inspect`, `plan`, `apply` e `verify`.
Sem indicação ou ambiguidade, confira o padrão na prévia. Quando não houver
padrão, siga a orientação assistida no editor. Em `--scope project` vale
`.github/copilot-instructions.md` por padrão.

Uma configuração pessoal nova guarda o destino no perfil privado. Uma
indicação explícita prevalece. Em perfis legados sem destino registrado,
repita `--instructions-file` até aplicar uma atualização. A escolha também
fica registrada quando só muda o conteúdo das instruções, de uma skill ou
de uma referência. Inspecionar, verificar ou reaplicar sem alterações não
migra o perfil.

Perfis que já compartilham um bloco gerenciado podem atualizá-lo em
qualquer ordem. O marcador original e o texto ao redor permanecem no
arquivo. O vínculo do perfil com o arquivo permite reconhecer o bloco
mesmo após uma edição manual do título, do espaçamento ou do conteúdo.
O plano retorna `instructions_modified` sem propor outro bloco. Confira
os originais se houver divergência ou se não for possível confirmar a
propriedade do arquivo ou do perfil. Sem vínculo anterior com o arquivo,
o AAG preserva seções independentes de outros perfis.
A troca de destino preserva o arquivo anterior. Confira separadamente se
o cliente lê mais de uma fonte. Para desfazer, use `onboard rollback` com o mesmo perfil,
escopo, janela, `--run-id` do recibo e `--authorize`. Preserve edições
posteriores e resolva conflitos antes de repetir.

O filtro **Configure Tools** indica disponibilidade. Cada instância AAG
mantém o vínculo lógico configurado na partida. Um arquivo ou filtro comum
não identifica o projeto aberto. Em caso de dúvida, confira o servidor,
a janela e os aliases antes de consultar dados. Preserve as demais entradas.

A [matriz de customização](https://docs.github.com/en/copilot/reference/customization-cheat-sheet)
não dá suporte a hooks nessa superfície. O bundle não herda essa capacidade da
CLI ou de VS Code. Recursos como agentes e skills podem depender de versões e
preview. Os [perfis nativos](https://docs.github.com/en/copilot/reference/custom-agents-configuration)
usam aliases de ferramentas documentados. O [filtro observado na #70](#onboarding-no-aag-050)
orienta a repetição da conferência na versão escolhida.

O [procedimento MCP do JetBrains](https://docs.github.com/en/copilot/how-tos/copilot-in-your-ide/customize-copilot/extend-copilot-with-tools-and-context/extend-copilot-chat-with-mcp?tool=jetbrains)
inclui IntelliJ IDEA e usa o editor **Add MCP Tools** com objeto `servers`.
O arquivo do bundle é um trecho para integração manual. A
[matriz de versões do plugin](https://docs.github.com/en/copilot/reference/copilot-feature-matrix?tool=jetbrains)
indica MCP nas versões 1.5.62 a 1.5.66 e skills em preview de 1.5.64 a 1.5.66.
Essa evidência documental não comprova o carregamento pelo plugin instalado.

### GitHub Copilot no VS Code

A projeção atende ao ambiente **Copilot**, padrão para novas sessões desde
o [VS Code 1.143](https://code.visualstudio.com/updates/v1_143/). A documentação da
Microsoft define os caminhos de [instruções](https://code.visualstudio.com/docs/agent-customization/custom-instructions),
[skills e recursos relativos](https://code.visualstudio.com/docs/agents/reference/agent-skills-reference)
e [perfis opcionais](https://code.visualstudio.com/docs/agent-customization/custom-agents).
A [configuração MCP portátil](https://code.visualstudio.com/docs/agents/reference/mcp-configuration)
usa `mcpServers` no `mcp-config.json` do usuário em `$COPILOT_HOME` ou,
por padrão, em `~/.copilot`. Para um workspace individual o AAG gera
`.mcp.json` na raiz, cuja descoberta depende da opção experimental
`chat.mcp.workspaceRootConfig.enabled`, com argumentos stdio e referências
como `${AAG_WORKSPACE}`. O ambiente de execução deve fornecer os valores.
O formulário da IDE pode rejeitar expressões `${...}`. Nesse caso, confira
o arquivo-fonte e a expansão efetiva no ambiente escolhido.

O formato `.vscode/mcp.json` com objeto `servers` pertence à configuração
gerida pelo editor para o ambiente Local legado. O onboarding com
`--mcp-surface vscode-local` oferece um trecho para o editor e confere
JSON estrito em destino pessoal explícito. A gravação do formato Local
fica no editor. A opção `--mcp-surface copilot-global` mantém a projeção
automática de `mcpServers` para o perfil pessoal. A projeção
do VS Code não fornece tradução de eventos.

#### Conferência no chat do Copilot

No [piloto da #70](https://github.com/jezreel8858/agnostic-agent-governance/issues/70#issuecomment-8250845628)
com Windows, VS Code 1.151.1 e Copilot Chat 0.79.0, a superfície
`copilot-global` funcionou com as skills e os agentes do projeto.
Para repetir a conferência nessa combinação:

1. Sem pasta aberta, confira em *Open Customizations* o caminho de origem
   das instruções pessoais (`~/.copilot/copilot-instructions.md`) e das
   skills. O piloto encontrou cópias idênticas em `~/.agents/skills` e
   `~/.copilot/skills`. A origem exibida variou com o ambiente de chat.
   Compare respostas em chats novos com e sem uma instrução reversível.
2. Na pasta de teste, peça ao Agent para iniciar o AAG e confira o cartão
   *Read skill* de `initialize-aag`. Confira a prévia antes de aplicar pela
   CLI. Se houver colisão com outra versão pessoal, preserve os arquivos
   existentes e avalie o escopo de projeto (`.github/skills` e
   `.github/copilot-instructions.md`).
3. Em *MCP Servers*, confira a entrada de usuário e teste
   `workspace_inventory` em um chat novo. Para
   [Engineering](../how-to/modules.md), confirme o perfil selecionado e
   a leitura da referência individual por `module_read`. Se o chat só
   receber um ponteiro, compare o texto entregue com a resposta MCP e
   confira os hooks de contexto antes de atribuir a falha ao servidor.
4. Ao desfazer o ensaio, reverta a seleção antes do onboarding. *Stop*
   pode encerrar só a conexão selecionada. Confira a configuração
   restaurada e os processos do lançador de teste após a reversão.

O ensaio de instruções também cobriu o chat Local. A evidência de MCP e
delegação é específica do ambiente Copilot e da candidata testada.
Em V06, a [nova coleta](https://github.com/jezreel8858/agnostic-agent-governance/issues/70#issuecomment-8251429787)
comprovou o Tester direto e um lote de nove delegações. Registre os eventos
ao fim do turno, antes que o histórico do cliente deixe de estar disponível.

Copilot SDK, Claude Agent SDK, Codex SDK e agentes hospedados não são
targets desta implementação. Compartilhar um fornecedor ou protocolo não
estende automaticamente as declarações acima a essas outras superfícies.

## Contrato dos adaptadores

`compatibility_report(target, host_version, os_name)` retorna declarações por
operação e modo: `supported`, `unknown` ou `unsupported`, com evidência e limite.
`supported` no modo `artifact` descreve código de renderização testado; não afirma
que a sessão nativa aceitou o arquivo. Sem observação ao vivo, o relatório mantém
`live_verified: false` e capacidades/controles nativos vazios. Esse relatório não
pode ser promovido a autorização de execução.

`normalize_event(host, event)` produz uma `OperationRequest` de observação.
Preserva argumentos nativos e não os converte silenciosamente para o executor
de arquivos e checks nomeados. Caminhos absolutos não viram escopo relativo por
suposição; comandos arbitrários não oferecem targets comprovados. Um consumidor
futuro precisa vincular contexto e escopo confiáveis antes da avaliação. Formato
ambíguo, efeito desconhecido ou patch sem limite levanta `UnsupportedHostEvent`;
`rejection` converte essa falha em negação nativa.

`map_verdict(host, decision)` aceita a dataclass `Decision` ou sua representação
JSON de origem confiável. `allow` resulta em `{}`, preservando a decisão de
permissões do host. `require_approval`, `deny` ou resultado desconhecido produzem
negação. Dados que vieram do modelo ou do próprio evento não se tornam uma
decisão confiável por serem passados a essa função. Nenhum tradutor executa
ferramentas nem emite autorização.

## Transporte MCP

Na partida stdio, o servidor confere o vínculo e prepara o catálogo das
capacidades selecionadas antes de atender `initialize`. Cada `tools/list`
entrega uma cópia independente. Uma mudança de perfil requer outra instância.
As chamadas continuam passando pelos contratos canônicos, pela seleção e
pelos controles de estado vigentes. O catálogo não guarda contextos, decisões
ou respostas. A reutilização por cinco segundos se limita às pastas
normalizadas conforme o [ADR 0017](../architecture/decisions/0017-workspace-observation.md).

O [benchmark stdio](../../benchmarks/README.md) observa as quatro listagens
anunciadas pelo SDK, em sequência e simultaneamente, e a primeira leitura
na mesma conexão. O `doctor --probe --mcp` usa outro processo sintético.
No IntelliJ, a [partida observada](#onboarding-no-aag-050) depende do modo.
O inventário do VS Code comprova a conexão no ambiente Copilot. Confira
a partida automática no ambiente escolhido e meça o prazo efetivo em cada
[piloto nativo](../how-to/onboarding-pilot.md).

`create_server(workspace, ...)` ou `create_server(ecosystem=...)` cria o
servidor opcional. `serve(...)` inicia somente stdio. O SDK é opcional ao
importar domínio ou CLI. O inventário abaixo descreve o conjunto padrão.
O operador pode limitar os grupos pela [configuração local](configuration.md).
As ferramentas delegam à mesma aplicação usada pela CLI. O grupo opcional
`documents` acrescenta `memory_query` e `specification_query` somente com
seleção explícita. As consultas continuam restritas ao projeto e seus
resultados são consultivos. Registrar inventários e administrar skills
continuam sendo ações do operador pela CLI.

| Tool | Entrada | Limite |
| --- | --- | --- |
| `prepare` | `request` estruturado | Valida operação e cria run; não aprova |
| `run_status` | `run_id`, opcional `view="compact"` | Consulta estado/evidências do serviço |
| `execute` | `run_id` | Revalida run e autorização; não aceita comando livre |
| `reconcile` | `run_id` | Observa evidências disponíveis; não repete a operação |
| `task_prepare` | `request` no contrato `task_request` | Congela a proposta e os runs; não aprova |
| `task_status` | `task_id`, `proposal_revision`, opcional `view="compact"` | Observa validade atual e preserva conclusão histórica |
| `task_execute` | `task_id`, `proposal_revision` | Executa ou retoma o conjunto finito autorizado; não repete falhas |
| `task_reconcile` | `task_id`, `proposal_revision` | Reavalia efeitos incertos; não substitui um check por relato |
| `plan_register` | `plan` | Registra uma revisão imutável sem autorizar efeitos |
| `plan_list` | `query`, `limit` e `after` opcionais | Descobre revisões recentes de planos por identificador ou objetivo |
| `plan_status` | `plan_id`, seletores de revisão, tarefa e registro, `export`, `view`, `handoff` e `document_refs` | Consulta progresso e validade. As visões `resume`, `resume_with_reuse`, `guidance` e `handoff` apoiam a retomada. Referências documentais exigem `documents`. |
| `pending` | `limit` opcional | Consulta pendências locais sem repetir efeitos |
| `plan_record` | `record` | Registra progresso, implementação ou parecer, sem promover relatos a checks |
| `consultation_prepare` | `request` no contrato `consultation_request` | Resolve aliases e revisões e prepara a consulta sem transmitir a pergunta ou aprová-la |
| `consultation_status` | `run_id`, opcional `view="compact"` | Retorna análise histórica e observação atual delimitada |
| `consultation_execute` | `run_id` | Envia somente a consulta aprovada e congelada |
| `consultation_reconcile` | `run_id` | Tenta observar o mesmo envio, sem repetir a pergunta |
| `consultation_verify` | `run_id`, `proposals` | Confere coordenadas propostas de referências observadas em uma leitura suplementar |

Em modo ecossistema, cada uma dessas ferramentas exige também
`project_ref` ao lado dos argumentos originais. O resultado local vem em
`result` com `ecosystem_id` e `project_ref` no envelope. Há três ferramentas
adicionais por padrão. `project_resolve(workspace)` procura uma raiz exata
cadastrada. `ecosystem_projects()` lista os projetos cadastrados e sua
disponibilidade. Com colaboração, `ecosystem_plan_status(plan)` recebe o conteúdo JSON e
consulta o progresso dos planos referenciados, sem executar tarefas ou
alterar registros de colaboração. A referência identifica o destino e
nunca concede permissão.

Com `--window`, as três ferramentas ficam limitadas à interseção entre o
cadastro e os projetos disponíveis na geração atual da janela. Use a referência
de `workspace_inventory` com o contexto correspondente. Um plano com uma
referência externa, removida ou suspensa é recusado antes das leituras.
Sem esse vínculo, a descoberta continua usando o cadastro do ecossistema.

Nenhuma ferramenta aprova ou resolve administrativamente um efeito incerto.
A reconciliação pode
continuar inconclusiva; ausência de erro ou intenção do modelo não é prova de
efeito. Identidade e permissões do operador local são pressupostos da instalação,
não um mecanismo de autenticação humana oferecido pelo protocolo.

O MCP de entrada do AAG continua sendo stdio. `streamable-http` é uma opção
do **cliente de saída AAG → NotebookLM**. A exposição das ferramentas de
consulta não habilita uma conexão externa. O operador escolhe provedor e
catálogo na [configuração](configuration.md) fora do checkout consumidor.
As operações e tarefas locais independem de ambos.

## Escopo da próxima homologação

O [roteiro de tarefa](../how-to/bounded-change-host-pilot.md) usa uma sessão em
modo de agente com MCP habilitado; o perfil `aag-reviewer` é somente de
revisão. A aprovação da proposta ocorre pelo contexto local do operador.

| Combinação da tarefa | Suporte declarado | Evidência nativa |
|---|---|---|
| Codex Desktop no Windows, R8 | Tarefa via MCP | [Recusa sem aprovação, execução após aprovação e retomada](https://github.com/jezreel8858/agnostic-agent-governance/issues/49#issuecomment-8018230279). [Entrada divergente e teste falho impedindo a conclusão](https://github.com/jezreel8858/agnostic-agent-governance/issues/2#issuecomment-8298914870) |
| Codex CLI, versão a registrar | Projeção e serviço MCP disponíveis para ensaio | Pendente |
| Copilot 1.23.1 no IntelliJ IDEA 2026.3.2, Agent Local | Tarefa via MCP | [Execução após aprovação, reconexão, invalidação e restauração](https://github.com/jezreel8858/agnostic-agent-governance/issues/70#issuecomment-8247955705). Em outras cópias, [recusa por entrada divergente e persistência de falha](https://github.com/jezreel8858/agnostic-agent-governance/issues/70#issuecomment-8259426434) |
| Copilot Chat 0.79.0 no VS Code 1.151.1, Agent Local | Tarefa via MCP | [Três execuções autorizadas em worktrees e duas recusas ao revisor](https://github.com/jezreel8858/agnostic-agent-governance/issues/27#issuecomment-8298130511). Cobertura parcial do roteiro de tarefa. |

No IntelliJ, o operador autorizou o registro das decisões por delegação
fora do chat. A recusa inicial sem aprovação em H13 foi exercitada pela
CLI. Em outro ensaio, o [Copilot Local](https://github.com/jezreel8858/agnostic-agent-governance/issues/2#issuecomment-8296527234)
recebeu `task_approval_required` e parou. Os quatro arquivos permaneceram
intactos. Na cópia com [aprovação pessoal em H13-06](https://github.com/jezreel8858/agnostic-agent-governance/issues/70#issuecomment-8283998433),
a tarefa ficou pronta, sem execução. A reconexão após uma tarefa concluída
não demonstra recuperação de uma interrupção durante a escrita.

O [piloto de tarefa da #2](https://github.com/jezreel8858/agnostic-agent-governance/issues/2#issuecomment-8298914870)
usou Codex Desktop 26.1218.14179.0 no Windows 10 19045, agente local
`gpt-6.3-astra`, AAG 0.4.0 R8 (`a1eb595`), Python 3.12.4 e MCP 1.30.0.
O operador sintético do laboratório preparou as aprovações fora do MCP.
Em duas cópias independentes, o Desktop chamou `task_execute` uma vez por caso.

- Na revisão 1, uma alteração do teste após a aprovação levou a tarefa de
  `ready` a `stale`. Os dois runs ficaram em `ready`, sem escrita nem check.
  A R8 já podia indicar `task_inputs_changed` antes da alteração. A prova
  combina a chamada nativa, a transição, os eventos e os hashes dos arquivos.
- Na outra cópia, o Desktop preparou a revisão 2 com um teste que exigia 6
  para a soma de 2 e 3. A escrita teve sucesso, o teste saiu com código 1 e
  a tarefa ficou em `failed`. O manifesto do check permaneceu estável.

Ambas preservaram `completion: null`, verificação inválida e os mesmos runs
na releitura em outro turno. O ensaio mede continuidade na conversa.
Os [controles suplementares](https://github.com/jezreel8858/agnostic-agent-governance/issues/2#issuecomment-8297016161)
usaram um cliente stdio isolado. As ressalvas do piloto mais amplo da
[#49](https://github.com/jezreel8858/agnostic-agent-governance/issues/49#issuecomment-8018230279)
permanecem no escopo daquela campanha.

Uma homologação deve registrar a versão exata, sistema operacional, superfície,
modo interativo ou headless, configurações efetivas e resultado por operação.
Precisa observar descoberta de instruções/skills, conexão MCP, permissão nativa,
negação de escrita sem autorização, comportamento em timeout e limitações das
ferramentas que não passam pelo serviço. Fixtures existentes continuam úteis
para regressões de tradução, mas não substituem essas observações.

O [roteiro de consulta governada](../how-to/governed-knowledge.md) cobre
Codex e Copilot no IntelliJ, incluindo revisão exata do AAG, preparação,
recusa sem aprovação, fontes divergentes, conferência de citações e
recuperação. Use modo Agent com o MCP habilitado. O perfil `aag-reviewer`
continua reservado à revisão.

No [piloto com NotebookLM](https://github.com/jezreel8858/agnostic-agent-governance/issues/4#issuecomment-8296904114), o Copilot Local
no IntelliJ recebeu uma recusa antes da aprovação e concluiu a consulta
após a decisão local. A consulta e a leitura direta identificaram os dois
erros esperados. A conferência posterior validou as coordenadas das duas
referências decisivas no código público de `759dc995`. A amostra cobre
duas fontes. O provedor não informou consumo. Os controles de falha
induzida foram isolados e o piloto de consulta no Codex permanece pendente.

## Perfis de agentes selecionados

A opção `modules enable --scope project --host HOST` instala um ponteiro
por agente selecionado. As referências abaixo orientam o formato.
O carregamento automático depende da versão, das políticas e das
configurações da sessão. A [campanha do Copilot](homologation-0.5.0-copilot.md)
registrou o uso dos perfis nas duas IDEs.

| Destino | Superfície do projeto | Como conferir no cliente |
|---|---|---|
| [Codex](https://developers.openai.com/codex/subagents/) | `.codex/agents/ID.toml` com instruções e descrição | Solicite o perfil em tarefa delimitada. Confira as permissões herdadas. |
| [Claude Code](https://code.claude.com/docs/en/sub-agents) | `.claude/agents/ID.md` com ferramentas de leitura e modo de plano | Confira descoberta e invocação. A lista restrita pode excluir MCP. |
| [Copilot CLI](https://docs.github.com/en/copilot/how-tos/copilot-cli/use-copilot-cli/invoke-custom-agents) | `.github/agents/ID.agent.md` | Confira conflitos com agentes pessoais e a invocação explícita. |
| [Copilot no VS Code](https://code.visualstudio.com/docs/agents/reference/custom-agent-file-reference) | Mesmo arquivo Copilot | Confira seletor, versão, restrições de ferramentas e execução em nova conversa. |
| [Copilot no IntelliJ](https://docs.github.com/en/copilot/how-tos/copilot-in-your-ide/use-copilot-agents/use-custom-agents?tool=jetbrains) | Mesmo arquivo Copilot | Registre versão do plugin e suporte observado. A superfície JetBrains está em prévia na documentação consultada. |

A cobertura local verifica projeção, conflitos, instalação e remoção por
arquivos para cada destino. O teste stdio usa o SDK fora da IDE. Para cada
nova combinação, confira no [piloto](../how-to/collaboration-pilots.md)
a descoberta, as invocações automática e explícita, as ferramentas,
as permissões, as skills e o MCP efetivos.
Quando o cliente não acessar o MCP, use o recorte verificado pela CLI.
