# Decisões arquiteturais

Estes registros descrevem decisões materiais da fundação e de sua evolução.
O status da decisão não declara que sua implementação está disponível.
Mudanças futuras devem atualizar o status ou indicar o registro que as substitui.

| ADR | Decisão |
|---|---|
| [0001](0001-single-runtime.md) | Um runtime para a base e SDKs opcionais. |
| [0002](0002-local-state-and-paths.md) | Estado SQLite local e paths explícitos. |
| [0003](0003-versioned-contracts.md) | Contratos versionados e fontes canônicas. |
| [0004](0004-evidence-and-proportionality.md) | Proporcionalidade e alegações limitadas à evidência. |
| [0005](0005-external-knowledge-consultation.md) | Consulta externa opcional, proveniência e separação entre análise e autoridade; decisão detalhada na implementação 0007. |
| [0007](0007-governed-knowledge-runtime.md) | Consulta governada, fontes reais do sincronizador e conferência focal sem autoridade semântica. |

O número 0006 pertence à entrega de tarefas do
[PR #6](https://github.com/jezreel8858/agnostic-agent-governance/pull/6),
que é uma linha de trabalho separada desta revisão.
