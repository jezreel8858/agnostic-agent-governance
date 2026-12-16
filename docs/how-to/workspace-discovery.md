# Configurar uma janela de desenvolvimento

Abra o backend A como projeto principal. No exemplo, `api`, `domain` e
`infra` estão no Git de A. O backend B e o frontend Angular têm repositórios
próprios. A janela `loja` pode ser reaberta depois de reiniciar o AAG. Outra
janela com a mesma âncora pode ter pastas diferentes.

Use [initialize-aag](initialize-aag.md) para selecionar os projetos com o
agente, revisar a configuração e vincular o servidor à janela. Essa opção
pertence à próxima versão após a 0.2.0. O percurso manual a seguir também
serve para verificar uma configuração existente.

## Preparar a âncora uma vez

Use a [instalação local](installation.md), com Python 3.12 ou 3.13. Reserve
um diretório privado fora dos projetos para o runtime e o TOML. Este exemplo
usa `D:/aag/config.toml`. Ao adaptar um arquivo existente, preserve as demais
opções e as capacidades que já usa.

```toml
runtime_dir = "D:/aag/runtime"

[parallel]
allowed = ["D:/workspace", "D:/wt"]
worktree_dir = "D:/wt"

[mcp]
capabilities = ["operations", "tasks", "collaboration", "parallel"]
```

`allowed` delimita a leitura de candidatos. Prefira o menor conjunto de
raízes possível. O AAG só consulta os caminhos indicados pela fonte e seus
ancestrais pertinentes. Uma raiz fora dessa política exige uma decisão no
TOML e reinício do servidor. O operador continua controlando a admissão de
cada lote novo. A âncora que ele seleciona no setup e os projetos estáticos
do [ecossistema](../reference/configuration.md#ecossistemas) já têm
autorização local. Em modo ecossistema, acrescente `ecosystem` às
capacidades, use `--ecosystem ID` nas chamadas e escolha `--anchor`
explicitamente. Use o mesmo TOML e modo durante toda a sessão.

Em PowerShell, ajuste os caminhos e execute na conta do operador.

```powershell
$env:AAG_CONFIG_FILE = 'D:\aag\config.toml'
aag workspace setup --anchor D:/workspace/A --window loja --dry-run
aag workspace setup --anchor D:/workspace/A --window loja
```

O setup cria o [descritor](../../src/aag/contracts/v1/workspace.schema.json)
`.aag/workspace.yaml` em A. Ele contém `schema_version: '1'`,
`workspace_id` gerado, `anchor: .` e `discovery: ide`. Se a política proibir
esse arquivo, passe `--descriptor D:/aag/loja.yaml` nas duas chamadas de
setup. Essa opção move somente o descritor. O manifesto de cada projeto
permanece em sua raiz. Se a escrita local falhar, a sincronização sinaliza o
projeto pendente. O descritor não contém permissões, caminhos do runtime ou
configuração do host.

## VS Code com Copilot

Salve a janela como `D:/workspace/loja.code-workspace`. O AAG admite
comentários e vírgulas finais e resolve os caminhos relativos ao arquivo.
O exemplo explicita os módulos para demonstrar o agrupamento independente
dos nomes Maven ou Gradle.

```jsonc
{
  "folders": [
    { "path": "A" },
    { "path": "A/api" }, { "path": "A/domain" }, { "path": "A/infra" },
    { "path": "B" }, { "path": "Angular" },
  ],
}
```

```powershell
$source = @('--window', 'loja', '--source', 'code-workspace', '--inventory', 'D:/workspace/loja.code-workspace')
$preview = aag workspace sync @source --dry-run | ConvertFrom-Json
$preview.projects | Format-Table alias, path, modules, status, reason, diff
$preview.removals
$preview.admission_digest
```

Confira os destinos físicos e os diffs. Para três repositórios separados, a
prévia deve apresentar três projetos e os três módulos agrupados em A.
Se o lote novo estiver correto, confirme com o digest retornado.

```powershell
aag workspace sync @source --admit $preview.admission_digest
aag workspace status --window loja
```

Sem novos projetos, omita `--admit` e seu argumento. Ao anexar ou retirar
pastas, salve o arquivo e use `aag workspace sync --window loja`. A fonte
selecionada fica registrada no índice após aplicação. A prévia permite
inspecionar as mudanças sem criar arquivos ou bancos. Se houver destinos
novos, repita a prévia e a confirmação. O AAG preserva configurações e
perfis existentes. O inicializador de projeto só cria manifestos ausentes
e usa checks vazios. Revise manifestos inválidos no próprio projeto.

O digest vincula janela, âncora, geração, projetos ativos, fonte, arquivo
de inventário, cobertura e composição observada. Inclui destinos físicos,
módulos, aliases e digests dos manifestos, inclusive dos projetos já
admitidos. A ordem das pastas e o avanço de HEAD não alteram o lote.
Confira em `removals` os aliases que sairão da janela se a sincronização
for completa. Se a prévia mostrar A+B+C e B desaparecer antes da confirmação,
o AAG retorna `workspace_admission_changed`. Refaça a prévia e confira a saída
de B antes de admitir C. O [teste de composição da janela](../../tests/integration/test_workspace_windows.py)
exercita a recusa, a nova prévia e a preservação do banco de B. Descarte
também prévias de versões anteriores.

Para consultar um projeto ou planejar no checkout principal, use o objeto
`context` do projeto escolhido no status. A janela e a geração do inventário
acompanham a referência física. Atualize essa seleção após uma mudança
na janela. Autorizações de efeitos e reservas de edição seguem separadas.

Com o servidor MCP do AAG habilitado, `workspace_inventory(window="loja",
refresh=true)` atualiza os vínculos já autorizados pela fonte selecionada.
Em janela não salva, prefira `workspace_roots(window="loja")` quando o cliente
negociar `roots/list`. Solicite uma atualização após mudar as pastas. O AAG
não depende de entrega contínua de eventos. A lista pode omitir módulos,
portanto a resposta indica cobertura parcial e conserva os vínculos
anteriores. Sem acesso às raízes ativas, use o arquivo salvo ou o inventário
explícito.

### Admitir uma pasta descoberta pelo MCP

Nas duas consultas de atualização, `projects` contém somente os projetos
ativos com contexto. `candidates` lista as raízes que aguardam admissão,
`pending` resume impedimentos de inspeção e `outside_policy` identifica
pastas fora dos limites do operador. `suspended` sinaliza vínculos ativos
que perderam validade. O MCP fornece `operator_action` quando há candidatas.
Somente a CLI permite confirmar o lote.

Para a fonte configurada, execute `aag workspace sync --window loja --dry-run`.
Se `discovery_source` for `roots`, confira os caminhos absolutos na IDE e
informe explicitamente as raízes que deseja revisar. Por exemplo, ao
acrescentar C à janela de A, use o mesmo TOML e ecossistema do servidor.

```powershell
$roots = @('--window', 'loja', '--source', 'roots', '--root', 'D:/workspace/A', '--root', 'D:/workspace/C')
$preview = aag workspace sync @roots --dry-run | ConvertFrom-Json
$preview.projects | Format-Table alias, path, status, reason, diff
$preview.admission_digest
```

Após revisar, repita os mesmos argumentos com `--admit` e o digest da
prévia local, por exemplo `aag workspace sync @roots --admit $preview.admission_digest`.
Essa lista tem cobertura parcial, conserva os projetos ausentes e mantém a
fonte configurada. Consulte `workspace_roots` ou `workspace_inventory` na mesma
conexão para obter os contextos da geração atual.

## Vincular o MCP à janela

Depois de configurar e sincronizar a janela, use o executável da instalação
aprovada. Por exemplo, a entrada de inicialização para uma janela individual
com skills pessoais corresponde a este comando.

```powershell
& 'D:/aag/venv/Scripts/aag.exe' --workspace D:/workspace/A --config D:/aag/config.toml mcp --window loja --skill-scope user
```

No arquivo do host, separe o executável e os argumentos conforme o
[formato da integração](host-bundles.md). Para skills no projeto, escolha
`--skill-scope project`. Omita essa opção se o perfil não tiver sido
instalado. Ela seleciona os nomes usados nas orientações do MCP. A
descoberta e o carregamento nativos ainda dependem do cliente.

O servidor exige a capacidade `parallel`, o mesmo TOML e uma janela já
registrada para a âncora. Para ecossistemas use `--ecosystem ID` em lugar
de `--workspace`, com a capacidade adicional `ecosystem`. Cada processo
mantém o próprio vínculo. Outro nome de janela em uma chamada produz
`window_mismatch`. Para mudar a configuração, reinicie o servidor. Sem
`--window` nem perfil, o servidor preserva o comportamento anterior, com
janela `default` quando omitida no inventário.

Na primeira consulta de contexto, `workspace_inventory()` recupera a
geração vigente com `refresh=false`. O agente escolhe o alvo sem ambiguidade
e passa seu objeto `context` como `work_context` nas operações de projeto.
Em ecossistema, envie também o mesmo `project_ref` do inventário. Sem o
contexto, o servidor vinculado recusa a operação com `work_context_required`,
inclusive com um só projeto. Para editar, siga a
[reserva da worktree](parallel-work.md). O servidor evita misturar as
seleções de chamadas simultâneas.

Solicite `workspace_inventory(refresh=true)` quando precisar atualizar a
fonte configurada. Em janela vinculada à fonte `inventory`, o AAG recusa
`workspace_roots` com `inventory_restricted` para preservar a seleção
explícita. Nas demais fontes, a chamada também aceita omitir a janela.
O ensaio `doctor --mcp --probe` exercita uma janela sintética quando
`parallel` estiver habilitada. A verificação do onboarding consulta a
janela real por stdio. Confirme separadamente a conexão pela IDE.

## IntelliJ IDEA com Copilot

No [servidor MCP integrado da JetBrains](https://www.jetbrains.com/help/idea/mcp-server.html),
obtenha a configuração **HTTP Stream** do projeto. Instale o extra `mcp` do
AAG e acrescente apenas o URL local no TOML do operador. Troque o endereço
abaixo pelo fornecido pela IDE e reinicie o AAG.

```toml
[parallel.jetbrains]
url = "http://127.0.0.1:64342/stream"
```

```powershell
aag workspace sync --window loja --source jetbrains --dry-run
```

A conexão é explícita e limitada a HTTP local sem credenciais, redirects ou
proxy. O cliente negocia as ferramentas e solicita apenas `get_repositories`
e `get_project_modules` que aceitem `projectPath`, com a âncora selecionada.
Esse servidor consulta a IDE. A entrada AAG do Copilot inicia outro
processo, com transporte stdio.

O [formato VcsRoots da JetBrains](https://github.com/JetBrains/intellij-community/blob/0d379ab5abbc7f31749ed036d4ffb9a027c52605/plugins/mcp-server/mcpserver.vcs/src/com/intellij/mcpserver/toolsets/vcs/VcsToolset.kt)
usa `roots` e `pathRelativeToProject`. Nesse campo, a string vazia
representa a raiz do projeto. O AAG aceita dados estruturados ou um
único bloco de texto JSON. Também reconhece caminhos explícitos em
`repositories`, `path`, `rootPath` e `contentRoots` nas
[variantes exercitadas com o servidor de teste](../../tests/integration/test_jetbrains_discovery.py).
Os caminhos continuam sujeitos à política de descoberta e à admissão.

A [resposta de módulos da JetBrains](https://github.com/JetBrains/intellij-community/blob/0d379ab5abbc7f31749ed036d4ffb9a027c52605/plugins/mcp-server/mcpserver.toolsets/src/general/AnalysisToolset.kt)
pode conter apenas nome e tipo. Nesse caso, `modules_paths_missing`
sinaliza cobertura parcial. `repositories_unsupported` indica um formato
desconhecido e `anchor_not_reported` indica que a descoberta não identificou
a âncora. Não deduza caminhos pelos nomes. Peça à skill que prepare uma
seleção explícita das pastas autorizadas. Para completar os caminhos
manualmente, passe também
`--inventory D:/aag/modulos.json`. Use o mesmo conjunto de argumentos
na confirmação com `--admit DIGEST`. Se a fonte continuar parcial, a remoção
de entradas fica suspensa. Sem servidor JetBrains, use `--source inventory`
com o mesmo arquivo ou `--source registry` para os destinos já cadastrados.

## Inventário explícito e recuperação

O [inventário v1](../../src/aag/contracts/v1/workspace_inventory.schema.json)
recebe JSON estrito. Declare `complete: true` somente para a janela completa.

```json
{
  "schema_version": "1",
  "complete": true,
  "folders": [
    {"path": "D:/workspace/A"},
    {"path": "D:/workspace/A/api"},
    {"path": "D:/workspace/A/domain"},
    {"path": "D:/workspace/A/infra"},
    {"path": "D:/workspace/B"},
    {"path": "D:/workspace/Angular"}
  ]
}
```

Os aliases opcionais são únicos mesmo com diferenças de caixa e permanecem
vinculados aos caminhos aprovados. Nomes de pastas iguais recebem sufixo
quando necessário. Uma worktree vinculada tem checkout e banco próprios.
Links, junctions, repositórios aninhados e submódulos ambíguos exigem
reorganização das raízes. Cada inventário admite até 128 pastas e 64 projetos,
com até 1 MiB por arquivo de entrada. O descritor ocupa até 4 KiB. A consulta
JetBrains tem limite de 12 segundos. A identificação local verifica o
orçamento de 30 segundos entre operações, sem interromper uma chamada de
filesystem já em curso.

Só uma lista completa e válida pode retirar projetos da janela. Os bancos,
branches, worktrees, admissões e demandas continuam preservados. Uma
atualização concorrente pode gerar `inventory_conflict`. Consulte o status e
refaça a prévia. Em caso de falha parcial, restaure o acesso e repita a
sincronização. Um arquivo já inicializado e válido permanece intacto.

Se `suspended` listar um projeto, restaure o checkout, o vínculo Git e o
banco originais antes de retomar. Se o descritor for perdido, recupere a
cópia exata. Para outro ambiente, selecione outro nome de janela e âncora.
Para interromper a integração, retire a capacidade `parallel` e as opções
específicas do fornecedor do TOML e reinicie o servidor. Guarde o índice e
os manifestos necessários à [recuperação](recovery.md).

## Piloto de edição nativa

Nas duas IDEs, confira pasta ativa, branch e HEAD antes de cada primeira
edição e após retomar em outra sessão. Enquanto o redirecionamento das
ferramentas nativas continuar sem comprovação, abra a worktree de edição em
uma janela separada. Faça uma alteração descartável e confira o diff dos
dois checkouts pelo Git. Registre versões, destino efetivo, resultado e
falhas observadas. Os testes de [inventários](../../tests/integration/test_workspace_discovery.py),
[servidor JetBrains controlado](../../tests/integration/test_jetbrains_discovery.py)
e [janelas](../../tests/integration/test_workspace_windows.py) não homologam
a integração real das IDEs.
