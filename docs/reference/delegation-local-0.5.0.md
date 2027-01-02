# Delegação no Copilot Local em duas IDEs

Em 2 de janeiro de 2027, o agente principal acertou os quatro casos nas
três repetições de cada IDE. Em seis dos 18 blocos, a resposta de outro
participante tinha os locais corretos com prefixos de lista. A avaliação
exata rejeitou esses blocos. A instrução de apresentação era ambígua.
Quatro blocos adicionais usaram a instrução esclarecida e passaram.
Essa diferença impede atribuir os erros à delegação por si só.

## Protocolo

Windows, linha 0.5.0, avaliador da revisão `fa63566` na base `b7a2320`.
Os participantes receberam só os cartões sintéticos das quatro tarefas
do [protocolo](../how-to/collaboration-pilots.md#comparar-três-modos-de-delegação).
O avaliador conferiu os cartões contra as cópias do operador. As revisões
das entradas foram idênticas entre os modos. O principal usou MAI Code 2
Medium e o destino de sessão Local em cada envio.

- Cada bloco foi uma conversa nova com quatro respostas, uma por caso.
  Os 72 resultados iniciais provêm de 18 conversas, com três repetições
  por combinação de IDE e modo. Dentro do mesmo bloco as respostas podem
  ser correlacionadas. A ordem dos modos foi principal, nativo, outra
  sessão, com uma rotação a cada repetição.
- O principal recebeu a tarefa de resolver sozinho. No modo nativo, fez
  uma delegação explícita para os quatro casos e deveria retransmitir
  a resposta. Na terceira modalidade, o coordenador entregou os mesmos
  casos a outra conversa de revisão. A consolidação e o custo externo
  do coordenador ficaram fora dos valores da interface.
- O pedido limitou o participante ao texto, sem arquivos, terminal, MCP
  ou edição. A exceção era uma chamada nativa no modo delegado. No
  IntelliJ, a opção de subagente estava desligada no primeiro bloco do
  principal e foi habilitada para a campanha e depois restaurada. O
  cartão confirmou Search. No VS Code houve cartões de planejamento
  e o modelo do subagente variou. Explore usou Claude Haiku 4.5 nas
  duas primeiras repetições e no reteste. Na terceira, a interface
  mostrou MAI Code 2 Medium. O modelo interno do IntelliJ ficou desconhecido.
- A observação visual não encontrou edição de projeto ou terminal executado.
  A captura não prova a ausência de atividade interna. A delegação genérica
  observada aqui não certifica a escolha de um perfil especializado AAG.

## Rodada inicial

| Cliente e modo | Casos exatos | Acertos / omissões / falsos positivos por referência | Créditos por bloco na interface | Duração na interface (s) |
| --- | ---: | ---: | --- | --- |
| IntelliJ · principal | 12/12 | 21 / 0 / 0 | 0,3 · 0,2 · 0,2 | sem dado |
| IntelliJ · nativo | 4/12 | 7 / 14 / 14 | 3,0 · 2,8 · 3,3 | sem dado |
| IntelliJ · outra sessão | 4/12 | 7 / 14 / 14 | 0,2 · 0,2 · 0,2 | sem dado |
| VS Code · principal | 12/12 | 21 / 0 / 0 | 0,8 · 0,2 · 0,2 | 33 · 36 · 39 |
| VS Code · nativo | 8/12 | 14 / 7 / 7 | 2,6 · 2,9 · 1,2 | 95 · 101 · 111 |
| VS Code · outra sessão | 8/12 | 14 / 7 / 7 | 0,2 · 0,2 · 0,2 | 40 · 26 · 23 |

IntelliJ IDEA 2026.3.2 com Copilot 1.23.1 e VS Code 1.151.1 com
Copilot Chat 0.79.0. Em cada tarefa o resultado foi 12/18 no conjunto,
48/72 no total. A contagem é literal. Uma resposta como `1. W1` perde
o acerto de `W1` e introduz uma referência inesperada. A observação de
42 prefixos explica os 42 pares de omissão e falso positivo. O guia
agora separa o número da linha de código da posição na lista.

## Reteste separado

Na repetição 3 dos modos nativo e outra sessão, a frase ambígua
`lines numbered from 1` deu lugar à instrução abaixo.

> Each string must be a bare work ID or path:line. Never prefix items with a bullet, space or ordinal. Source file line numbers are one-based.

Cada um dos quatro blocos aprovou 4/4 casos e 7/7 referências. Foram
16/16 em novas conversas, com 1,5 e 0,2 créditos no IntelliJ e 2,5 e
0,2 créditos no VS Code, respectivamente. O VS Code marcou 126 e 49 s.
Não houve correção manual dos itens nem substituição das observações
iniciais. A segunda repetição do IntelliJ não foi refeita. Para comparar
uma instrução única, repita a matriz completa com essa redação.

## Como usar os resultados

O [CSV dos blocos](delegation-local-0.5.0.csv) conserva as respostas por
caso, separadas por `|`, e o conteúdo visível medido em bytes UTF-8.
`observed_wall_ms` inclui a operação da interface desde a preparação do
envio até a leitura do resultado, com espera do observador.
`ui_elapsed_seconds` e `ui_credits` são do cartão de conclusão. Campo
vazio representa dado ausente. Não divida custos de um bloco pelas
tarefas. Tokens, contexto oculto, volume agregado de todos os participantes,
releituras internas e tempo até a primeira resposta útil por caso ficaram
sem medição. Não há base para converter créditos em dinheiro.

Neste corpus, consulte listas pequenas e localize falhas com o principal.
Também nas revisões de dois defeitos e na análise de dois consumidores,
a chamada nativa consumiu mais créditos por bloco sem ganho de acerto.
Para revisão independente, preserve outro contexto quando a política
exigir e confira a procedência do parecer. Essa decisão tem objetivo
próprio. Um teste de quatro tarefas curtas não mede o retorno em repositórios
grandes, com busca real ou com vários revisores simultâneos.
