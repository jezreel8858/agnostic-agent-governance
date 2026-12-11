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

## Resultados e interpretação

O resultado local associa tentativa, pedido, autorização e evidência. O campo
`verification.kind` identifica o que foi observado: conteúdo de arquivo,
hash, comando nomeado ou relato do operador. A evidência deve ser interpretada
nesse limite. Veja [fronteiras de confiança](../explanation/trust-boundaries.md).
