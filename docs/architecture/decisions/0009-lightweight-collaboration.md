# ADR 0009 — Colaboração por planos e evidências portáteis

**Status** Adotada para o percurso local. Pilotos de IDE pendentes.

## Contexto

Um desenvolvedor pode trocar de sessão ou modelo entre o desenho, a
implementação e a revisão. O chat anterior pode estar indisponível.
Um parecer genérico pode sobreviver por engano a uma mudança de código.

## Decisão

O host escolhe modelos e coordena sessões. O pack oferece skills independentes
e referências sob demanda. Atividades simples dispensam um plano registrado.
Quando a continuidade justificar registro, o [plano JSON](../../reference/contracts.md#colaboração)
é a fonte portátil, imutável por revisão. Markdown é uma apresentação derivada.

O SQLite v3 acrescenta planos, fatos ordenados e vínculos exclusivos a
propostas. Isso permite reabrir o trabalho em outro processo e recusar
atualizações concorrentes incompatíveis. Uma transação curta confere revisão,
chave idempotente e versão. O lock do workspace protege a observação local
e seu registro, sem ficar aberto durante o trabalho do modelo.

A composição fornece a `Plans` as operações compartilhadas e a consulta de
estado de tarefa. O percurso orientado confere hashes no escopo explícito.
O governado reutiliza a [conclusão de bounded-change](0006-bounded-change-tasks.md).
O parecer vincula a implementação examinada. Uma nova observação determina
sua atualidade, preservando o histórico e a procedência declarada.

## Consequências

Só a verificação governada atesta checks mediados. O AAG não autentica
modelos, garante independência de revisão ou autoriza efeitos com um plano.
O manifesto não cobre dependências omitidas nem mudanças transitórias.
Outro host pode ler o JSON sem servidor. Compartilhar o histórico local
requer o mesmo workspace e runtime. Os [pilotos](../../how-to/collaboration-pilots.md)
medem separadamente a integração e o comportamento de modelos.
