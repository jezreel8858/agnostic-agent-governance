# Transportar um plano e retomar a implementação

Para trocar de sessão **na mesma worktree**, vá direto à retomada.
Para implementar em outro checkout, transporte o plano. Uma consulta simples
dispensa demanda e plano. O [fluxo individual](session-continuity.md)
continua disponível.

## Do planejamento à worktree

Neste exemplo em PowerShell, o operador já sincronizou a janela `principal`,
preparou a worktree e registrou o plano `cache` no projeto de origem. Use os
valores retornados por `work status`. `$demanda` é o `work_id` estável,
`$projeto` é o `project_ref` qualificado, `$arvore` é o `worktree_ref`.
Mantenha os argumentos globais do mesmo runtime e da mesma âncora.

```powershell
$local = @('--workspace', 'D:/projetos/backend-a', '--runtime-dir', 'D:/aag')
$alvo = @('--window', 'principal', '--project-ref', $projeto, '--worktree-ref', $arvore)
aag @local work import $demanda @alvo --plan-id cache --revision 2
```

Faça a importação com a reserva livre. A CLI do operador seleciona a revisão
atual do plano JSON, sem registros de progresso. O destino confere o escopo
inteiro pela política de leitura local, incluindo caminhos de criação previstos.
O recibo `plan_transfer` v1 identifica os dois bancos por digest e registra
ID, revisão e digest de cada plano. A primeira revisão local é 1, mesmo que
a origem já esteja na revisão 2. Uma repetição com o mesmo conteúdo reutiliza
a revisão local. Um conflito exige conferir o histórico do destino.

Se o status for `remapping_required`, confira os IDs lógicos em `pending`.
Nenhuma revisão foi gravada. Para cada tarefa governada, prepare uma proposta
no destino com o contexto de edição daquela worktree. Libere a reserva
após conferir o estado. Informe `--remap MAPA.json` na importação, usando
os três campos retornados pela preparação local. Neste exemplo para a
tarefa lógica `replace`, substitua o digest ilustrativo pelo valor real.

```json
{
  "replace": {
    "task_id": "replace-local",
    "proposal_revision": 1,
    "proposal_digest": "0000000000000000000000000000000000000000000000000000000000000000"
  }
}
```

Mesmo IDs iguais requerem remapeamento explícito. A proposta local precisa
estar atual, com o digest e os arquivos esperados. Aprovações, execuções,
documentos, conclusões e verificações ficam no banco de origem. Uma falha
entre gravação e vínculo no índice permite repetir a importação exata.
Consulte [recuperação](recovery.md) antes de qualquer nova tentativa de efeito.

Para [reservar a tarefa](parallel-work.md#escolher-o-alcance-da-reserva),
use o ID lógico do plano de destino. O serviço obtém a identidade exata
de `bounded_change` nessa revisão. Dois planos podem ter a tarefa `fix`
e apontar para propostas diferentes. O segundo pedido recebe
`checkout_reserved` se o primeiro ainda ocupar o destino. Progresso
registrado pelo titular conserva o vínculo. A troca da revisão do plano
ou da proposta exige nova seleção antes de executar.

## Retomar em outra sessão

Guarde a referência compacta em um caminho autorizado fora dos checkouts.
Para incluir documentos aceitos no destino, repita `--document-refs ARQUIVO`
com cada referência local na criação. O exemplo usa PowerShell 7.

```powershell
$arquivo = 'D:/aag/retomada-cache.json'
$ref = aag @local work handoff $demanda @alvo --plan-id cache --task-id replace
if ($LASTEXITCODE -ne 0) { throw 'Confira a seleção e os documentos' }
$ref | Set-Content -LiteralPath $arquivo -Encoding utf8NoBOM
aag @local work handoff $demanda @alvo --plan-id cache --previous $arquivo
```

Com o MCP optativo, use a ação `handoff` de `work_context` e passe o objeto
inteiro em `previous`. A referência `work_handoff` v1 envolve o
`plan_handoff` v1. Selecione a mesma demanda, projeto e worktree. O serviço
reobserva o banco físico, a revisão, a versão dos fatos, os arquivos, a
proposta, os controles e os documentos selecionados. Um vínculo de outro
projeto produz `handoff_project_mismatch`. Inspecione `changes` quando o
status for `changed`. Um documento retirado sai da nova referência.

Uma troca de branch suspende o uso da worktree inclusive no mesmo SHA.
Confira `checkout_branch_changed` e restaure a seleção original com segurança.
Se avançou legitimamente o HEAD da branch, confira o novo commit e use
`aag @local worktree revalidate $demanda @alvo` antes de retomar. Releia
`work status` para obter o contexto atual. A troca de sessão requer
participação própria e transferência explícita quando houver outro escritor.
O handoff não concede uma reserva ou aprovação.

## Antes de integrar

Registre dependências pelo `project_ref` e recursos por nomes compartilhados
sem dados sensíveis. Vincule cada plano à sua worktree. A importação já grava
esse vínculo. Compare com outras demandas pelo `work_id`.

```powershell
aag @local work link $demanda @alvo --dependencies $projetoB --resources port-3100
aag @local work integration $demanda --window principal --compare $outraDemanda
```

O relatório consultivo `integration_report` v1 identifica pares por
`worktree_ref`. Compara caminhos relativos apenas dentro da mesma origem Git,
considerando escopos planejados, alterações rastreadas e arquivos novos
visíveis ao Git. Diferenças só de caixa também podem gerar alerta.
Recursos e dependências declarados podem atravessar projetos. O comando
usa a referência local de `origin/develop` e o ancestral comum de cada
branch. Se a referência faltar, tenta a base registrada e sinaliza a lacuna.
Confira `base_changed`, `bases_differ` e `issues` por destino. A indisponibilidade
de um checkout mantém os outros resultados visíveis.

Selecione até 64 worktrees. O relatório mostra até 32 caminhos por par,
256 ao todo e até 64 recursos comuns por par. Confira `truncated` e
`overlap_count` antes de concluir a análise. Arquivos ignorados e dependências
implícitas podem escapar. Um alerta indica risco potencial. A ausência de
alertas não comprova compatibilidade semântica. Atualize a base conforme
a política do projeto, revise o conjunto integrado, revalide os inputs e
controles e repita os checks afetados. A inspeção não faz merge.
