# application

Casos de uso que coordenam política, autorização, execução, persistência e recuperação.

`service.py` compõe os colaboradores e mantém a API de `GovernanceService`.
`Operations` admite pedidos e coordena cada run. `BoundedChange` prepara a
proposta, agrupa as aprovações e usa essas operações sob o mesmo lock.
As regras de conclusão e validade ficam em `domain/tasks.py`.

Consulte a [matriz de dependências](../../../docs/architecture/repository-map.md)
e o [ADR 0007](../../../docs/architecture/decisions/0007-modular-composition.md).
