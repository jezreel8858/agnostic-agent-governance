# Consultar conhecimento externo com escopo e aprovação

Neste tutorial, você prepara uma pergunta sobre código já publicado,
aprova o envio exato, recebe uma análise consultiva e confere uma referência
decisiva. O exemplo usa o NotebookLM como provedor e os artefatos do
`notebooklm-codebase-sync` como catálogo de fontes. São integrações opcionais.
Para uma tarefa local, siga o [percurso local](local-change.md) sem configurar
essas integrações.

A CLI e o MCP do AAG compartilham a preparação, a execução e a recuperação
da consulta. A aprovação cabe ao operador pela CLI. A consulta não sincroniza
fontes nem implementa uma correção.

## 1. Preparar a instalação e as fontes

Para reproduzir esta combinação, prepare os seguintes itens.

- AAG com o extra MCP. Execute `python -m pip install ".[mcp]"` no checkout do AAG.
- Um servidor `notebooklm-mcp` instalado separadamente e autenticado pelo
  operador, com a versão declarada na configuração.
- Manifestos, artefatos e estado de publicação reais do sincronizador.
- Um checkout com os arquivos originais da revisão consultada.
- Um `config.toml` confiável, **fora do workspace consumidor**, seguindo o
  [exemplo de configuração das fontes](../reference/knowledge-sources.md).

No exemplo, a conexão `notes` identifica o destino configurado pelo operador.
Em `knowledge.connections.notes.provider`, selecione `notebooklm-mcp`. Em
`knowledge.connections.notes.catalog`, selecione `notebooklm-codebase-sync`
e confira o ID do notebook e o mapeamento do projeto `orders.backend`.
Para consultar mais de um projeto, configure também os arquivos de catálogo
de integração e recibo conjunto. Selecione somente os projetos necessários.

Nos comandos, substitua `WORKSPACE`, `RUNTIME` e `CONFIG` pelos respectivos
caminhos. `RUNTIME` e `CONFIG` ficam fora de `WORKSPACE`. Use aspas em
caminhos com espaços. Execute `init` somente se faltar o manifesto AAG.

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG init --project-id orders-investigation
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG doctor
```

`doctor` mostra os caminhos e as capacidades locais. Ele não testa o login
do NotebookLM nem prova que as fontes continuam acessíveis remotamente.

## 2. Delimitar a pergunta

Salve o modelo abaixo como `consultation.json` em uma pasta de trabalho do
operador. Ajuste os aliases de conexão e projeto conforme o `config.toml`.
Substitua `<COMMIT_HEX_COMPLETO>` pela revisão publicada no manifesto antes
de validar o arquivo.

```json
{
  "schema_version": "1",
  "request_id": "orders-bug-001-question-1",
  "task_id": "orders-bug-001",
  "task_revision": 1,
  "connection_id": "notes",
  "project_ids": ["orders.backend"],
  "target_revisions": {
    "orders.backend": "<COMMIT_HEX_COMPLETO>"
  },
  "mode": "current",
  "question": "Na revisão selecionada, onde a criação de pedidos valida um identificador duplicado? Responda de forma concisa, separe fatos, hipóteses e lacunas, cite até três fontes e sugira os arquivos a conferir. Não afirme que testes foram executados.",
  "budget": {
    "timeout_seconds": 120,
    "max_output_bytes": 16384,
    "max_calls": 61
  }
}
```

Use commit completo de 40 ou 64 caracteres hexadecimais. Somente um snapshot
local sem commit usa `snapshot_id`. Não use nome de branch ou data como revisão.
`target_revisions` deve conter exatamente os projetos selecionados. Para
dois projetos, acrescente o segundo alias e sua revisão própria.

`task_id` e o campo opcional `task_revision` identificam a investigação.
Eles não criam uma tarefa `bounded-change` nem alteram sua conclusão.
O orçamento de 61 chamadas admite um início e até 60 observações neste
adaptador, dentro do prazo e dos tetos da conexão. Confira se o destino
pode receber todos os dados da pergunta.

## 3. Preparar e revisar o pedido congelado

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG validate --kind consultation_request --file consultation.json
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG consultation prepare --file consultation.json
```

A preparação resolve as referências pelo catálogo e persiste o pedido
sem enviar a pergunta. No `consultation_report`, copie **`run.run_id`
e `run.request_digest`**.

Antes de aprovar, confira os campos do pedido normalizado.

- Pergunta, orçamento, tarefa e revisão de correlação.
- Em `run.request.remote`, a conexão `connection_id`, o destino
  `destination_id`, a referência da coleção `collection_ref` e a lista
  explícita de fontes `source_ids`. Nesta combinação, verifique se a coleção
  identifica o notebook configurado e se as fontes pertencem à publicação
  pretendida.
- Repositórios, commits/snapshots e gerações em `consultation.provenance`.
- Diagnósticos de cobertura e ausência de bloqueio de publicação.
- `status: "pending_approval"` para o efeito externo.

Uma publicação parcial, uma revisão divergente ou um arquivo inválido
impedem a preparação. Se os adaptadores forem incompatíveis, revise a
conexão com o operador. O AAG não tenta consultar outro destino. Cobertura
limitada pode acompanhar uma consulta válida. A ausência de uma referência
no corpus não demonstra que o comportamento inexiste.

## 4. Aprovar e executar

O operador substitui `RUN_ID` e `REQUEST_DIGEST` pelos valores da preparação.

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG approve RUN_ID --digest REQUEST_DIGEST
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG consultation execute RUN_ID
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG consultation status RUN_ID
```

A aprovação cobre o pedido exato, incluindo a pergunta, o orçamento,
os parâmetros resolvidos, o destino, as fontes e as revisões. Alterar o
vínculo com os adaptadores, a configuração ou a publicação exige nova
preparação e aprovação. O efeito `external_write` reconhece transmissão
da pergunta, consumo de cota e possível histórico remoto.

`succeeded` indica conclusão da consulta. Para avaliar a hipótese, leia
`consultation.analysis.answer`, `citations`, `gaps`, `truncated` e `metrics`.
`authority` continua `consultative_only`.
Saídas truncadas podem omitir qualificações e referências.

O NotebookLM inicia uma conversa nova. Para continuar a investigação,
confira se há `consultation.analysis.continuation_ref` em uma resposta
observada com sucesso. No novo pedido, use outro `request_id` e informe
`previous_run_id` com o `run_id` anterior. Prepare e aprove a nova pergunta.
O AAG resolve a referência de continuação e exige o mesmo contexto e
escopo. Não envie um identificador de conversa. Se mudar o problema, as
fontes ou a revisão, inicie uma investigação independente.

## 5. Conferir uma referência decisiva

O provedor pode devolver apenas `source_id`, número de citação e texto.
Sem coordenadas verificáveis, o AAG marca a citação como `unconfirmed`.
Ele não extrai caminhos de prosa nem transforma `chunk_id` em linha de código.

Leia o trecho relevante nos arquivos originais e no manifesto. Se conseguir
propor coordenadas, crie `citations.json`. O exemplo abaixo exige substituir
fonte, caminho, linhas e literal por valores realmente encontrados.

```json
{
  "schema_version": "1",
  "citations": [
    {
      "source_id": "<SOURCE_ID_OBSERVADO_NA_RESPOSTA>",
      "citation_number": 1,
      "repo_identity": "https://github.com/exemplo/orders-backend.git",
      "path": "src/orders/validation.py",
      "start_line": 12,
      "end_line": 12,
      "quoted_text": "<LITERAL_EXATO_DO_TRECHO>"
    }
  ]
}
```

`citation_number` e `repo_identity` são opcionais. Se fornecer o número, ele
deve corresponder à referência observada. Use as linhas do arquivo original.
O AAG registra a proposta de coordenadas como contribuição de quem solicitou
a verificação.

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG consultation verify RUN_ID --file citations.json
```

Esta operação é de leitura e requer uma consulta `succeeded` com resposta
observada. Ela confere a referência recebida, a fonte selecionada, o intervalo
de linhas publicado, o hash do arquivo e o literal. Se a fonte ou o número
não aparecer na resposta, o resultado indica `citation_not_observed`.
O relatório identifica a origem das coordenadas como `caller_proposal` e
pode retornar `verified_coordinates` ou `unconfirmed`, com as respectivas razões.

O relatório suplementar não altera `run.result`, não executa testes e não
aprova mudança. Guarde-o se for necessário comparar observações. Execute a
conferência novamente após mudanças. Mesmo uma correspondência mecânica
mantém `semantic_support: "not_evaluated"`. Avalie se o trecho realmente
sustenta a hipótese.

## 6. Interpretar atualidade e seguir a investigação

`consultation status` preserva o resultado histórico e retorna uma visão
atual de configuração, fontes e citações armazenadas. O tipo de observação é
`configured_sources_and_cited_files`. Uma citação antes confirmada que deixou
de corresponder produz `cited_content_changed`. Uma observação atual válida
não confirma automaticamente citações sem coordenadas.

Essa visão não verifica todo o HEAD ou todas as alterações locais. Como a
conferência suplementar do passo 5 não é persistida no run, ela precisa ser
repetida separadamente para representar outro instante.

Se a análise justificar uma correção, formule os arquivos e checks a partir
do código conferido e use o [percurso local](local-change.md). A consulta não
executa essa correção. Em timeout, autenticação expirada ou resultado incerto,
siga o [guia de recuperação e piloto](../how-to/governed-knowledge.md).

Este tutorial descreve o fluxo disponível. Não registra uma sessão real
NotebookLM, homologação de Codex/IntelliJ ou economia já medida.
