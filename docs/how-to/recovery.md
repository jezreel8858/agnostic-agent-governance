# Recuperar uma operação interrompida

Comece consultando a tentativa original:

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME status RUN_ID
```

Os termos em maiúsculas são valores a substituir. Preserve `run_id`,
`request_digest`, estado, resultado e eventos. Não prepare outra operação
para repetir um efeito antes de entender o que ocorreu.

## Estado terminal

`succeeded` e `failed` são estados finais. Uma nova chamada de `execute`
retorna o resultado persistido e não repete a ação. Se for necessário realizar
uma nova operação, crie um novo pedido com identidade própria.

## Estado `needs_reconciliation`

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

## Estado `running` e resolução do operador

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
e seu registro final. Atualizar um arquivo existente usa staging e `replace`
por arquivo. Criar um arquivo novo usa criação exclusiva (`O_EXCL`), que impede
sobrescrever um criador concorrente, mas pode deixar bytes parciais se houver
interrupção durante a escrita.

O readback e a reconciliação verificam esse conteúdo. Uma operação com vários
arquivos também pode terminar parcialmente aplicada: não existe uma transação
abrangendo todo o workspace. Veja
[fronteiras de confiança](../explanation/trust-boundaries.md).
