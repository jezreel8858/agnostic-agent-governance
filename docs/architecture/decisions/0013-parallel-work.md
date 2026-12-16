# ADR 0013 — Identidade da demanda e isolamento da edição

**Status** adotada. O roteamento nativo nas IDEs aguarda piloto.

## Problema observado

Dois clientes podem receber a mesma recomendação do plano. Um módulo interno
cadastrado como projeto sobrepõe a raiz. O cadastro estático exige reinício
para mudar o TOML. Uma troca de branch no mesmo commit pode manter todos os
arquivos observados pelo handoff v1. Nenhuma dessas observações identifica o
chat que deve editar uma demanda.

## Decisão

O operador escolhe âncora, janela e limites de descoberta. O descritor
portátil identifica o agrupamento. A janela identifica uma publicação local
do inventário. O mesmo descritor em outro diretório, arquivo de configuração
ou ecossistema não permite redirecionar uma demanda. A admissão é explícita
e vinculada ao digest da prévia. Atualizações parciais preservam entradas.
Cada acesso revalida o destino, inclusive a identidade do banco.

O índice de coordenação v1 é compartilhado pelo runtime local. Distingue
demanda, sessão, projeto, origem Git, checkout, geração do inventário,
revisão da worktree e geração da reserva. Referências e papéis são
declarações do chamador. Não autenticam pessoas. Os modelos e as conversas
permanecem no host. O banco v4 de cada workspace conserva exclusividade
sobre fatos, propostas, runs, documentos, autorizações e verificações.
O [ADR 0012](0012-engineering-continuity.md) continua valendo.

Uma demanda tem até uma worktree por origem editada. Um destino só pode
pertencer a uma demanda. Conflitos potenciais entre destinos diferentes
são consultivos. No mesmo destino há um escritor cooperante por vez,
inclusive para tarefas distintas. A escolha conservadora permite proteger
comandos com efeitos indiretos, arquivos gerados e checks compartilhados.
As leituras não adquirem uma reserva.

A identidade do pedido de reserva permanece imutável mesmo quando os fatos
do plano avançam. Uma reserva específica delimita os efeitos à proposta
exata da tarefa selecionada. Renovação, transferência e recuperação
preservam esse escopo. Um registro anterior sem identidade suficiente
permite reconciliar o que ocorreu e liberar a reserva com segurança.

## Concorrência e recuperação

O acesso começa por uma fotografia do índice. A transação termina antes de
Git ou da abertura do workspace. Para reservar, transferir, recuperar ou
executar, o serviço obtém o lock do workspace e confere o estado atual.
A mutação do índice usa uma transação curta com `BEGIN IMMEDIATE`.
O lock permanece durante o efeito ou o registro da incerteza. Não há
transação SQLite longa envolvendo Git, o provedor ou o usuário. Um processo
encerrado perde o lock do sistema, mas conserva sua reserva persistente.
A expiração sinaliza abandono. A recuperação requer ação explícita e recusa
runs ativos ou incertos. Uma geração antiga não volta a ser válida.

O registro de intenção precede a criação por Git. A conclusão confere
identidade física, origem comum, base, branch e HEAD. Uma interrupção pode
deixar uma worktree sem vínculo final. O operador inspeciona e retoma a mesma
intenção, sem limpeza automática. Não há atomicidade entre Git, bancos e arquivos.

Na adoção, o destino já existe. A identidade do checkout e do banco e a
ausência de operações ativas são conferidas sob o lock do destino antes de
publicar a intenção. Uma intenção incompleta permanece sem contexto de edição.

## Consequências

Há custo adicional para reabrir e revalidar o destino. A seleção focal evita
listar novamente todas as demandas. Skills e MCP são opcionais. Ferramentas
legadas sem o novo código, editores nativos, outros runtimes e processos com
acesso irrestrito ao sistema não participam da exclusão. Impedir esses
acessos exigiria migrar os clientes e controlar a execução no host. Os
[procedimentos de recuperação](../../how-to/recovery.md) preservam as
evidências, as branches e o trabalho pendente.
