# Configurar uma janela de desenvolvimento

Abra o backend A como projeto principal. No exemplo, `api`, `domain` e
`infra` estão no Git de A. O backend B e o frontend Angular têm repositórios
próprios. A janela `loja` pode ser reaberta depois de reiniciar o AAG. Outra
janela com a mesma âncora pode ter pastas diferentes.

Use [initialize-aag](initialize-aag.md) para selecionar os projetos com o
agente, revisar a configuração e vincular o servidor à janela. Essa opção
está disponível a partir da versão 0.3.0. O percurso manual a seguir também
serve para verificar uma configuração existente.

## Acompanhar mudanças após a configuração

Peça ao agente “Analise o fluxo entre A e D”. Em um servidor vinculado,
ele usa os contextos válidos da janela. Se faltarem ou houver sinal de
mudança, uma chamada a `workspace_inventory(observe="auto")` recupera os
contextos autorizados e uma comparação com a fonte permitida. O agente
omite `window` e `refresh`. Cada projeto da análise recebe sua própria
chamada governada com o `context` correspondente. Se não houver uma
associação inequívoca, o agente pergunta qual ambiente ou alvo usar.

### Qual é o alvo da pergunta?

Para pendências no checkout principal, reutilize o contexto válido do pedido.
Quando faltar contexto, consulte o inventário e use apenas `projects`. Um
alias explícito e único resolve a escolha. Sem alvo indicado, um único
elegível compatível basta. Se houver vários, pergunte uma vez no idioma do
operador, com os aliases nas opções e Cancelar. Sem opções, explique o
impedimento. Uma resposta inválida ou cancelada interrompe a consulta.

“Neste projeto aberto” exige conferir o vínculo, mesmo com um único servidor
habilitado. Confira o foco fornecido pelo cliente com `target` confiável e
resultado resolvido ou peça confirmação do vínculo por janela e alias.
Com divergência, interrompa antes de ler demandas ou pendências. O arquivo
MCP e o filtro de ferramentas podem ser compartilhados entre janelas.

Associe a resposta às identidades exibidas na janela e no workspace.
Depois de reconexão, retomada ou mudança da seleção, confira `project_id`
e `project_ref` no inventário atual e use o novo contexto. Posição, diretório
incidental e histórico de outro chat não identificam o projeto. Pare diante
de suspensão, revogação ou troca de identidade. Declare se a origem foi
escolha explícita, foco confirmado, único elegível ou alvo indefinido.

`pending` recebe o `context` como `work_context`, mais `project_ref` em
ecossistema. Assim uma reconciliação simples termina no inventário e a
consulta das pendências pode ir diretamente a `pending`. Reserve a ação
`list` para demandas, descoberta de trabalho e repetição exigida pelo roteiro.
Em worktrees, mantenha o contexto de `status` da demanda e sessão corretas.

### Exemplo com dois projetos e dois módulos

Em outra janela de teste, A e D são repositórios separados. Abra as pastas
`A/B` e `A/C`, ambas no Git de A. Quando a fonte fornecer esses caminhos,
o agente pode pedir `workspace_inventory(observe="auto", modules=true)`.
Em `observation.modules`, os caminhos relativos `B` e `C` ficam sob o
alias de A. São dois projetos e um só contexto principal para A. Em
observações normais aparecem apenas as contagens de módulos adicionados
ou removidos. A referência de comparação é a última sincronização autorizada.
Atualizar apenas esses metadados preserva a geração do inventário. Uma
retirada de módulo requer cobertura completa da fonte.

Se o host informar o caminho de um arquivo existente em C, o agente pode
incluir `target="D:/workspace/A/C/src/Main.java"` na consulta. O AAG verifica
a identidade, os limites de leitura e a raiz. `observation.target` com
`status="resolved"` e `alias="A"` identifica o projeto. Para
`status="worktree"`, [confira a demanda e a reserva](parallel-work.md#retomar-depois-de-reiniciar-o-mcp).
Em outros resultados, esclareça o alvo antes de encaminhar o pedido.
O AAG não recebe o foco automaticamente. A posição na lista, o nome, a
branch ou o diretório do processo não bastam para selecionar um contexto.

### Interpretar a resposta

O agente usa `projects` para as operações disponíveis e verifica `suspended`
para vínculos impedidos. O cadastro do ecossistema, a seleção admitida na
janela e as pastas observadas podem ser diferentes. Uma pasta aberta não
concede acesso. Em janela de ecossistema o agente mantém a interseção
entre registro, seleção e identidades válidas. A observação não expõe o
restante do registro.

| Em `observation` | Interpretação e próxima ação |
|---|---|
| `source`, `available`, `coverage`, `issues` | Confira o alcance e eventuais falhas antes de interpretar ausências. |
| `changed`, `changes` | Diferenças observadas em relação ao inventário. Um candidato aparece como `new_candidate`, sem contexto ou referência governada. |
| `operator_required` | Examine a divergência. Pode exigir uma escolha, reparo ou autorização. A consulta nunca aprova efeitos. |
| `cached` | Houve reutilização da evidência da fonte. A validade dos vínculos atuais continua sendo verificada. |

Ao abrir E, peça “Inclua E na análise com A”. Para um alvo desconhecido
o agente tenta `observe="force"` uma vez. Se a política permitir e a fonte
comprovar E, ele prepara a [prévia de admissão](#admitir-uma-pasta-descoberta-pelo-mcp).
Depois da decisão e da atualização autorizada, ele lê os contextos atuais
e retoma o pedido. Se a fonte não informar E, confirme a seleção com o
agente. O AAG não procura outros repositórios ao lado da âncora.

Ao fechar D, `not_observed` indica apenas ausência na resposta. Com
cobertura completa pode haver uma retirada a revisar na prévia. Sem
retirada autorizada, a reabertura com a mesma identidade reutiliza o
vínculo. Após a retirada, a janela conserva a identidade histórica de D.
Se essa identidade voltar, `previously_admitted` indica um candidato à
readmissão. Já `unavailable`, `identity_changed` ou suspensão exigem
verificar o checkout e o banco. Nunca redirecione a análise para A.

Mesmo após reiniciar o servidor, `workspace_roots()` e
`workspace_inventory(refresh=true)` mantêm D fora dos projetos ativos.
Quando a janela permite exibir o candidato, ele aparece em `candidates`
sem contexto ou referência operacional. Uma janela vinculada a um
ecossistema continua ocultando os projetos fora da seleção. Um inventário
explícito recusa `workspace_roots()` com `inventory_restricted`.

### Escolher a evidência disponível

| Fonte configurada | O que a observação comprova |
|---|---|
| `inventory` | Só o arquivo explícito. A indicação de cobertura completa depende do conteúdo válido, da âncora presente e de `complete: true`. |
| `code-workspace` | As pastas do arquivo salvo. A cobertura completa aplica-se ao arquivo válido com a âncora presente. Edições não salvas podem faltar. |
| `jetbrains` | Cobertura parcial do projeto âncora, mesmo com as duas ferramentas disponíveis. Pode incluir o complemento autorizado. |
| `registry` | Quando o cliente negocia `roots/list`, o agente recebe a evidência de `roots` com cobertura desconhecida ou parcial. Sem essa capacidade, o registro estático não comprova pastas abertas. |

Se a fonte falhar, `available=false` indica que não foi possível observá-la.
Uma resposta vazia, truncada ou com erros não permite retirar projetos.
Confira a âncora, o acesso ao arquivo salvo, a lista de ferramentas ou o
servidor local, conforme a fonte. Continue apenas com contextos válidos
e inequívocos. Sem uma fonte suficiente, reveja a seleção explicitamente.

O cache em memória reutiliza por até cinco segundos as evidências da fonte,
isoladas por conexão, janela e escopo. O agente pode forçar uma observação
se a IDE mudar nesse intervalo. Alterações no arquivo, na geração ou na
configuração impedem o reaproveitamento da evidência antiga. Não há
monitoramento permanente. A integração FastMCP usada aqui consulta sob
demanda, inclusive quando o cliente anuncia `roots.listChanged`.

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
$preview.selection_digest
```

Confira os destinos físicos e os diffs. Para três repositórios separados, a
prévia deve apresentar três projetos e os três módulos agrupados em A.
Se houver novas admissões e o operador autorizar o lote, confirme com o
digest de admissão retornado.

```powershell
aag workspace sync @source --admit $preview.admission_digest
aag workspace status --window loja
```

Sem novas admissões, use `--confirm` com o digest da seleção revisada
quando precisar publicar uma mudança autorizada. Por exemplo, após salvar
a retirada de Angular, peça a prévia e confira as remoções.

```powershell
$preview = aag workspace sync --window loja --dry-run | ConvertFrom-Json
$preview.removals
$preview.projects | Format-Table alias, status, reason, diff
```

Se a retirada for a esperada, não houver novas admissões e o operador
autorizar essa composição, confirme a prévia.

```powershell
aag workspace sync --window loja --confirm $preview.selection_digest
```

A fonte selecionada fica registrada no índice após aplicação. A prévia permite
inspecionar as mudanças sem criar arquivos ou bancos. Se houver destinos
novos, repita a prévia e a confirmação. O AAG preserva configurações e
perfis existentes. O inicializador de projeto só cria manifestos ausentes
e usa checks vazios. Revise manifestos inválidos no próprio projeto.

O digest vincula o estado anterior da janela, inclusive o histórico,
a seleção ativa, a geração e os módulos, à fonte, ao arquivo de inventário,
à cobertura e à composição observada. Inclui destinos físicos,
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

### Admitir uma pasta descoberta pelo MCP

Consulte `observation.changes`. Para um candidato da fonte configurada,
execute `aag workspace sync --window loja --dry-run`. Reveja a seleção física
em ambiente privado e confirme somente após autorização do operador.

| Resultado da prévia | Decisão na mesma CLI |
|---|---|
| D voltou com `previously_admitted` e não há projeto novo | Use `--confirm` com `selection_digest`. A referência original de D volta em um contexto da nova geração. |
| Há um `needs_admission`, inclusive junto com o retorno de D | Confira o lote inteiro e use `--admit` com `admission_digest`. |
| Identidade alterada ou prévia desatualizada | Restaure o vínculo original quando necessário e gere outra prévia. |

Uma sincronização sem digest mantém D retirado. Se a única evidência do
retorno vier de `roots/list` e o arquivo salvo continuar sem D, decida se
vai atualizar o arquivo ou revisar uma lista explícita de raízes. Para a
lista, confira os caminhos absolutos na IDE e use o mesmo TOML e ecossistema
do servidor. O exemplo a seguir acrescenta o novo projeto E à janela de A.

```powershell
$roots = @('--window', 'loja', '--source', 'roots', '--root', 'D:/workspace/A', '--root', 'D:/workspace/E')
$preview = aag workspace sync @roots --dry-run | ConvertFrom-Json
$preview.projects | Format-Table alias, path, status, reason, diff
$preview.admission_digest
```

Para admitir o novo E, repita os mesmos argumentos com
`aag workspace sync @roots --admit $preview.admission_digest`.
Essa lista tem cobertura parcial, conserva os projetos ausentes e mantém a
fonte configurada. Consulte `workspace_inventory(observe="auto")` na mesma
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

Em uma janela já configurada, `workspace_inventory()` recupera somente a
seleção vigente. Para comparar com a fonte, acrescente `observe="auto"`
ou `observe="force"`. Somente esses dois modos aceitam detalhes de módulos
e indicação de alvo. O agente escolhe o alvo sem ambiguidade
e passa seu objeto `context` como `work_context` nas operações de projeto.
Em ecossistema, envie também o mesmo `project_ref` do inventário. Sem o
contexto, o servidor vinculado recusa a operação com `work_context_required`,
inclusive com um só projeto. Para editar, siga a
[reserva da worktree](parallel-work.md). O servidor evita misturar as
seleções de chamadas simultâneas.

O modo legado `workspace_inventory(refresh=true)` continua disponível
com `observe="off"`, que é o padrão. Essa atualização e `workspace_roots`
podem publicar alterações e inicializar destinos autorizados. Reserve-as
para manutenção autorizada. Combinar atualização e observação retorna
`invalid_observation`. Em janela vinculada à fonte `inventory`, o AAG recusa
`workspace_roots` com `inventory_restricted` para preservar a seleção
explícita. Nas demais fontes, a chamada também aceita omitir a janela.
O ensaio `doctor --mcp --probe` exercita uma janela sintética quando
`parallel` estiver habilitada. A verificação do onboarding consulta a
janela real por stdio. Confirme separadamente a conexão pela IDE.

### Alternar entre janelas e IDEs

Mantenha, por exemplo, o perfil IntelliJ de A e D no servidor da janela
`loja`, outro perfil IntelliJ de E em `estoque` e o perfil VS Code de F e G
em `portal`. Reutilize apenas um vínculo comprovado de servidor, perfil,
janela e âncora. Uma janela física nova pode exigir seleção assistida do
perfil ou uma nova configuração autorizada pelo
[onboarding](initialize-aag.md). O nome da janela da IDE não identifica
automaticamente o servidor. Após reiniciar ou mudar de chat, recupere os
contextos pelo servidor correspondente. Em `inventory_conflict`, releia
uma vez e valide os alvos. Reconcilie qualquer efeito de resultado incerto
antes de decidir o próximo passo.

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
na confirmação com `--admit DIGEST` para novas admissões ou
`--confirm DIGEST` para outras mudanças. A consulta à âncora não comprova
que projetos ausentes saíram da janela. Sem servidor JetBrains, revise com o
operador o uso de `--source inventory` com a seleção completa desejada.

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

Para manter exatamente onze projetos, selecione o inventário completo
dessas onze raízes no perfil. Abrir uma 12ª raiz na IDE não altera o arquivo.
Mesmo com `observe="force"`, o AAG consulta somente a lista escolhida.
O campo `target` não procura worktrees externas nessa modalidade.
Para incluir a nova raiz,
peça à skill uma revisão da seleção explícita e confira os caminhos e efeitos
antes de autorizar. A pasta não recebe manifesto nem contexto pela observação.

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
