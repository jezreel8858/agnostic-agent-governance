# Manter decisões e especificações entre sessões

Use uma memória para explicar uma decisão de engenharia e uma especificação
para acompanhar o que o produto deve fazer. Ambos são documentos consultivos.
O operador inspeciona a revisão, o conteúdo e a procedência antes de aceitar
o digest exato. O texto pode conter instruções incorretas, inclusive após
o aceite. Nenhum registro muda a política, aprova uma operação ou comprova a
execução de um teste.

## Preparar o projeto

Os exemplos usam PowerShell em um projeto inicializado. Selecione caminhos
locais autorizados e guarde os JSON fora do projeto. A mesma CLI funciona
em terminais do IntelliJ com Copilot ou do Codex.

~~~powershell
$aag = 'D:\aag\entry\Scripts\aag.exe'
$cfg = 'D:\aag\config\config.toml'
$projeto = 'D:\workspace\pedidos'
$ctx = @('--config', $cfg, '--workspace', $projeto)
~~~

Para um ecossistema, substitua o par de argumentos do workspace por
`--ecosystem ID --project REF`, usando a referência qualificada do projeto
escolhido. Cada banco mantém as suas próprias revisões, mesmo quando
dois projetos usam os mesmos identificadores.

## Registrar e conferir uma decisão

Salve esta proposta como `decisao.json` na pasta local de trabalho do operador.

~~~json
{
  "schema_version": "1",
  "kind": "memory",
  "id": "convencao-cache",
  "revision": 1,
  "scope": "pedidos",
  "subject": "Cache de preços",
  "type": "decision",
  "content": "Em falha da leitura em cache, consultar o preço na origem.",
  "rationale": "Um preço ausente tem significado diferente de uma falha.",
  "provenance": "Ata de revisão de engenharia",
  "references": ["ADR-7"],
  "evidence": ["cenario-falha-cache"],
  "validity": "Enquanto a origem permanecer disponível para consulta direta.",
  "inputs": []
}
~~~

~~~powershell
& $aag validate --kind memory --file decisao.json
& $aag @ctx memory propose --file decisao.json --expected-revision 0
& $aag @ctx memory inspect convencao-cache --revision 1
~~~

Confira os arquivos observados, a justificativa e o digest de
`reference`. Se desejar registrar um parecer, use `review`. O parecer
não altera a versão vigente. Para aceitar, o operador deve executar
`accept` no contexto local confiável. A CLI depende das permissões da
conta local e não autentica a identidade humana.

~~~powershell
$digest = Read-Host 'Digest SHA-256 conferido na inspeção da revisão 1'
$rev = @('convencao-cache', '--revision', '1', '--digest', $digest)
& $aag @ctx memory review @rev --note 'Conferi a ata e o cenário de falha.'
& $aag @ctx memory accept @rev
& $aag @ctx memory query --scope pedidos --subject cache --limit 5
& $aag @ctx memory current convencao-cache
& $aag @ctx memory revalidate @rev
~~~

A referência `reviewed_document_ref` v1 contém `schema_version`, `kind`,
`id`, `revision` e `digest`. O digest vincula conteúdo canônico, projeto,
banco e observação dos arquivos. Uma proposta com o mesmo ID em outro
workspace requer nova inspeção. Repetir uma proposta idêntica ainda
vigente no histórico de propostas devolve a mesma referência.

Para corrigir um item, altere o JSON, incremente `revision` e informe a
última revisão proposta em `--expected-revision`. Uma proposta não substitui
o conteúdo aceito. Após inspecionar a nova revisão, use `replace` com o
novo número e digest quando já existir uma versão aceita. Para retirar
uma versão aceita, use `withdraw` com a referência dela. Por exemplo,
se a revisão 1 continuar vigente, execute `& $aag @ctx memory withdraw @rev`.
A retirada não reativa uma versão anterior. O histórico continua disponível
em `inspect`. Em caso de `document_conflict`, consulte a última proposta e
a revisão aceita antes de refazer a mudança. Não reutilize o digest antigo.

## Evoluir um requisito

Salve como `pedido-v1.json` um documento `specification` v1.

~~~json
{
  "schema_version": "1",
  "kind": "specification",
  "id": "limite-pedido",
  "revision": 1,
  "subject": "Quantidade por pedido",
  "scope": "pedidos",
  "provenance": "Revisão de produto",
  "objective": "Limitar o número de itens de um pedido.",
  "references": ["regra-comercial-8"],
  "requirements": [{
    "id": "R1",
    "text": "Aplicar o teto de itens por pedido.",
    "rules": ["Somar as quantidades de todas as linhas."],
    "criteria": [
      {"id": "C1", "text": "Aceitar até 10 itens.", "tests": ["limite"], "evidence": ["E1"]},
      {"id": "C2", "text": "Recusar o pedido vazio.", "tests": ["vazio"], "evidence": ["E2"]}
    ]
  }],
  "plans": ["pedido-1"],
  "tasks": ["validar-quantidade"],
  "dependencies": [],
  "limitations": [],
  "inputs": []
}
~~~

~~~powershell
& $aag validate --kind specification --file pedido-v1.json
& $aag @ctx spec propose --file pedido-v1.json
& $aag @ctx spec inspect limite-pedido --revision 1
$sha = Read-Host 'Digest conferido na inspeção da especificação'
& $aag @ctx spec accept limite-pedido --revision 1 --digest $sha
~~~

Crie `pedido-v2.json` com `revision` igual a 2. Troque apenas o limite de
10 para 20 no texto de C1, mantendo os IDs. Compare antes de substituir.

~~~powershell
& $aag @ctx spec propose --file pedido-v2.json --expected-revision 1
& $aag @ctx spec compare limite-pedido --from 1 --to 2
& $aag @ctx spec current limite-pedido
& $aag @ctx spec export limite-pedido --revision 2 --as markdown
~~~

`changed_criteria` e `needs_revalidation` identificam `R1/C1`.
`affected_evidence` aponta para `E1`. A revisão 1 continua vigente.
Alterações na regra ou no texto de um requisito afetam seus critérios.
Lacunas em testes e evidências aparecem em `traceability_gaps`.
As referências são declaradas e `validation` permanece `not_verified`.
Não se herdam aprovação, cobertura, validação ou conclusão de outro item.
Use `spec inspect` e depois `spec replace` com o digest exato da revisão 2
se decidir promovê-la. `spec` e `memory` compartilham as mesmas operações.
`export` devolve o JSON portátil por padrão. Markdown é uma apresentação
derivada. Em um ecossistema, a resposta preserva a identificação do projeto.

## Recuperar somente as referências necessárias

Na configuração **do operador**, acrescente `documents` aos grupos MCP
desejados e reinicie o servidor. Declarar uma lista substitui o conjunto
padrão. Este exemplo habilita também colaboração e seleção de projetos.

~~~toml
[mcp]
capabilities = ["documents", "collaboration", "ecosystem"]
~~~

Sem esse grupo explícito, nenhuma ferramenta de documentos é exposta.
`memory_query` e `specification_query` aceitam `subject` (trecho sem distinção
de caixa), `scope` (escopo exato) ou `document_id`. Em ecossistemas, envie
também o `project_ref` explícito. Os dois primeiros filtros devolvem resumos
e referências. Somente o ID pede o conteúdo. No terminal, use `query --id`.
Os filtros se combinam e a ordenação usa o identificador. Há 10 resultados
por padrão, no máximo 20 por página. Continue com `next_offset` em
`offset` se `has_more` for verdadeiro, mesmo após uma página vazia.

A consulta reobserva apenas os arquivos listados em `inputs`, até oito
caminhos relativos por revisão. Arquivos indisponíveis ou alterados excluem
a revisão da orientação atual e incrementam `excluded_stale_or_unavailable`.
Sem arquivos, `freshness` é `not_verified`. A seleção continua válida como
decisão local aceita. Procedência e condições de validade em linguagem natural
exigem conferência humana. Não registre segredos, conversas ou dados privados.
O limite do JSON canônico é 64 KiB por revisão. Não há captura automática de
conversas nem gravação de propostas ou decisões pelo MCP.

## Persistência e reversão

A primeira proposta válida cria a extensão local v1 dentro da mesma transação
SQLite que insere a revisão. A extensão usa `aag_docs_meta`, `aag_docs`,
`aag_doc_events` e a visão `aag_current_docs`. O banco permanece v4. Clientes
anteriores podem continuar operando planos e tarefas, ignorando a extensão.
Reverter o executável não apaga as revisões. Uma extensão com versão
incompatível interrompe a consulta documental. Preserve o banco e use uma
versão compatível, sem editar as tabelas. A CLI não escreve nos arquivos
do projeto ao manter esses documentos.

Para repetir a prova de compatibilidade, execute
`python scripts/check_document_compatibility.py` na raiz de um clone com
o commit `f0b55e3` disponível e as dependências do projeto instaladas.
O script extrai a revisão local com `git archive`, registra um plano com
o cliente antigo, aceita uma memória com o atual e reabre o mesmo banco
em ambos. Verifica a preservação do plano e da decisão em processos
separados, sem trocar de branch nem usar dados reais.
