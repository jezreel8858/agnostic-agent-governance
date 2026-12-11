# application

Casos de uso que coordenam política, autorização, execução, persistência e recuperação.

`GovernanceService` mantém uma implementação de preparação, aprovação exata
e lifecycle para CLI e MCP. `Consultations` compila aliases e
revisões em uma operação `knowledge.query`, usando a mesma persistência.
O provider não escolhe política, destino ou autorização.

`consultations.py` congela a resolução do sincronizador, revalida antes do
envio, associa conversa ao contexto e limita a análise devolvida.
O resultado persistido é histórico; o relatório reobserva fontes e citações
armazenadas. A conferência de coordenadas propostas é suplementar e somente
leitura: não altera o run nem cria check de software.

Veja [contratos públicos](../../../docs/reference/contracts.md) e
[decisão de consulta](../../../docs/architecture/decisions/0007-governed-knowledge-runtime.md).
