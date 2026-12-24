# Preparar o AAG antes de abrir a IDE

Com o [onboarding da versão 0.4.0](initialize-aag.md), use primeiro
`onboard inspect` com o perfil escolhido. Confira os códigos, a versão, o
executável e a presença do extra. Use `verify --probe` depois de configurar
a janela. O teste lança um processo novo e lê o inventário com os argumentos
projetados. O cliente da IDE pode ter outro PATH, ambiente ou processo em cache.
Registre a [prova de chat novo](onboarding-pilot.md) separadamente.
Em `worktree_dir_missing` ou `worktree_dir_invalid`, a consulta pode prosseguir.
Siga a [configuração assistida](initialize-aag.md#prontidão-para-trabalhar)
antes de pedir uma worktree. O diagnóstico não cria branches ou reservas.

Comece com a [instalação Windows](installation.md) em um diretório permitido.
Use a conta que executará o servidor MCP. O exemplo usa o kit. Para uv,
pipx ou venv, substitua `$aag` pelo caminho absoluto do comando instalado.
Confira versão e revisão com o registro aprovado da instalação. A declaração
local do build não autentica o arquivo recebido. Em uma instalação mínima, omita
`--mcp` do diagnóstico. O transporte opcional será pulado no ensaio.

Se usou o [assistente do Windows](windows-installer.md), substitua `$aag`
abaixo por `D:\aag\bin\aag.exe` ou seu caminho real e confira o TOML da
mesma pasta. Em `distribution`, exija `installation.manager=standalone`,
o executável estável e o interpretador privado da versão ativa. Um
comando diferente no PATH pode ser de outra instalação. Use o caminho
absoluto da instalação escolhida também para o servidor MCP.

~~~powershell
$aag = 'D:\aag\entry\Scripts\aag.exe'
$config = 'D:\aag\config\config.toml'
& $aag --version
& $aag distribution
& $aag --config $config doctor --format human
& $aag --config $config doctor --mcp --probe
& $aag self-test --offline
~~~

## Interpretar o diagnóstico

Na prévia de onboarding, `available` indica disponibilidade física.
`path_status` e `path_matches` comparam a seleção com o comando do terminal.
Em `executable_mismatch`, confira a [instalação escolhida](installation.md#configurar-a-ide-e-os-projetos)
e repita a prévia com a entrada dessa instalação. Um teste stdio bem-sucedido
ainda exige conferir a descoberta e o foco no cliente.

Sem `--probe`, o doctor inspeciona a configuração, os destinos, o pack,
a disponibilidade do SDK e as seleções explícitas. O diagnóstico global
dispensa projeto. Em um projeto, ele confere o manifesto, a identidade física
e o vínculo SQLite v4 existente. Cada check é identificado por índice a
partir de zero na ordem do YAML. A descoberta do executável não executa o
comando. Para projetos novos, revise e inicialize o manifesto explicitamente.

O resultado global é `failed` se algum item falhar, `warning` se houver
avisos sem falha e `ok` nos demais casos. Um item `skipped` sinaliza
uma opção fora do percurso e `not_verified` identifica uma evidência que
ainda falta. `passed` vale apenas para a observação descrita. Uma seleção
inválida pode impedir até mesmo montar o relatório e retorna erro de CLI.
A integridade do pack inclui estrutura e recursos declarados. O campo
`record_hashes` conta os hashes conferidos com o RECORD do wheel quando
disponível. Uma cópia de desenvolvimento pode ter zero hashes. Proteja a
instalação e confirme a proveniência do wheel separadamente.

`--probe` cria os diretórios de runtime e exercita escrita, leitura, renomeação
e limpeza após as validações. Com `--mcp`, usa o próprio interpretador
isolado e um projeto sintético no temporário escolhido. Verifica a negociação,
o inventário e schemas das ferramentas expostas, uma consulta local e erro
estruturado. A duração inclui a criação e o encerramento do processo. `open_ns`
mede a abertura dos canais pelo SDK, `initialize_ns` mede a inicialização
incluindo a espera pelo servidor e `list_tools_ns` mede a descoberta.
O probe usa o SDK oficial e ignora comandos de bundles ou do consumidor.
Nenhum check do projeto, consulta NotebookLM ou login participa do percurso.

`self-test --offline` usa conteúdo e configurações descartáveis e exige um
temporário externo aos projetos. Se a unidade do sistema for restrita,
escolha uma pasta gravável fora dos projetos para `TEMP` e `TMP` na sessão.
O ensaio inclui recusa de efeitos sem autorização, retomada em outro
processo, troca de diretório, biblioteca local opcional e integridade dos
bundles. Um erro interrompe a validação do cenário afetado. Consulte os
itens e seus limites antes de iniciar o host.

## Projetos e Copilot no IntelliJ

Faça o [percurso completo com dois projetos e Codex](evolution.md) para
verificar continuidade depois de reiniciar a IDE, mudança de modelo,
recuperação de referências e preservação de personalizações. Registre
separadamente as observações por host e perfil.

Registre as raízes no [TOML do operador](../reference/configuration.md#ecossistemas).
Verifique a seleção antes de preparar o [bundle](host-bundles.md).

~~~powershell
$eco = @('--config', $config, '--ecosystem', 'seguros')
$bundle = 'D:\aag\bundles\IntelliJ seguros'
& $aag @eco projects --format table
& $aag @eco doctor --host copilot-jetbrains --mcp --probe
& $aag @eco render --host copilot-jetbrains --executable $aag --output $bundle
& $aag @eco doctor --host copilot-jetbrains --executable $aag --bundle $bundle
~~~

Informe a mesma versão de host, executável e seleções `--skill ID@DIGEST`
usados na geração. Sem seleção externa, a verificação canônica dispensa
a biblioteca. Revise o trecho MCP gerado e configure um único servidor
do ecossistema no IntelliJ. Confira a passagem dos argumentos separados,
a escolha do projeto e a [retomada entre sessões](session-continuity.md).
Repita os [pilotos do host](collaboration-pilots.md) para qualificar a IDE,
o plugin, a versão e as permissões efetivamente observadas. Os mesmos limites
valem para [Codex, Claude Code, Copilot CLI e VS Code](../reference/host-compatibility.md).

## Suporte local

Ative a [observabilidade](../reference/configuration.md#observabilidade-local)
no TOML do operador e reinicie o servidor. Execute o percurso de interesse
antes de consultar as amostras.

~~~powershell
& $aag @eco diagnostics summary --format human
& $aag @eco diagnostics export --output 'D:\aag\backups\suporte local.json'
~~~

O resumo conta operações, erros e resultados. A duração em nanossegundos
mede a chamada local, sem o transporte da IDE. A mediana usa as amostras
disponíveis e o p95 usa o posto superior com pelo menos 20 observações.
O tamanho representa a serialização JSON local. A rotação, uma falha de
escrita ou contenção podem eliminar amostras. O suporte não substitui
evidências do SQLite.

O arquivo JSON de suporte é criado exclusivamente em um caminho novo e
reúne versões, grupos efetivos por ferramenta, origem do runtime, códigos e
contagens do diagnóstico, estatísticas e até dez erros recentes. Não inclui
caminhos, identificadores de projeto, argumentos, tokens, dados de clientes,
conteúdo de consultas, saídas de processos, bancos ou TOML bruto.
Revise o arquivo antes de compartilhá-lo. Não há upload automático.
