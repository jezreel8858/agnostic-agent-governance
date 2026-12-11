# storage

Persistência SQLite e resolução centralizada dos caminhos locais.

`RunStore` mantém runs, eventos e revisões imutáveis de tarefas no mesmo banco.
A migração aditiva v1→v2 preserva os registros anteriores. A aprovação da tarefa
e as autorizações dos filhos são gravadas em uma transação.

`WorkspaceLock` serializa efeitos e conclusão entre processos que compartilham
o mesmo estado, sem manter uma transação SQLite aberta durante comandos. O SO
libera o lock após interrupção, mas um run durável incerto continua exigindo
reconciliação; a presença do arquivo de lock não significa que há um dono ativo.
