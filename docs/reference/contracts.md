# Contratos públicos

Os schemas JSON Schema 2020-12 ficam em
[`src/aag/contracts/v1/`](../../src/aag/contracts/v1/) e são distribuídos no
wheel. A validação usa os recursos empacotados; não depende de buscar schemas
na rede.

| Contrato | Responsabilidade |
|---|---|
| `operation_request` | Identidade, capability, efeito, alvos e parâmetros do pedido. |
| `policy` | Efeitos permitidos, paths protegidos, controles e aprovação. |
| `host_capabilities` | Host, superfície, versão, plataforma, capacidades e controles declarados. |
| `authorization` | Autorização emitida pela aplicação para o digest de um pedido. |
| `decision` | Decisão `allow`, `require_approval` ou `deny`, com razões e obrigações. |
| `pack_manifest` | Identidade e caminhos exatos dos recursos de um pack empacotado. |
| `workflow` | Sequência declarativa de capabilities, skills e evidências de conclusão. |
| `run` | Pedido persistido, snapshots, estado, revisão e detalhes opcionais da resposta. |
| `operation_result` | Resultado observado, evidências, verificação e detalhes de erro. |
| `task_request` | Objetivo, revisão da proposta, alterações e checks declarados de uma tarefa. |
| `input_manifest` | Identidade e hashes dos arquivos abrangidos por uma observação de entradas. |
| `task` | Proposta preparada, aprovação, runs, conclusão histórica e verificação atual. |

Todos os contratos públicos exigem `schema_version` com a string `"1"`,
inclusive os envelopes `run` e `operation_result`. Essa versão é distinta
da versão do pacote e do banco. Valores aninhados também preservam a versão
de seus respectivos contratos. Campos desconhecidos são rejeitados.
Referências entre schemas são resolvidas
por um registro local empacotado, sem recuperação de schemas na rede. O domínio
aplica invariantes adicionais; validação de schema não concede permissão.

## Pedido de leitura

```json
{
  "schema_version": "1",
  "request_id": "read-example-1",
  "capability": "workspace.read",
  "effect": "read",
  "targets": ["example.txt"],
  "parameters": {}
}
```

Os alvos são paths lógicos relativos, com `/` como separador. Precisam apontar
para arquivos regulares permitidos no workspace. Caminhos absolutos, traversal
e links que ultrapassem a fronteira suportada são rejeitados.

## Pedido de escrita

```json
{
  "schema_version": "1",
  "request_id": "create-example-1",
  "capability": "workspace.write",
  "effect": "write",
  "targets": ["example.txt"],
  "parameters": {
    "changes": [
      {
        "path": "example.txt",
        "before_sha256": null,
        "content": "Conteúdo aprovado.\n"
      }
    ]
  }
}
```

`before_sha256: null` exige que o arquivo não exista. Para alterar um arquivo,
informe o SHA-256 dos bytes anteriores, em hexadecimal minúsculo, obtido na
leitura. Os paths em `changes` devem corresponder exatamente aos `targets`,
sem duplicatas. O executor admite de 1 a 32 mudanças; cada conteúdo UTF-8
tem limite de 1 MiB. O pai do arquivo deve existir.

A verificação posterior compara os hashes dos bytes escritos. O resultado
declara `semantic_review: false` e `tests_executed: false`; essa operação não
executa testes de software implicitamente.

Uma atualização prepara conteúdo em staging e substitui o arquivo existente
por `replace`. A criação de um arquivo novo usa criação exclusiva (`O_EXCL`)
para não sobrescrever um arquivo criado concorrentemente. Uma interrupção
durante a criação pode deixar conteúdo parcial; o readback e a reconciliação
determinam o resultado observado. Não há atomicidade entre vários arquivos.

## Pedido de verificação por comando

```json
{
  "schema_version": "1",
  "request_id": "check-example-1",
  "capability": "process.execute",
  "effect": "execute",
  "targets": ["test_calculator.py"],
  "parameters": {"check": "focused-tests"}
}
```

O check precisa estar definido no manifesto. `prepare` associa o pedido ao
`argv`, timeout e digest da configuração. A aprovação se refere a esse pedido
enriquecido. `targets` identifica o escopo declarado; não limita por si só
as permissões do processo. O comando herda o acesso do operador no SO.

## Controles adicionais

O pedido pode incluir `required_controls`, uma lista sem duplicatas. Se o
host não declara um controle exigido, a política deve negar a operação. O
cliente não pode converter uma capability ausente em autorização adicionando
um campo à mensagem.

`external_write` existe no vocabulário público de efeitos, mas não há executor
de mutação remota na base. A enumeração não representa suporte funcional a
uma operação.

## Pedido de tarefa bounded-change

Uma tarefa reúne alterações e checks em uma proposta revisável. O exemplo
abaixo pressupõe que `test_calculator.py` e o check `focused-tests` já existam;
`calculator.py` será criado pela alteração:

```json
{
  "schema_version": "1",
  "task_id": "create-calculator",
  "proposal_revision": 1,
  "objective": "Criar a função de soma e verificar seu comportamento focal.",
  "workflow": "bounded-change",
  "changes": [
    {
      "path": "calculator.py",
      "before_sha256": null,
      "content": "def add(left, right):\n    return left + right\n"
    }
  ],
  "checks": [
    {
      "name": "focused-tests",
      "inputs": ["calculator.py", "test_calculator.py"]
    }
  ]
}
```

Todos esses campos são obrigatórios. `proposal_revision` é inteiro positivo
e a primeira proposta de um `task_id` usa 1. A mesma identidade com o mesmo
conteúdo é idempotente; ela não pode designar outro pedido. Uma nova proposta
usa a revisão seguinte e substitui a anterior como atual, preservando seu
histórico. Uma autorização não é transportada para a nova revisão.

`changes` usa as mesmas pré-condições e conteúdos da escrita estruturada.
`checks[].name` referencia a configuração confiável do projeto; `inputs`
declara arquivos de código, testes e configurações relevantes. O serviço
forma um manifesto conservador unido com todas as alterações, todos os inputs
e `.aag/project.yaml`. Não descobre dependências transitivas.

Na proposta normalizada, `operations` contém os pedidos exatos dos runs,
`input_manifest` registra a situação anterior e `expected_manifest` identifica
o conteúdo esperado após a aplicação. O digest da proposta vincula os pedidos
e essas entradas. O comando efetivo e seu timeout estão resolvidos antes do
aceite. Mudanças de entradas relevantes invalidam o vínculo; não atualizam
automaticamente uma autorização existente.

Nos checks gerados pela tarefa, `targets` delimita os arquivos alterados.
Os inputs de evidência podem incluir outros arquivos somente para observação;
incluí-los no manifesto não concede autorização para modificá-los. O processo
continua herdando permissões do SO, sem sandbox do AAG.

Cada `input_manifest` contém `schema_version: "1"` e `files`, com entradas
`path`, `exists`, `sha256` e `bytes`. Um arquivo ausente tem `exists: false`,
hash `null` e zero bytes; isso representa uma pré-condição de criação, não
um arquivo vazio existente. Os paths são ordenados e a identidade deriva do
conteúdo canônico do manifesto. A observação admite até 257 arquivos e 1 MiB
por arquivo nesta entrega.

## Resultado de tarefa

O relatório apresenta `proposal_digest`, `proposal`, `approval`, `runs`,
`completion` e `current_verification`, além da identidade e do estado. Cada
item de `runs` contém `position`, `role` (`apply` ou `verify`) e o `run` completo.
`approval` identifica o aceite da proposta; cada run mantém sua autorização
exata derivada desse aceite.

Quando a tarefa termina com evidência suficiente, `status` é `completed` e
`completion` contém:

- `schema_version: "1"` e `kind: "bounded_change_v1"`.
- `task_id`, `proposal_revision` e `proposal_digest`.
- `manifest_digest`, `run_ids` e `verified_at`.

Essa conclusão é histórica. `current_verification` informa `valid`, `reasons`,
`observed_at` e `manifest` (ou `null` quando indisponível). Um `completion`
presente não garante `valid: true`: alterações posteriores, nova proposta ou
evidência insuficiente precisam permanecer distinguíveis.

O sucesso de uma escrita por hash não substitui o resultado observado dos
checks exigidos. Um relato manual do operador também não é evidência de teste.
Um check que modifica inputs abrangidos não produz verificação válida daquele
conteúdo. Veja [a explicação do ciclo](../explanation/bounded-change.md).

## Resultados e interpretação

O resultado local associa tentativa, pedido, autorização e evidência. O campo
`verification.kind` identifica o que foi observado: conteúdo de arquivo,
hash, comando nomeado ou relato do operador. A evidência deve ser interpretada
nesse limite. Veja [fronteiras de confiança](../explanation/trust-boundaries.md).
