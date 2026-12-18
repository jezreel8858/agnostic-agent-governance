# ADR 0018 — Bibliotecas declarativas e revisão delegada

**Status** adotada para a implementação local. Pilotos nativos pendentes.

## Contexto

Equipes precisam escolher partes de uma biblioteca e continuar o trabalho
sem depender do mesmo editor. O [ADR 0007](0007-modular-composition.md)
preserva o monólito modular. Os [artefatos de colaboração](0009-lightweight-collaboration.md)
e o [trabalho paralelo](0013-parallel-work.md) já têm identidade e lifecycle.

## Decisão

Distribuir três bibliotecas JSON no wheel. Fixar os hashes dos índices
oficiais na composição do pacote. O pack de política continua único.
Um índice referencia corpos locais por ID, versão e SHA-256 dos bytes.
As dependências têm escopo na biblioteca. As skills recomendadas vêm
do manifesto canônico. O digest do índice cobre os hashes do grafo.
Proibir extensões executáveis, URLs para resolução, scripts e hooks.

Aplicar os princípios do [ADR 0011](0011-governed-skill-imports.md).
O operador adquire uma cópia local, inspeciona todos os arquivos da raiz
plana e aprova aquele digest. Não há clonagem, instalação de dependências
ou atualização em segundo plano. A CLI persiste decisões, referências
e recibos no runtime privado usando o mecanismo de [onboarding](0015-onboarding.md).
A seleção de projeto tem precedência sobre a pessoal. O limite corporativo
se aplica às duas. A integridade é verificada na leitura. O operador deve
conservar revisões antigas em pastas imutáveis para permitir reversão.

Usar um grupo MCP de leitura optativo. A conexão conserva o catálogo
autorizado. Reutilizar seleção de projeto e geração a cada chamada.
Uma lista entrega até 32 metadados por página. O identificador vincula
conexão, projeto, rota e seleção. Não há cache de corpos entre chamadas.
A distribuição opcional e a projeção estática não provam consumo do texto.
O ponteiro nativo contém a identidade da orientação. O host controla
ferramentas, modelos e invocação. O runtime não controla ações externas.

Para portabilidade, compor o recorte com os handoffs v1. O contexto
não carrega a reserva nem autentica o participante. A leitura de escopo
passa pela política. O participante principal registra fatos pelo mesmo
controle de escrita, ordenação e versão de plano. Um digest de resultado
identifica um relato. Nunca certifica quem o produziu.

A tarefa pode incluir um requisito v1 de independência. A decisão central
de progresso separa implementação corrente, veredito e confirmação do
operador. A confirmação externa referencia o digest do parecer completo,
cujo vínculo inclui plano, revisão, manifesto e identidade local. Para
tarefas com esse requisito o vínculo inclui também configuração do
projeto, política, checkout e banco físico. Uma nova implementação exige
outra avaliação. As visões v1 continuam conservadoras. Fatos históricos,
propostas e autorizações permanecem no layout existente.

## Consequências e limites

A revisão humana de instruções continua indispensável. Filtrar formato e
confinar arquivos não elimina injeção semântica. Um adversário com escrita
na instalação ou na configuração privada ultrapassa essa fronteira.
O registro de um recibo pelo operador é uma decisão local auditável.
O runtime não autentica o revisor. Nenhuma integração atual comprova
independência automaticamente. A conclusão de uma operação governada
não encerra uma tarefa ainda pendente de revisão.

A publicação usa substituição atômica por arquivo com recibo de recuperação.
O conjunto de arquivos não tem atomicidade global. O custo da validação
é pago ao selecionar e buscar orientação. Consulte o [guia](../../how-to/modules.md)
e os [ensaios](../../../benchmarks/README.md).
