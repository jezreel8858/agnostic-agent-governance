# Governança proporcional

Uma operação simples deve exigir os controles necessários para seu efeito e
risco. Uma leitura não precisa passar pelo mesmo percurso de uma escrita
ou de um comando arbitrário.

A proporcionalidade nasce do contrato da operação: capability, efeito,
alvos, pré-condições, evidência e requisitos de autorização. Não depende de
o texto do pedido conter palavras como “rápido” ou “urgente”.

## Percursos da base

| Operação | Tratamento esperado |
|---|---|
| Avaliar um pedido | Diagnóstico de política; não produz autorização executável. |
| Ler um arquivo permitido | Tentativa governada com escopo explícito. |
| Escrever conteúdo conhecido | Alvos e conteúdo vinculados ao digest, aprovação quando exigida e pré-condição de conteúdo anterior. |
| Executar uma verificação | Pedido próprio, comando configurado e autorização para seu efeito. |
| Recuperar uma tentativa | Inspeção do estado e reconciliação; não repetição automática de efeito incerto. |
| Consultar conhecimento externo | Aprovação da pergunta, destino, fontes e orçamento congelados; resposta consultiva. |
| Conferir coordenadas de referência | Leitura suplementar contra fonte observada, manifesto e bytes; sem outra transmissão ou aprovação de escrita. |

O fluxo completo não é obrigatório para uma análise conceitual fora do
runtime. Dentro dele, a operação só dispensa uma etapa quando o contrato
permite. A resposta diagnóstica de `evaluate` não pode ser reaproveitada como
se fosse uma reserva de execução.

## Política e julgamento

O núcleo verifica decisões objetivas: contrato válido, capability conhecida,
efeito compatível, território e autorização. O julgamento sobre a adequação
de uma solução de software continua exigindo análise, teste e revisão.

Essa fronteira evita dois erros: esperar que texto instrucional imponha
permissões físicas e esperar que validadores estruturais decidam toda
questão de engenharia.

## Evolução

Novos controles precisam indicar o problema real que resolvem e o ponto em
que são aplicados. Não acrescente uma aprovação, um estado ou um documento
somente para duplicar uma garantia já existente. Uma capacidade ainda não
implementada deve permanecer explícita como indisponível, sem ampliar
automaticamente as permissões do host.
