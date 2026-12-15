# Fontes do sincronizador para consultas governadas

O AAG lê os arquivos já produzidos pelo `notebooklm-codebase-sync` e resolve os
IDs autorizados antes de preparar a consulta. O pedido do modelo seleciona
aliases de projetos e revisões; não fornece notebook ou IDs remotos arbitrários.
O leitor não extrai código, executa o sincronizador ou publica fontes.

Esta referência corresponde aos formatos examinados no
[baseline 075fd385](https://github.com/jezreel8858/notebooklm-codebase-sync/tree/075fd385c523eaeacc08134c2e1230c0900b9192)
e na
[develop 692d8a24](https://github.com/jezreel8858/notebooklm-codebase-sync/tree/692d8a24fdd678468f5d5dd987a501f6febf36ae).
Isso não identifica a versão instalada na máquina do operador. Os contratos
upstream estão em interfaces TypeScript e validações do código, sem um JSON
Schema público desses documentos.

## Arquivos consumidos

| Arquivo real | Campos relevantes | Uso no AAG |
| --- | --- | --- |
| `manifest.json` da geração | `artifact_schema_version`, `repo_identity`, `branch`, `snapshot_type`, `commit`, `snapshot_id`, `generation_id`, `artifacts`, `inventory`, `evidence`, `coverage`, `integrations` quando presente | Identifica revisão, artefatos canônicos, seleção e coordenadas publicadas. |
| Arquivo de estado configurado no sync | Mapa por chave de tarefa; cada registro tem `state_version`, `status`, `notebookId`, `generationId`, `snapshotId`, `fingerprint` e `active` | Associa cada `artifactKey` ao `sourceId` remoto confirmado. O nome padrão upstream é `.pipeline-state.json`. |
| `catalog.json` de integrações | `schemaVersion`, `notebookId`, `environment`, `fingerprint`, `projects`, `unavailableProjects` | Delimita participantes, revisões e ambiente do conjunto. |
| `publication.json` ao lado do catálogo | `fingerprint`, `complete`, `status`, `projects` com `confirmed` e `generationId` | Registra a confirmação conjunta observada pelo sincronizador. Esse arquivo não tem campo de versão ou timestamp próprio. |
| Markdown indicado em `artifacts[].localPath` | Bytes cujo SHA-256 é `artifacts[].digest` | Confere a integridade do artefato canônico local. |
| Arquivos originais no `checkout_root` configurado | Caminhos e hashes registrados no inventário | Confere citações decisivas em arquivos locais, quando suas coordenadas foram fornecidas. |

O leitor aceita manifesto nas versões **1 e 2**, estado de publicação **2** e
catálogo de integrações **1**. Versão desconhecida é recusada. Não é suficiente
renomear um JSON de outro formato para esses nomes.

Na organização padrão upstream, os manifestos ficam em
`repos/.artifacts/<tarefa>/<geração>/manifest.json`; catálogo e recibo ficam em
`repos/.integrations/<conjunto>/`. A configuração do AAG aponta para os caminhos
efetivos. Copie a chave de tarefa do mapa de estado e o caminho da geração
registrado pelo sincronizador; não os deduza pelo título da fonte. Consulte a
[geração e leitura dos manifestos](https://github.com/jezreel8858/notebooklm-codebase-sync/blob/692d8a24fdd678468f5d5dd987a501f6febf36ae/src/application/generation/artifacts.ts)
e a
[gravação do recibo conjunto](https://github.com/jezreel8858/notebooklm-codebase-sync/blob/692d8a24fdd678468f5d5dd987a501f6febf36ae/src/application/pipeline/pipeline.ts).

## Configuração confiável do operador

Use o `config.toml` local selecionado pelo AAG, **fora do workspace consumidor**.
A consulta recusa configurações dentro dele. Caminhos relativos são resolvidos
a partir do diretório desse arquivo; o leitor recebe caminhos absolutos. O
exemplo é ilustrativo: substitua executável, notebook, chaves de tarefa,
repositórios e caminhos pelos valores reais. Ele não instala nem autentica
o servidor NotebookLM.

```toml
[knowledge.connections.notes]
destination_id = "nome-operador"

[knowledge.connections.notes.provider]
adapter = "notebooklm-mcp"
transport = "stdio"
command = "/opt/notebooklm/bin/notebooklm-mcp"
args = []
contract_version = "0.16.9"
package_version = "0.18.2"
poll_interval_seconds = 2

[knowledge.connections.notes.limits]
max_question_bytes = 16384
max_timeout_seconds = 300
max_output_bytes = 32768
max_calls = 101

[knowledge.connections.notes.catalog]
adapter = "notebooklm-codebase-sync"
notebook_id = "NOTEBOOK_ID_REAL"
state_file = "/dados/sync/.pipeline-state.json"
catalog_file = "/dados/sync/repos/.integrations/CONJUNTO/catalog.json"
publication_file = "/dados/sync/repos/.integrations/CONJUNTO/publication.json"

[knowledge.connections.notes.catalog.projects."orders.frontend"]
state_key = "CHAVE_EXATA_DO_ESTADO_FRONTEND"
manifest_file = "/dados/sync/repos/.artifacts/TAREFA_FRONTEND/GERACAO/manifest.json"
checkout_root = "/dados/checkouts/orders-frontend"
repo_identity = "https://github.com/exemplo/orders-frontend.git"

[knowledge.connections.notes.catalog.projects."orders.backend"]
state_key = "CHAVE_EXATA_DO_ESTADO_BACKEND"
manifest_file = "/dados/sync/repos/.artifacts/TAREFA_BACKEND/GERACAO/manifest.json"
checkout_root = "/dados/checkouts/orders-backend"
repo_identity = "https://github.com/exemplo/orders-backend.git"
```

O executável `notebooklm-mcp` é uma entrada declarada pelo
[pacote comunitário](https://github.com/jacob-bd/gemini-notebook-mcp-cli/blob/4b6fb9513cb57e639b4d69d84b6ccf32866b93a9/pyproject.toml).
O caminho precisa identificar a instalação escolhida pelo operador.
`package_version` é sua declaração; a identificação do servidor no handshake
MCP não prova a versão do pacote Python. As versões de pacote admitidas pela
configuração são `0.16.9` e `0.18.2`, usando o contrato qualificado `0.16.9`.
Isso não declara um piloto nativo concluído.

No Windows, use paths locais e strings literais TOML quando houver barras:

```toml
command = 'D:\Ferramentas\notebooklm\Scripts\notebooklm-mcp.exe'
state_file = 'D:\Dados\sync\.pipeline-state.json'
```

Essas linhas pertencem às respectivas tabelas do exemplo completo. No macOS,
substitua os caminhos absolutos pela instalação e pelos diretórios escolhidos;
não há dependência de uma unidade ou pasta fixa.

As variáveis em `env` e os headers de uma conexão HTTP, quando configurados,
pertencem à configuração confiável. Não vêm do pedido do modelo. O modo stdio
força `NOTEBOOKLM_DISABLE_HEADLESS_REFRESH=1`, `NOTEBOOKLM_RPC_TRANSPORT=http`
e `NOTEBOOKLM_RATE_LIMIT_MAX_RETRIES=0`; a operação não deve automatizar
recuperação de autenticação. Não inclua credenciais no pedido, no manifesto,
em fixtures ou em documentos versionados.

`catalog_file` e `publication_file` são opcionais **juntos** para a consulta
de um único projeto. Sem eles, o AAG não alega confirmação conjunta nem
completude entre projetos. Uma consulta que seleciona mais de um projeto exige
os dois arquivos. O sincronizador só produz esse recibo quando o escopo de
integrações foi configurado; sua ausência não deve ser preenchida com um JSON
fabricado.

## Vínculo entre fonte, revisão e publicação

Para cada projeto selecionado, o leitor confere:

1. A identidade `repo_identity` do manifesto contra o mapeamento do operador.
2. A revisão-alvo contra o `commit` completo, quando presente; para snapshot
   local sem commit, contra `snapshot_id`. Branch, horário ou título não
   substituem essa identidade. O modo `historical` também exige a revisão
   publicada explicitamente, sem liberar uma divergência arbitrária.
3. O registro de estado `OK`, sem pendência, com notebook, geração, snapshot,
   commit e fingerprint correspondentes.
4. A correspondência completa entre `artifacts` e `active`. Cada entrada ativa
   precisa estar `confirmed` e associar o artefato ao seu `sourceId`,
   geração, snapshot e digest.
5. O hash dos bytes do Markdown canônico. O digest upstream exclui o envelope
   de transporte adicionado ao upload; não é um hash do texto integral
   recuperado remotamente do NotebookLM.
6. Quando configurados, o catálogo e o recibo precisam concordar entre si e com
   o estado atual dos participantes. Um projeto indisponível, uma geração
   divergente ou `complete: false` impede tratar o conjunto como confirmado.

`artifactKey` não é uma identidade global: partes de projetos diferentes podem
ter a mesma chave. O join mantém projeto, geração e artefato separados. Os
campos do manifesto usam predominantemente `snake_case`; o estado e o catálogo
usam `camelCase`. O AAG consome esses campos reais, sem exigir um novo exportador.

O
[contrato de estado](https://github.com/jezreel8858/notebooklm-codebase-sync/blob/692d8a24fdd678468f5d5dd987a501f6febf36ae/src/domain/publication.ts)
e o
[publicador](https://github.com/jezreel8858/notebooklm-codebase-sync/blob/692d8a24fdd678468f5d5dd987a501f6febf36ae/src/application/publication/publisher.ts)
registram confirmação de identidade, prontidão e marcador remoto. Essa
observação passada não garante que uma fonte continua acessível no momento
da consulta. `uploadedAt` é o momento do upload, não o horário de uma
revalidação posterior. Não há inferência de atualidade por data de modificação.

## Resultados, mudanças e cobertura

`resolve_sources` devolve `query_allowed`, `diagnostics`, `publication`,
`projects`, `sources` e `source_ids`. `inputs` registra paths e hashes dos
arquivos lidos; `config_digest` identifica o mapeamento efetivo. O `digest` da
resolução é determinístico e exclui somente `observed_at`. O adaptador mantém
caminhos e formatos internos no leitor. O serviço congela o digest e a
projeção com coleção, fontes, revisão observada, cobertura e proveniência.
Revalida essa seleção antes da execução.

Arquivo ausente, versão desconhecida, fonte sem identidade suficiente,
publicação parcial, revisão divergente, recibo incoerente e digest de artefato
inválido produzem diagnósticos e impedem a consulta. O leitor relê os metadados
ao final para detectar mudanças durante a resolução. Isso não cria uma
transação compartilhada com o sincronizador ou com o NotebookLM.

Cobertura desconhecida ou incompleta fica explícita e pode acompanhar uma
consulta útil. `not_exported`, `graph_only`, padrões não suportados e campos
dinâmicos não resolvidos limitam o que se pode concluir. Uma publicação
confirmada não significa que todos os arquivos do repositório foram exportados
ou que toda integração foi descoberta.

O relatório atual usa `current_verification.kind =
"configured_sources_and_cited_files"`. Revalida configuração, fontes e citações
armazenadas; se uma citação antes confirmada regredir, acrescenta
`cited_content_changed`. O resultado histórico permanece em `run.result`.
Essa observação não declara que todo o checkout está limpo, que a branch remota
continua no mesmo commit ou que as conclusões semânticas estão corretas.
`valid: true` também não transforma citações já não confirmadas em confirmadas.

## Conferência mecânica de citações

O verificador recebe os campos normalizados `source_id` e, quando disponíveis,
`citation_number`, `quoted_text`, `path`, `start_line`, `end_line` e
`repo_identity`. Um ID de fonte, número de citação ou `chunk_id` opaco sem
coordenadas verificáveis permanece **não confirmado**. O AAG não inventa o
arquivo ou as linhas a partir da plausibilidade do texto.

O adapter NotebookLM qualificado normaliza ID, número e texto da referência;
não extrai `path`, linhas ou identidade do repositório a partir da prosa.
Essas referências normalmente não bastam para confirmação automática.
`consultation verify` permite fornecer coordenadas encontradas no código
para uma referência observada. O resultado identifica a origem
`caller_proposal` e confere o manifesto congelado, sem atribuir ao provider
as coordenadas propostas. Consulte o
[passo de conferência do tutorial](../tutorials/knowledge-consultation.md).

Para obter `verification.status = "verified_coordinates"`, a referência deve
pertencer aos IDs selecionados, ter um intervalo publicado compatível, apontar
para arquivo incluído e ter seu literal conferido contra bytes locais com o
SHA-256 registrado. Linhas são as linhas físicas originais, não as linhas do
Markdown consolidado. A comparação de apresentação retira BOM e representa
CRLF como LF, preservando espaços; continuações longas respeitam os offsets
UTF-16 do manifesto.

Uma fonte do projeto A pode conter evidência de B em
`integrations.facts`, `relations` ou `diagnostics`. Nesses casos, o verificador
considera o span publicado, o manifesto e arquivo local do projeto citado e
a presença do marcador na parte canônica. O repositório citado precisa
identificar uma revisão selecionada sem ambiguidade. O leitor não interpreta
de novo a relação nem reexecuta a extração.

`verified_coordinates` confirma a correspondência mecânica observada.
`semantic_support` permanece `not_evaluated`: trecho existente pode ser
irrelevante para a hipótese de bug. O resultado não aprova uma alteração,
executa teste ou satisfaz critério de conclusão de tarefa.

A conferência suplementar é somente leitura e não persiste as coordenadas
em `run.result`. Por isso, o status não passa a observar essas propostas;
execute `consultation verify` novamente para atualizar essa observação.

Os
[critérios upstream](https://github.com/jezreel8858/notebooklm-codebase-sync/blob/692d8a24fdd678468f5d5dd987a501f6febf36ae/eval/README.md)
separam coordenadas, literal e revisão humana. Seu avaliador é específico dos
12 casos originais; a
[avaliação de integrações](https://github.com/jezreel8858/notebooklm-codebase-sync/blob/692d8a24fdd678468f5d5dd987a501f6febf36ae/eval/integrations/README.md)
não transforma sucesso de testes determinísticos em qualidade observada de
respostas de um LLM.

## Limites desta implementação

| Entrada ou trabalho | Limite |
| --- | --- |
| Projetos na allowlist de uma conexão | 256 |
| Projetos por consulta | 16 |
| Fontes remotas selecionadas | 256 |
| Cada arquivo JSON do sincronizador | 16 MiB |
| Inventário e lista de evidências de um manifesto | 50.000 entradas em cada lista |
| Artefato canônico individual | 200 MiB |
| Bytes de artefatos lidos por resolução ou conferência de citações | 256 MiB no total |
| Arquivo original para conferência local | 8 MiB |
| Citações por resposta | 64 |
| Literal de uma citação | 64 KiB |
| Intervalo de uma citação | Até 1.000 linhas |
| Documento público de coordenadas propostas | 128 KiB |

Exceder um limite não amplia automaticamente o escopo ou o orçamento. A
consulta recebe diagnóstico, ou a citação permanece não confirmada, conforme
a etapa. Paths de artefatos e spans precisam ser relativos e portáveis; não
podem escapar de suas raízes. A verificação de arquivos rejeita links e
reparse points dentro do território observado. Isso não substitui isolamento
do sistema operacional contra outro processo que controle os diretórios.

Os testes do leitor usam arquivos no formato real com dados sintéticos e
revisões identificadas. Não há conta NotebookLM envolvida nesses testes e
eles não declaram homologação de sessões nativas nem economia de créditos.
O [guia operacional](../how-to/governed-knowledge.md) descreve transporte,
recuperação, piloto real e medições ainda necessárias.
