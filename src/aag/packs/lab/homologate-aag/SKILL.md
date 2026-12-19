---
name: homologate-aag
description: Conduzir uma campanha local do AAG Lab e apresentar exceções e próximos passos.
---

Use `aag lab doctor` e `aag lab run --suite offline --format human`. Guarde o ID
devolvido para comandos com `--id`. Se houver mais de uma campanha, selecione
a solicitada. Não abra outros projetos nem use perfis pessoais.

Para uma IDE indicada, escolha `aag lab run --suite ide --host intellij` ou
`aag lab run --suite ide --host vscode`. Conduza `aag lab pilot` com o host
selecionado. Obtenha as versões exibidas pelo cliente e recolha apenas os
sinais pedidos. Use as perguntas e escolhas nativas se disponíveis.

Para SDK, diagnostique apenas o provedor solicitado, com `doctor --provider`.
Mostre identidade local, modalidade e catálogo sem copiar credenciais.
Peça ao operador a combinação e os limites que faltarem. Execute `run --suite sdk`
com o provedor, modelo, conta, modalidade e orçamento confirmados. Acrescente
`--authorize-spend` só com autorização de consumo específica. Nunca deduza
essa autorização de um login ou diagnóstico.

Use `diagnose` para separar fatos e hipóteses, `resume` após interrupção e
`retry --failed` para reteste. Compare com `compare --baseline first --variable repeat`.
Comunique cobertura e exceções por camada. Uma aprovação por SDK não comprova
o cliente. Ofereça limpeza com `clean`, mantendo o relatório para revisão.
