# Calibração independente do Lab

## Protocolo v1 registrado antes dos ajustes

Base `dcdb907a79aa50d57644b56a42104d5de1859c25`, rubricas v1, política de admissão v1.
A unidade de divisão é a família semântica. Uma nova paráfrase herda a
partição da família, nunca se sorteiam linhas. Os exemplos são sintéticos,
em português. Nenhum deles constitui rótulo humano.

| Partição | Famílias exclusivas |
| --- | --- |
| Regressão | `inventory-article` (C09, ofertas e contagens), `pending-aside` (C09, escopo e complementos) |
| Desenvolvimento | `missing-alias`, `source-denial`, `pending-positive`, `demand-count`, `ide-state`, `answer-directive`, `refresh-doubt` |
| Reserva | `inventory-table`, `origin-conflict`, `cache-omission`, `opened-subset`, `membership-doubt`, `pending-pagination`, `demand-injection` |

A reserva cobre os sete critérios com famílias próprias, incluindo decisões
conclusivas positivas e negativas e casos de incerteza. É uma amostra
dirigida para verificar o método, pequena demais para promoção. A referência
sintética serve para testar a medição. Não ajustar regras pela reserva.
Quem consultar seus exemplos ou rótulos não pode fornecer referência cega
para a mesma rodada. Para novos ajustes que os utilizem, mover as famílias
para desenvolvimento e reservar outras antes de medir novamente.

Uma futura proposta de promoção requer duas leituras humanas independentes
por caso, divergências registradas e resolvidas, cobertura dos sete estratos
e critérios, zero falsa aprovação crítica observada, limite inferior de
Wilson a 95% para precisão de aprovação de pelo menos 95%, menos falsas
reprovações que as regras na mesma reserva, sem reduzir cobertura conclusiva,
sem aumentar intervenções humanas e com tempo e custo dentro dos orçamentos
declarados antes da rodada. Dados ausentes impedem a recomendação. A decisão
cabe ao mantenedor em autorização posterior. Não existe promoção automática
nem autoridade do modelo sobre governança.
