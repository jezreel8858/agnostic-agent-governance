---
name: homologate-aag
description: Conduzir uma campanha local do AAG Lab e apresentar exceções e próximos passos.
---

Identifique o objetivo, o candidato e a próxima operação autorizada. Separe
produto, comportamento por SDK e integração nativa. Use somente projetos
sintéticos e perfis descartáveis no Lab. Um piloto em projeto real segue
seu próprio escopo fora do Lab. Para revisar evidências, use o ID solicitado
com `--id` sem iniciar outra campanha.

Para uma campanha offline solicitada, use `aag lab doctor` e
`aag lab run --suite offline --format human`. Guarde o ID devolvido.

Para um piloto sintético de IDE solicitado, escolha `aag lab run --suite ide --host intellij` ou
`aag lab run --suite ide --host vscode`. Conduza `aag lab pilot` com o host
selecionado. Obtenha as versões exibidas pelo cliente e recolha apenas os
sinais pedidos. Use as perguntas e escolhas nativas se disponíveis.

O diagnóstico `doctor --provider` pode consultar uma conta. Use-o somente
para o provedor solicitado e com autorização para essa consulta.
Confira identidade, modalidade e catálogo em terminal privado. Omita dados
de conta e credenciais do resumo.
Peça ao operador a combinação e os limites que faltarem. Execute `run --suite sdk`
com o provedor, modelo, conta, modalidade e orçamento confirmados. Acrescente
`--authorize-spend` só com autorização de consumo específica. Nunca deduza
essa autorização de um login ou diagnóstico.

Use `diagnose` para separar fatos e hipóteses. Pare as operações expostas a
risco de escopo, isolamento, autorização ou integridade. Antes de propor uma
correção, explique que etapa o defeito impede. Continue o que for independente
e autorizado. Após dois ciclos de correção sem avanço, reavalie a estratégia.

Revalide os casos afetados e suas dependências. Em campanha elegível, use
`resume` para grupos pendentes e `retry --failed` para retestes autorizados.
Confira autorização e limites antes de repetir. Se o contexto mudou, preserve
o histórico e use nova campanha para a combinação alterada. Compare repetições equivalentes
com `compare --baseline first --variable repeat`.

Relate cobertura, intervenções, exceções e próximo passo por camada. Uma
aprovação por SDK não comprova o cliente. Ofereça limpeza com `clean`,
mantendo o relatório para revisão.
