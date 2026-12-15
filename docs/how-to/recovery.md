# Recuperar uma tarefa ou operação interrompida

## Tarefa bounded-change

Preserve a identidade da tarefa e consulte a proposta original:

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME task status TASK_ID --revision N
```

Leia `proposal_digest`, `approval`, `runs`, `completion` e
`current_verification`. O estado pertence à proposta indicada; `N` é a
`proposal_revision`, não a revisão CAS de um run. Não reconstrua o progresso
pela memória do agente ou por uma mensagem de chat.

Se a consulta retornar `workspace_busy`, outro processo pode estar mantendo
o lock durante a execução ou observação. Não crie uma segunda raiz de runtime
para contornar a coordenação. Após um crash, o lock do SO pode ser liberado
enquanto o run continua `running`; esse registro ainda impede novos efeitos
até a resolução apropriada.

| Situação observada | Como continuar |
|---|---|
| Proposta ainda não aprovada | Revise o pedido efetivo e aprove seu digest no contexto do operador. |
| Operações concluídas e próximas operações ainda não iniciadas | `task execute` pode continuar as elegíveis, após revalidar proposta e inputs; não repete as concluídas. |
| Um run falhou | Preserve o resultado. Uma nova tentativa exige nova proposta/revisão e autorização; repetir a execução não apaga a falha. |
| Um efeito ficou incerto | Inspecione os runs e use reconciliação; não crie uma repetição sob outro ID para contornar a incerteza. |
| `completion` presente, validade atual falsa | O histórico permanece. Revise as mudanças observadas e prepare uma nova proposta quando necessário. |
| Proposta substituída por uma revisão posterior | Consulte a revisão atual para agir; a anterior continua sendo histórico. |

Para observar os efeitos incertos da tarefa:

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME task reconcile TASK_ID --revision N
```

A reconciliação não repete escrita ou check e não promove uma observação de
bytes a resultado de teste. Se um run continuar `running`, ele pode ainda
pertencer a um processo vivo. A liberação de um lock local também não comprova
que todos os processos filhos terminaram. Investigue antes de usar a resolução
do operador descrita abaixo.

Um run resolvido manualmente pode registrar o desfecho conhecido, mas seu
`operator_report` não substitui evidência observada de check. Não use esse
relato para transformar a tarefa em verificada. A próxima proposta deve
partir dos arquivos efetivamente observados e definir os checks necessários.

## Consultar um run

Comece consultando a tentativa original:

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME status RUN_ID
```

Os termos em maiúsculas são valores a substituir. Preserve `run_id`,
`request_digest`, estado, resultado e eventos. Não prepare outra operação
para repetir um efeito antes de entender o que ocorreu.

### Estado terminal

`succeeded` e `failed` são estados finais. Uma nova chamada de `execute`
retorna o resultado persistido e não repete a ação. Se for necessário realizar
uma nova operação, crie um novo pedido com identidade própria.

### Estado `needs_reconciliation`

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME reconcile RUN_ID
```

Para escrita de arquivo, a reconciliação compara o conteúdo observado com
os hashes anterior e posterior esperados. Conteúdo posterior completo pode
sustentar conclusão; conteúdo anterior completo pode sustentar que a mudança
não ocorreu. Efeito parcial ou divergente permanece incerto.

A reconciliação não reexecuta a escrita. Para um comando, observar apenas
arquivos não comprova todos os efeitos; pode ser necessária uma resolução
do operador.

### Estado `running` e resolução do operador

Uma tentativa `running` pode pertencer a um executor ainda ativo. Verifique
o processo e interrompa-o, se necessário, antes de declarar uma resolução.
Não há detecção universal de morte do executor nesta base.

Depois de inspecionar os efeitos e a evidência disponível, o operador pode
registrar sua conclusão:

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME resolve RUN_ID --digest DIGEST --outcome failed --note "Executor interrompido; efeitos inspecionados e motivo registrado."
```

Use `succeeded` somente quando sua investigação sustentar esse resultado.
O registro identifica a origem `local_operator`; sua verificação é um
`operator_report`, sem alegar confirmação independente. Esse comando não é
exposto pelo MCP.

## Limites

O banco protege transições locais. Ele não torna atômicos uma operação externa
e seu registro final. O lock entre processos serializa efeitos e observações
do AAG no workspace, mas não isola editores nem programas fora do serviço.
Atualizar um arquivo existente usa staging e `replace`
por arquivo. Criar um arquivo novo usa criação exclusiva (`O_EXCL`), que impede
sobrescrever um criador concorrente, mas pode deixar bytes parciais se houver
interrupção durante a escrita.

O readback e a reconciliação verificam esse conteúdo. Uma operação com vários
arquivos também pode terminar parcialmente aplicada: não existe uma transação
abrangendo todo o workspace. Veja
[fronteiras de confiança](../explanation/trust-boundaries.md).

## Consulta externa

Use `consultation status RUN_ID` com a mesma configuração para obter histórico
e observação atual. Em `needs_reconciliation`, `consultation reconcile RUN_ID`
só pode observar ou recuperar a mesma operação identificada, quando o provedor
suportar essa capacidade e os vínculos, prazo e orçamento ainda permitirem.
Os checkpoints preservam o progresso. Não reenvie a pergunta ao perder uma
resposta. Sem evidência suficiente, o efeito permanece incerto.

Qualquer `running` ou efeito local incerto continua bloqueando o workspace.
Apenas uma consulta exclusivamente remota e íntegra em `needs_reconciliation`
permite operações e tarefas locais independentes. Ela permanece no histórico e
bloqueia novos envios até resolução.

No adaptador NotebookLM, o transporte HTTP admite retomar a observação de
um identificador válido. Identificadores de uma sessão stdio encerrada
não são retomáveis.

Se o run continuar `running` após uma interrupção, confirme que o executor
parou antes da resolução pelo operador. O relato `operator_report` não
substitui uma resposta observada para continuar uma conversa ou conferir
citações. O [guia de consulta](governed-knowledge.md) detalha esses casos.
