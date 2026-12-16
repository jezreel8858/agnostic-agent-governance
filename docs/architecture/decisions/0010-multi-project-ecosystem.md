# ADR 0010 — Ecossistemas e colaboração entre workspaces

**Status** Implementado. A homologação das IDEs permanece pendente.

## Contexto

Uma mudança pode atravessar serviços e frontends. Configurar um servidor por
repositório multiplica o trabalho de instalação. Um projeto ativo implícito
poderia encaminhar uma aprovação ou recuperação ao destino errado, inclusive
quando duas propostas têm os mesmos identificadores e digests.

## Decisão

O operador cadastra raízes disjuntas no TOML externo. CLI e MCP selecionam um
ecossistema. Cada operação local apresenta uma referência que vincula alias,
ecossistema, raiz física e banco efetivo. A composição confere o vínculo antes
de reutilizar ou abrir o serviço daquele workspace. Mudanças no cadastro exigem
reiniciar o servidor. O modo individual conserva seus argumentos e seu estado.

Os dois modos e os aliases da mesma raiz usam o mesmo SQLite, lock e casos
de uso da [composição modular](0007-modular-composition.md). O caminho
canônico localiza o banco. Uma linha na v4 vincula o estado à identidade
física da raiz, conferida ao abrir o banco e a cada leitura ou escrita.
Assim, uma referência recém-emitida não transfere o histórico para outro
checkout no mesmo caminho. A v4 também impede que clientes v3 abram o banco
ignorando o vínculo. A [adoção de estado anterior](../../reference/configuration.md#estado-de-workspace)
depende de confirmação explícita do operador.

Selecionar o projeto não autoriza efeitos. A CLI conserva as decisões
do operador, com os digests
originais. A consulta externa preserva [conexão, fontes e aprovação
próprias](0008-governed-knowledge-runtime.md).

O host materializa um JSON versionado com recibos dos [planos locais](0009-lightweight-collaboration.md)
e dependências opcionais. A consulta delimita o conjunto de tarefas, recusa
ciclos e consulta a validade das evidências por projeto. Somente os registros
locais sustentam o progresso. O host escolhe a próxima ação.

## Consequências

Falhas e efeitos incertos permanecem no projeto de origem. A leitura conjunta
pode ser parcial e as observações podem ocorrer em instantes distintos.
Não há transação, rollback ou autorização coletiva. Ao trocar de instalação,
restabeleça os vínculos com os planos portáteis. As verificações de caminhos
pressupõem controle local confiável dos diretórios. Consulte os
[limites de configuração](../../reference/configuration.md#ecossistemas).
