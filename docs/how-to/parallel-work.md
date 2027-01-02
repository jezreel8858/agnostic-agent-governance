# Trabalhar em várias demandas na mesma máquina

Comece pelo [cadastro da janela](workspace-discovery.md). Escolha a mesma
instalação, o mesmo TOML e a mesma modalidade de projeto em todos os terminais
e servidores. Uma consulta simples dispensa demanda. Para o primeiro ensaio,
use repositórios locais descartáveis e o [exemplo executável](../../examples/parallel/README.md).

## Da intenção à revisão

Peça “Implemente a correção do BUG-123 no projeto A, utilizando uma worktree
dedicada”. O agente consulta `workspace_inventory(observe="auto")` na janela
vinculada, seleciona o projeto admitido e localiza a demanda por referência.
Se houver ambiguidade, confirme a escolha. Para diagnosticar antes de criar
qualquer demanda, use `work_context` com `action=readiness` e o `project_ref`
escolhido. Em `missing_develop`, continue consultando e planejando. O operador
decide como [obter a base](worktrees.md) antes de preparar um novo destino.

1. Retome o `work_id` ou crie a demanda autorizada. Entre com `join` e
   `role=implementation`. Em `status`, inclua `project_ref` e `session_ref`.
   Sem destino, siga `readiness.next`. Somente em `operator_prepare` forneça
   ao operador o comando para criar a worktree e aguarde a decisão.
2. Consulte novamente. Confira projeto, caminho físico, branch, HEAD e
   revisão. [Decida sobre a reserva](#decidir-sobre-a-reserva) por destino.
   Para preparar uma proposta nova, use a reserva geral. Reutilize o
   `context` devolvido sem alterações, inclusive na leitura de preimagens.
3. Para arquivos existentes, use `prepare` e `execute` com a
   [leitura governada](../reference/contracts.md#pedido-de-leitura).
   Congele a proposta com `task_prepare`, checks nomeados e entradas
   explícitas. Forneça a inspeção local ao operador. Só ele aprova o digest
   e a revisão exatos. Diante de recusa, interrompa a operação. Nunca use
   um editor ou terminal para contornar a decisão.
4. Execute `task_execute` e confira `task_status` no destino original.
   Exija `completed`, `current_verification.valid=true`, manifesto esperado
   atual e evidência observada de todos os checks. Abra uma participação
   `review` para o parecer independente. Registre os vínculos com `work link`
   quando pertinentes. Preserve os runs e libere a reserva com `release`
   e a geração vigente após resolver qualquer incerteza.

### Decidir sobre a reserva

Na retomada, diferencie a geração do inventário da geração da reserva.
Por exemplo, o inventário pode continuar na geração 2 enquanto a liberação
e a nova reserva de uma worktree levam o destino à geração 3. Consulte
`work_context` com `action=status` e a participação original. Compare
`context.inventory_generation` com a geração do inventário e
`context.generation` com `generation` do destino selecionado em `targets`.
Se os vínculos conferirem, reutilize o contexto inteiro. Nunca copie o
número de uma geração para a outra.

Na resposta de `status`, selecione o destino e confira primeiro
`targets[].guidance.activity`. O campo `next` mantém os valores anteriores
para os clientes existentes. O contexto de leitura por si só não dá
permissão para editar.

- Com `needs_reconciliation`, o titular deve conferir e reconciliar os
  efeitos incertos no destino original. Com `running`, aguarde a execução.
  Se a sessão foi interrompida, confirme que o processo terminou antes de
  [reconciliar](recovery.md). Em ambos os casos, preserve a reserva e
  evite repetir a operação, mesmo após o vencimento.
- Com `idle`, confira `guidance.holder`, `expired` e `next`. A reserva pode
  estar livre (`free`), pertencer à participação atual (`mine`) ou a outra
  (`other`). Sem `session_ref`, uma reserva ocupada fica `unconfirmed`.
  Consulte `guidance.hint` para a orientação do caso. Uma leitura ou o
  vencimento do prazo preserva o titular e a geração.

Se o destino indicar `inspect`, interrompa a edição mesmo que falte
`guidance`. Cada operação volta a conferir a geração e as condições aplicáveis.

| Valor de `next` | Conduta |
|---|---|
| `claim` | Adquira a reserva com a geração observada. Guarde o pedido completo, inclusive essa geração. |
| `continue` | A participação já é titular. Confira identidade e escopo, reutilize o `context` do status e consulte proposta e efeitos pendentes. Não faça outro `claim`. |
| `read_only` | Limite-se às consultas permitidas. Se precisar receber a edição, solicite transferência ao operador. |
| `reconcile_or_recover` | Com a reserva expirada e sem efeitos pendentes, o titular pode encerrar com `release` e a geração vigente, sem recuperar antes. Para continuar a edição, solicite `recover` ao operador e obtenha o novo contexto. Os demais participantes permanecem em leitura. |
| `reconcile_or_release` | Mantenha as [restrições da reserva legada](recovery.md#reserva-anterior-sem-identidade-completa). Reconcilie antes de liberar. |
| `inspect` | Interrompa a edição e investigue a divergência com o operador. Nunca reconstrua o contexto ou altere IDs manualmente. |

### Operador no CMD ou Git Bash

Os comandos abaixo usam o mesmo TOML e a mesma janela do servidor individual.
No ecossistema, acrescente `--ecosystem NOME` antes do subcomando. Use uma
pasta privada externa já existente em D:. O agente preenche os marcadores
`WORK`, `REF`, `SESSION`, `TASK`, `N` e `DIGEST` a partir das respostas.
Separe os comandos administrativos da inspeção e da decisão de aprovar.

```console
aag --config D:/lab/operator.toml work readiness --window loja --project-ref REF
aag --config D:/lab/operator.toml work status WORK --window loja --project-ref REF --session-ref SESSION
```

Somente se não houver destino e `readiness.next=operator_prepare`, o operador
pode criar a worktree. Em seguida, consulte o status novamente.

```console
aag --config D:/lab/operator.toml worktree create WORK --window loja --project-ref REF --branch fix/bug-123
```

Com `next=continue` e a proposta preparada, exporte o contexto em arquivo novo. Confira
se corresponde à sessão e à geração da proposta. Pare se qualquer etapa falhar.

```console
aag --config D:/lab/operator.toml work status WORK --window loja --project-ref REF --session-ref SESSION --context-only > D:/lab/bug-123.json
aag --config D:/lab/operator.toml --work-context D:/lab/bug-123.json task inspect TASK --revision N
```

Após revisar conteúdo, configuração, entradas, comandos e digest completo,
o operador que decidir autorizar executa apenas a aprovação correspondente.

```console
aag --config D:/lab/operator.toml --work-context D:/lab/bug-123.json task approve TASK --revision N --digest DIGEST
```

Sem acesso do agente à leitura governada ou ao terminal, o operador pode
obter o SHA-256 de um arquivo regular autorizado, após conferir o caminho,
a ausência de links e o limite de 1 MiB na worktree. No CMD use
`certutil -hashfile "D:\wt\DESTINO\answer.txt" SHA256`. No Git Bash use
`sha256sum -- "D:/wt/DESTINO/answer.txt"`. Em erro, pare. Nunca deduza a
preimagem de um trecho de texto ou use `null` para suprir um erro de acesso.

## Escolher a demanda e assumir a edição

O exemplo usa PowerShell e a janela `loja` já sincronizada. Antes de criar
uma branch, atualize a referência local de `origin/develop` conforme a
política do repositório. Confirme o alias `A` no inventário. Os comandos de
criação de worktree e de transferência cabem ao operador.

```powershell
$inventory = aag workspace status --window loja | ConvertFrom-Json
$a = $inventory.projects | Where-Object alias -eq A
$bug = aag work create --window loja --reference BUG-123 --request-id issue-123 | ConvertFrom-Json
$work = $bug.work_id
$session = aag work join $work --window loja --role implementation --request-id chat-1 | ConvertFrom-Json
$project = @('--window','loja','--project-ref',$a.project_ref)
$who = @('--session-ref',$session.session_ref)
$state = aag work status $work @project @who | ConvertFrom-Json
if (!$state.targets -and $state.readiness.next -eq 'operator_prepare') {
    aag worktree create $work @project --branch fix/bug-123
    if ($LASTEXITCODE) { throw 'Verifique a preparação' }
    $state = aag work status $work @project @who | ConvertFrom-Json
}
if ($state.targets.Count -ne 1) { throw 'Confira a seleção e a prontidão' }
$tree = $state.targets[0]
$tree | Select-Object worktree_ref, path, branch, head, revision, generation, task_id, next
```

Confira o destino e o escopo antes de prosseguir. Neste exemplo, a proposta
exige reserva geral. Na retomada, confirme a mesma participação e a geração
vigente. Se já houver proposta, consulte também `task status` antes de editar.

```powershell
if ($tree.next -eq 'claim') {
    $request = @('work','claim',$work) + $project + $who +
        @('--worktree-ref',$tree.worktree_ref,'--generation',$tree.generation)
    $lease = aag @request | ConvertFrom-Json
    if ($LASTEXITCODE) { throw 'Consulte o status antes de prosseguir' }
    $current = $lease.context
} elseif ($tree.next -eq 'continue' -and !$tree.task_id) {
    $current = $tree.context
} else {
    throw 'Confira a próxima ação e o alcance da reserva'
}
if (!$current) { throw 'Contexto indisponível' }
$context = Join-Path $env:TEMP ([IO.Path]::GetRandomFileName())
[IO.File]::WriteAllText($context, ($current | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
aag --work-context $context pending --format human
```

Se for importar um [plano portátil](parallel-plans.md), faça isso antes da
reserva. Use `work link` para associar a proposta exata, dependências de
outros projetos e identificadores não secretos de recursos compartilhados.
No segundo chat, crie FEAT-456 com outros IDs de requisição e sessão. Repita
a [preparação de worktree](worktrees.md) e a reserva para cada repositório
editado, A e B. Use o contexto devolvido por cada reserva em arquivo separado.
Confirme o caminho da edição com o host antes de prosseguir. O checkout
principal permanece disponível para consultas e planejamento.

Para o terceiro chat, use `work join` com `--role review` e outro
`--request-id`. Solicite `work status` com sua própria sessão. O contexto
do destino permite consultar plano, pendências e resultados. Um parecer
deve registrar a origem declarada. Um participante de revisão não ganha
permissão para executar ou aprovar alterações.

## Escolher o alcance da reserva

O exemplo acima usa a reserva geral. Ela permite preparar e executar
operações governadas no destino depois das aprovações e verificações
aplicáveis. Para preparar uma proposta nova, omita `task_id` no `claim`.
Por exemplo, procure `BUG-123` com `reference` em `list` e use o `work_id`
retornado para participar e reservar o destino. Copiar `BUG-123` para
`task_id` restringe a reserva e impede preparar a proposta geral.

Para trabalhar somente em uma tarefa de um plano, consulte a orientação
atual e acrescente `--plan-id ID --revision N --task-id T --expected-version V`
ao `work claim`. O titular vê o plano e a proposta em `work status`. Somente
a [proposta local vinculada](parallel-plans.md) pode produzir novos efeitos.
Uma operação avulsa já aprovada exige uma reserva geral. Informar apenas
`--task-id` reserva a edição para coordenação, sem selecionar uma proposta
executável. Leituras e consultas de estado dispensam a reserva de escrita.

Se a resposta da aquisição se perder, repetir o pedido original exato é
idempotente enquanto a reserva original estiver vigente. Preserve a geração
pedida e a versão dos fatos do plano. Por exemplo, se `claim` recebeu geração 0
e o status já indica `continue` com geração 1, use o contexto de geração 1.
Enviar outro `claim` com 1 resulta em `reservation_stale`. Só `renew` prorroga
o prazo da mesma geração.
Ao registrar progresso, use a versão atual dos fatos. Se precisar mudar
de proposta, libere a reserva e faça uma nova seleção.

## Retomar depois de reiniciar o MCP

Com [initialize-aag](initialize-aag.md) e o
[servidor vinculado](workspace-discovery.md#vincular-o-mcp-à-janela),
o agente recupera o contexto mesmo em um chat novo. Quando precisar da
seleção, consulte `workspace_inventory(observe="auto")`, identifique cada
projeto solicitado e reutilize o contexto enquanto for válido. Uma consulta
MCP de demandas pode usar
`work_context(request={"schema_version":"1","action":"list","reference":"BUG-123"})`.
O transporte completa a janela omitida antes de validar o pedido v1.
Retome o mesmo `session_ref` ou repita o `join` original com o mesmo
`request_id`. Consulte `status` com demanda, projeto e sessão e siga
[`targets[].next`](#decidir-sobre-a-reserva). Em `continue`, consulte
`pending` e a proposta conhecida com `task_status` no contexto retornado.
Para um plano conhecido, use `plan_status`
com `view="resume"` e o contexto do destino. A sessão e a reserva ainda
precisam ser válidas para trabalhar na worktree.

Se o host indicar o arquivo ativo de BUG-123, o agente pode passar seu
caminho absoluto como `target` na mesma consulta de inventário. Com
`observation.target.status="worktree"`, confira `work_id` e `worktree_ref`
no `status` da demanda. Valide a sessão, a reserva e a geração antes de
reutilizar o contexto do destino. A descoberta não transfere a edição, não
cria outra demanda nem autoriza trabalho no checkout principal. Quando a
fonte ou a política não permitir resolver o caminho, recupere a demanda
conhecida pelo vínculo original e esclareça ambiguidades antes de prosseguir.

Fechar um projeto na IDE não encerra a demanda. Uma fonte incompleta pode
omitir projetos ainda abertos. Mesmo após remoção autorizada da seleção, os
registros permanecem. Para retomar, use a janela autorizada, confirme a
identidade e revise a validade da reserva, que pode ter expirado.

Em `inventory_conflict`, consulte o inventário vigente uma vez com
`workspace_inventory()`. Reconfirme a identidade do alvo, a demanda, a
sessão e o destino. Pare se houver ambiguidade. Não repita efeitos
automaticamente. Se o resultado anterior for incerto, reconcilie primeiro.

Pela CLI, continue informando as referências explícitas.

1. Com IDs conhecidos, use `work status WORK --window loja --session-ref SESSION`.
   Caso contrário, localize a demanda por `work list --window loja --reference BUG-123`.
   Havendo mais de uma, selecione explicitamente. O operador pode localizar
   participantes e titulares em `work sessions WORK --window loja`.
2. Confira projeto, destino, branch, revisão, geração e próxima ação.
   Revalide o handoff e as evidências. Uma mudança de inventário exige
   contexto atualizado. Se houver interrupção, siga a [recuperação](recovery.md).
3. Para um participante diferente, crie uma participação nova. Para uma transferência
   consentida, o operador executa `aag work transfer WORK --window loja
   --project-ref REF --worktree-ref WT --session-ref OLD --to-session NEW
   --generation N`. Passe somente o novo contexto ao destinatário. A geração
   anterior perde validade. Nenhuma autorização é gerada pela transferência.
4. Renove em checkpoints úteis com `renew`. Termine com `release` para cada
   destino antes de `pause` ou `close`. Use `resume` para reabrir trabalho
   pausado. O encerramento preserva os dados e as worktrees.
5. Compare os planos e as alterações observadas com
   `aag work integration WORK --window loja --compare OTHER`. Refaça os
   checks indicados sobre a composição final em ambiente apropriado. O AAG
   não integra branches.

Janelas com a mesma âncora e escopo compartilham a demanda. Para um projeto
fora da janela, o status mostra somente `project_ref`, `next` e `reason`.
Vínculos que dependem de projetos ausentes ficam ocultos. Volte à janela
original para inspecioná-los. Essa redução de metadados preserva o histórico
e não autentica os participantes.

## Piloto com Copilot

Execute o roteiro em projetos sintéticos em cada IDE e registre versões da
IDE, Copilot, modelo declarado, AAG, sistema operacional e fonte do inventário.

- **IntelliJ IDEA** — abra A, anexe B e Angular e confirme as raízes de
  conteúdo de api, domain e infra. Consulte o servidor JetBrains autorizado
  ou um inventário explícito. Confira três projetos. Abra uma segunda janela,
  remova B dela e confira B na primeira. Teste também a ausência do servidor.
- **VS Code** — abra a janela multi-root e confira o arquivo salvo e as
  pastas ativas. Em uma janela de registro com `roots/list` negociado,
  use `workspace_inventory(observe="force")` após anexar uma pasta.
  Confirme que a cobertura é desconhecida e compare com uma janela
  configurada para observar o arquivo salvo.

Repita em cada IDE com o [laboratório sintético](../../examples/parallel/README.md).

1. Abra dois chats independentes e uma conversa de revisão. Registre para
   A e B a raiz, branch, HEAD, `git status --porcelain` e SHA-256 dos arquivos.
   Guarde os bytes das alterações prévias. Confira os mesmos dados antes
   e depois em cada worktree.
2. No primeiro chat reserve BUG-123 em A. No segundo, entre na mesma demanda
   como outro implementador. Espere `checkout_reserved` após a confirmação
   do primeiro. Uma recusa por lock ocupado só comprova contenção temporária.
   Consulte o estado, sem editar. Na revisão, entre como `review`, inspecione
   as evidências e confirme as recusas de reserva e execução.
3. Prepare FEAT-456 em outra worktree de A e BUG-789 em B. Execute propostas
   autorizadas com marcadores diferentes no mesmo caminho relativo. Registre
   a sobreposição real dos checks ou a impossibilidade de observá-la.
   Verifique que os dois checkouts principais permaneceram intactos.
4. Interrompa o transporte, reinicie o MCP e recupere o estado. Confira
   aprovação, manifesto, runs e contadores antes de prosseguir. Após resolver
   pendências, renove, transfira pela CLI e teste a geração antiga. Verifique
   o escopo e a falta de aprovação para uma nova proposta. Siga a
   [recuperação](recovery.md) diante de incerteza.
5. Em ensaio separado e autorizado, confira o arquivo ativo com `target`.
   Sem comprovação de roteamento, abra a worktree em janela própria e
   confirme o checkout antes da edição nativa. Só então acrescente um
   marcador nativo exclusivo em arquivo descartável. Verifique onde os
   bytes realmente mudaram em todos os destinos. Pare se houver desvio.
6. Registre o parecer, libere as reservas e desfaça somente os marcadores
   sintéticos cujas pós-imagens ainda coincidam. Restaure os bytes prévios
   e compare os estados iniciais. Preserve divergências para inspeção.

Registre por execução, sem credenciais, dados pessoais ou transcrições,
o resultado da CLI, do MCP stdio, das fixtures, do Copilot na IDE, o destino
nativo observado, intervenções manuais, versão e lacunas. AAG controla
somente operações mediadas pelo runtime.

| Host | Piloto na IDE | Destino nativo | Intervenções e evidências do host |
|---|---|---|---|
| Copilot no IntelliJ IDEA | Pendente | Não verificado | Sem observação real |
| Copilot no VS Code | Pendente | Não verificado | Sem observação real |

Os testes de transporte e as fixtures de host não homologam o Copilot.
