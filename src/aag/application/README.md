# application

Casos de uso que coordenam política, autorização, execução, persistência e recuperação.

`service.py` compõe os colaboradores e mantém a API de `GovernanceService`.
`Operations` admite pedidos e coordena cada run. `BoundedChange` prepara a
proposta, agrupa as aprovações e usa essas operações sob o mesmo lock.
As regras de conclusão e validade ficam em `domain/tasks.py`.

`Plans` registra [planos e fatos](../../../docs/reference/contracts.md#colaboração)
por revisão. Recebe a consulta de estado de tarefa pela composição e
mantém as regras de progresso em `domain/plans.py`.

`Consultations` prepara `knowledge.query` com fontes e revisões explícitas.
O `SourceCatalog` fornece proveniência e conferência de referências.
O `KnowledgeProvider` consulta o escopo aprovado. A aplicação revalida os
vínculos, limita chamadas e respostas e registra checkpoints. A observação
atual preserva o histórico. Conferir coordenadas não altera o run.

Consulte a [matriz de dependências](../../../docs/architecture/repository-map.md),
o [ADR 0007](../../../docs/architecture/decisions/0007-modular-composition.md)
e o [ADR 0008](../../../docs/architecture/decisions/0008-governed-knowledge-runtime.md).
