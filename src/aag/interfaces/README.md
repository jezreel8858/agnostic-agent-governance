# interfaces

Interfaces de entrada CLI e MCP. Traduzem entradas e saídas sem duplicar regras.

A CLI expõe operações, tarefas e consultas governadas. `approve`,
`task approve` e `resolve` pertencem ao contexto confiável do operador.

O servidor MCP stdio expõe quatro ferramentas de operação, quatro de tarefa
e cinco de consulta.
Não expõe aprovação, resolução manual, comando arbitrário ou configuração
de conexão fornecida pelo modelo. O cliente MCP de saída para NotebookLM
fica no adaptador opcional de conhecimento.

Veja [CLI](../../../docs/reference/cli.md) e
[contrato MCP](../../../docs/reference/host-compatibility.md).
