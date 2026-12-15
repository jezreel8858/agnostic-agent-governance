# ADR 0011 — Governed Skill Imports e fronteira de confiança

**Status** Implementada para a biblioteca local. As decisões de uso cabem ao operador.

## Contexto

Um commit fixado pode conter instruções manipuladas, scripts, permissões de
outro host ou uma técnica legítima incompatível com a política local.
Uma instalação automática misturaria aquisição de dados e autoridade.

## Decisão

Preservar a [composição modular](0007-modular-composition.md). Somente a CLI
do operador inicia aquisição, curadoria, aprovação ou revogação. `SkillSource`
resolve uma origem explícita e fornece um conjunto limitado de dados.
O núcleo confere caminhos, bytes, referências e o subconjunto textual.
Uma proposta revisada contém [manifesto e relatório](../../reference/contracts.md#identidade-de-uma-skill).
A aprovação vincula o digest exato. O catálogo JSON por runtime aponta para
objetos imutáveis fora da descoberta nativa. Decisões de uso são separadas
da identidade da versão. SQLite v4 continua exclusivo do estado por workspace.

O mesmo gerador recebe a seleção após conferência da aprovação, política,
integridade e composição. O lock local cobre essa conferência e o staging.
A orientação é complementar ao pack. O host continua responsável por
descoberta, permissões e uso progressivo. Uma skill não redefine uma política,
autoriza efeitos nem substitui uma evidência ou um papel canônico.

## Consequências

Importações idênticas preservam decisões anteriores. Atualizações exigem nova
revisão e seleção. A revogação bloqueia novas projeções pelo AAG e requer
[retirada manual](../../how-to/skill-imports.md#retirar-uma-versão) das cópias.
Proteger a conta, a instalação, a configuração e o catálogo faz parte da
fronteira de confiança. O [modelo de ameaças](../../how-to/skill-imports.md#ameaças-e-limites)
distingue recusas estruturais de avaliação semântica. Os
[pilotos](../../how-to/skill-pilots.md) permanecem pendentes.
