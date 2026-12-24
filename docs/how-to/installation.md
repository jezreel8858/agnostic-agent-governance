# Instalar e escolher os caminhos locais

Para instalar o AAG 0.4.0, confirme primeiro a versão e a procedência no
canal aprovado. Com CPython 3.12 ou 3.13, escolha o [índice autorizado](#a-instalar-pelo-nome-com-conexão)
ou o [kit Windows x64](#b-instalar-o-kit-corporativo-offline). Para usar o
servidor MCP, selecione o extra `mcp` ou o kit `mcp`. Os ZIPs de skills
servem para orientar o agente e podem ser instalados antes do executável.

## Começar pela IDE

Se seu canal aprovado disponibiliza uma versão com onboarding, use a
[skill initialize-aag](initialize-aag.md). O bootstrap funciona antes do AAG
e da conexão MCP. O perfil `standard` da versão 0.4.0 inclui os ZIPs de skills.
A release original v0.2.0 foi publicada sem esses arquivos.

1. Obtenha `aag-initialize-skill-<versão>.zip` no canal aprovado da release
   ou no catálogo interno da empresa. Confira o SHA-256 do arquivo por canal
   independente, vinculado à versão e à revisão. Recuse qualquer divergência.
   Uma distribuição corporativa pode fornecer a mesma pasta já verificada.
2. Em uma pasta privada, extraia o diretório `initialize-aag` inteiro,
   preservando `SKILL.md` e `references/`. Use a instalação nativa do cliente
   se aceitar essa estrutura ou indique a pasta no mecanismo de descoberta
   suportado. Evite cópias redundantes e preserve qualquer skill existente.
3. Abra o projeto na IDE e solicite `/skill:initialize-aag` onde houver esse atalho.
   Também pode pedir “Use a skill initialize-aag para configurar o AAG”.
   O agente confere a instalação, prepara a prévia e solicita as decisões
   de escopo e permissões. Para diagnóstico, peça somente a inspeção.

O arquivo `aag-skills-<versão>.zip` contém os diretórios canônicos completos
para distribuição interna e instalação assistida. Verifique-o da mesma forma.
Para instalar no escopo pessoal com os nomes protegidos pelo prefixo do AAG,
use o onboarding. Não extraia esse pacote diretamente sobre skills pessoais.
Os ZIPs de skills contêm orientação. Para instalar o executável offline,
use o assistente autorizado ou o kit Windows compatível descrito na opção B.

## Escolher a instalação do executável

Escolha **A** se um índice autorizado já oferece a versão, **B** se recebeu
um kit de procedência confirmada ou **C** para desenvolver a partir do código.
Confira o [processo de publicação](releases.md) e a versão disponível no
seu canal. Os percursos A e B dispensam checkout. Use uma conta comum e
um diretório privado, local e gravável fora dos projetos.

## A. Instalar pelo nome com conexão

Com Python compatível, gerenciador já aprovado e índice configurado, escolha
**uma** linha. Os exemplos com versão fixa pressupõem que o índice contenha
essa versão. Sem o extra `mcp` a CLI, políticas e armazenamento continuam
disponíveis. O transporte stdio e o cliente JetBrains opcional usam o extra.

~~~console
uv tool install agnostic-agent-governance
uv tool install "agnostic-agent-governance[mcp]"
uv tool install "agnostic-agent-governance[mcp]==0.4.0"
pipx install agnostic-agent-governance
pipx install "agnostic-agent-governance[mcp]"
pipx install "agnostic-agent-governance[mcp]==0.4.0"
~~~

### Início rápido no Windows com diretórios autorizados

No PowerShell 5.1 ou 7, em sessão limpa, escolha o Python existente e
reserve pastas permitidas. O diretório temporário deve existir. Ajuste o
índice de exemplo ao espelho **único** autorizado, com todos os pacotes
transitivos. Confira as configurações herdadas antes de prosseguir.

~~~powershell
$python = 'D:/Python aprovado/python.exe'
$indice = 'https://pacotes.example.org/simple/'
$env:UV_TOOL_DIR = 'D:/aag-tools/envs'
$env:UV_TOOL_BIN_DIR = 'D:/aag-tools/bin'
$env:UV_CACHE_DIR = 'D:/aag-tools/cache'
$env:UV_PYTHON_INSTALL_DIR = 'D:/aag-tools/python'
$env:TEMP = 'D:/aag-tools/tmp'
$env:TMP = $env:TEMP
New-Item -ItemType Directory -Force -Path $env:TEMP | Out-Null
& 'D:/Ferramentas/uv.exe' --no-config --no-python-downloads tool install --python $python --default-index $indice "agnostic-agent-governance[mcp]==0.4.0"
$aag = "$env:UV_TOOL_BIN_DIR/aag.exe"
~~~

`UV_INSTALL_DIR` é uma opção do instalador do próprio uv, quando autorizado.
`UV_PYTHON_INSTALL_DIR` só se aplica a interpretadores gerenciados. O comando
acima desativa o download de Python. Consulte as
[variáveis do uv](https://docs.astral.sh/uv/reference/environment/) e a
[seleção de índice](https://docs.astral.sh/uv/concepts/indexes/).

Para pipx, use em vez do uv os caminhos abaixo na mesma preparação. A prova
usa [pipx](https://pipx.pypa.io/stable/reference/cli.html) 1.21.5 com backend
pip e [uv](https://docs.astral.sh/uv/reference/cli/) 0.13.16. Confira
`--help` se a sua versão diferir. Inclua o próprio pip no espelho para o
ambiente compartilhado do pipx.

~~~powershell
$env:PIPX_HOME = 'D:/aag-tools/pipx'
$env:PIPX_BIN_DIR = 'D:/aag-tools/pipx-bin'
$env:PIP_CACHE_DIR = 'D:/aag-tools/pip-cache'
$env:PIP_INDEX_URL = $indice
& 'D:/Ferramentas/pipx.exe' install --backend pip --fetch-python never --python $python --index-url $indice "agnostic-agent-governance[mcp]==0.4.0"
$aag = "$env:PIPX_BIN_DIR/aag.exe"
~~~

Para pip, use `PIP_INDEX_URL` e `PIP_CACHE_DIR` acima e um ambiente exclusivo.
Dispensa ativação e instalação global.

~~~powershell
& $python -m venv D:/aag-tools/venv
$venv = 'D:/aag-tools/venv/Scripts/python.exe'
& $venv -m pip install --index-url $indice "agnostic-agent-governance[mcp]==0.4.0"
$aag = 'D:/aag-tools/venv/Scripts/aag.exe'
~~~

No CMD, use `set "PIP_INDEX_URL=https://pacotes.example.org/simple/"` e
`set "PIP_CACHE_DIR=D:/aag-tools/pip-cache"`. No Git Bash use
`export PIP_INDEX_URL=https://pacotes.example.org/simple/` e
`export PIP_CACHE_DIR=D:/aag-tools/pip-cache`. Em ambos, execute

~~~console
"D:/Python aprovado/python.exe" -m venv D:/aag-tools/venv
"D:/aag-tools/venv/Scripts/python.exe" -m pip install "agnostic-agent-governance[mcp]==0.4.0"
"D:/aag-tools/venv/Scripts/aag.exe" setup --home D:/aag
"D:/aag-tools/venv/Scripts/aag.exe" --config D:/aag/config/config.toml doctor --mcp --probe
"D:/aag-tools/venv/Scripts/aag.exe" self-test --offline
~~~

Em Bash e Zsh no Linux ou macOS com índice aprovado já configurado, use

~~~sh
python3 -m venv "$HOME/aag-tools/venv"
"$HOME/aag-tools/venv/bin/python" -m pip install "agnostic-agent-governance[mcp]==0.4.0"
aag="$HOME/aag-tools/venv/bin/aag"
"$aag" setup --home "$HOME/aag"
"$aag" --config "$HOME/aag/config/config.toml" doctor --mcp --probe
"$aag" self-test --offline
~~~

**Isolamento do índice.** Uma opção de índice principal não apaga fontes
adicionais herdadas. Trabalhe com configuração aprovada sem `extra-index-url`,
`find-links` ou índices alternativos nas variáveis, arquivos ou argumentos.
Evite misturar fontes públicas e privadas para o mesmo nome. No pip, em
sessão dedicada autorizada, `PIP_CONFIG_FILE=NUL` no Windows ou `/dev/null`
no POSIX desativa [arquivos de configuração](https://pip.pypa.io/en/stable/topics/configuration/).
Isso não remove variáveis herdadas. Preserve proxy, autenticação protegida e
CA aprovados pela empresa (por exemplo `HTTPS_PROXY`, `PIP_CERT` ou
`SSL_CERT_FILE` para uv). Mantenha TLS verificado. Não coloque credenciais
nas URLs, exemplos ou logs. Se a resolução falhar, confira versão de Python,
ABI, índice e cobertura do espelho antes de repetir. Use `pip check` pelo
Python do ambiente, `pipx list` ou `uv tool list` e retire dados privados
antes de compartilhar diagnósticos.

### Configurar a IDE e os projetos

No PowerShell, depois de escolher `$aag`, execute

~~~powershell
& $aag --version
& $aag distribution
& $aag setup --home D:/aag
& $aag --config D:/aag/config/config.toml doctor --mcp --probe
& $aag self-test --offline
~~~

No perfil mínimo, omita `--mcp`. Localize o comando com `uv tool dir --bin`,
`pipx environment --value PIPX_BIN_DIR` ou `Scripts/aag.exe` no venv pip.
Em POSIX use `bin/aag`. Se estiver no PATH, confira `(Get-Command aag).Source`,
`where.exe aag` ou `command -v aag`. Use o caminho absoluto do executável
na [projeção da IDE](host-bundles.md). Não altere PATH, registro, perfil do
shell ou política de execução. O `--home` cria a configuração e os diretórios
de dados, sem realocar o gerenciador. Use o mesmo executável e configuração
para vários projetos, com [raízes e módulos explícitos](workspace-discovery.md)
e autorizações próprias. A projeção não garante roteamento de edições
nativas do Copilot.

No Windows, execute `distribution` pelo mesmo caminho que pretende passar a
`onboard plan --executable`. Compare `executable` e `interpreter` com a instalação
escolhida. O AAG reconhece o launcher mesmo quando o script de console omite
`.exe`. O PATH pode apontar para outra instalação da mesma versão.

- No venv do pip, use `Scripts\aag.exe`. O proprietário pode aparecer como `unknown`.
- No pipx, um link direto no diretório de exposição do gerenciador pode levar
  ao launcher físico registrado. A proposta MCP usa esse destino. Se o diretório
  personalizado não estiver identificado por `PIPX_BIN_DIR`, invoque diretamente
  o launcher do ambiente após conferir o caminho no gerenciador.
- Para uma cópia pública do uv ou pipx, o caminho de exposição, o recibo local
  e o conteúdo precisam corresponder à instalação carregada.
- No kit, mantenha `entry\Scripts\aag.exe`. O seletor `aag.pth` aponta para
  a versão ativa e acompanha atualizações e reversões.

Esses vínculos locais não comprovam a origem da publicação.

### Atualizar ou remover uma instalação externa

Consulte `aag distribution`, confira os recibos e o inventário do gerenciador.
`INSTALLER=pip` sozinho não identifica o dono do ambiente. Em caso de
dúvida, confirme a origem antes de agir. `aag distribution --manager pip`
apenas orienta com base na declaração do operador. Para consultar o índice
por ação explícita use `python -m pip index versions agnostic-agent-governance`
com o Python autorizado e índice exclusivo, inclusive para planejar pins do pipx.

Pare servidores e escritores, resolva efeitos incertos, confirme compatibilidade
com todos os runtimes e faça backup consistente quando necessário. Mantenha
o mesmo perfil e índice. Execute somente a operação desejada com o dono do
ambiente. Exemplos PowerShell para instalações sem pin e perfil MCP

~~~powershell
uv tool upgrade agnostic-agent-governance
pipx upgrade agnostic-agent-governance
& $venv -m pip install --upgrade "agnostic-agent-governance[mcp]"
~~~

Para fixar ou retornar a uma versão aprovada, prefira instalar em ambiente
isolado paralelo e validar antes de apontar a IDE para ele. Use os comandos
de instalação com `==VERSAO` e o mesmo extra. Para reinstalar no mesmo
destino, remova primeiro pelo gerenciador e instale novamente com o pin.
Para voltar à 0.2.0, confira antes a compatibilidade dos dados e a
disponibilidade dessa versão. No venv, o comando
`& $venv -m pip install "agnostic-agent-governance[mcp]==0.2.0"`
seleciona essa versão. Não há garantia de reversão atômica.
Na remoção do pacote, mantenha home, dados e backups separados do venv.

~~~powershell
uv tool uninstall agnostic-agent-governance
pipx uninstall agnostic-agent-governance
& $venv -m pip uninstall agnostic-agent-governance
~~~

## B. Instalar o kit corporativo offline

Use Windows x64 com CPython padrão 3.12 ou 3.13 aprovado, venv e pip.
O Python que inicia o ZIP pode estar sem o AAG e suas bibliotecas.
O instalador usa os wheels verificados do kit para instalar as dependências
no ambiente dedicado à versão selecionada.
Escolha o ZIP da mesma versão menor e perfil (`minimal` ou `mcp`). ARM64,
Python sem GIL e interpretador embutido não fazem parte desta matriz.
Transfira para área local privada, com espaço para temporários e dois ambientes.
O gerador, a prova no Windows e o instalador do ZIP usam a primeira variável
preenchida entre `RUNNER_TEMP`, `TMPDIR`, `TEMP` e `TMP`. Confira se ela aponta
para uma pasta absoluta, local, privada, já existente e gravável fora de
qualquer projeto. Pode estar em outra unidade local. Se estiver indisponível
ou dentro de um workspace, o processo para sem tentar outro destino.

Somente para essa raiz, o instalador aceita nomes curtos 8.3 depois de
conferir o nome informado pelo Windows e a identidade física do diretório.
Use os caminhos completos para o pacote e o `--home`. Em caso de caminho
redirecionado, escolha uma pasta sem links, junctions ou pontos de nova
análise em toda a hierarquia. Caminhos UNC não são permitidos. A verificação
pressupõe que terceiros não possam trocar os arquivos ou diretórios durante o uso.

**Antes de executar qualquer conteúdo**, obtenha o SHA-256 do ZIP por canal
independente aprovado, vinculado à release, commit, plataforma e perfil
corretos. Um hash no mesmo ZIP só confere consistência interna. Use uma
ferramenta já confiável. Mantenha a cópia protegida contra substituição
entre a verificação e a execução. Em PowerShell

~~~powershell
$python = 'D:/Python aprovado/python.exe'
$kit = 'D:/Pacotes/aag-0.4.0-windows-x64-py312-mcp.zip'
$esperado = (Read-Host 'SHA-256 externo aprovado').Trim()
if ($esperado -notmatch '^[0-9a-fA-F]{64}$' -or (Get-FileHash -Algorithm SHA256 -LiteralPath $kit -ErrorAction Stop).Hash -ne $esperado) { throw 'ZIP não confirmado' }
& $python -I -B $kit --home D:/aag
if ($LASTEXITCODE) { throw 'Verifique o kit e a instalação' }
$aag = 'D:/aag/entry/Scripts/aag.exe'
& $aag distribution
& $aag --config D:/aag/config/config.toml doctor --mcp --probe
& $aag self-test --offline
~~~

Em CMD ou Git Bash, confira o digest com o Python aprovado e compare
manualmente com o valor externo. Só depois de confirmar a igualdade execute
o segundo comando, sem depender de scripts PowerShell.

~~~console
"D:/Python aprovado/python.exe" -I -c "import hashlib; print(hashlib.file_digest(open('D:/Pacotes/aag-0.4.0-windows-x64-py312-mcp.zip','rb'),'sha256').hexdigest())"
"D:/Python aprovado/python.exe" -I -B D:/Pacotes/aag-0.4.0-windows-x64-py312-mcp.zip --home D:/aag
~~~

Não é necessário extrair o ZIP. Se o canal aprovado já entregou a pasta
verificada e protegida, use `python -I -B install.py --home D:/aag` nela.
O bootstrap valida manifesto, arquivos, hashes, identidade e compatibilidade
em cópia privada antes de importar o wheel. O pip usa apenas wheels locais
e requisitos com hashes. Em `invalid_kit` confira digest, perfil, diretório,
arquitetura e Python. Em falta de dependência peça o kit completo.
Repetir o mesmo comando com o mesmo wheel e perfil preserva a seleção.

### Manutenção do kit

Pare os processos e confira estado e backups como em
[atualização](#atualizar-e-reverter-o-executável). Para atualizar, repita
a verificação externa com o **novo** ZIP do mesmo perfil e use
`& $python -I -B $kit --home D:/aag --upgrade`. Para recuperar a seleção
anterior compatível use `& $python -I -B $kit --home D:/aag --rollback`
com kit confiável e Python independente, inclusive com a versão ativa
danificada. O comando `aag upgrade --check` faz apenas inspeção local.

Para remover, com todos os processos parados, inspecione primeiro com
`& $python -I -B $kit --home D:/aag --uninstall`. Confira os caminhos antes
de repetir com `--uninstall --apply`. A alternativa é outra CLI íntegra,
externa ao home alvo, com `aag uninstall --home D:/aag` e depois `--apply`.
A remoção exige recibos e inventário local dos ambientes. Se houver
alterações, links, bloqueios ou instalação antiga sem comprovante, confira os
recursos restantes manualmente. Preserve o home, `installation.lock`, TOML,
runtime, bancos, backups, bundles, IDEs e worktrees. O procedimento não
revoga nem apaga autorizações.

## Instalar pelo assistente no Windows x64

O [instalador gráfico](windows-installer.md) dispensa terminal, Python prévio,
pip e gerenciadores de pacotes. Use apenas o artefato autorizado para seu
ambiente. O perfil `standard` de publicação exclui o EXE. A promoção
oficial do instalador assinado ainda está pendente.

Escolha uma pasta local gravável e separada de projetos, outros ambientes e
instalações. Selecione os clientes nos quais deseja preparar as skills. Após
a validação, abra a IDE e prossiga no passo 3 de
[Começar pela IDE](#começar-pela-ide). O assistente já inclui o pack com
`initialize-aag` e suas referências. Sem cliente selecionado,
execute o assistente novamente para preparar o perfil desejado.

Para coexistir com uv, pipx, venv ou kit, mantenha a pasta e os dados
separados. Para copiar o estado compatível, consulte o procedimento de
migração no guia do assistente. Pare os escritores antes da cópia e confira
a configuração da IDE na primeira janela.

## Instalar o Lab opcional

O wheel inclui os cenários, os contratos e a skill `homologate-aag` do
[laboratório](lab.md). Para avaliar o produto, use uma venv dedicada com
Git no PATH e o extra `lab` para MCP. Os extras `lab-copilot`, `lab-codex`
e `lab-claude` acrescentam o SDK correspondente. O núcleo dispensa esses
SDKs. Confira a instalação com `aag lab doctor` fora do checkout.

Para qualificar um wheel de desenvolvimento do CI, siga a
[instalação isolada em CMD ou Git Bash](lab-windows.md) com o arquivo
verificado da execução escolhida. Instalar pelo nome e pela versão no
índice não identifica aquele build.

## C. Contribuir no checkout e usar o bootstrap legado

O restante do guia cobre desenvolvimento, wheels avulsos aprovados e detalhes
do ciclo gerenciado. Para os testes da contribuição siga
[CONTRIBUTING.md](../../CONTRIBUTING.md). O modo legado depende da procedência
do próprio bootstrap e dos artefatos fornecidos pelo operador. Não oferece
o manifesto fechado e o lock com hashes do kit.

Para [trabalho paralelo](parallel-work.md), use o mesmo executável e runtime
nas janelas. O wheel inclui schemas, pack e adaptadores. A CLI de coordenação
funciona com a instalação mínima. Instale Git local para isolamento e o
extra MCP para stdio e para consultar o servidor JetBrains. A instalação
offline usa a mesma wheelhouse do restante do AAG. Confira `aag doctor` e
`aag self-test --offline` antes de [configurar a raiz](workspace-discovery.md).

### Bootstrap a partir do checkout no Windows

O mesmo instalador Python aceita caminhos com espaços e acentos. No CMD,
PowerShell 5.1 e PowerShell 7 execute na raiz do checkout aprovado, com
Python 3.12 ou 3.13 da sua conta e venv e pip disponíveis.

~~~console
python -I -B scripts/install.py --home "D:/aag" --with-mcp
~~~

Omitir `--with-mcp` cria o perfil mínimo. Para repetir sem troca de versão,
informe o mesmo wheel e perfil, conforme a [instalação offline](#instalar-de-um-wheel-offline).
Use uma pasta local gravável fora de projetos, com espaço para dois ambientes.
O comando público fica em `entry`. Não ative o venv manualmente.

### CMD e Git Bash no Windows

A primeira linha usa o interpretador absoluto e o perfil mínimo. No Git Bash,
use o Python do Windows e caminhos com barras normais. A mesma sequência
funciona no CMD, inclusive com PATH restrito.

~~~console
"D:/Python local/python.exe" -I -B scripts/install.py --home "D:/AAG ação"
"D:/AAG ação/entry/Scripts/aag.exe" --config "D:/AAG ação/config/config.toml" doctor --probe
"D:/AAG ação/entry/Scripts/aag.exe" self-test --offline
~~~

### Bash no Linux, Zsh no macOS e WSL

No WSL, use Python Linux, um checkout local do lado Linux e instalação,
configuração e runtime separados dos do Windows. Troque `python3` pelo
caminho absoluto do interpretador local quando necessário.

~~~sh
python3 -I -B scripts/install.py --home "$HOME/AAG ação" --with-mcp
aag="$HOME/AAG ação/entry/bin/aag"
cfg="$HOME/AAG ação/config/config.toml"
"$aag" --config "$cfg" doctor --probe
"$aag" self-test --offline
"$aag" --config "$cfg" upgrade --check
~~~

Para instalar offline nesses shells, acrescente
`--wheel "$pacote/$arquivo" --wheelhouse "$pacote"` ao instalador com as
variáveis apontando para o pacote aprovado e o nome do wheel.
Para atualizar, use `"$aag" --config "$cfg" upgrade --from "$pacote/$arquivo" --wheelhouse "$pacote"`.
Para reverter, use `"$aag" --config "$cfg" rollback` após conferir a
[compatibilidade do estado](#atualizar-e-reverter-o-executável).

### PowerShell 5.1 e 7

Para a instalação com MCP já criada em `D:/aag`, confira o comando estável.
O facilitador `install.ps1` continua opcional e respeita a política vigente.

~~~powershell
$python = (Get-Command python.exe).Source
# Opcional, somente se a política local permitir
# .\scripts\install.ps1 -Home D:\aag -Python $python -WithMcp
$aag = 'D:\aag\entry\Scripts\aag.exe'
$config = 'D:\aag\config\config.toml'
& $aag --version
& $aag setup --home D:\aag --check
& $aag --config $config doctor --probe
& $aag self-test --offline
& $aag upgrade --check
~~~

Omitir `-WithMcp` no facilitador instala o perfil mínimo. O bootstrap constrói o wheel a
partir de uma cópia temporária e usa o índice do pip para obter dependências.
Se a política local impedir scripts PowerShell, use diretamente o mesmo
bootstrap Python. O exemplo também funciona com um interpretador absoluto
sem entrada no PATH.

~~~powershell
& 'D:\Ferramentas Python\python.exe' -I -B .\scripts\install.py --home D:\aag --with-mcp
~~~

O bootstrap não altera PATH, registro, políticas da máquina nem a instalação
Python global. Use a instalação gerenciada para testes e operação em uma
máquina sem elevação. Proteja a raiz e a origem dos wheels com permissões
da conta operadora. Um wheel contém código executável. Confirme procedência
e integridade antes de instalá-lo.

| Relativo à raiz | Finalidade |
| --- | --- |
| `entry/Scripts/aag.exe` | Entrada estável no Windows. Em Linux e macOS use `entry/bin/aag`. |
| `versions/` | Ambientes isolados com o pacote e suas dependências. |
| `config/config.toml` | Configuração mínima do operador com `runtime_dir` relativo ao TOML. |
| `runtime/` | Estado, cache, temporários e logs criados sob demanda. |
| `bundles/` | Destino disponível para preparar projeções antes da instalação manual. |
| `backups/` | Espaço reservado a cópias explícitas. Nenhum banco é copiado automaticamente. |

Informe `--config` em cada comando ou defina `$env:AAG_CONFIG_FILE = $config`
na sessão. O instalador conserva a [precedência existente](../reference/configuration.md).
O executável isolado não muda o default global. O [guia de bundles](host-bundles.md)
mostra como configurar um servidor MCP para vários projetos no IntelliJ.
O teste offline não homologa o cliente nativo.

## Instalar de um wheel offline

Em uma máquina conectada com a mesma plataforma, arquitetura e versão
menor do Python, prepare os artefatos. Use um diretório de saída limpo.

~~~powershell
python -m venv 'D:\AAG build'
$buildPython = 'D:\AAG build\Scripts\python.exe'
& $buildPython -m pip install build
& $buildPython -m build --wheel
$wheel = (Get-ChildItem .\dist\agnostic_agent_governance-*.whl).FullName
& $buildPython -m pip download --only-binary=:all: --dest '.\Pacote offline' "$wheel[mcp]"
Copy-Item .\scripts\install.py, .\scripts\install.ps1 '.\Pacote offline'
~~~

Transfira os artefatos aprovados. No destino, abra a pasta transferida.
Não é necessário copiar o checkout. O parâmetro `-Wheelhouse` exige um wheel
local, desativa o índice e a cache do pip e restringe a resolução a uma
cópia temporária de wheels locais validados. Reservar espaço para essa cópia
evita seguir links de catálogos HTML. Dependências ausentes ou com referência
direta falham.

~~~powershell
$wheel = (Get-ChildItem .\agnostic_agent_governance-*.whl).FullName
$python = (Get-Command python.exe).Source
.\install.ps1 -Home D:\aag -Python $python -Wheel $wheel -Wheelhouse $PWD.Path -WithMcp
~~~

Equivalente portátil, inclusive sob restrição de scripts PowerShell, usando
a mesma pasta de artefatos.

~~~powershell
& $python -I -B .\install.py --home D:\aag --wheel $wheel --wheelhouse $PWD.Path --with-mcp
~~~

Usar apenas `--wheel` permite ao pip buscar as dependências. Repetir com o
mesmo artefato e perfil valida a instalação sem trocar de ambiente. Selecione
outra raiz para trocar de perfil ou versão menor de Python. A troca de wheel
na mesma instalação exige `upgrade`.

## Preparar e verificar a configuração

O bootstrap prepara a configuração inicial. Também é possível usar qualquer
CLI AAG instalada para criar a estrutura de dados. Execute, conforme necessário,
`aag setup --home D:\aag --dry-run` para prever caminhos ausentes,
`aag setup --home D:\aag` para criá-los e `aag setup --home D:\aag --check`
para verificar sem escrita. A verificação retorna 1 se faltarem arquivos ou
pastas. O setup não instala o executável, não cadastra projetos nem altera
a IDE. TOML existente permanece intacto, inclusive comentários e seções
adicionais. Em `installation_conflict`, confira manualmente a sintaxe, o
`runtime_dir` e a existência de links. O doctor verifica a configuração efetiva.

## Atualizar e reverter o executável

Para a instalação com `bin\aag.exe` abra o [assistente do Windows](windows-installer.md).
Os comandos abaixo se aplicam ao modo gerenciado com `entry/`.

Pare os servidores MCP e escritores antes da troca. Garanta que não há
operações em curso. Passe a configuração e os overrides de runtime usados
na operação. O exemplo usa um novo wheel previamente verificado.

~~~powershell
$aag = 'D:\aag\entry\Scripts\aag.exe'
$config = 'D:\aag\config\config.toml'
$pacote = 'D:\Próxima versão'
$wheel = (Get-ChildItem "$pacote\agnostic_agent_governance-*.whl").FullName
$antes = & $aag --config $config upgrade --check | ConvertFrom-Json
$antes.active
& $aag --config $config upgrade --from $wheel --wheelhouse $pacote
& $aag self-test --offline
~~~

`upgrade --check` informa versão, SHA-256 do wheel selecionado, perfil e
ambiente anterior, sem consultar um catálogo remoto. `upgrade --from` instala
um candidato limpo, verifica dependências e identidade e troca atomicamente
um arquivo de seleção `.pth` no ambiente de entrada. Uma instrução fixa
`site.addsitedir` usa o ID hexadecimal do ambiente para carregar o diretório
da distribuição e seus arquivos de inicialização Python, inclusive os de
pywin32 no Windows. A instalação verifica o executável e a compatibilidade
binária do Python. Conserve o ID e o digest de `$antes.active` para recuperação.
O executável gerado pelo pip permanece estável, inclusive quando está aberto
no Windows. Um wheel que muda o destino do comando `aag` de
`aag.interfaces.cli:main` é recusado com `incompatible_installation`.
Sob o mesmo lock, upgrade e rollback testam o executável estável após a troca.
Se ele falhar, o instalador restaura atomicamente a seleção original inteira,
inclusive a referência anterior.

Para voltar à seleção imediatamente anterior, execute
`& $aag --config $config rollback`. A troca requer contrato de estado
compatível, bancos SQLite de workspace v4 e índice de coordenação v1
legíveis quando existentes, sem journal ou WAL pendente, nos
runtimes gerenciado e selecionado. A verificação de estado é repetida antes
da ativação. O lock da instalação não impede escritas de outros processos
no runtime entre a última leitura e a troca. Mantenha os escritores parados.
O comando não conhece runtimes adicionais usados por outras sessões.
Verifique-os separadamente antes da troca. O bootstrap do kit vê o runtime
do home. A CLI também verifica o runtime selecionado. O preflight compara
as estruturas persistidas com os schemas esperados, além da versão.
Use um instalador atualizado. O rollback para um cliente sem contrato
explícito de coordenação e documentos é recusado.
Não apague locks, não adote estado legado nem restaure bancos para contornar
uma recusa. Nenhuma troca migra dados ou concede autorizações. Ambientes
publicados anteriormente são conservados em `versions/` e ocupam espaço.
Reinicie os servidores MCP após uma troca bem-sucedida e confira o doctor.

### Recuperar quando o comando ativo não inicia

Use uma CLI independente, confiável e com esta correção. Versões antigas
podem exigir que a versão ativa ainda funcione. O exemplo usa o ambiente
aprovado registrado antes do upgrade. Confirme que ele continua íntegro,
tem a correção e corresponde à seleção anterior. Outra instalação confiável
com Python compatível também pode executar o comando com `--home`.

~~~powershell
$raiz = 'D:\aag'
$resgate = Join-Path $raiz "versions\$($antes.active.id)\Scripts\python.exe"
& $resgate -I -m aag --config $config rollback --home $raiz
& $aag --config $config upgrade --check
~~~

O resgate valida o destino da reversão, o perfil MCP e os bancos sem exigir
a execução do pacote danificado. Se o sistema impedir também a restauração
automática, `installation_recovery_required` indica que a seleção pode
continuar apontando para o candidato. Ambos os ambientes são conservados.
Mantenha os servidores parados e confira os IDs no comentário da primeira
linha de `entry/Lib/site-packages/aag.pth` no Windows antes do resgate.
Se o seletor ou o executável estável tiver sido removido, interrompa a
operação e verifique a integridade da instalação.

## Instalação a partir do repositório

A base requer Python 3.12 ou posterior; a matriz inicial verifica 3.12 e 3.13.
Use um ambiente virtual destinado à ferramenta. A partir da raiz do checkout:

```console
python -m pip install .
aag --help
```

Para incluir o transporte MCP:

```console
python -m pip install ".[mcp]"
```

Para contribuir, use `python -m pip install -e ".[dev,mcp]"` no ambiente de
desenvolvimento. O runtime não depende desse modo editável.

O [uv](https://docs.astral.sh/uv/guides/tools/) é uma alternativa de instalação
isolada. O pacote também pode ser instalado por ferramentas Python
convencionais; o AAG não exige que `uv` esteja disponível ao executar a CLI.
O [fluxo de release](releases.md) exige disparo autorizado separado.

## Verificar o artefato distribuível

Em um ambiente de ensaio descartável, instale `uv==0.13.16` e `pipx==1.21.5`
conforme a [action de distribuição](../../.github/actions/prove-distribution/action.yml).
Use uma pasta temporária privada fora dos projetos.

`python scripts/distribution_check.py --wheel ARQUIVO` prepara um índice
PEP 503 local e exercita uv, pipx e pip. Com `--wheelhouse PASTA`, forneça
as dependências MCP e o pip em wheels locais compatíveis. Para a prova do
kit, use `--kit ZIP --sha256 DIGEST --shell cmd` em vez da wheelhouse.

O percurso pelo índice com pip mínimo gera os dois ZIPs de skills e confere
se cada entrada corresponde ao recurso declarado. Para conservá-los, informe
`--skill-output DIRETÓRIO_NOVO` fora do projeto. Para reproduzir apenas essa
etapa com o Python do wheel instalado, execute
`python -I -B scripts/build_skills.py --output DIRETÓRIO_NOVO`. Compare os
hashes retornados em dois destinos novos e privados. A geração local não
confere procedência oficial aos arquivos.

Acrescente `--kit-lifecycle` para testar a manutenção pelo ZIP com Git
disponível. O CI faz essa prova em Windows 3.12 MCP com PowerShell 5.1.
Depois de instalar o primeiro ZIP, a prova usa suas dependências locais
para gerar outro, com versão sintética de desenvolvimento. Confere o
SHA-256 de cada cópia antes da execução, recusa uma ABI incompatível e
executa `--upgrade` e `--rollback`. Compara o executável, o perfil, o TOML,
as evidências de dois projetos e o índice de coordenação a cada troca.
O segundo ZIP fica no diretório temporário e não integra a publicação.

`python scripts/install_check.py --wheel ARQUIVO --wheelhouse PASTA --shell cmd --smoke`
valida a passagem pelo CMD com PATH restrito, repete a instalação e verifica
o executável, o TOML, o perfil, doctor e self-test. Sem `--smoke` inclui o
ciclo de recuperação. As opções `windows-powershell`, `pwsh`, `git-bash`,
`bash` e `zsh` exigem o interpretador correspondente. Para testar o facilitador
use `--powershell` no lugar de `--shell`. Cada invocação precisa produzir um
marcador pelo próprio shell. Para Git Bash o ensaio escolhe o Bash distribuído
com Git for Windows e exige que o executável em uso corresponda ao Bash
da mesma distribuição. O CI reparte os shells entre
os jobs existentes. Linux nativo não cobre WSL. Os runners não comprovam
as permissões, as políticas ou a instalação nas IDEs da empresa.

Para construir o wheel de desenvolvimento com os contratos e o pack, use
um ambiente virtual dedicado e uma cópia limpa e descartável dos fontes.

```console
python -m pip install build
python -m build --wheel
```

Instale o wheel de `dist/` em um ambiente separado. Execute `aag --help` e
inicialize um workspace fora do checkout. O CI realiza essa verificação nas
plataformas suportadas, usando o pacote instalado e não apenas os imports
do código-fonte.

## Máquina corporativa ou unidade do sistema indisponível

Escolha uma raiz de runtime gravável e autorizada, fora do projeto consumidor.
Exemplos de sintaxe; substitua os caminhos pelos diretórios disponíveis:

```console
aag --workspace D:/projects/demo --runtime-dir D:/aag-runtime doctor --probe
```

```console
aag --workspace /data/projects/demo --runtime-dir /data/aag-runtime doctor --probe
```

Não é necessário instalar um shell Unix no Windows nem manter um `.sh` como
parte da execução. A resolução de paths e os efeitos de referência usam as
APIs da plataforma.

`--runtime-dir` redireciona os arquivos operacionais do AAG. A instalação do
Python, do ambiente virtual e do gerenciador de pacotes tem caminhos próprios.
Se também estiverem bloqueados, configure-os antes da instalação. O `uv`
documenta `UV_TOOL_DIR`, `UV_TOOL_BIN_DIR`, `UV_PYTHON_INSTALL_DIR` e
`UV_INSTALL_DIR`; consulte sua
[referência de armazenamento](https://docs.astral.sh/uv/reference/storage/).

Não altere permissões corporativas para satisfazer um default da ferramenta.
Um destino explícito inacessível produz erro e não causa uma tentativa
silenciosa em outra unidade.

## Persistir a configuração

Use `AAG_RUNTIME_DIR` com caminho absoluto ou o campo `runtime_dir` de uma
configuração local TOML. A [referência de configuração](../reference/configuration.md)
explica precedência, caminhos relativos e a separação entre configuração
da máquina e manifesto versionado do projeto.
