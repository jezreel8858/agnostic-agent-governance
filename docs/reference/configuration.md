# Referência de configuração

## Perfil de onboarding

Na implementação posterior a 0.2.0, `--config` e `AAG_CONFIG_FILE` têm
precedência sobre `--home/config/config.toml`. Use um TOML externo e caminhos
absolutos para as opções de onboarding. O TOML criado com `--home` usa o
runtime dessa instalação, respeitadas as substituições explícitas.
Uma configuração nova habilita `parallel` e `collaboration`. Uma seleção
existente é preservada e a prévia propõe as capacidades necessárias.
O transporte recebe os argumentos de janela e escopo no perfil do operador.
A seção de instruções do projeto permanece portátil.

Em `state/onboarding/`, recibos por execução e cópias anteriores permitem
recuperação. Mantenha todo o runtime privado, inclusive os backups que podem
conter credenciais preexistentes. `state/inventories/` guarda seleções
explícitas por conteúdo. `onboarding-profiles/` e `onboarding-selections/`
em state registram uso compartilhado e versões externas selecionadas.
O vínculo usa âncora, ecossistema, host, escopo, janela, perfil e TOML.
O destino MCP é observado dentro desse vínculo. Se o editor não expuser
o destino, o perfil conserva a referência anterior pelo hash, sem abrir
o arquivo por suposição. Perfis legados usam a evidência de tipo em
`owners/` quando disponível. Um novo destino explícito participa da prévia.
Novas alterações de MCP guardam apenas os dados para desfazer a entrada
gerenciada e seus digests. Recibos antigos conservam a reversão por arquivo
íntegro. Proteja ambos com as permissões da conta.
Consulte [inicialização e reversão](../how-to/initialize-aag.md).

Escolha locais privados fora de qualquer checkout, inclusive para
`--mcp-file`, preferências pessoais, cache, logs, temporários, diários e
backups. O onboarding examina o destino e seus ancestrais por `.git`
(arquivo ou pasta), `.aag/project.yaml` e `.aag/workspace.yaml`. Isso inclui
o runtime relativo ao TOML e as substituições por ambiente. As instruções
e skills de escopo `project` e os descritores governados continuam nos
destinos autorizados do projeto.

O manifesto descreve o projeto. A configuração local da máquina define
caminhos, ecossistemas e conexões opcionais. O descritor de janela identifica
o agrupamento escolhido e não concede permissões.

## Perfil do instalador Windows x64

Na [instalação por usuário](../how-to/windows-installer.md) a pasta escolhida
é o `HOME` do AAG. O padrão sugerido é `%LOCALAPPDATA%\Programs\AAG`.
O launcher `HOME\bin\aag.exe` define `AAG_CONFIG_FILE` para
`HOME\config\config.toml` e remove `AAG_RUNTIME_DIR` do ambiente do
subprocesso. As opções explícitas da CLI continuam disponíveis.
Para manutenção, o TOML deve apontar para o runtime próprio da instalação.
O valor inicial é `runtime_dir = "../runtime"`.

| Local em `HOME` | Finalidade |
|---|---|
| `versions/<id>/` | CPython privado 3.14.11, dependências, AAG, metadados e manifesto da versão. |
| `state/standalone.json` | Seleção ativa e anterior, identidade da instalação e recibos de integração. |
| `state/removing.json` | Progresso da remoção, componentes concluídos e arquivos preservados. |
| `state/installing.json`, `state/guard`, `installation.lock` | Recuperação de manutenção e proteção durante o uso. Não apague esses arquivos manualmente. |
| `runtime/state/` | Bancos, histórico, inventários e recibos do onboarding, inclusive os das skills pessoais instaladas pelo assistente. |

O interpretador privado executa os subprocessos internos e substitui
`{python}` nos checks que usam esse marcador. Seus caminhos de importação são
restritos. Para testes que dependam de bibliotecas ou módulos do projeto,
configure o executável próprio do projeto no `argv` aprovado e confira o
ambiente do processo filho. Não injete o checkout no runtime do AAG.

## Coordenação opcional

Use o TOML externo do operador, separado dos arquivos de configuração da IDE.

```toml
[parallel]
allowed = ["D:/workspace", "D:/wt"]
worktree_dir = "D:/wt"
lease_seconds = 1800

[parallel.jetbrains]
url = "http://127.0.0.1:64342/stream"
```

São até 64 caminhos absolutos de inspeção. A criação exige um diretório
externo absoluto. A validade da reserva aceita de 30 a 86400 segundos,
com padrão de 1800. A seção JetBrains é opcional e exige um endpoint
Streamable HTTP local selecionado pelo operador. O grupo MCP `parallel`
exige habilitação explícita em `mcp.capabilities`. Preserve os demais grupos
necessários. Mudanças no TOML requerem reinício. Janelas sincronizadas
atualizam o índice sem reescrever esse arquivo.

O cadastro estático existente serve como fonte `registry`. Escolha uma
âncora, uma janela e sincronize. Use as referências da janela para a
coordenação. Cada projeto mantém seu próprio `.aag/project.yaml` e banco.
O [guia de descoberta](../how-to/workspace-discovery.md) descreve admissão,
permissões externas e armazenamento alternativo do descritor.

### Observação sob demanda

A F11 reutiliza `parallel`, o perfil e a janela vinculada. Não requer
outra chave TOML. O servidor segue a seleção salva pela CLI.

| Fonte da janela | Evidência consultada em `auto` e `force` |
|---|---|
| `inventory` | Exclusivamente o arquivo do operador, inclusive se estiver ausente ou inválido. |
| `code-workspace` | Pastas salvas em JSONC. Edições pendentes da IDE podem estar ausentes. |
| `jetbrains` | Ferramentas negociadas para a âncora indicada em `projectPath` e eventual complemento configurado. Cobertura parcial. |
| `registry` | `roots/list` se negociado. Sem essa capacidade conserva o inventário como referência estática e a cobertura da IDE é desconhecida. |

O servidor usa até oito entradas de cache em memória, separadas por
conexão e janela, por cinco segundos de relógio monotônico. A chave inclui
o escopo, a geração, a configuração de descoberta e o digest do arquivo
quando presente. Releituras não prolongam o prazo. Atualização explícita,
troca de fonte ou contexto, alvo desconhecido e falhas de identidade
invalidam ou ignoram a evidência anterior. Identidades e autorizações são
verificadas a cada uso. A observação não grava métricas no runtime.

## Manifesto do projeto

Arquivo: `.aag/project.yaml`, criado por `aag --workspace PATH init`.

```yaml
schema_version: "1"
project_id: example-project
pack: software-engineering
checks:
  focused-tests:
    argv: ["{python}", "-m", "unittest", "test_calculator.py"]
    timeout_seconds: 30
```

| Campo | Contrato |
|---|---|
| `schema_version` | String `"1"`. |
| `project_id` | Identificador não vazio, de até 128 caracteres. |
| `pack` | `software-engineering` nesta entrega. |
| `checks` | Mapa opcional de até 64 verificações nomeadas; default vazio. |
| `checks.<name>.argv` | Lista de 1 a 128 argumentos; execução sem shell implícito. |
| `checks.<name>.timeout_seconds` | Inteiro de 1 a 300; default 30. |

O argumento exatamente igual a `{python}` é substituído pelo interpretador
do processo AAG. A aplicação resolve `argv`, timeout e digest da configuração
antes da aprovação de `process.execute`. Mudar o manifesto depois de preparar
uma tentativa invalida a configuração vinculada; prepare e revise um novo
pedido.

O exemplo pressupõe que o interpretador importe o módulo de teste no
diretório atual. O [Python privado no Windows](#perfil-do-instalador-windows-x64)
restringe essas importações. Nesse caso, indique o Python aprovado do
projeto no primeiro argumento e valide o check no ambiente do cliente.

Em uma tarefa bounded-change, a proposta referencia esses mesmos checks e
declara `inputs` para evidência. O serviço inclui `.aag/project.yaml` no
manifesto unido e vincula as entradas antes do aceite. Alterar configuração,
código ou testes abrangidos exige avaliar uma nova proposta; um comando com
o mesmo nome não herda autorização sobre outro conteúdo.

Um comando configurado é confiável pelo operador e herda suas permissões do
SO. A lista de argumentos evita a interpretação de uma string por um shell;
ela não oferece sandbox para o programa iniciado.

O manifesto não contém os diretórios absolutos de estado ou cache da máquina.
O AAG não sobrescreve um manifesto existente ao repetir `init`.

## Configuração local

`aag setup --home PATH` prepara `config/config.toml`, `runtime/`, `backups/`
e `bundles/` fora dos checkouts. A localização do Python, dos executáveis,
dos ambientes e caches de uv, pipx ou pip é escolhida separadamente pelo
operador na [instalação](../how-to/installation.md). O modo gerenciado
mantém `entry/`, `versions/` e `installation.lock` nesse home. Nenhum
índice ou segredo de publicação faz parte do TOML do AAG.

O TOML local aceita `runtime_dir`, `ecosystems`, `knowledge`, `mcp` e
`observability`. Use UTF-8 com ou sem BOM, até 1 MiB, fora dos projetos.
A tolerância ao BOM é exclusiva dos arquivos TOML do operador. Os bytes de
skills e artefatos canônicos continuam vinculados à identidade original.

```toml
runtime_dir = "D:/aag-runtime"
```

A localização desse arquivo segue a ordem:

1. `--config PATH`.
2. `AAG_CONFIG_FILE`, com caminho absoluto.
3. `config.toml` no diretório de configuração de usuário fornecido por
   `platformdirs` para `agnostic-agent-governance`.

Uma configuração explícita ausente ou inválida produz erro. Campos não
reconhecidos também são rejeitados. A precedência de valores não torna válido
um arquivo de configuração malformado.

## Ferramentas MCP

A seleção é opcional. Sem a tabela, permanecem disponíveis os grupos
originais aplicáveis ao modo do servidor. O grupo `documents` exige seleção
explícita. Este exemplo omite consultas externas e documentos revisados.

~~~toml
[mcp]
capabilities = ["operations", "tasks", "collaboration", "ecosystem"]
~~~

- `operations` expõe pedidos, status, execução e reconciliação de runs.
- `tasks` expõe o ciclo bounded-change. Um dos dois grupos habilita `pending`.
- `collaboration` expõe registro, descoberta e retomada de planos e fatos.
  Pode operar sozinho em um workspace. Uma tarefa governada continua
  exigindo sua aprovação pelo operador.
- `ecosystem` é obrigatório no servidor multiprojeto. Habilita descoberta
  e resolução da raiz. Com `collaboration`, inclui `ecosystem_plan_status`.
  É ignorado no modo individual, que exige ao menos um grupo aplicável.
- `knowledge` expõe as ferramentas de consulta externa. Uma conexão
  desabilitada não bloqueia colaboração local.
- `documents` habilita somente `memory_query` e `specification_query`.
  Filtre por assunto, escopo ou ID. O conteúdo exige ID e uma revisão
  aceita e disponível. Propostas, decisões e retiradas ficam na CLI.
  Não exige `knowledge` nem `collaboration`. Consulte o
  [guia de documentos revisados](../how-to/reviewed-documents.md).

Use nomes únicos e conhecidos. O servidor resolve a seleção na inicialização.
Após mudanças, regenere as projeções afetadas, revise a allowlist e reinicie
o MCP. A seleção controla exposição de ferramentas. Autorizações, validações e
permissões do host continuam valendo. Um manifesto consumidor não configura
grupos. A [referência dos hosts](host-compatibility.md) descreve o transporte.

## Observabilidade local

~~~toml
[observability]
enabled = true
max_bytes = 1048576
~~~

Desligada por padrão. O limite por arquivo é de 1.024 a 8.388.608 bytes.
Em `paths.logs`, o runtime mantém `events.jsonl`, até uma geração anterior
e um lock cooperativo entre processos. A lista de campos inclui horário UTC,
correlação aleatória, operação, interface, duração monotônica, resultado,
código de erro, volume JSON e versão. Não há identificador de cliente.
O doctor, o self-test e os comandos de suporte não acrescentam eventos.
Desativar a opção interrompe as gravações e preserva o histórico já coletado.
Consulte [diagnóstico e suporte](../how-to/operational-readiness.md).

## Biblioteca de skills

`skills` segue a mesma precedência de runtime. Uma raiz configurada usa
`state/skills/catalog.json`, `catalog.lock` e `objects/`. Com defaults da
plataforma, procure `skills/` sob o campo `paths.state` de `doctor`. Proteja
o diretório, os backups e o TOML com permissões da conta operadora. Mantenha
a raiz fora de checkouts, áreas de descoberta do host e staging. O AAG recusa
raízes de projeto selecionadas, ancestrais com `.git` ou `.aag/project.yaml`
e caminhos nativos conhecidos. Diretórios sem marcadores e mecanismos de
descoberta personalizados dependem da configuração do operador.

Qualquer valor não vazio de `AAG_DISABLE_GITHUB_SKILLS` desabilita a aquisição
GitHub. Remova a variável para voltar a permitir a seleção explícita. O acervo
empacotado, a origem local, a governança e a renderização funcionam offline.
Nenhum token, endpoint ou versão ativa é configurado no projeto.

## Ecossistemas

O operador mantém o TOML fora dos workspaces, em arquivo regular sem hardlinks.
Selecione explicitamente um cadastro com `--ecosystem seguros`. O modo
individual continua disponível sem essa seção.

```toml
runtime_dir = "D:/aag/runtime"

[ecosystems.seguros.projects]
orcamento = "D:/workspace/orcamento-service"
sinistro = "D:/workspace/sinistro-service"
frontend = "D:/workspace/frontend-angular"
```

Nomes de ecossistema e aliases começam com letra ASCII e aceitam também
dígitos, hífen e sublinhado até 64 caracteres. Use a grafia exata.
Colisões de caixa são inválidas. Cada cadastro selecionado contém de 1 a 64
raízes físicas explícitas. Caminhos relativos de projeto partem da pasta do
TOML. Use caminhos diretos, sem links, junctions, curingas ou expansão de
variáveis. Pastas vizinhas não são descobertas. Raízes iguais ou aninhadas
são recusadas, inclusive variantes de caixa e normalização Unicode.
Mantenha estado, logs, cache e temporários separados das raízes cadastradas.

`projects` e `ecosystem_projects()` leem o cadastro e os manifestos
`.aag/project.yaml`. Não abrem os bancos ou leem código. Cada entrada traz
`alias`, `project_ref`, `project_id`, `available` e `initialized`. Um diretório
acessível sem manifesto tem `available: true`, `initialized: false` e
`reason.code` igual a `project_not_initialized`. Um diretório ausente ou
manifesto inválido aparece indisponível. A listagem não testa gravabilidade,
integridade de cada banco ou disponibilidade dos provedores.

A referência `alias@<64 dígitos hexadecimais>` vincula o ecossistema, o
alias, o SHA-256 do caminho canônico, a identidade do diretório fornecida
pelo sistema de arquivos e o caminho do SQLite naquele runtime.
O alias pode diferir do `project_id` local e dos nomes do catálogo de
conhecimento. Uma mesma raiz no mesmo runtime usa o mesmo banco sob aliases
de ecossistemas diferentes. Use sempre a mesma grafia canônica da raiz.

O processo confere identidade, tamanho e datas do arquivo de configuração,
caminhos de runtime e o destino selecionado antes de encaminhar chamadas.
Uma mudança detectada no TOML exige reinício do servidor e nova consulta
das referências. Reinicie também se uma raiz ausente voltar a existir ou
se o diretório for substituído. A nova referência não libera o
[estado do diretório anterior](#estado-de-workspace). Após remapear o alias ou mudar de runtime,
revise também o plano compartilhado. Uma referência identifica o destino, sem conceder
autorização. Não há proteção contra um processo hostil que consiga trocar
arquivos durante a operação ou forjar metadados. Preserve a propriedade e
as permissões dos diretórios locais.

## Conexões de conhecimento

A seção opcional `knowledge.connections.<alias>` identifica um destino
confiável por `destination_id`. A conexão aceita `enabled = false` sem
configurar adaptadores. O padrão é habilitada. A seleção ocorre somente
no uso da consulta. O operador configura de forma independente
`provider.adapter`, `catalog.adapter` e os tetos em `limits`.
Os aliases de conexão, destino e projeto começam por letra ou dígito ASCII
e admitem ainda `_`, `-` e `.` até 128 caracteres. Há até 32 conexões.

O [exemplo completo](knowledge-sources.md) usa o provedor opcional
`notebooklm-mcp` e o catálogo opcional `notebooklm-codebase-sync`.
Uma conexão ausente, desabilitada, inválida ou incompatível não seleciona
substitutos nem afeta tarefas locais. O TOML de runtime precisa ser válido.
O arquivo usado para consulta deve ficar **fora do workspace consumidor**.
A consulta recusa `knowledge_config_inside_workspace`. Não inclua opções
de adaptador ou credenciais em `.aag/project.yaml`.

A composição em `application/service.py` seleciona os adaptadores de
produção conhecidos. Substitua cada implementação nesse ponto e teste seu
contrato conforme o [ADR 0008](../architecture/decisions/0008-governed-knowledge-runtime.md).
O modelo não escolhe comandos ou endpoints. Veja
[transporte, orçamento e transição do formato experimental](../how-to/governed-knowledge.md).

## Precedência da raiz de runtime

1. `--runtime-dir PATH`.
2. `AAG_RUNTIME_DIR`, com caminho absoluto.
3. `runtime_dir` na configuração local TOML.
4. Defaults da plataforma.

Um path relativo recebido pela CLI é resolvido contra o diretório de invocação.
Um path relativo no TOML é resolvido contra o diretório do próprio TOML.
Variáveis de ambiente exigem caminhos absolutos.

| Origem | Estado | Cache | Temporários de runtime | Logs |
|---|---|---|---|---|
| Raiz explícita `R` | `R/state` | `R/cache` | `R/tmp` | `R/logs` |
| Plataforma | `user_state_path` | `user_cache_path` | cache + `tmp` | estado + `logs` |

O namespace da aplicação é `agnostic-agent-governance`, sem um subdiretório
extra de autor. A consulta de paths informa a origem como `argument`,
`environment`, `local_config` ou `platform`. Esses defaults seguem a
[biblioteca platformdirs](https://platformdirs.readthedocs.io/en/stable/platforms.html).

## Estado de workspace

O SHA-256 do caminho canônico localiza `state/workspaces/<digest>/runs.sqlite3`.
O modo individual e todos os aliases da mesma raiz no mesmo runtime usam
esse arquivo e seu lock. Mover a raiz muda o endereço do estado. Não há
migração automática entre caminhos.

O schema v4 do SQLite registra a identidade física da raiz ao criar o banco,
sem exigir confirmação no uso rotineiro. A cada conexão, inclusive em
serviços já abertos, o AAG compara o diretório atual
com a identidade da sessão e do banco. Uma divergência gera
`workspace_identity_mismatch` antes de usar aprovações, conclusões ou pareceres.
O banco permanece intacto. A descoberta de projetos não abre bancos, por isso
a recusa pode surgir no primeiro uso. Outros projetos continuam disponíveis.

Pare os clientes antes de investigar uma troca. Para retomar, restaure o
diretório original no caminho original e reinicie o servidor. Para trabalhar
em outro checkout, use um caminho distinto e preserve o estado anterior.
Não edite o vínculo nem copie o banco para transferir autorizações.
Se houver efeitos incertos, [investigue a recuperação](../how-to/recovery.md)
no contexto de origem antes de repetir qualquer ação.

O identificador combina `st_dev` e `st_ino` (inode em Linux e macOS, índice
de arquivo no Windows) e inclui `st_birthtime_ns` quando disponível. Um índice
zero ou uma raiz impossível de identificar gera `workspace_identity_unavailable`.
Esses [metadados](https://docs.python.org/3.12/library/os.html#os.stat_result)
dependem do sistema de arquivos. Uma remontagem pode alterar identificadores,
e a reutilização de todos os campos após exclusão pode ocultar uma troca.
Alterar arquivos ou trocar a branch dentro da mesma raiz não troca sua
identidade. O controle pressupõe diretórios locais confiáveis e não autentica
o operador nem isola processos concorrentes.

Consultas usam o mesmo SQLite. Cada checkpoint confirma progresso,
revisão e evento juntos. A durabilidade local não se estende ao serviço remoto.

Tarefas e seus runs compartilham esse estado. Um lock local entre processos
serializa operações e observações governadas no workspace. Todos os clientes
precisam usar a mesma configuração de runtime para compartilhar essa
coordenação. Apontar outra raiz de estado não cria coordenação entre bancos.

O serviço de execução rejeita runtime dentro do workspace consumidor.
Staging de uma atualização autorizada pode usar um arquivo temporário no diretório
do alvo para realizar sua substituição. Esse staging não é o banco, cache nem
um temporário geral da aplicação.

Não use o SQLite como armazenamento compartilhado entre máquinas por uma
pasta de rede. A base coordena processos locais e não oferece locking
distribuído.

### Adoção de estado v1 a v3

Essas versões não registravam a identidade física. A abertura normal devolve
`workspace_identity_required`. O operador deve parar os clientes, guardar uma
cópia do estado e verificar por meios independentes a continuidade do checkout
e do runtime. Manifesto e arquivos idênticos são insuficientes. Se a origem
for incerta, mantenha o banco arquivado e use outro caminho para o projeto.

Confirmada a continuidade, execute uma vez por banco na CLI, inclusive para
um projeto cadastrado em ecossistema. Use a configuração de runtime original.

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME bind-legacy-state
```

O comando exige `--workspace` explícito e não é exposto no MCP. Sob o lock
local, a migração aditiva grava o vínculo e a versão de origem em uma única
transação, preservando runs, eventos, autorizações, checkpoints, tarefas,
planos e pareceres. Bancos adotados da v3 conservam o cálculo original do
vínculo dos pareceres. Bancos novos incluem a identidade física nesse cálculo.

A confirmação representa a declaração do operador e não comprova
retrospectivamente a identidade. Um banco já vinculado não aceita nova
adoção. Clientes antigos recusam a v4 ao reabrir o banco. Não há downgrade
automático.

## Seleção de orientação

O perfil Essencial é implícito. A CLI grava seleções em `state/modules`
sob uma chave derivada da configuração e, no projeto, também da raiz e
identidade física. A seleção de projeto substitui a pessoal. No primeiro
ajuste incremental recebe uma cópia da seleção efetiva. Uma aprovação
herdada continua dependendo do registro pessoal original. As decisões
locais não vêm do manifesto do consumidor.

Exemplo de restrição no TOML do operador e leitura MCP explicitamente
habilitada para um projeto individual.

```toml
[modules]
allowed = ["aag-workflows", "aag-prompts"]

[mcp]
capabilities = ["parallel", "collaboration", "modules"]
```

Uma lista vazia bloqueia todas as bibliotecas. Sem a seção, a seleção
ainda depende de ativação e de aprovação para recursos privados.
Preserve os grupos já autorizados ao incluir `modules`. Em ecossistemas
inclua `ecosystem`. Aplique restrições em todas as instalações administradas.
O novo grupo oferece apenas `module_read`. Na administração portátil, a
indicação `capability_scope=configured_only` limita o diagnóstico aos grupos
configurados. O servidor confere os requisitos contra a modalidade da conexão
em cada acesso. Um servidor individual exclui `ecosystem` mesmo com esse
grupo no TOML. Vincular uma janela mantém essa distinção. Nenhuma seleção
habilita ferramentas ou comprova permissões no editor.

A leitura de recortes de plano
exige também `collaboration` e a observação avulsa exige `operations`.
Para decisões do operador sobre revisão, veja
[review_confirmations](../how-to/modules.md#exigir-e-conferir-revisão-independente).
Mantenha esse arquivo privado, fora de projetos e inacessível para escrita
pelos agentes. Reinicie a conexão após alterar o TOML.
