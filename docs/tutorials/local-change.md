# Tutorial — uma tarefa com alteração e verificação

Este percurso usa o executor local real, SQLite e um check `unittest`. Não
precisa de modelo de IA, conta de provedor ou SDK. A fixture contém uma função
que subtrai quando deveria somar. Uma única proposta congela a correção e o
check que deve validar seu resultado.

## 1. Instalar e preparar a demonstração

Instale o pacote seguindo o [guia de instalação](../how-to/installation.md).
Execute o comando na raiz do checkout, usando diretórios novos fora dele:

```console
python examples/local-change/demo.py --workspace ../aag-demo-workspace --runtime-dir ../aag-demo-runtime
```

O script recusa um workspace ocupado e runtime dentro dele. Cria
`calculator.py`, `test_calculator.py`, `.aag/project.yaml` e `task-request.json`.
Essa criação inicial é a montagem explícita da fixture, não uma operação
emitida por um agente. A alteração posterior passa pelo serviço AAG.

Sem `--approve`, o script prepara a tarefa e para antes da escrita e do check.
A saída JSON apresenta `workspace`, `runtime_dir`, `task_request` e `task`.
A identidade da demonstração é `local-change-demo`, revisão de proposta 1.

```python
def add(left, right):
    return left - right
```

A proposta troca a subtração pela soma. O check `focused-tests` executa o
interpretador do AAG com `-B -m unittest test_calculator`, para verificar
`add(2, 3) == 5`. Tanto o código quanto o teste são inputs declarados; a
configuração do projeto entra automaticamente no manifesto.

## 2. Validar, preparar e revisar

```console
aag --workspace ../aag-demo-workspace --runtime-dir ../aag-demo-runtime doctor --probe
aag --workspace ../aag-demo-workspace --runtime-dir ../aag-demo-runtime validate --kind task_request --file ../aag-demo-workspace/task-request.json
aag --workspace ../aag-demo-workspace --runtime-dir ../aag-demo-runtime task prepare --file ../aag-demo-workspace/task-request.json
```

A validação estrutural não autoriza efeitos. A preparação já foi feita pelo
script; repetir o mesmo pedido recupera sua proposta, sem criar outra tarefa.
Confira no resultado:

- `task_id`, `proposal_revision` e o objetivo.
- `proposal`, incluindo operações concretas, conteúdos, comando efetivo e
  manifestos anterior (`input_manifest`) e esperado (`expected_manifest`).
- `runs`: a operação de aplicação e a verificação nomeada, com seus próprios
  IDs e digests.
- `proposal_digest`, que será aprovado, e `approval`, ainda ausente.
- [`readiness`](../explanation/bounded-change.md#prontidão-antes-de-aprovar),
  com a reserva aplicável, a configuração do check, o executável e as
  entradas declaradas. Confira essas condições antes da aprovação.
- `completion`, ainda ausente, e `current_verification.valid`, ainda falso.

O manifesto unido inclui `calculator.py`, `test_calculator.py` e
`.aag/project.yaml`. Ele não descobre dependências transitivas. Em um projeto
real, declare os módulos, testes e configurações relevantes para o check.

## 3. Aprovar o conjunto finito e executar

Copie o `proposal_digest` real do resultado anterior. Substitua
`PROPOSAL_DIGEST` abaixo por esse valor; não use o digest de outro arquivo,
de um run isolado ou de uma revisão anterior.

```console
aag --workspace ../aag-demo-workspace --runtime-dir ../aag-demo-runtime task approve local-change-demo --revision 1 --digest PROPOSAL_DIGEST
aag --workspace ../aag-demo-workspace --runtime-dir ../aag-demo-runtime task execute local-change-demo --revision 1
aag --workspace ../aag-demo-workspace --runtime-dir ../aag-demo-runtime task status local-change-demo --revision 1
```

A aprovação abrange apenas os pedidos preparados daquela revisão: esta
escrita e este check, sobre as entradas vinculadas. Não permite incluir
outros comandos nem repetir um check falho indefinidamente. O operador
precisa revisar também o código executado pelo teste, que herda suas
permissões do sistema operacional e não é isolado por um sandbox do AAG.

A aprovação pressupõe um contexto local confiável, sem autenticar uma pessoa.
Ela não é uma ferramenta MCP. Veja as
[fronteiras de confiança](../explanation/trust-boundaries.md).

## 4. Interpretar a conclusão

Na execução bem-sucedida desta fixture, o resultado esperado é:

- `status: completed`.
- `completion` com identidade da tarefa, digest da proposta, digest do
  manifesto, IDs dos runs e instante de verificação.
- `current_verification.valid: true`, com observação das entradas atuais.
- Evidência do check `focused-tests` com exit code zero.

A escrita possui sua evidência de integridade; o check possui sua evidência
observada de execução. A tarefa associa ambos ao conteúdo previsto. O teste
cobre o comportamento que ele exerce, não a correção completa de qualquer
programa que use a função.

## 5. Observar a invalidação após o teste

Como exercício opcional na fixture descartável, abra `calculator.py` e
acrescente um comentário depois da conclusão. Consulte novamente:

```console
aag --workspace ../aag-demo-workspace --runtime-dir ../aag-demo-runtime task status local-change-demo --revision 1
```

A conclusão histórica permanece em `completion`, mas a correspondência com
o conteúdo atual deixa de ser válida. Leia `current_verification.reasons`.
Mesmo uma mudança sem efeito semântico altera os bytes vinculados; o runtime
não reaproveita o resultado antigo como um novo teste.

Para corrigir, ampliar ou tentar novamente uma tarefa, prepare a revisão
seguinte com as pré-condições atuais e o conjunto completo de mudanças e
checks pretendidos. Revise e autorize seu novo digest. Não reescreva a
proposta anterior nem ajuste hashes automaticamente para ocultar uma
alteração externa.

## 6. Retomar com a mesma identidade

Reabrir a CLI ou o host não exige reconstruir o trabalho em memória: consulte
`task status` com o mesmo `task_id` e `proposal_revision`. A execução pode
continuar operações ainda não iniciadas, desde que a proposta e suas entradas
continuem elegíveis. Ela não repete runs terminais nem efeitos incertos.

Uma falha exige decisão sobre uma nova proposta; uma interrupção com efeito
incerto exige reconciliação. Consulte [recuperação](../how-to/recovery.md)
antes de criar novas operações. Para exercitar o percurso no editor, use o
[roteiro de pilotos](../how-to/bounded-change-host-pilot.md).

## Demonstração automática explicitamente autorizada

Em diretórios novos, o mesmo script aceita uma autorização expressa para a
fixture conhecida:

```console
python examples/local-change/demo.py --workspace ../aag-auto-workspace --runtime-dir ../aag-auto-runtime --approve
```

O flag aprova somente a tarefa preparada por essa demonstração. O script
executa e consulta o mesmo serviço compartilhado da CLI/MCP; seu único check
é o teste focal configurado. Não executa uma suíte de projeto nem um teste
inicial fora do fluxo governado. O comando retorna falha se não houver uma
conclusão com verificação atual válida.

Esse flag não é um padrão para aprovar pedidos de origem desconhecida. O
percurso manual permite revisar concretamente a proposta antes do aceite.
