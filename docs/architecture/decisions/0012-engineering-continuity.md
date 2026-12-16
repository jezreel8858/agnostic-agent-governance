# 0012 · Continuidade e evidência consultiva

Status aceito para a implementação local.

## Contexto

Uma sessão nova precisa de uma referência pequena. O histórico pode permanecer
igual enquanto arquivos, projeto, instalação e validade dos checks mudam.
Uma decisão de engenharia pode sobreviver à troca de sessão sem se tornar
autorização para um efeito.

## Decisão

Derivar elegibilidade, explicação e referência de retomada sobre a observação
do plano e das tarefas existente. Revalidar identidade, versão e inputs na
retomada. Associar novos checks ao banco físico além dos vínculos de proposta,
manifesto e operação. Manter a decisão de política separada da classificação
de risco. Expor apenas consultas adicionais de documentos no MCP optativo.

Registrar memória e especificação no mesmo SQLite v4 com tabelas e uma visão
opcionais de versão própria. Apenas uma proposta explícita inicializa a extensão
em transação. Preservar JSON imutável e decisões anexadas por revisão e digest.
Uma versão anterior pode ignorar a extensão. Restaurar a compatibilidade exige
conservar o estado e a identidade da instalação.

Vincular os recursos de uma projeção verificada à instalação local por um
inventário de hashes externo registrado pelo operador. A auditoria pode assim
reconhecer uma cópia revogada mesmo quando a projeção deixou de ser admissível.

## Consequências

Não há nova autoridade de execução. O operador precisa proteger runtime e
instalação e escolher quais decisões e projeções aceitar. Transferir a
identidade de um banco por cópia, substituir uma raiz ou desativar o
catálogo não comprova validade. Use os [guias de retomada](../../how-to/session-continuity.md),
[documentos](../../how-to/reviewed-documents.md) e
[distribuição](../../how-to/host-bundles.md) para reavaliar os vínculos.
