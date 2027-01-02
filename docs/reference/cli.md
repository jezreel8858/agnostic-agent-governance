# Referência da CLI

## aag lab

Use o [guia](../how-to/lab.md) para instalação, limites, exemplos em CMD e Git Bash
e pilotos. `--runtime-dir` vem antes de `lab`. A campanha mais recente é o padrão
dos comandos de consulta e controle. Selecione outra com `--id`.

| Comando após `aag lab` | Efeito |
| --- | --- |
| `doctor` | Consulta local sem inferência. `--provider` pede diagnóstico explícito do SDK. |
| `prepare`, `run` | `--suite offline` por padrão, ou `sdk`, `ide` e `full`. `--seed` fixa a variante. `--inject MAI-11` exercita o controle negativo. |
| `run --suite sdk` | Selecione `--provider copilot`, `codex`, `claude` ou `simulator`, com `--model` ou `--select-models`. `--case` limita a um caso e suas dependências. |
| `run --suite ide`, `pilot` | `--host intellij` ou `--host vscode`. `pilot --collect` exige versões da IDE e extensão. |
| `cancel`, `resume`, `retry --failed` | Solicita parada, continua grupos pendentes ou repete falhas e lacunas. Reapresente a autorização de gastos. |
| `result`, `diagnose`, `insights` | Relatório completo, diagnóstico consultivo ou projeção de leitura local. |
| `compare --baseline first --variable repeat` | Compara a primeira tentativa com a atual. Aceita ID ou versão e `--baseline-file`. |
| `skill`, `clean` | Emite a skill ou remove recursos comprovados. `--purge` retira também o relatório. |

O formato padrão é JSON. Use `--format human` para o resumo. Em execução, 0 indica
cobertura aplicável sem falha, 1 indica falha, 2 erro de entrada ou ambiente,
3 lacuna, bloqueio ou comparação incompatível e 130 interrupção ou cancelamento.
Os comandos de administração podem retornar 0 sem executar uma campanha.

## Onboarding no AAG 0.5.0

`aag [--workspace ABS | --ecosystem ID] [--config ABS] [--runtime-dir ABS] onboard AÇÃO --host HOST [opções]`

| Ação | Decisão e saída |
|---|---|
| `windows` | Lista apenas os nomes das janelas desta âncora física, configuração e ecossistema no runtime ativo. Não cria o índice. |
| `inspect` | Observa instalação, destinos, estado e impedimentos. Sem gravação. |
| `plan` | Devolve o contrato da prévia e `plan_digest`. |
| `apply --plan-digest SHA --authorize [--admit]` | Recalcula a mesma prévia. A última opção registra a decisão separada de admissão quando `admission_required`. |
| `verify [--probe]` | Compara arquivos e inventário. O probe inicia stdio com o executável verificado e coteja a lista do ecossistema quando selecionado. Confira [readiness](contracts.md#onboarding-v1) para os requisitos de edição. |
| `rollback --run-id ID --authorize` | Reverte apenas alterações pertencentes à execução, com conferência do conteúdo. |

Em `inspect`, `plan`, `apply` e `verify`, use opcionalmente
`--intent query` ou `--intent parallel [--check NOME]`. Só `verify` recebe
`--client-tools NOME,NOME` e `--client-version VERSÃO`. Consulte o
[guia de intenção e catálogos](../how-to/initialize-aag.md#escolher-o-trabalho-e-comparar-catálogos).

Use `--host copilot-jetbrains|copilot-vscode|copilot-cli|codex|claude`,
`--scope user|project` (padrão pessoal), `--profile` e `--window` (ambos
`default`), `--format json|human` (JSON por padrão). `--home` aponta para
a instalação AAG e `--user-home` para a base pessoal do cliente.
`--executable`, `--skills-dir`, `--instructions-file` e `--mcp-file` recebem
caminhos absolutos. Em ecossistema informe `--anchor ABS`. Sem ecossistema
ou workspace explícito usa-se a âncora informada ou o diretório atual.

Em `inspect` e `plan`, `environment.executable_digest` identifica por SHA-256
os bytes do executável aceito. Para um link público comprovado do pipx no
Windows, o comando e o digest correspondem ao destino físico. Com
`python -I -B -m aag`, o comando é o próprio interpretador e os quatro
argumentos permanecem na proposta MCP. Versão ou hash iguais em outra
instalação não autorizam a troca. Um executável ausente ou recusado fica
sem digest e sem proposta, bloqueia a aplicação e impede o probe.

No Windows, `environment.architecture` identifica a arquitetura nativa do
sistema, mesmo com Python emulado ou sem as variáveis `PROCESSOR_*`.
Esse campo faz parte do `plan_digest`. Se a arquitetura ou outra entrada
material mudar, `apply` recusa a prévia com `onboarding_changed`. Gere e
revise outro plano antes de autorizar a aplicação.

Com `architecture_unavailable`, o onboarding interrompe a inspeção, o
planejamento, a aplicação e a verificação antes de iniciar um probe.
Use `aag distribution` para conferir a instalação e verifique com o
administrador o acesso às APIs nativas do Windows e a compatibilidade do
sistema. Depois repita `onboard inspect` e `onboard plan`.

Confira a sintaxe com `aag onboard inspect --help`. As opções globais
precedem `onboard`. Passe `--home` **depois da ação**. Em JetBrains,
`--mcp-file ABS` identifica o arquivo confirmado no editor oficial.
Com `--host copilot-vscode`, identifique a superfície MCP em `inspect`,
`plan`, `apply` e `verify`. Use `--mcp-surface copilot-global` para
o destino pessoal padrão ou explícito e `--mcp-surface vscode-local`
para edição assistida no VS Code. A opção é exclusiva desse host.
Comandos anteriores sem a opção continuam aceitos, com confirmação MCP
pendente. O caminho sozinho não seleciona uma superfície.
Repita os mesmos argumentos de seleção e destino ao verificar e reinspecionar.
Em `inspect`, `plan`, `apply` e `verify`, `--worktree-dir ABS` permite
propor ou conferir apenas a opção `parallel.worktree_dir` do TOML. O plano
recusa destino impedido ou sem estimativa de escrita. Uma configuração
ambígua requer edição assistida. O diretório permanece intacto.

`--source registry|inventory|code-workspace|jetbrains|roots` seleciona
descoberta. Use `--inventory ABS` ou repita `--root ABS` e, se necessário,
`--alias NOME=ABS`. No inventário privado, use cada raiz uma única vez e
informe no máximo um alias por raiz selecionada. A ordem, a barra final e
os componentes `.` não mudam a associação. No Windows, também são equivalentes
os separadores `\` e `/` e as variações de caixa da unidade e do caminho
aceitas pelo sistema. No Linux, a caixa é significativa.
Com `--source roots` a cobertura é consultiva. Para o inventário privado
completo, inclua a âncora uma vez e omita `--source roots`.
`--allow ABS` amplia a leitura apenas nessa execução. Repita
`--skill ID@DIGEST` para uma seleção externa aprovada de projeto.
Veja o [procedimento completo](../how-to/initialize-aag.md).

`mcp [--window ID] [--skill-scope user|project]` permite vincular uma janela
existente ao processo. Omitir a nova opção de janela preserva o modo legado.

## Distribuição local

| Comando | Efeito |
|---|---|
| `aag --version` | JSON com o único campo `version` da distribuição Python. |
| `aag distribution [--manager uv\|pipx\|pip]` | JSON local com `name`, `version`, `schema`, `kind`, `commit`, `tag`, interpretador, executável, prefixo e `installation` (gerenciador, evidência e orientação). A declaração opcional orienta apenas quando a origem é desconhecida. |
| `aag setup --home PATH [--dry-run\|--check]` | Prepara ou inspeciona os dados sem reescrever o TOML existente. |
| `aag upgrade [--home PATH] --check` | Inspeciona a seleção gerenciada local. Não consulta índices. |
| `aag upgrade [--home PATH] --from WHEEL [--wheelhouse DIR]` | Troca gerenciada com validação de estado, candidato e entrada estável. |
| `aag rollback [--home PATH]` | Restaura a seleção anterior compatível. Admite uma CLI de resgate independente. |
| `aag uninstall --home PATH [--apply]` | Inspeciona os ambientes gerenciados. Exige confirmação explícita e execução externa ao alvo para removê-los. |

`source_authenticated=false` indica que o comando não atesta procedência.
Sem recurso de release, `kind=development` e commit e tag são nulos.
Uma identidade de release inconsistente gera erro. Para verificação externa,
atualização por kit e preservação de dados consulte o [guia](../how-to/installation.md).

Na [instalação gráfica Windows](../how-to/windows-installer.md),
`distribution` informa `installation.manager=standalone` quando o pacote
privado, a versão ativa e o digest do launcher correspondem. `executable`
indica `bin\aag.exe` e `interpreter` mostra o Python da versão selecionada.
O onboarding usa o executável estável para o MCP. Em `executable_mismatch`,
confira o comando da IDE e repare a instalação antes de tentar novamente.
Não declare `standalone` via `--manager`. Use o assistente para manutenção
da instalação e a superfície de aplicativos do Windows para desinstalar.
Os comandos `upgrade`, `rollback` e `uninstall` acima são do modo gerenciado
com `entry/`. A reversão de uma execução de `onboard` continua separada.

## Workspace, demanda e worktree

Opções globais precedem o comando. Use o mesmo `--config FILE`, runtime e
modo individual ou `--ecosystem ID` em todas as chamadas. Os comandos dos
três grupos aceitam `--window NAME` (padrão `default`) e
`--format json|human|table`. Use uma janela distinta por inventário.

| Comando | Argumentos e efeito |
|---|---|
| `workspace setup` | `[--anchor PATH] [--descriptor FILE] [--dry-run]`. Âncora explícita em ecossistema. No modo individual pode usar `--workspace` ou a raiz atual. |
| `workspace sync` | `[--source registry\|inventory\|code-workspace\|jetbrains\|roots] [--inventory FILE] [--root PATH] [--dry-run] [--admit DIGEST\|--confirm DIGEST]`. Sem fonte retoma a seleção persistida. Repita `--root` para cada pasta em `roots`. |
| `workspace status` | Projetos admitidos, geração, suspensões e contextos locais da janela. |
| `work create` | `[--reference REF] [--request-id ID]`. Use ID estável para repetir sem duplicar. |
| `work list` | `[--reference REF] [--limit N] [--after WORK]`. Filtro exato. Página padrão de 10, máximo de 50. |
| `work join WORK` | `--role planning\|implementation\|review [--correlation ID] [--request-id ID]`. Gera uma participação. |
| `work readiness` | `--project-ref REF`. Verifica os pré-requisitos de criação em um projeto admitido sem criar demanda ou atualizar o Git. |
| `work status WORK` | `[--session-ref SESSION] [--project-ref REF] [--context-only]`. Mostra vínculos, ocupação, geração e próxima ação. Com projeto, inclui prontidão focal. |
| `work sessions WORK` | Localiza participantes e titulares no terminal do operador. |
| `work pause WORK`, `work resume WORK`, `work close WORK` | Pausa, reabre ou encerra preservando histórico. Libere as reservas primeiro. |
| `worktree create WORK` | `--project-ref REF --branch NAME`. Revalida a referência local de origin/develop. A atualização autorizada cabe ao operador. |
| `worktree adopt WORK` | `--project-ref REF --path PATH [--allow-dirty]`. Exige worktree vinculada e caminho absoluto. |
| `worktree revalidate WORK` | `--project-ref REF --worktree-ref WT`. Atualiza o HEAD observado na mesma branch. |
| `work link WORK` | `--project-ref REF [--worktree-ref WT] [--plan-id P --revision N] [--task-id T --proposal-revision N] [--resources KEY] [--dependencies REF]`. Os dois últimos admitem repetição. |
| `work integration WORK` | `[--compare WORK]` repetível. Consulta riscos e dependências sem alterar branches. |

Use `workspace sync --dry-run` antes de alterar a seleção. Para admitir
novos projetos, passe `--admit` com o `admission_digest` revisado. Sem
novas admissões, `--confirm` aceita o `selection_digest` da prévia, inclusive
para uma retirada ou a readmissão de um vínculo `previously_admitted`.
Se também houver um projeto novo, `--admit` cobre o lote inteiro. Ambas as
opções recusam uma composição diferente com `workspace_admission_changed`.
A sincronização direta preserva a retirada até a confirmação do operador.

Os comandos abaixo recebem `WORK --project-ref REF --worktree-ref WT`.

- `work claim`, `renew`, `release`, `recover` e `transfer` exigem
  `--session-ref SESSION --generation N`. Para adquirir, use a geração observada
  somente em [`next=claim`](../how-to/parallel-work.md#decidir-sobre-a-reserva).
  Em `next=continue`, reutilize o contexto do status. Uma repetição idempotente
  usa o pedido original completo, com a geração original.
  `transfer` exige também `--to-session NEW`. `claim` aceita `--task-id T`.
  Para identificar uma tarefa do plano, inclua também
  `--plan-id P --revision N --expected-version V` com a versão dos fatos.
- `work import` exige `--plan-id P --revision N` e aceita `--remap FILE`.
- `work handoff` exige `--plan-id P` e aceita `--revision N`, `--task-id T` e
  `--document-refs FILE` repetível. Para conferir use `--previous FILE` com
  o mesmo plano, sem repetir a seleção opcional.

Passe `--work-context FILE` antes da operação de projeto no lugar de
`--project`. Salve apenas o objeto `context` retornado. O contexto da janela
permite leitura e planejamento. O da worktree seleciona o destino exato da
demanda. `next`, `explain` e `pending` preservam as respostas anteriores.
Para gravar o JSON exato de `--work-context`, use `work status WORK
--window JANELA --project-ref REF --session-ref SESSION --context-only`.
Exige uma única worktree validada com contexto disponível. Um leitor também
pode obter o próprio contexto. A opção não concede reserva nem aprovação.
Confira também `work status` antes de assumir uma tarefa. O
[roteiro operacional](../how-to/parallel-work.md) mostra a sequência.

```console
aag [--workspace PATH] [--runtime-dir PATH] [--config PATH] COMMAND
aag --ecosystem ID [--project REF] [--runtime-dir PATH] [--config PATH] COMMAND
```

Forneça as opções globais antes do comando. `--workspace` identifica a raiz
consumidora; para um percurso reproduzível, passe esse valor explicitamente.
`--runtime-dir` e `--config` seguem a
[precedência de configuração](configuration.md).

Por padrão as operações retornam JSON em stdout, salvo a exportação Markdown
individual. Erros de aplicação seguem para stderr. Use `--format human` ou
`--format table` no fim de doctor, self-test, projects, project resolve,
pending, plan list, diagnósticos, task inspect ou consultas de status.
A tabela é mais útil para listas. A opção de formato preserva os fatos. A ajuda e os erros de sintaxe de argumentos são texto do parser.
Um JSON de estado deve ser interpretado pelo seu `status` e `result`; a
presença de uma resposta não significa que o efeito terminou com sucesso.

| Saída | Significado |
|---|---|
| `0` | Comando concluído; em `evaluate`, a decisão continua sendo apenas diagnóstica e pode ser `deny`. |
| `1` | Resultado `failed`, `needs_reconciliation`, `stale`, `incomplete` ou `superseded`, conflito de projeção ou consulta transversal parcial. |
| `2` | Erro de contrato, configuração, operação ou sintaxe de argumentos. |

| Comando | Argumentos | Resultado e efeito |
|---|---|---|
| `init` | `--project-id ID` opcional | Cria o manifesto; preserva um manifesto existente. |
| `bind-legacy-state` | Exige a opção global `--workspace PATH` | O operador confirma a continuidade do [estado v1 a v3](configuration.md#adoção-de-estado-v1-a-v3) uma única vez. |
| `setup` | `--home DIR` e opcionalmente `--check` ou `--dry-run` | Prepara ou inspeciona a configuração mínima. |
| `upgrade` | `--check` ou `--from WHEEL [--wheelhouse DIR]` | Inspeciona ou ativa uma instalação candidata. |
| `rollback` | `--home DIR` opcional | Reativa a versão anterior compatível sem restaurar bancos. |
| `doctor` | `[--probe] [--mcp] [--host HOST] [--bundle DIR] [--host-version VERSION] [--executable PATH] [--skill ID@DIGEST]` | [Inspeciona o contexto](../how-to/operational-readiness.md). O probe testa os destinos e opcionalmente stdio. |
| `diagnostics summary` e `diagnostics export` | Export exige `--output FILE` | Resume as métricas locais ou cria pacote JSON sanitizado. |
| `self-test` | `--offline` | Exercita o pacote em fixtures temporárias. |
| `project resolve` | `--path ROOT` | Em ecossistema, resolve uma única raiz absoluta registrada. |
| `pending` | `[--limit N]` | Consulta pendências históricas do projeto. |
| `plan list` | `[--query TEXTO] [--limit N] [--after ID]` | Lista as revisões mais recentes em ordem de ID. |
| `task inspect` | `TASK_ID --revision N` | Exibe proposta, comandos efetivos, aprovação e diferenças disponíveis. |
| `task decide` | `TASK_ID --revision N` | [Revisão interativa privada](../how-to/bounded-change-host-pilot.md#3-aprovar-pelo-contexto-do-operador). Exija `decision=approved` para reconhecer aceite. Não executa. |
| `host verify` e `host diff` | `--host HOST --bundle DIR` e opções da projeção. Diff exige `--destination DIR` | Confere o staging e compara a instalação sem atualizá-la. |
| `validate` | `--kind KIND --file PATH` | Valida um documento contra o schema empacotado. |
| `evaluate` | `--file PATH` | Retorna decisão diagnóstica, pedido normalizado e digests; não reserva execução. |
| `prepare` | `--file PATH` | Persiste uma tentativa, pronta ou aguardando aprovação. |
| `approve` | `RUN_ID --digest DIGEST` | Registra autorização no contexto local do operador. |
| `execute` | `RUN_ID` | Executa uma tentativa autorizada; retorna resultado/evidência. |
| `status` | `RUN_ID` | Consulta a tentativa e seu histórico de eventos. |
| `reconcile` | `RUN_ID` | Observa uma operação incerta sem repetir o efeito. |
| `resolve` | `RUN_ID --digest DIGEST --outcome failed\|succeeded --note TEXT` | Registra uma resolução explícita do operador. |
| `task prepare` | `--file PATH` | Prepara uma tarefa bounded-change com proposta e runs exatos. |
| `task approve` | `TASK_ID --revision N --digest DIGEST` | Autoriza o conjunto finito da proposta pelo contexto do operador. |
| `task execute` | `TASK_ID --revision N` | Executa ou retoma operações elegíveis da proposta autorizada. |
| `task status` | `TASK_ID --revision N` | Retorna histórico e validade atual da conclusão. |
| `task reconcile` | `TASK_ID --revision N` | Reavalia efeitos incertos sem repetir operações. |
| `plan register` | `--file PATH` | Registra uma revisão imutável. Retorna ID, revisão e digest. |
| `plan status` | `PLAN_ID [--plan-revision N] [--task-id ID] [--record-id ID] [--export json\|markdown]` | Consulta progresso, detalhe ou exporta o plano. |
| `plan record` | `--file PATH` | Acrescenta um fato, retornando posição e referência. |
| `consultation prepare` | `--file PATH` | Resolve fontes e prepara a consulta sem transmitir a pergunta. |
| `consultation execute` | `RUN_ID` | Revalida e envia a consulta aprovada, dentro do orçamento congelado. |
| `consultation status` | `RUN_ID` | Preserva histórico e observa a validade atual de fontes e citações armazenadas. |
| `consultation reconcile` | `RUN_ID` | Tenta observar o mesmo envio identificado, conforme capacidades, prazo e orçamento. |
| `consultation verify` | `RUN_ID --file PATH` | Confere coordenadas propostas de referências observadas em uma leitura suplementar. |
| `render` | `--host HOST --output PATH [--executable PATH] [--host-version VERSION] [--skill ID@DIGEST]...` | Gera uma projeção preservando arquivos divergentes. Cada seleção externa exige aprovação. |
| `skills` | Subcomandos abaixo | Gerencia o acervo do operador sem abrir o SQLite dos projetos. |
| `mcp` | Sem argumentos próprios | Inicia o transporte stdio opcional. |

Os nomes disponíveis de host e os limites de cada projeção estão na
[matriz de compatibilidade](host-compatibility.md). Para `validate`, os kinds
incluem `request`, `operation_request`, `policy`, `host`, `host_capabilities`,
`authorization`, `decision`, `pack_manifest`, `workflow`, `run`,
`operation_result`, `task_request`, `input_manifest`, `task`, `plan`, `plan_record`, `ecosystem_plan`,
`consultation_request`, `consultation_report`, `citation_proposals` e
`citation_report`, além de `skill_manifest`, `doctor`, `project_resolution`,
`plan_list`, `plan_resume`, `plan_resume_with_reuse` e `pending`. Os schemas disponíveis são a fonte exata desses
contratos. O diagnóstico de `doctor` é local e não autentica nem consulta
um provedor externo.

Para gerar ou conferir projeções com caminho absoluto, passe
`--executable PATH` em `render`, `host verify` ou `host diff`.
`skills verify-bundle` aceita `--host HOST` opcional. Confira a seleção completa
no [guia dos bundles](../how-to/host-bundles.md).

Em `plan status`, use `--view resume` para retomar uma revisão. Para obter
também a cobertura das verificações em uma chamada, use
`--view resume_with_reuse` e leia `resume` e `reuse`. Em `status`,
`task status` e `consultation status`, use `--view compact` para reduzir o
volume. Sem a opção, a resposta continua completa. Veja
[como trocar de sessão ou modelo](../how-to/session-continuity.md).

## Biblioteca local

Após as opções globais use `skills` e um subcomando. Não passe `--project`.
Use o SHA-256 hexadecimal minúsculo completo, sem prefixo.

| Subcomando | Argumentos | Resultado |
|---|---|---|
| `import` | `--source seed` com `--all` ou `--id ID` | Reconstrói as candidatas do wheel. |
| `import` | `--source filesystem --id ID --path DIR` | Snapshot local em quarentena. |
| `import` | `--source github --id ID --repository OWNER/REPO --ref SHA --path DIR` | Snapshot público em quarentena. |
| `list` | `[--id ID] [--offset N]` | Até 20 versões por página, sem corpos. |
| `inspect` | `ID --digest HASH [--compare ANTERIOR]` | Textos completos como dados JSON, fatos e diferenças. |
| `curate` | `ID --digest SNAPSHOT --license NOME --attribution TEXTO --review JSON [--adapted DIR]` | Valida e produz versão revisada. |
| `approve` | `ID --digest HASH --reviewed --accept-risks` | Registra decisão sobre a versão final. |
| `revoke` | `ID --digest HASH --reason TEXTO` | Registra retirada irreversível dessa versão. |
| `verify-bundle` | `--bundle DIR [--host HOST] --skill ID@DIGEST [--skill ID@DIGEST]...` | Confere a seleção externa esperada e as cópias. |

Consulte o [formato de revisão e o tratamento de falhas](../how-to/skill-imports.md).

## Seleção em ecossistemas

`--workspace` e `--ecosystem` são mutuamente exclusivos. Omitir ambos
seleciona o diretório atual como workspace individual, exceto em
`bind-legacy-state`, exclusivo do modo individual com raiz explícita. Use o
[cadastro do operador](configuration.md#ecossistemas) para obter referências.

```console
aag --config CONFIG --ecosystem seguros projects
aag --config CONFIG --ecosystem seguros --project REF init
aag --config CONFIG --ecosystem seguros --project REF plan register --file local.json
aag --config CONFIG --ecosystem seguros ecosystem-plan status --file shared.json
aag --config CONFIG --ecosystem seguros --project REF approve RUN_ID --digest REQUEST_DIGEST
aag --config CONFIG --ecosystem seguros --project REF task approve TASK_ID --revision 1 --digest PROPOSAL_DIGEST
aag --config CONFIG --ecosystem seguros mcp
```

No ecossistema, passe `--project` com a referência qualificada em todas as
operações de projeto, inclusive consultas externas e recuperação. A resposta
identifica `ecosystem_id` e `project_ref` e conserva o registro em `result`.
A exportação Markdown fica em `result.markdown`. Confira o destino e o digest
antes de aprovar. A CLI recusa um alias isolado, caminho ou referência antiga.

Omita `--project` em `projects`, `project resolve`, `ecosystem-plan status`,
`render`, `host`, `mcp`, `skills`, `doctor`, `diagnostics` e `validate`. O último valida somente o schema. A CLI lê o
[plano comum](contracts.md#plano-de-ecossistema) pelo caminho indicado
pelo operador. O MCP recebe apenas o conteúdo. A consulta devolve JSON
também quando `partial` é verdadeiro e o código de saída é 1.

## Retomada entre sessões

~~~console
aag next PLANO --format human
aag explain PLANO --plan-revision 1 --task-id TAREFA
aag plan status PLANO --view guidance
aag plan status PLANO --view handoff --task-id TAREFA --document-ref REF.json
aag plan status PLANO --view handoff --handoff RETOMADA.json
aag risk --file PEDIDO.json
aag review-tests --base BASE.json --candidate CANDIDATO.json
~~~

`next` e `explain` compartilham a decisão de `plan_status(view="guidance")`.
A referência de retomada pode incluir até oito referências de documentos
aceitos. Ao revalidá-la, omita revisão e seletores. O [laboratório](../how-to/evolution.md)
inclui exemplos em ecossistema. Use `risk` com o contrato de operação.
`review-tests` recebe [snapshots](../how-to/test-integrity.md) da máquina
local e dispensa a seleção de projeto.

### Documentos e distribuição

~~~console
aag memory propose --file DECISAO.json --expected-revision 0
aag memory review ID --revision 1 --digest SHA --note "Procedência conferida"
aag memory accept ID --revision 1 --digest SHA
aag memory query --scope core --subject cache --limit 5
aag spec current ID
aag spec compare ID --from 1 --to 2
aag spec export ID --revision 2 --as json
aag host register --host codex --bundle BASE --destination LOCAL
aag host diff --host codex --bundle CANDIDATO --destination LOCAL --base DIGEST
aag skills audit
aag skills audit --host codex --destination LOCAL --base DIGEST
~~~

`memory` e `spec` compartilham as [operações de revisão](../how-to/reviewed-documents.md),
inclusive `inspect`, `replace`, `withdraw` e `revalidate`. A administração fica
na CLI. O grupo MCP optativo `documents` só consulta. Repita as opções de
geração de cada [bundle](../how-to/host-bundles.md) ao verificá-lo.
A [auditoria](../how-to/skill-imports.md) identifica cópias vinculadas ao
inventário, inclusive após revogação. A retirada é manual.

O [tutorial](../tutorials/collaboration.md) usa os [contratos de colaboração](contracts.md#colaboração).
No MCP, passe o objeto JSON em `plan_register(plan)` ou `plan_record(record)`.
Use `plan_status(plan_id, plan_revision?, task_id?, record_id?, export?)`
para a mesma consulta da CLI. Mantenha workspace e runtime iguais.

Por padrão, a consulta usa a revisão mais recente. O resumo informa
`version`, `tasks` e `next_task_id`. Confirme `is_current` antes de retomar.
A seleção por tarefa inclui a definição e `record_ids`. Por ID de fato,
retorna o registro, a tarefa e seu resumo atual. Combine os dois filtros
para conferir o vínculo. Uma seleção focal dispensa o histórico de outras
tarefas e omite o cálculo global da próxima pendência.

Para exportar, omita os filtros de tarefa e fato. `json` devolve o próprio
plano, pronto para compartilhar. `markdown` escreve a apresentação em
stdout ou no campo `markdown` do MCP. O histórico e as autorizações
permanecem locais. Nenhum comando de plano aprova, altera código ou executa checks.

## Preparação e aprovação

`prepare` retorna `run_id`, `request_digest`, `policy_digest`, `status`,
`revision`, o pedido normalizado e sua decisão. Revise o pedido preparado;
para comandos, ele inclui a configuração efetiva que será executada.

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME prepare --file request.json
aag --workspace WORKSPACE --runtime-dir RUNTIME approve RUN_ID --digest DIGEST
aag --workspace WORKSPACE --runtime-dir RUNTIME execute RUN_ID
aag --workspace WORKSPACE --runtime-dir RUNTIME status RUN_ID
```

Substitua os termos em maiúsculas pelos valores do seu caso. Não gere o digest
de aprovação a partir de um arquivo diferente do pedido preparado.

`evaluate` não emite uma autorização nem cria uma reserva executável. Os
comandos `approve` e `resolve` pertencem à superfície do operador e não são
ferramentas MCP. Isso pressupõe um contexto local confiável, conforme o
[modelo de segurança](../../SECURITY.md).

## Estados de run

Consultas externas reutilizam estes estados; não têm um lifecycle paralelo.

| Estado | Significado |
|---|---|
| `pending_approval` | Pedido persistido que aguarda autorização. |
| `ready` | Tentativa elegível para execução após revalidar seus vínculos. |
| `running` | Reserva persistida antes de iniciar o efeito. |
| `succeeded` | Resultado final de sucesso segundo a evidência declarada. |
| `failed` | Resultado final de falha. |
| `needs_reconciliation` | O efeito não pode ser concluído com a evidência disponível. |

`succeeded` e `failed` são terminais. Repetir `execute` nesses estados retorna
o resultado existente, sem repetir a operação. Uma tentativa incerta não
volta automaticamente a `ready`. Consulte o
[guia de recuperação](../how-to/recovery.md).

## Consultas e citações

`consultation prepare` retorna um envelope com `status`, `run` e
`consultation`. Use **`run.run_id` e `run.request_digest`** na aprovação
comum da CLI. O exemplo usa a mesma configuração confiável em cada etapa.

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG consultation prepare --file consultation.json
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG approve RUN_ID --digest REQUEST_DIGEST
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG consultation execute RUN_ID
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG consultation verify RUN_ID --file citations.json
```

`CONFIG` deve apontar para a configuração de conhecimento fora do consumidor.
O operador seleciona o provedor e o catálogo independentemente. O pedido
informa a conexão por alias. A seleção efetiva, a pergunta, as revisões,
o destino, a coleção e as fontes integram o vínculo conferido na execução.
O [tutorial](../tutorials/knowledge-consultation.md) contém os dois payloads.
A conferência exige resposta observada `succeeded`; `operator_report` não a
substitui. Ela retorna `proposal_digest`, citações com origem das coordenadas,
`truncated` e `citations_omitted`, sem alterar o run original.

Um comando válido de conferência pode retornar `unconfirmed`. Mesmo com
saída zero, confira quais referências foram confirmadas. Para recuperação
de transporte e medição, consulte o [guia operacional](../how-to/governed-knowledge.md).

## Preparar, aprovar e executar uma tarefa

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME task prepare --file task-request.json
aag --workspace WORKSPACE --runtime-dir RUNTIME task approve TASK_ID --revision 1 --digest PROPOSAL_DIGEST
aag --workspace WORKSPACE --runtime-dir RUNTIME task execute TASK_ID --revision 1
aag --workspace WORKSPACE --runtime-dir RUNTIME task status TASK_ID --revision 1
```

`--revision` seleciona a `proposal_revision`; não é a revisão CAS de um registro
do banco. O digest do aceite é `proposal_digest` retornado pela preparação.
A aprovação congela o conjunto exato de operações e os inputs vinculados,
incluindo o conteúdo que os checks executarão. `task approve` não é uma tool
MCP e não aceita uma autorização fornecida no pedido pelo modelo.

`task execute` não repete runs terminais e não reinicia automaticamente uma
falha ou efeito incerto. Para corrigir ou tentar novamente, prepare uma nova
revisão com escopo explícito. Antes disso, resolva operações cujo efeito
permaneça incerto conforme o [guia de recuperação](../how-to/recovery.md).

`status: completed` informa conclusão com evidência observada. Leia também
`completion` e `current_verification`: a conclusão histórica permanece após
mudança dos arquivos, mas a validade atual pode ser falsa. A consulta da
tarefa observa os inputs relevantes; ela não executa checks novamente.

Essa observação participa do mesmo lock de workspace usado pelos efeitos.
Enquanto outro processo executa uma tarefa, a consulta pode retornar
`workspace_busy`; ela não publica uma validade transitória no meio do check.
Isso também se aplica às operações avulsas que disputam o mesmo runtime.

O [tutorial](../tutorials/local-change.md) contém comandos completos sobre uma
fixture. O [contrato de tarefa](contracts.md) define os campos do relatório.

### Estados de tarefa

O estado é derivado da proposta, dos runs, do contexto e da observação atual.
Ele não substitui os estados históricos de cada operação.

| Estado | Significado |
|---|---|
| `pending_approval` | A proposta atual ainda não recebeu o aceite. |
| `ready` | Os runs preparados estão autorizados e aguardam execução. |
| `running` | Um run está em execução; também pode exigir investigação após interrupção. |
| `needs_reconciliation` | Há um efeito incerto que impede prosseguir. |
| `failed` | Um dos runs terminou em falha; não haverá replay automático. |
| `incomplete` | Ainda não há conclusão; pode haver passos não iniciados ou evidência insuficiente. |
| `completed` | Conclusão registrada e verificação atual válida. |
| `stale` | Inputs ou contexto vinculados divergiram. |
| `superseded` | Outra revisão da mesma tarefa passou a ser a proposta atual. |

## Bibliotecas e delegação

Veja [exemplos completos](../how-to/modules.md). Use a seleção global de
workspace ou ecossistema antes do comando. A escrita de configuração é
local, com `--scope user|project` obrigatório e confirmação por prévia.

| Comando | Entrada e resultado |
|---|---|
| `modules list` | Origem, perfil, instalações, recursos habilitados, perfis nativos e falhas. |
| `modules inspect ID` | Índice instalado ou corpo habilitado. Para prompts, repita `--param NOME=VALOR`. |
| `modules doctor` | Auditoria explícita dos índices e corpos locais. |
| `modules enable [SELETOR ...]` | Aceita módulo ou módulo/recurso. `--module-profile` define o conjunto base. `--replace MODULO/ID` substitui um recurso oficial do mesmo tipo. |
| `modules enable --host HOST` | Projeta agentes no projeto. Repita para cada destino ou use `--portable` para retirar perfis. |
| `modules disable SELETOR ...` | Retira recursos da seleção atual. |
| `modules import`, `modules update` | `--source DIRETORIO_ABSOLUTO` inspeciona a origem local. |
| `modules approve ID --digest HASH` | Vincula a aprovação local ao índice revisado. |
| `modules revoke ID`, `modules remove ID` | Revoga ou desinstala o registro nesse escopo. |
| `modules rollback --run-id ID` | Prévia da reversão do recibo, com checagem de propriedade. |
| `delegation prepare PEDIDO`, `delegation verify CONTEXTO` | Cria ou revalida o artefato portátil. |
| `delegation read CONTEXTO DETALHE` | Aceita `record/ID`, `skill/ID` ou `decision/INDICE` a partir de zero. |
| `delegation consolidate CONTEXTO RELATO ...` | Compara até oito respostas. Preserva divergências. |
| `delegation record CONTEXTO RELATO` | Registra no plano pelo participante principal. Reutiliza versão e identidade da tarefa. |

Repita alterações de módulos com `--confirm PLAN_DIGEST`. O hash de aprovação,
o digest da seleção e o da prévia têm finalidades distintas. `onboard`
aceita `--module-profile` e `--module` repetido na prévia e aplicação.
O parâmetro `--profile` continua identificando a configuração do host.
