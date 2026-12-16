# Trabalhar em várias demandas na mesma máquina

Comece pelo [cadastro da janela](workspace-discovery.md). Escolha a mesma
instalação, o mesmo TOML e a mesma modalidade de projeto em todos os terminais
e servidores. Uma consulta simples dispensa demanda. Para o primeiro ensaio,
use repositórios locais descartáveis e o [exemplo executável](../../examples/parallel/README.md).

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
$tree = aag worktree create $work --window loja --project-ref $a.project_ref --branch fix/bug-123 | ConvertFrom-Json
$target = @('--window','loja','--project-ref',$a.project_ref,'--worktree-ref',$tree.worktree_ref)
$claim = aag work claim $work @target --session-ref $session.session_ref --generation 0 | ConvertFrom-Json
$context = Join-Path $env:TEMP "$work.json"
[IO.File]::WriteAllText($context, ($claim.context | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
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
aplicáveis. Use essa modalidade para preparar uma proposta nova.

Para trabalhar somente em uma tarefa de um plano, consulte a orientação
atual e acrescente `--plan-id ID --revision N --task-id T --expected-version V`
ao `work claim`. O titular vê o plano e a proposta em `work status`. Somente
a [proposta local vinculada](parallel-plans.md) pode produzir novos efeitos.
Uma operação avulsa já aprovada exige uma reserva geral. Informar apenas
`--task-id` reserva a edição para coordenação, sem selecionar uma proposta
executável. Leituras e consultas de estado dispensam a reserva de escrita.

Uma repetição exata recupera a reserva sem prorrogar o prazo. Guarde o
pedido original, inclusive a geração e a versão dos fatos do plano.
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
Recupere a demanda com `status`. Para um plano conhecido, use `plan_status`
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
3. Para outro chat, crie uma participação nova. Para uma transferência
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
- **Ambos** — mantenha duas demandas em A e uma leitura de revisão.
  Abra a worktree correta em janela separada antes de qualquer edição nativa
  sem prova de redirecionamento. Edite um marcador descartável, verifique
  `git status` e o conteúdo nos três destinos. Reinicie o MCP e transfira
  a edição. Verifique a recusa da geração anterior e o destino de uma nova
  tentativa. Registre lacunas e evidências sem credenciais ou transcrições.

Os testes de transporte e os fixtures de host não homologam o Copilot.
