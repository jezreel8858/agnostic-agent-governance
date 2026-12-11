# ADR 0002 — Estado local e caminhos explícitos

**Status:** adotada na fundação.

## Contexto

Paths implícitos no diretório de trabalho, na instalação do pacote ou em uma
unidade específica quebram o uso em worktrees e máquinas corporativas.
Tentativas concorrentes também precisam compartilhar uma autoridade local.

## Decisão

Resolver os caminhos em uma fronteira central. Admitir raiz de runtime
explícita, manter estado fora do consumidor e persistir transições em SQLite
local com controle de concorrência. Usar as convenções da plataforma quando
não houver configuração explícita. Uma falha de acesso não escolhe outro
destino silenciosamente.

## Consequências

O banco serve um ambiente local, não máquinas distintas em uma pasta de rede.
Movimentar um checkout ou recuperar estado exige tratamento explícito.
O registro transacional não torna atômica uma escrita externa; efeito
incerto exige reconciliação e não autoriza repetição automática.
