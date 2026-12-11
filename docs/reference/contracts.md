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
| `consultation_request` | Pergunta, conexão autorizada, aliases de projetos, revisões e orçamento. |
| `consultation_report` | Run, proveniência, análise consultiva e validade atual delimitada. |
| `citation_proposals` | Coordenadas explícitas propostas para referências observadas. |
| `citation_report` | Conferência suplementar de coordenadas, com origem, digest e limites. |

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

Os alvos das operações locais são paths lógicos relativos, com `/` como separador. Precisam apontar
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

`external_write` é suportado para `knowledge.query`. Representa transmissão
da pergunta, possível histórico e consumo de quota, sem autorizar upload,
alteração ou exclusão de fontes. Outras capabilities não recebem suporte
remoto pela presença dessa enumeração.

## Consulta governada

O pedido público `consultation_request` exige `schema_version`, `request_id`,
`task_id`, `connection_id`, `project_ids`, `target_revisions` e `question`.
`task_revision`, `mode`, `previous_run_id` e `budget` são opcionais.
Veja o [payload completo](../tutorials/knowledge-consultation.md).

| Campo | Regra |
| --- | --- |
| `request_id` e `task_id` | De 1 a 128 caracteres, conteúdo não vazio e sem controles. |
| `task_revision` | Inteiro positivo; correlação, sem criar tarefa executável. |
| `connection_id` | Alias de conexão local confiável. |
| `project_ids` | De 1 a 16 aliases únicos, presentes na allowlist da conexão. |
| `target_revisions` | Exatamente uma revisão por projeto selecionado: commit completo de 40/64 hex ou snapshot local sem commit. |
| `question` | Texto não vazio; até 65.536 caracteres no schema e teto UTF-8 adicional da conexão. |
| `mode` | `current` por padrão; `historical` também exige correspondência exata de revisão. |
| `previous_run_id` | Continuação de resposta observada na mesma tarefa, revisão, configuração e escopo. |
| `budget` | `timeout_seconds`, `max_output_bytes` e `max_polls` limitados pela conexão. |

A aplicação transforma esse documento em uma `OperationRequest` de
`knowledge.query`, `effect: "external_write"`, `targets: []` e
`remote: {connection_id, notebook_id, source_ids}`. A lista remota tem de
1 a 256 IDs. Notebook e fontes vêm da resolução de arquivos configurados;
não são escolhidos livremente no pedido público.

O digest vincula a operação normalizada completa: pergunta, orçamento,
conexão, fontes, revisões, conversa aplicável e controles. O serviço exige
`remote_scope`, `source_provenance`, `response_budget` e
`result_observation`, além da aprovação exata. Campos remotos não alteram
o digest de operações locais que os omitem.

Repetir `request_id` com o mesmo pedido preserva idempotência. Mudar o
conteúdo exige outra identidade; não reutilize uma autorização para uma
pergunta ou seleção diferente.

## Resposta consultiva e atualidade

`consultation_report` contém `status`, `run` e `consultation`. Este último
informa tarefa/revisão de correlação, digests de pergunta e escopo, provider,
proveniência, análise ou `null` e `authority: "consultative_only"`.
O resultado histórico fica em `run.result`.

`current_verification` declara `kind: "configured_sources_and_cited_files"`,
`valid`, `reasons` e `observed_at`. O status revalida a configuração e as
fontes, e confere novamente as citações armazenadas. Uma referência antes
confirmada que deixou de corresponder acrescenta `cited_content_changed`.
O histórico continua preservado; essa observação não verifica todo o HEAD
nem garante que todas as referências tenham coordenadas confirmadas.

`analysis` conserva resposta, citações, conversa, truncamento, lacunas e
métricas. `semantic_support` é `not_evaluated`. O orçamento limita JSON UTF-8
de resposta e citações após metadados locais; não promete limite de mensagem
de transporte, memória do SDK ou cobrança.

## Coordenadas propostas

`citation_proposals` contém `schema_version: "1"` e de 1 a 64 entradas em
`citations`. Cada entrada exige `source_id`, `quoted_text`, `path`,
`start_line` e `end_line`; `repo_identity` e `citation_number` são opcionais.
O documento completo é limitado a 128 KiB. Semântica de paths, spans e
literais está na [referência de fontes](knowledge-sources.md).

Só uma consulta `succeeded` com resposta observada aceita a conferência
suplementar. O ID e, quando informado, o número precisam aparecer nas
referências persistidas; caso contrário a citação permanece não confirmada.
O manifesto usado é o congelado no pedido e o hash local precisa coincidir.

`citation_report` associa `run_id`, `request_digest` e `proposal_digest` às
citações conferidas, com `observed_at`, `truncated` e `citations_omitted`.
`coordinate_origin: "caller_proposal"` distingue coordenadas propostas das
referências brutas. O relatório não altera o run nem persiste um novo check.
Sua autoridade continua consultiva; é necessário repetir a leitura para
observar mudanças posteriores.

## Resultados e interpretação

O resultado local associa tentativa, pedido, autorização e evidência. O campo
`verification.kind` identifica o que foi observado: conteúdo de arquivo,
hash, comando nomeado ou relato do operador. A evidência deve ser interpretada
nesse limite. Veja [fronteiras de confiança](../explanation/trust-boundaries.md).
