# Retomar uma mudança entre o IntelliJ e o Codex

Esta prova usa dois projetos de laboratório. Substitua os caminhos por diretórios
graváveis da sua conta. Guarde a instalação, a configuração, os bundles e os
arquivos de troca fora dos dois projetos. Os exemplos supõem PowerShell 5.1
ou 7 no Windows e uma cópia aprovada do AAG no diretório atual.

## Preparar o ambiente com PATH restrito

Instale pelo [bootstrap Python](installation.md) com `--with-mcp`. Se a rede
for restrita, use o procedimento offline do mesmo guia. Defina caminhos
absolutos e prepare dois projetos descartáveis ainda inexistentes.

~~~powershell
$aag = 'D:/aag/entry/Scripts/aag.exe'
$config = 'D:/aag/config/config.toml'
$lab = 'D:/Lab AAG'
$exemplos = (Resolve-Path examples/evolution).Path
New-Item -ItemType Directory "$lab/alpha","$lab/beta","$lab/troca"
foreach ($id in 'alpha','beta') {
    & $aag --config $config --workspace "$lab/$id" init --project-id $id
    Set-Content -Encoding Ascii "$lab/$id/cache.py" 'def lookup(now): return 42 if now <= 5 else None'
}
~~~

Integre no TOML do operador, preservando o runtime e outras configurações.
Se já existir a tabela MCP, edite sua lista uma vez. Inclua `documents` apenas
se desejar consultar [documentos aceitos](reviewed-documents.md).

~~~toml
[ecosystems.lab.projects]
alpha = "D:/Lab AAG/alpha"
beta = "D:/Lab AAG/beta"

[mcp]
capabilities = ["ecosystem", "collaboration", "tasks", "documents"]
~~~

~~~powershell
$eco = @('--config',$config,'--ecosystem','lab')
$ref = (& $aag @eco project resolve --path "$lab/alpha" | ConvertFrom-Json).project_ref
$alvo = $eco + @('--project',$ref)
& $aag @alvo risk --file "$exemplos/read.json"
& $aag @alvo plan register --file "$exemplos/plan.json"
& $aag @alvo next cache
& $aag @alvo explain cache --task-id verify
~~~

Confirme que a leitura permanece diagnóstica e que `verify` depende de
`boundary`. A alteração do código e a execução de checks precisam de
autorização própria. A [prova automatizada](../../benchmarks/evolution_scenario.py)
demonstra a preparação de uma tarefa governada, aprovação explícita e execução
de um check local, com dados descartáveis.

## Abrir o projeto no IntelliJ IDEA com GitHub Copilot

~~~powershell
$hostArgs = @('--host','copilot-jetbrains','--executable',$aag)
$bundle = "$lab/jetbrains-v1"
& $aag @eco doctor @hostArgs --mcp --probe
& $aag @eco render @hostArgs --output $bundle
& $aag @eco host verify @hostArgs --bundle $bundle
~~~

Confira a versão da IDE, do plugin, as ferramentas efetivamente listadas e os
argumentos de lançamento. No editor de MCP do Copilot, integre manualmente
o trecho de `jetbrains-mcp.json` conforme o [guia de bundles](host-bundles.md).
Revise as instruções e skills. Preserve entradas de terceiros. Registre a base
apenas se corresponder à distribuição original verificada. Aqui a instalação
local representa os recursos distribuídos em `alpha`.

~~~powershell
$local = "$lab/alpha"
$base = (& $aag @eco host register @hostArgs --bundle $bundle --destination $local | ConvertFrom-Json).inventory_digest
& $aag @eco skills audit --host copilot-jetbrains --destination $local --base $base
~~~

Peça ao agente para resolver a raiz aberta com `project_resolve`, consultar
`plan_status` para `cache` com `view="guidance"` e explicar o bloqueio de
`verify`. Confira a referência qualificada em cada chamada. Consulte somente
os registros necessários. Para obter o resumo com a cobertura de checks, use
`plan_status(view="resume_with_reuse")`. A resposta contém o resumo original
em `resume` e a avaliação em `reuse`. Neste plano guiado, `reuse` vale
`null`. Para simular a troca de sessão, salve a referência em UTF-8 fora
do projeto.

~~~powershell
& $aag @alvo plan status cache --view resume_with_reuse
$arquivo = "$lab/troca/retomada.json"
$json = & $aag @alvo plan status cache --view handoff --task-id boundary
[IO.File]::WriteAllText($arquivo, ($json -join "`n"))
& $aag @alvo plan status cache --view handoff --handoff $arquivo
~~~

## Trocar de sessão, modelo ou host

Reinicie o MCP. Em sessão limpa, passe apenas a identidade do projeto e a
referência. No MCP envie o objeto interno `result` como `handoff` com a
mesma referência do projeto e `view="handoff"`. Repita após compactar a
conversa ou trocar de modelo. Se a referência estiver ausente, use
`plan_list` e `plan_status`. Repita em `beta` e confira a recusa da referência
de `alpha`. Um plano com o mesmo ID não torna os projetos intercambiáveis.

Para testar a perda de validade, faça uma alteração externa controlada em
`cache.py` no laboratório. Repita a última chamada e confira `changed`.
Em tarefa governada, investigue `reuse.invalidations` e os runs originais.
Diante de execução incerta, siga o [guia de recuperação](recovery.md).

Para o Codex use `$hostArgs = @('--host','codex','--executable',$aag)`
e `$bundle = "$lab/codex-v1"`. Repita o diagnóstico, a geração, a verificação
e a integração manual conforme o bundle correspondente. Use o mesmo TOML,
runtime, raiz e referência. Compare a orientação em uma nova sessão.
Para retomar a avaliação no IntelliJ, restaure `$hostArgs` e o digest dele.
O formato das projeções e as capacidades efetivamente disponíveis podem variar.

## Atualizar preservando personalizações

Guarde o digest registrado por host e destino. Antes de integrar uma nova
distribuição, gere outro bundle em pasta vazia com as opções revistas.
Use o mesmo conjunto de `$hostArgs`, `$base` e `$local` do host em avaliação.

~~~powershell
$novo = "$lab/jetbrains-v2"
& $aag @eco render @hostArgs --output $novo
& $aag @eco host diff @hostArgs --bundle $novo --destination $local --base $base
~~~

Revise conflitos e remoções manualmente. Confira o hash dos arquivos
personalizados antes e depois e reinicie a sessão após integrar a seleção
autorizada. Registre os resultados no [roteiro de pilotos](collaboration-pilots.md).
O teste de transporte e a execução de fixtures não homologam a IDE.
