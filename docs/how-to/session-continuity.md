# Retomar uma entrega em outra sessão ou modelo

Para uma pergunta simples, responda diretamente. Use o plano compartilhado
quando o trabalho precisar sobreviver à sessão. O operador cadastra projetos
no [TOML local](../reference/configuration.md#ecossistemas) e mantém o mesmo
runtime ao trocar de ferramenta.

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

- `pending` identifica trabalho pendente. Examine `evidence` e `attention`,
  inclusive para implementação desatualizada e checks indisponíveis.
- `blocked` pede intervenção sobre o impedimento indicado. Uma tarefa com
  aprovação pendente continua exigindo decisão do operador para o digest exato.
- `reported` indica que as tarefas satisfazem os critérios de relato atuais do
  plano. Autoria e independência de review continuam sem comprovação.
- `superseded` identifica história de uma revisão anterior. Reabra a vigente.
- `inconsistent` e `no_eligible_task` pedem inspeção do vínculo ou da seleção.
  A ausência de próxima tarefa sozinha é insuficiente para inferir conclusão.

Use `review_refs` para recuperar achados com `record_id`. Se já conhece a
tarefa, consulte `task_id` diretamente na visão completa. O campo `omitted`
indica os detalhes disponíveis por esses seletores ou por exportação do
[plano completo](../reference/cli.md#retomada-entre-sessões). A visão
`resume` aceita revisão opcional e exige consulta separada para seletores
ou exportação. Ao alternar de modelo, transfira só a referência, plano,
revisão, digest e fatos relevantes. Revalide antes de agir. Progresso e
pareceres nunca aprovam nem executam operações.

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
