# interfaces

Interfaces de entrada CLI e MCP. Traduzem entradas e saídas sem duplicar regras.

A CLI expõe o percurso local e `consultation prepare/execute/status/reconcile/verify`.
`approve` e `resolve` são operações do contexto confiável do operador.

O servidor MCP stdio expõe quatro tools de operação e cinco de consulta.
Não expõe aprovação, resolução manual, comando arbitrário ou configuração
de conexão fornecida pelo modelo. O cliente MCP de saída para NotebookLM
fica no adapter de conhecimento, não nesta interface.

Veja [CLI](../../../docs/reference/cli.md) e
[contrato MCP](../../../docs/reference/host-compatibility.md).
