# Preparar e recuperar worktrees por demanda

Escolha uma demanda e o `project_ref` da janela sincronizada. Na primeira
edição de cada repositório, crie uma worktree ou adote uma existente. Para
BUG-123 e FEAT-456 em A, prepare duas branches distintas. Se FEAT-456 também
editar B, prepare outro destino em B para a mesma demanda. Para revisar as
mudanças, abra a worktree já vinculada em leitura.

## Criar pelo terminal do operador

Use Git local com suporte a `git worktree list --porcelain -z` e caminhos
absolutos diretos. No [TOML do operador](../reference/configuration.md),
fora de qualquer checkout, configure uma pasta curta, local, separada do
runtime. Reserve espaço para os arquivos materializados.

```toml
[parallel]
worktree_dir = 'D:/wt'
```

Consulte `aag work readiness --window loja --project-ref REF`. Para uma
demanda conhecida use `aag work status WORK --window loja --project-ref REF`.
Uma pasta gravável e uma branch local `develop` não bastam. Diante de
`missing_develop`, o operador confere o remoto e, com autorização, pode
usar `git -C D:/workspace/A fetch origin refs/heads/develop:refs/remotes/origin/develop`.
Confira a referência exata com `git -C D:/workspace/A show-ref --verify refs/remotes/origin/develop`
e repita a consulta. A base deve apontar diretamente para um commit. Branches
locais, tags homônimas e referências descendentes não substituem essa referência.
O AAG não faz fetch nem escolhe outra base.

Atualize `origin/develop` pelo procedimento autorizado do repositório antes de
criar. O AAG verifica o commit da referência local e falha se ela faltar.
Não consulta o remoto para determinar a atualidade da referência. Escolha
nomes de branch exclusivos. Use letras e dígitos ASCII, ponto, hífen, barra
e sublinhado, começando por letra ou dígito, até 128 caracteres.
O runtime compara o OID novamente antes de criar a worktree a partir dele.
Um destino válido conserva sua base registrada mesmo que a referência
avance ou desapareça depois. Confira o
[roteiro no CMD e Git Bash](parallel-work.md#operador-no-cmd-ou-git-bash).

No PowerShell, preencha os identificadores devolvidos pelo AAG.

```powershell
$aag = @('--config', 'D:/aag/config.toml')
$janela = 'backend'
$bug = Read-Host 'work_id de BUG-123'
$projetoA = Read-Host 'project_ref de A'
aag @aag worktree create $bug --window $janela --project-ref $projetoA --branch fix/bug-123
```

Guarde o `worktree_ref` e confira o destino físico no Git. Sem prova de que a
IDE redirecionou edições nativas, abra esse diretório em uma janela separada
antes de editar. O AAG materializa os arquivos versionados do commit de base.
Alterações locais e arquivos não rastreados do checkout de origem ficam lá.
Verifique que a base versionada é apropriada antes de preparar o destino.
A participação e a reserva de edição preservam as exigências de aprovação
da operação local.

## Adotar uma branch existente

Use a raiz exata de uma worktree vinculada ao mesmo repositório físico.
O Git deve reconhecer a branch como exclusiva daquele checkout. Um clone
independente, uma subpasta, um submódulo ou um HEAD destacado não servem
como destino. A adoção conserva a branch e os commits locais.

```powershell
aag @aag worktree adopt $bug --window $janela --project-ref $projetoA --path 'D:/wt/bug existente'
```

Se houver alterações locais, confira sua procedência e autorize a inclusão
delas com `--allow-dirty` somente quando pertencerem à demanda. Use um único
procedimento, criação ou adoção, para o mesmo repositório e a mesma demanda.

Na adoção, o runtime confere a worktree e a origem Git, o banco local e as
operações em curso sob o mesmo lock usado para executar efeitos. Se o lock
estiver ocupado ou houver um efeito incerto, uma nova tentativa falha antes
de publicar a intenção. [Recupere a operação no destino original](recovery.md#adoção-interrompida-com-operação-direta-pendente)
antes de tentar novamente. A criação reserva o destino antes de chamar o Git.

## Recuperar sem perder mudanças

Se a criação for interrompida, confira a lista de worktrees do Git, o caminho
reservado, a branch e o SHA. Preserve qualquer resultado parcial. Reabra a
mesma demanda e repita a solicitação original com as mesmas referências
somente depois de inspecionar o destino. Uma divergência exige investigação
local. Não force a reutilização de uma branch ou de um caminho.

Uma troca de branch suspende o vínculo mesmo no mesmo SHA. A substituição
da pasta, da origem Git ou do banco local também exige investigação. Para
avanço legítimo do HEAD na mesma branch, inspecione as alterações e revalide.

```powershell
$wt = Read-Host 'worktree_ref vinculado a BUG-123'
aag @aag worktree revalidate $bug --window $janela --project-ref $projetoA --worktree-ref $wt
```

Releia o plano, os documentos relevantes e as verificações. Em caso de
execução interrompida, [reconcilie a operação local](recovery.md) antes de
qualquer repetição. Mantenha branches, worktrees e bancos ao reverter a
instalação. O operador decide sobre integração e limpeza posterior.

## Limites

- O adaptador usa Git sem shell, suprime hooks e fsmonitor, desativa
  download de objetos sob demanda e recusa operações de conteúdo com
  filtros ou includes locais configurados. Repositórios que dependem de
  filtros de checkout, incluindo LFS, exigem conferência manual.
- Cada comando tem limite de 30 segundos e 1 MiB de saída. Um timeout
  durante a criação exige inspecionar também processos descendentes.
  A lista consultiva de mudanças comporta até 2.048 caminhos, incluindo
  novos arquivos não ignorados. Ela não cobre o conteúdo de submódulos.
- As verificações pressupõem Git, configuração local e diretórios sob
  controle do operador. O Git e o índice local não formam uma transação.
  Edições nativas e outros runtimes podem intervir. Sem Git, use os fluxos
  que dispensam isolamento de branches.
