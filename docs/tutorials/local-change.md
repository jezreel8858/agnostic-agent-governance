# Tutorial — da leitura à alteração verificada

Este percurso usa o executor local real, SQLite e um teste `unittest`. Não
usa modelo de IA, conta de provedor nem SDK. A tarefa é corrigir uma função
que subtrai quando deveria somar, em uma fixture descartável.

## 1. Instalar e preparar a demonstração

Instale o pacote seguindo o [guia de instalação](../how-to/installation.md).
Execute os comandos abaixo a partir da raiz do checkout. Use dois diretórios
novos, lado a lado e fora dele:

```console
python examples/local-change/demo.py --workspace ../aag-demo-workspace --runtime-dir ../aag-demo-runtime
```

O script recusa um workspace já ocupado. Ele cria `calculator.py`,
`test_calculator.py`, o manifesto e três pedidos JSON. Faz a leitura governada
de `calculator.py` e prepara uma escrita; sem `--approve`, a escrita fica
aguardando autorização e o teste ainda não foi executado pelo check.

O relatório mostra o workspace, o runtime, a tentativa de escrita e o caminho
de `check-request.json`. A fixture original contém:

```python
def add(left, right):
    return left - right
```

A alteração proposta troca a subtração pela soma. O conteúdo anterior está
vinculado a `before_sha256`; o pedido inclui o conteúdo completo a escrever.

## 2. Inspecionar o ambiente e o pedido

```console
aag --workspace ../aag-demo-workspace --runtime-dir ../aag-demo-runtime doctor --probe
aag --workspace ../aag-demo-workspace --runtime-dir ../aag-demo-runtime validate --kind request --file ../aag-demo-workspace/write-request.json
aag --workspace ../aag-demo-workspace --runtime-dir ../aag-demo-runtime evaluate --file ../aag-demo-workspace/write-request.json
```

`validate` confere a estrutura. `evaluate` mostra a decisão e os digests,
com `diagnostic_only: true`. Nenhum dos dois substitui a preparação e a
aprovação da tentativa.

## 3. Preparar e revisar a escrita

```console
aag --workspace ../aag-demo-workspace --runtime-dir ../aag-demo-runtime prepare --file ../aag-demo-workspace/write-request.json
```

O script já preparou esse pedido. Repetir `prepare` com a mesma identidade e
conteúdo recupera a tentativa correspondente, em vez de criar outra ação.
Confira:

- `request.capability`: `workspace.write`.
- `request.effect`: `write`.
- `request.targets`: apenas `calculator.py`.
- `request.parameters.changes`: conteúdo anterior esperado e conteúdo novo.
- `status`: `pending_approval`.

Copie `run_id` e `request_digest` do resultado. Nos próximos comandos,
substitua `WRITE_RUN_ID` e `WRITE_DIGEST` por esses valores reais.

## 4. Aprovar como operador e executar

```console
aag --workspace ../aag-demo-workspace --runtime-dir ../aag-demo-runtime approve WRITE_RUN_ID --digest WRITE_DIGEST
aag --workspace ../aag-demo-workspace --runtime-dir ../aag-demo-runtime execute WRITE_RUN_ID
aag --workspace ../aag-demo-workspace --runtime-dir ../aag-demo-runtime status WRITE_RUN_ID
```

A aprovação deve ocorrer no contexto do operador que revisou o pedido. Ela
não é autenticação de identidade humana. O
[modelo de confiança](../explanation/trust-boundaries.md) explica por que um
agente com shell irrestrito exige controles adicionais do host.

O resultado esperado é `succeeded`, com evidência do arquivo e
`verification.kind: content_sha256`. `tests_executed: false` informa que essa
etapa conferiu os bytes escritos; ela não executou o teste.

Se o conteúdo anterior mudar antes da execução, a pré-condição deixa de
ser válida. Não atualize o hash automaticamente para fazer o pedido passar:
leia a mudança, revise o escopo e prepare outro pedido quando necessário.

## 5. Preparar a verificação como outra operação

O manifesto da fixture define `focused-tests`, que executa o interpretador
Python corrente com `-B -m unittest test_calculator`. O pedido de teste
referencia esse nome:

```console
aag --workspace ../aag-demo-workspace --runtime-dir ../aag-demo-runtime prepare --file ../aag-demo-workspace/check-request.json
```

Revise o `argv` efetivo, o timeout e o digest da configuração no pedido
normalizado. Copie seu novo `run_id` e `request_digest` como `CHECK_RUN_ID` e
`CHECK_DIGEST`:

```console
aag --workspace ../aag-demo-workspace --runtime-dir ../aag-demo-runtime approve CHECK_RUN_ID --digest CHECK_DIGEST
aag --workspace ../aag-demo-workspace --runtime-dir ../aag-demo-runtime execute CHECK_RUN_ID
aag --workspace ../aag-demo-workspace --runtime-dir ../aag-demo-runtime status CHECK_RUN_ID
```

Agora a evidência deve registrar o check `focused-tests`, `exit_code: 0` e
`verification.kind: named_check`. O resultado sustenta o comportamento
exercitado pelo teste — `add(2, 3) == 5` — e não uma avaliação abrangente de
qualidade do projeto.

## 6. Interpretar repetição e recuperação

Repetir `execute` para uma tentativa terminal devolve o resultado persistido.
Para uma observação nova, use um novo `request_id`; não reutilize a identidade
da leitura inicial esperando um snapshot atualizado.

Uma tentativa incerta não é repetida automaticamente. Consulte
[recuperação](../how-to/recovery.md) para `needs_reconciliation` ou `running`
após uma interrupção.

## Demonstração automática explicitamente autorizada

Em outros diretórios novos, o mesmo script aceita uma autorização explícita
para a fixture conhecida:

```console
python examples/local-change/demo.py --workspace ../aag-auto-workspace --runtime-dir ../aag-auto-runtime --approve
```

Essa opção autoriza somente a escrita e a verificação dessa demonstração.
O script também observa um teste inicial falhando antes da correção. Essa
execução inicial é feita diretamente pelo harness da fixture; a verificação
posterior passa pela operação governada `process.execute`. Não represente a
checagem inicial como uma reserva AAG.

O flag não é um modelo de autenticação nem um padrão para aprovar pedidos de
origem desconhecida automaticamente. O percurso manual acima mantém a
revisão do pedido concreta e visível.
