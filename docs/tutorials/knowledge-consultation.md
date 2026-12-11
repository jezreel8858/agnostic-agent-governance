# Consultar conhecimento externo com escopo e aprovação

Este percurso prepara uma pergunta sobre código já publicado no NotebookLM,
aprova seu envio exato, recebe uma análise consultiva e confere uma referência
decisiva. Usa o serviço AAG pelo CLI; as mesmas operações estão disponíveis
por MCP. Não sincroniza fontes nem implementa uma correção.

## 1. Preparar a instalação e as fontes

São necessários:

- AAG com o extra MCP: `python -m pip install ".[mcp]"` no checkout do AAG.
- Um servidor `notebooklm-mcp` instalado separadamente e autenticado pelo
  operador, com a versão declarada na configuração.
- Manifestos, artefatos e estado de publicação reais do sincronizador.
- Um checkout com os arquivos originais da revisão consultada.
- Um `config.toml` confiável, **fora do workspace consumidor**, seguindo o
  [exemplo de configuração das fontes](../reference/knowledge-sources.md).

Para uma integração entre projetos, configure também o catálogo e o recibo
conjunto. A presença de todos os projetos em um notebook não é motivo para
enviar todos os IDs em cada pergunta.

Nos comandos, substitua `WORKSPACE`, `RUNTIME` e `CONFIG` por paths reais;
`RUNTIME` e `CONFIG` ficam fora de `WORKSPACE`. Use aspas em paths com espaços.
Se o consumidor ainda não tem manifesto AAG, inicialize-o:

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG init --project-id orders-investigation
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG doctor
```

`doctor` mostra a configuração e as capacidades locais; não testa login
NotebookLM nem prova que as fontes continuam acessíveis remotamente.

## 2. Delimitar a pergunta

Salve o modelo abaixo como `consultation.json` em uma pasta de trabalho do
operador. Substitua o alias e `<COMMIT_HEX_COMPLETO>` pelos valores do manifesto.
O placeholder é deliberadamente inválido até essa substituição.

```json
{
  "schema_version": "1",
  "request_id": "orders-bug-001-question-1",
  "task_id": "orders-bug-001",
  "task_revision": 1,
  "connection_id": "codebase",
  "project_ids": ["orders.backend"],
  "target_revisions": {
    "orders.backend": "<COMMIT_HEX_COMPLETO>"
  },
  "mode": "current",
  "question": "Na revisão selecionada, onde a criação de pedidos valida um identificador duplicado? Responda de forma concisa, separe fatos, hipóteses e lacunas, cite até três fontes e sugira os arquivos a conferir. Não afirme que testes foram executados.",
  "budget": {
    "timeout_seconds": 120,
    "max_output_bytes": 16384,
    "max_polls": 60
  }
}
```

Use commit completo de 40 ou 64 caracteres hexadecimais. Somente um snapshot
local sem commit usa `snapshot_id`. Não use nome de branch ou data como revisão.
`target_revisions` deve conter exatamente os projetos selecionados. Para
dois projetos, acrescente o segundo alias e sua revisão própria.

`task_id` e `task_revision` são correlação da investigação; não criam uma
tarefa executável. Revise a pergunta para evitar transmitir dados que o
destino não está autorizado a receber.

## 3. Preparar e revisar o pedido congelado

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG validate --kind consultation_request --file consultation.json
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG consultation prepare --file consultation.json
```

A preparação lê os arquivos locais do sincronizador, resolve os IDs e
persiste o pedido. Ela não envia a pergunta ao provider. A saída é um
`consultation_report`: copie **`run.run_id` e `run.request_digest`**.

Confira no pedido normalizado:

- Pergunta, orçamento, tarefa e revisão de correlação.
- Conexão, notebook e lista não vazia de fontes em `run.request.remote`.
- Repositórios, commits/snapshots e gerações em `consultation.provenance`.
- Diagnósticos de cobertura e ausência de bloqueio de publicação.
- `status: "pending_approval"` para o efeito externo.

Estado parcial, revisão divergente ou arquivo inválido impede a preparação.
Cobertura limitada pode acompanhar uma consulta válida: não conclua que
um comportamento inexiste apenas porque não apareceu no corpus.

## 4. Aprovar e executar

O operador usa os valores da preparação:

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG approve RUN_ID --digest REQUEST_DIGEST
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG consultation execute RUN_ID
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG consultation status RUN_ID
```

A aprovação cobre a pergunta, o orçamento, o destino e as fontes congelados.
Uma configuração ou publicação diferente exige nova preparação, sem ampliar
silenciosamente a autorização. O efeito `external_write` reconhece transmissão
da pergunta, consumo de quota e possível histórico remoto.

`succeeded` indica que a consulta produziu o resultado observado, não que o
bug foi confirmado. Leia `consultation.analysis.answer`, `citations`, `gaps`,
`truncated` e `metrics`. `authority` continua `consultative_only`.
Saídas truncadas podem omitir qualificações e referências.

O primeiro envio usa conversa nova. Para um esclarecimento na mesma tarefa,
crie outro `request_id` e inclua `previous_run_id` no novo pedido; prepare e
aprove essa pergunta. Só uma resposta anterior observada, no mesmo contexto
e escopo, permite reutilizar a conversa. Não forneça `conversation_id`
arbitrariamente. Mudar fontes, revisão ou problema pede investigação nova.

## 5. Conferir uma referência decisiva

O retorno do provider pode conter apenas `source_id`, número de citação e
texto. Sem coordenadas verificáveis, o AAG o marca `unconfirmed`; não extrai
paths de prosa nem transforma `chunk_id` em linha de código.

Leia o trecho relevante nos arquivos originais e no manifesto. Se conseguir
propor coordenadas, crie `citations.json`. O exemplo abaixo exige substituir
fonte, path, linhas e literal por valores realmente encontrados:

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
deve corresponder à referência observada. As linhas são do arquivo original,
não do Markdown consolidado. A proposta de coordenadas é sua contribuição;
não será apresentada como algo que o provider devolveu.

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG consultation verify RUN_ID --file citations.json
```

Esta operação somente lê e aceita uma consulta `succeeded` com resposta
observada. Confere referência observada, fonte selecionada, span publicado,
hash do arquivo e literal. Fonte ou número não observado produz
`citation_not_observed`. O resultado identifica `coordinate_origin:
"caller_proposal"` e pode retornar `verified_coordinates` ou `unconfirmed`,
com razões.

O relatório suplementar não altera `run.result`, não executa testes e não
aprova mudança. Guarde-o se for necessário comparar observações; execute a
conferência novamente após mudanças. Mesmo uma correspondência mecânica
mantém `semantic_support: "not_evaluated"`: avalie se o trecho realmente
sustenta a hipótese.

## 6. Interpretar atualidade e seguir a investigação

`consultation status` preserva o resultado histórico e retorna uma visão
atual de configuração, fontes e citações armazenadas. O tipo de observação é
`configured_sources_and_cited_files`. Uma citação antes confirmada que deixou
de corresponder produz `cited_content_changed`. Citações já não confirmadas
não tornam toda a consulta falsa; continuam sem confirmação.

Essa visão não verifica todo o HEAD ou todas as alterações locais. Como a
conferência suplementar do passo 5 não é persistida no run, ela precisa ser
repetida separadamente para representar outro instante.

Se a análise justificar uma correção, formule os arquivos e checks a partir
do código conferido e use o [percurso local](local-change.md). A consulta não
executa essa correção. Em timeout, autenticação expirada ou resultado incerto,
siga o [guia de recuperação e piloto](../how-to/governed-knowledge.md).

Este tutorial descreve o fluxo disponível. Não registra uma sessão real
NotebookLM, homologação de Codex/IntelliJ ou economia já medida.
