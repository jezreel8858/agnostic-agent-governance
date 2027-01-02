# Retomar uma entrega em outra sessão ou modelo

Para uma pergunta simples, responda diretamente. Use o plano compartilhado
quando o trabalho precisar sobreviver à sessão. O operador cadastra projetos
no [TOML local](../reference/configuration.md#ecossistemas) e mantém o mesmo
runtime ao trocar de ferramenta.

## Onde paramos neste projeto

Confirme servidor, janela e projeto com o caminho confiável do host ou
com a escolha do operador. Se o vínculo estiver incerto, resolva-o antes
da leitura. Para trabalho em andamento, consulte `work_context` com
`action=list`. A lista cobre a janela. Consulte `status` com os IDs devolvidos
e o `project_ref` selecionado. Inclua na retomada do projeto apenas demandas
com `project_match=confirmed`. Com várias correspondências, ofereça uma
escolha curta pelas referências e objetivos. Com uma só, prossiga sem pedir
IDs. Se nenhuma corresponder, informe que não há vínculo visível nesse
projeto. Não deduza que uma demanda precisa de outra worktree.
Enquanto `has_more` for verdadeiro, leia a página seguinte com `after`
igual ao último `work_id` e mantenha os filtros. Só conclua que não há
correspondências ou que existe uma só após percorrer as páginas.

Na retomada geral, omita `reference`. Esse filtro busca uma referência exata
de demanda, como `BUG-123`. Usar a pergunta ou o nome do projeto nesse campo
pode produzir uma lista vazia mesmo com trabalho ativo. Se isso ocorrer,
confirme o vínculo e refaça somente a leitura sem o filtro. Se a pessoa
pediu uma referência específica, preserve a busca exata e limite a conclusão
àquela referência.

Uma lista vazia não exclui pendências no checkout ou planos históricos.
Consulte `pending` com o contexto atual do projeto quando disponível.
Para planos e tarefas vinculados, use `plan_status` na vista `resume` e
`task_status` na revisão indicada. Identifique as fontes indisponíveis.
Resuma trabalho ativo, bloqueios, estado da reserva, conclusão histórica,
validade atual e próxima ação. Não deduza titularidade pela conversa nem
revele sessões de terceiros. Consultar não requer criar participação,
reservar, aprovar ou executar.

## Selecionar apenas o projeto relevante

Exemplo em PowerShell para um projeto inicializado e já cadastrado em
`seguros`. Use o executável e os caminhos efetivos da instalação.

```powershell
$aag = 'D:\aag\entry\Scripts\aag.exe'
$eco = @('--config', 'D:\aag\config\config.toml', '--ecosystem', 'seguros')
$root = 'D:\workspace\Orçamento Serviço'
$project = & $aag @eco project resolve --path $root | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw 'Confira o cadastro e a identidade física do projeto' }
$target = $eco + @('--project', $project.project_ref)
& $aag @target pending --limit 10
& $aag @target plan list --query 'cache' --limit 10 --format table
```

O MCP equivalente é `project_resolve(workspace=...)`. A raiz absoluta deve
corresponder exatamente ao diretório cadastrado. O servidor não procura
projetos em diretórios ancestrais nem interpreta seu próprio diretório atual
como contexto da IDE. O contrato `project_resolution` v1 devolve o ecossistema,
alias, identificação do projeto e `project_ref` depois da validação do
manifesto e do vínculo do estado. Uma raiz desconhecida ou indisponível
gera erro. Sem raiz confiável, use `projects` ou `ecosystem_projects` e
selecione explicitamente. Não escolha automaticamente o primeiro resultado.

Uma referência conhecida e válida dispensa nova descoberta. Informe-a em
cada operação de projeto no ecossistema. Se a configuração, o diretório ou
o estado mudar, confira o cadastro e [as opções de recuperação](recovery.md).
Nunca reutilize o histórico de outro checkout por coincidência do caminho.
Em modo individual substitua `$target` por `@('--workspace', $root, '--config', 'D:\aag\config\config.toml')`.

## Descobrir e retomar o plano

O contrato `plan_list` v1, compartilhado com a ferramenta homônima, retorna
a revisão mais recente por ID com digest e objetivo. A busca literal considera
ID e objetivo sem distinguir caixa e admite até 128 caracteres. A ordenação
binária crescente por ID único desempata objetivos iguais. Use entre 1 e 50
itens, com 10 por padrão. Continue com `--after` ou `after` igual a
`next_after` enquanto o cursor for diferente de `null`. Mantenha a mesma busca.
Cada página reflete seu próprio instante de leitura. Inserções anteriores ao
cursor só aparecem ao reiniciar a busca. Não há inferência de atividade por
linha, data ou posição de inserção.

Se já conhece o plano, passe diretamente ao status. No exemplo seguinte
o ID é `cache`. Use o ID escolhido na listagem e confirme a revisão esperada.

```powershell
$response = & $aag @target plan status cache --view resume | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw 'Confira a seleção do plano' }
$plan = if ($response.PSObject.Properties['result']) { $response.result } else { $response }
$plan | ConvertTo-Json -Depth 20
if ($plan.next_task_id) {
    & $aag @target plan status cache --plan-revision $plan.plan_revision --task-id $plan.next_task_id
}
```

O MCP `plan_status(plan_id="cache", view="resume")` produz o contrato
`plan_resume` v1. Em ecossistema, informe também `project_ref` e leia o
campo `result` da resposta. O plano informa revisão, digest, versão dos fatos, baseline,
decisões, pendências e tarefa com escopo, dependências, aceite e validação.
A seleção é a mesma do status completo. A releitura usa o lock existente e
confere alterações concorrentes da revisão e dos fatos. Um conflito exige
reler o estado antes de registrar outro fato.

| Objetivo no MCP | Argumentos além do plano e contexto |
|---|---|
| Retomar | `view=resume` ou `resume_with_reuse`, sem seletores nem exportação |
| Detalhar uma tarefa | `view=full`, `task_id` do plano |
| Conferir um fato | `view=full`, `record_id` retornado pelo registro |
| Exportar | `view=full`, `export=json` ou `markdown`, sem seletores |
| Conferir elegibilidade | `view=guidance`, foco opcional por tarefa |
| Criar referência | `view=handoff`, tarefa opcional e até oito documentos distintos quando habilitados |
| Conferir referência | `view=handoff`, mesmo `plan_id` e `handoff` recebido, sem revisão ou outros seletores |

Conserve a primeira recusa na evidência. Confira `code`, `message`,
`remediation` e as duas flags no cartão da ferramenta. O resumo do cliente
pode omitir a orientação de parada. Corrija apenas uma leitura de intenção
inequívoca. Se `operator_action_required` estiver ativo, pare. A correção de
argumentos de leitura nunca autoriza repetir uma operação com efeito.

- `pending` identifica trabalho pendente. Examine `evidence` e `attention`,
  inclusive para implementação desatualizada e checks indisponíveis.
- `blocked` pede intervenção sobre o impedimento indicado. Uma tarefa com
  aprovação pendente continua exigindo decisão do operador para o digest exato.
- `reported` indica que as tarefas satisfazem os critérios de relato atuais do
  plano. Autoria e independência de review continuam sem comprovação.
- `superseded` identifica história de uma revisão anterior. Reabra a vigente.
- `inconsistent` e `no_eligible_task` pedem inspeção do vínculo ou da seleção.
  A ausência de próxima tarefa sozinha é insuficiente para inferir conclusão.

Em `review_refs`, cada tarefa com parecer indica o último registro, mesmo
quando o plano está em `reported` e o parecer não tem achados nem ressalvas.
Selecione a referência pelo `task_id` da tarefa. Use o `record_id` do parecer
em uma consulta `full` com a revisão retornada pelo plano. Confira
`is_current`, `record_current` e o vínculo com a implementação examinada.
Se os arquivos mudarem, um `PASS` histórico pode continuar visível sem
estar vigente. Para detalhar a tarefa em si, use `task_id`. O campo `omitted`
indica os detalhes disponíveis por esses seletores ou por exportação do
[plano completo](../reference/cli.md#retomada-entre-sessões). A visão
`resume` aceita revisão opcional e exige consulta separada para seletores
ou exportação. Ao alternar de modelo, transfira só a referência, plano,
revisão, digest e fatos relevantes. Revalide antes de agir. Progresso e
pareceres nunca aprovam nem executam operações.

### Consultar retomada e verificações juntas

Use `resume_with_reuse` quando também precisar conferir a cobertura da
verificação da tarefa selecionada. A CLI e a ferramenta MCP `plan_status`
produzem o contrato `plan_resume_with_reuse` v1 com a mesma observação.

```powershell
$response = & $aag @target plan status cache --view resume_with_reuse | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw 'Confira a seleção do plano' }
$data = if ($response.PSObject.Properties['result']) { $response.result } else { $response }
$data.resume.next_task_id
$data.reuse | ConvertTo-Json -Depth 20
```

No MCP, envie `{"plan_id":"cache","view":"resume_with_reuse"}` e acrescente
`project_ref` em ecossistema. O campo `resume` preserva a resposta original
de `view="resume"`. O campo `reuse` vale `null` para tarefa guiada, ausência
de próxima tarefa ou relatório governado indisponível. Se houver relatório,
confira `reusable`, `scope` e `invalidations`. Uma evidência válida não
autoriza efeitos. Os seletores de tarefa e registro e a exportação continuam
reservados às visões que os aceitam.

Para repetir a prova do contrato original, execute
`python scripts/check_resume_compatibility.py` em um clone com `f0b55e3`
disponível. O script extrai o validador dessa revisão por `git archive` e
confere em outro processo as respostas atuais para uma tarefa guiada e
uma governada pendente, concluída e obsoleta. Tudo ocorre em diretório
temporário externo.

## Investigar pendências

A consulta `pending` v1 lista até 50 referências do projeto selecionado,
10 por padrão. Prioriza runs em execução ou com efeito incerto, inclusive
filhos de tarefas, e inclui aprovações, tarefas sem conclusão registrada,
runs prontos e referências de colaboração da revisão vigente de cada plano.
O último progresso com pendências e o último parecer desfavorável ou
inconclusivo vinculado à implementação podem aparecer juntos. Um progresso
vazio encerra só a pendência de progresso e um parecer favorável substitui
só o parecer anterior. Nova implementação supera os dois relatos anteriores.
As referências são ordenadas por plano, tarefa e posição de registro.
`has_more` avisa quando o recorte é parcial. A marca `historical` exige
consultar o status antes de tomar qualquer decisão. Uma tarefa sem conclusão
pode estar interrompida, ter falhado ou ainda aguardar execução.

Use `view="compact"` no MCP em `task_status`, `run_status` ou
`consultation_status`, ou `--view compact` nos comandos equivalentes.
O campo `details` fornece as chaves da visão completa, que permanece o padrão.
O status de run é histórico. A tarefa revalida os inputs e a consulta
apresenta os limites e a atualidade das fontes citadas. Nenhuma dessas
consultas repete o efeito. Reconcilie incertezas explicitamente e confira
a proposta integral com `task inspect` antes da aprovação.

## Escolher e explicar a próxima ação

Com os mesmos `$aag` e `$target` do início do guia, consulte o plano já
cadastrado. Substitua `cache`, `replace` e a revisão pelos valores do seu plano.

```powershell
& $aag @target next cache --format human
& $aag @target explain cache --task-id replace --plan-revision 1
& $aag @target plan status cache --view guidance --task-id replace
```

Os três comandos e o MCP `plan_status(view="guidance")` usam a mesma
decisão consultiva. Em `plan_guidance`, `next_task_id` conserva a primeira
tarefa com pré-requisitos satisfeitos segundo o status legado.
`selected_task_id` identifica o foco solicitado ou a primeira atividade
efetivamente disponível na ordem do plano. A primeira tarefa pode aguardar
aprovação enquanto outra independente está disponível. Sem alternativa,
o resultado explica o bloqueio. Consulte `recommendation` para ver o motivo,
o papel responsável e a forma segura de prosseguir.

Cada item em `tasks` indica disponibilidade, resultado relatado,
conclusão governada verificada, bloqueios e pré-requisitos diretos e
transitivos. A lista transitiva inclui os diretos. O seletor de tarefa
mantém os pré-requisitos no recorte. `independent_task_ids` indica as
tarefas sem vínculo de precedência com o foco. Essa independência lógica
não prova isolamento de arquivos nem permite execução concorrente.
Um efeito local incerto bloqueia a continuidade do workspace. Reconcile
explicitamente. O perfil `risk` orienta a revisão e preserva os controles.

Antes de recomendar uma tarefa guiada, `guidance` e `handoff` conferem o
escopo declarado sob o mesmo lock da consulta. Um alvo protegido
(`protected_target`), leitura sem autorização (`operation_denied`) ou
observação inviável (`observation_unavailable`) bloqueia a tarefa. Use
`explain` para consultar o motivo e `unavailable` para o detalhe da falha.
Uma tarefa independente pode continuar disponível. Se apenas o arquivo
final ainda não existe e o diretório pai é válido, `planned_creation`
permite planejar a criação. Para registrar a implementação, o arquivo já
deve existir. As observações compartilhadas expiram ao fim da consulta.

Em proposta governada, a falta de controle obrigatório
(`control_unavailable`) impede a recomendação de execução. O runtime
confere a política de todas as operações antes de iniciar os efeitos e
revalida cada efeito individualmente. Se um controle se perder depois
da escrita, inspecione os runs e siga o [guia de recuperação](recovery.md).
Uma operação já concluída não é repetida pela retomada.

## Transferir uma referência após compactação

No Copilot do IntelliJ ou no Codex, peça ao agente que use
`plan_status(plan_id="cache", task_id="replace", view="handoff")`.
Guarde o resultado JSON de `plan_handoff` no local autorizado para a troca
de sessão. Em ecossistema, use o `result` e preserve `project_ref` ao lado.
Na outra sessão, selecione o mesmo projeto e passe a referência no campo
`handoff` de `plan_status`, com o mesmo `plan_id` e `view="handoff"`.
Esse percurso independe de notificações de compactação ou do histórico
da conversa. Pela CLI, use um arquivo externo novo e UTF-8 sem BOM.

```powershell
$reference = Join-Path $env:TEMP ("aag-" + [guid]::NewGuid() + ".json")
$json = & $aag @target plan status cache --view handoff --task-id replace
if ($LASTEXITCODE -ne 0) { throw 'Não foi possível gerar a referência' }
[IO.File]::WriteAllText($reference, $json, [Text.UTF8Encoding]::new($false))
& $aag @target plan status cache --view handoff --handoff $reference
```

A CLI também aceita o envelope de ecossistema quando a seleção coincide.
A referência inclui vínculos por digest, revisão e versão dos fatos,
identificadores de registros e checks e referências de decisões do plano.
Contém identificadores do projeto em forma de digest e IDs técnicos do
trabalho. Proteja o arquivo como metadado local. Ele não contém histórico
de conversa, comandos, texto dos pareceres ou credenciais de aprovação.
É possível vincular até oito referências de memória ou especificação
aceitas e vigentes por `--document-ref ARQUIVO` repetido, ou
`document_refs` no MCP com consultas de documentos habilitadas.
Use o objeto `reviewed_document_ref` completo de cada revisão aceita.
Na retomada os vínculos retirados ou superados deixam de aparecer.

O resultado `handoff_check` compara a referência com o mesmo banco físico,
workspace, configuração, plano, fatos e observações atuais. A substituição
do banco ou projeto exige conferir a origem. `changed` identifica alterações
ou impossibilidade de observação em `changes`. Examine a orientação atual em
`guidance`, inclusive antes de adotar a nova `reference`. Uma referência
`current` indica correspondência com o estado observado. Confira separadamente
aprovação, bloqueios e validade das evidências. A validade pode mudar mesmo
sem um novo fato. A releitura protege contra operações cooperantes e
confere a versão ao terminar. Edições externas ainda podem ocorrer a qualquer
momento. Uma referência não é assinatura de autoria nem autorização.

## Reaproveitar verificações observadas

Em tarefas governadas, `reuse` aparece em `task inspect`, no status compacto
de tarefa e nas consultas de plano que detalham a verificação do foco.
O contrato `verification_reuse` indica `reusable`, os runs válidos,
digests da proposta e dos inputs, checks e motivos de invalidação.
`repeat_checks` é uma indicação para replanejar a validação. Uma execução
incerta exige recuperação explícita antes de qualquer nova tentativa.
Use `task status` completo para conferir os arquivos, comandos e observações.

A consulta exige a proposta exata, configuração, política, workflow,
comando efetivo, controles, vínculos dos runs e os manifestos antes e depois
dos checks. Os checks novos identificam o banco e o workspace por digest
em `verification.task_inputs.workspace_binding`. Evidência histórica sem
esse vínculo continua legível e recebe `verification_scope_unknown` em
`current_verification.reasons`. Um vínculo diferente gera
`verification_scope_changed`. Nos dois casos, a conclusão e o parecer
anteriores permanecem no histórico, sem sustentar novas implementações,
revisões ou a liberação de dependentes locais ou em outro projeto.
Para obter evidência atual, revise o estado presente e prepare uma nova
proposta com aprovação explícita. A cobertura se limita aos inputs declarados. O ambiente
inteiro e dependências implícitas não foram atestados. Nenhum resultado
substitui a revalidação imediatamente anterior aos efeitos.

## Enviar um recorte a outra sessão

Use o [pedido de delegação](modules.md#preparar-e-retomar-um-recorte) e
entregue o contexto mínimo. Mantenha credenciais, logs e reservas na sessão
de origem. A nova sessão revalida o recorte no projeto correspondente.
Uma geração vencida, mudança de HEAD, manifestação de novo conteúdo ou
nova revisão de plano exige atualizar a referência. Se a tarefa exige
independência, confira o detalhe do parecer mesmo quando o veredito for PASS.
