# storage

Persistência SQLite e resolução centralizada dos caminhos locais.

`RunStore` mantém runs, eventos e revisões imutáveis de tarefas no mesmo banco.
A migração aditiva v1→v2 preserva os registros anteriores. A aprovação da tarefa
e as autorizações dos filhos são gravadas em uma transação.

A migração v2→v3 acrescenta revisões de planos, vínculos exclusivos de propostas
e fatos de colaboração. Preserva os registros operacionais, inclusive checkpoints.
Cada revisão aceita até 256 fatos em ordem de registro. Uma transação curta confere
a revisão atual e a quantidade de fatos esperada antes de gravar. Repetir o mesmo
registro devolve a posição original e preserva a observação inicial. Os metadados
não concedem permissões nem exigem lock durante as sessões dos agentes.

`WorkspaceLock` serializa efeitos e conclusão entre processos que compartilham
o mesmo estado, sem manter uma transação SQLite aberta durante comandos. O SO
libera o lock após interrupção, mas um run durável incerto continua exigindo
reconciliação; a presença do arquivo de lock não significa que há um dono ativo.

O callback da consulta usa apenas uma transação curta, inclusive quando roda
em outra thread. `checkpoint` grava na mesma revisão o progresso e o evento.
Qualquer `running` ou efeito local incerto bloqueia o workspace. Uma consulta
remota íntegra em `needs_reconciliation` impede novo envio sem invalidar
tarefas locais independentes. Veja o [guia de recuperação](../../../../docs/how-to/recovery.md).
