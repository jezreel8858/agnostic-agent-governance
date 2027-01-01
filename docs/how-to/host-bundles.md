# Preparar uma integração de host

As projeções conectam instruções do host às fontes canônicas do AAG. Elas
não comprovam execução nativa, interceptação de ferramentas ou permissão
preventiva na IDE.

## Integrar um host pelo onboarding

Desde a versão 0.3.0, a [inicialização guiada](initialize-aag.md) prepara
uma integração no destino escolhido. Os bundles da versão 0.2.0 descritos
abaixo continuam sendo uma alternativa de revisão e cópia manual.

Para uma prévia, o agente identifica o executável absoluto e os diretórios
aprovados. Por exemplo, no PowerShell, com as variáveis já preenchidas e o
arquivo MCP selecionado no editor do Copilot no IntelliJ, pode usar

```powershell
& $aag --workspace $anchor onboard plan --host copilot-jetbrains --home $aagHome --user-home $userHome --scope user --profile default --window default --mcp-file $mcpFile
```

`--home` seleciona a instalação e o estado do AAG. `--user-home` representa o
diretório pessoal do usuário do host. Selecione o ambiente em que o agente
executará o processo, inclusive em uma sessão remota. A máquina do editor
pode ser outra. Confirme a superfície, a versão e as políticas da organização
antes de aplicar a prévia.

| Superfície | Skills e instruções pessoais padrão | Integração privada do servidor |
|---|---|---|
| [Copilot IntelliJ](https://docs.github.com/en/copilot/how-tos/copilot-in-your-ide/customize-copilot/configure-custom-instructions/add-repository-instructions-in-your-ide?tool=jetbrains) | `~/.copilot/skills/` e `global-copilot-instructions.md` em `%LOCALAPPDATA%/github-copilot/intellij/` no Windows ou `~/.config/github-copilot/intellij/` no macOS | Abra o [editor MCP do Copilot](https://docs.github.com/en/copilot/how-tos/copilot-in-your-ide/customize-copilot/extend-copilot-with-tools-and-context/extend-copilot-chat-with-mcp?tool=jetbrains) para identificar o `mcp.json` com `servers`. O servidor JetBrains que informa as raízes é independente. |
| [Copilot VS Code](https://code.visualstudio.com/docs/agents/reference/agent-skills-reference) no ambiente Copilot | `~/.copilot/skills/` e [`~/.copilot/copilot-instructions.md`](https://code.visualstudio.com/docs/agents/reference/custom-instructions-reference) | [Copilot Global](https://code.visualstudio.com/docs/agents/reference/mcp-configuration) usa `~/.copilot/mcp-config.json`, objeto `mcpServers`, tipo `stdio`. O ambiente Local legado usa outro formato, com `servers`, no arquivo de perfil ou em `.vscode/mcp.json`. |
| [Copilot CLI](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-config-dir-reference) | `~/.copilot/skills/` e `~/.copilot/copilot-instructions.md` | [`~/.copilot/mcp-config.json`](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-mcp-servers), objeto `mcpServers`, tipo `local`. Confira eventual compartilhamento com o VS Code. |
| [Codex](https://developers.openai.com/codex/skills/) | `~/.agents/skills/` e [`AGENTS.md`](https://developers.openai.com/codex/guides/agents-md/) em `CODEX_HOME` (padrão `~/.codex/`). Um `AGENTS.override.md` ativo tem precedência. | [`config.toml`](https://developers.openai.com/codex/mcp/) em `CODEX_HOME`, tabela `mcp_servers`. |
| [Claude Code](https://code.claude.com/docs/en/skills) | `~/.claude/skills/` e [`~/.claude/CLAUDE.md`](https://code.claude.com/docs/en/memory) | [`~/.claude.json`](https://code.claude.com/docs/en/mcp) no escopo de usuário, objeto `mcpServers`. Esse arquivo pode conter dados privados. Preserve seu acesso restrito. |

Confira substituições como `COPILOT_HOME`, `CODEX_HOME` e `CLAUDE_CONFIG_DIR`
na conta efetiva. Um `--user-home` alternativo isola a prévia dos diretórios
da conta atual. Indique `--instructions-file` ou `--mcp-file` com caminho absoluto
quando a localização depender do cliente. Para uma pasta pessoal externa
aprovada, use `--skills-dir` e confirme a mesma pasta nas preferências de
descoberta do host. Evite instalar a mesma skill em cada local pesquisado.

No onboarding do VS Code, confirme a superfície ativa no editor antes de
escolher o arquivo. Com `--host copilot-vscode`, use a mesma opção de
superfície em `inspect`, `plan`, `apply` e `verify`.

| Superfície confirmada | Opção | Ação sobre o MCP |
|---|---|---|
| Copilot Global | `--mcp-surface copilot-global` | Revise `mcpServers` com tipo `stdio` no diretório Copilot efetivo ou no destino pessoal confirmado por `--mcp-file`. |
| VS Code Local | `--mcp-surface vscode-local` | Integre apenas a entrada `servers` pelo editor com autorização. Para conferir um arquivo pessoal, indique `--mcp-file`. Deixe arquivos do workspace no editor. |
| Inconclusiva | Omita a opção e o destino | `mcp_surface_required` deixa a confirmação pendente, sem trecho ou gravação MCP. |

O nome do arquivo, a extensão e uma entrada gerada anteriormente não
identificam a superfície. Se o formato divergir, confira o ambiente e o
perfil abertos. Preserve comentários de JSONC, os demais servidores e as
credenciais no editor. O tipo `local` do Copilot CLI pertence a outra
integração.

O padrão pessoal usa o prefixo `aag-` e conserva `initialize-aag` para o
bootstrap. Aplique a orientação só no perfil, workspace e âncora governados.
Com `--scope project`, a autorização abrange explicitamente o checkout.
As skills mantêm os nomes canônicos em `.github/skills/`, `.agents/skills/`
ou `.claude/skills/`, conforme a superfície. O arquivo de instruções é
`.github/copilot-instructions.md`, `AGENTS.md` ou `CLAUDE.md`, preservando o
import de `AGENTS.md` quando aplicável. A configuração de lançamento MCP
continua privada. Uma [skill externa](skill-imports.md) exige aprovação
vigente e seleção `--skill ID@DIGEST` no projeto.

O perfil `default` usa o servidor `aag`. Outros perfis usam `aag-<perfil>`.
Uma segunda janela pode compartilhar skills e orientação idênticas.
A integração preserva o conteúdo fora dos marcadores `AAG:BEGIN` e
`AAG:END`. Se houver colisão, marcadores danificados ou alterações manuais,
preserve os dois conteúdos para conciliação e gere outra prévia. Para
JSONC ou trechos que exijam o editor oficial, revise `assisted` localmente
e integre apenas a entrada proposta. O trecho pode conter caminhos privados.
Reinicie o servidor quando necessário e valide uma chamada no host e a
retomada em chat novo. Uma resposta ao teste local de transporte comprova
somente o processo testado.

## Gerar um bundle revisável

Instale o AAG conforme o [guia de instalação](installation.md). Para usar
apenas instruções e skills, basta gerar e revisar o bundle. Não é necessário
inicializar um projeto AAG, instalar um servidor ou escolher um perfil.
Em um workspace existente, escolha uma pasta de saída separada.

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME render --host codex --output BUNDLE
```

Substitua `WORKSPACE`, `RUNTIME` e `BUNDLE` por caminhos reais. Escolha para o bundle
um diretório exclusivo, fora do workspace e que também não contenha o projeto.
Os hosts reconhecidos são `codex`, `claude`, `copilot-cli`, `copilot-jetbrains`
e `copilot-vscode`. `--host-version` registra a versão informada pelo operador.

Leia `BUNDLE.md`, `compatibility.json` e o manifesto de digests gerados.
Inspecione conflitos antes de instalar os arquivos no host. O gerador não
sobrescreve conteúdo preexistente divergente e não ativa hooks nativos
automaticamente.

O projeto consumidor conserva suas próprias instruções e permissões. Revise
as referências e a configuração MCP junto delas, seguindo a
[matriz de compatibilidade](../reference/host-compatibility.md).

## Conferir e atualizar a projeção

Em PowerShell, use o executável instalado mesmo quando o PATH da IDE for restrito.
Este exemplo pressupõe uma [instalação com MCP](installation.md) e um projeto
existente. Use o mesmo contexto, sistema operacional, versão de host e seleções
em todas as etapas.

```powershell
$aag = 'D:\aag\entry\Scripts\aag.exe'
$projeto = 'D:\workspace\Cálculo de prêmio'
$bundle = 'D:\aag\bundles\nova projeção'
$contexto = @('--workspace', $projeto, '--config', 'D:\aag\config\config.toml')
$opcoes = @('--host', 'copilot-jetbrains', '--executable', $aag)
& $aag @contexto render @opcoes --output $bundle
& $aag @contexto host verify @opcoes --bundle $bundle
& $aag @contexto host diff @opcoes --bundle $bundle --destination $projeto
```

Se optar por [skills externas](skill-imports.md), inclua em `$opcoes` um par
`'--skill', 'ID@DIGEST'` por versão aprovada. Use os identificadores guardados
pelo operador. Uma revogação ou a falta da aprovação bloqueia a conferência.
Sem seleções, a projeção canônica funciona com a biblioteca desativada.

- `verified` confirma os bytes de todo o bundle para as opções indicadas.
  Em caso de erro, confira a versão do AAG, o host, os caminhos e a seleção.
  Gere outro bundle em diretório externo novo e compare novamente.
- `host diff` sem base primeiro verifica o bundle. Depois compara somente os caminhos
  projetados na raiz indicada, sem os três arquivos de metadados do AAG.
  `identical` indica igualdade de bytes. `differences` lista caminhos
  `missing` ou `modified`. Arquivos adicionais de terceiros ficam fora da análise.
  Uma configuração mesclada pode legitimamente diferir, e um trecho integrado
  no editor da IDE pode não ter cópia no projeto. Revise a configuração efetiva
  no host, preserve as adaptações locais e incorpore manualmente o necessário.

Nenhum dos comandos inicia a IDE ou executa comandos lidos do bundle.

## Comparar três versões

Antes da primeira personalização ou atualização, guarde uma referência à
projeção original que você realmente distribuiu. Use o executável e as opções
daquela distribuição. O destino local deve existir. Para continuar o exemplo
do IntelliJ, execute no PowerShell os comandos abaixo. Para Codex, troque o
valor de `--host` por `codex` desde a geração inicial.

```powershell
$registro = & $aag @contexto host register @opcoes --bundle $bundle --destination $projeto | ConvertFrom-Json
if ($registro.status -ne 'registered') { throw 'Confira o bundle original e a seleção do operador.' }
$base = $registro.inventory_digest
$base
```

Guarde o digest completo junto ao registro da instalação. O AAG reconstrói
os arquivos esperados, verifica o bundle e grava o inventário imutável em
`state/host-inventories/<digest>.json` no runtime local. O documento preserva
hashes, host, versões, executável, opções e seleção externa. Pode conter
caminhos privados. Proteja a conta local e o runtime. O registro vincula a
origem ao contexto selecionado e à identidade física do diretório de destino.
É o operador que confirma qual versão foi distribuída. A verificação do
bundle não comprova que o host instalou ou carregou os arquivos.

Na atualização, gere o candidato em outro diretório externo e use as opções
da **nova** distribuição. Retire seleções revogadas de `$opcoes`. Em outra
sessão, recupere o digest registrado em `$base` e as variáveis do exemplo.

```powershell
$candidato = 'D:\aag\bundles\candidato'
& $aag @contexto render @opcoes --output $candidato
& $aag @contexto host diff @opcoes --bundle $candidato --destination $projeto --base $base
```

O candidato passa por nova conferência independente do inventário. Em
`mode=three_way`, `files` cobre a união dos arquivos gerenciados nas duas
projeções. Compare os hashes de `base`, `local` e `candidate` e a orientação
de cada linha.

| Classificação | Interpretação e ação |
| --- | --- |
| `unchanged`, `converged` | As três cópias coincidem ou as duas novas versões já concordam. |
| `local_only` | Preserve a personalização. |
| `product_only`, `added` | Revise a alteração ou inclusão do produto antes de incorporá-la manualmente. |
| `conflict` | Compare as edições ou a remoção proposta com a alteração local e resolva manualmente. |
| `removed` | A cópia original permanece localmente. Decida se deve arquivá-la ou retirá-la. |
| `local_missing`, `local_removed_product_changed` | Confirme a ausência local, especialmente se o produto também mudou. |
| `unsafe_path` | Verifique links, permissões, tipo e tamanho do arquivo. A leitura local é limitada a 1 MiB. |

Sem digest, ou se o registro estiver indisponível, adulterado ou vinculado a
outro contexto, `mode=two_way` e `origin=origin_unavailable` sinalizam que a
origem é incerta. Nesse caso a comparação de bytes não atribui autoria às
diferenças. Nunca escolha o digest a partir de um manifesto recebido.
O comando não escreve no destino, executa wheels ou modifica a instalação
do AAG. Após integrar e revisar as mudanças, registre o novo bundle como
origem da próxima atualização. Mantenha as bases anteriores para a
[auditoria de skills](skill-imports.md#auditar-o-catálogo-e-as-cópias-instaladas).

## Usar um servidor para vários projetos no Windows

Instale o extra `mcp` uma vez no ambiente local e faça o
[cadastro do ecossistema](../reference/configuration.md) no TOML do operador.
Gere o bundle da IDE escolhida fora dos workspaces. Para comparar as duas
projeções, use diretórios separados.

```powershell
$aag = 'D:\aag\entry\Scripts\aag.exe'
$selecao = @('--config', 'D:\aag\config\config.toml', '--ecosystem', 'seguros')
& $aag @selecao projects
& $aag @selecao render --host copilot-jetbrains --executable $aag --output D:\aag\bundles\idea
& $aag @selecao host verify --host copilot-jetbrains --executable $aag --bundle D:\aag\bundles\idea
& $aag @selecao render --host copilot-vscode --executable $aag --output D:\aag\bundles\vscode
```

1. Confira os aliases e o estado dos projetos. Revise `args` e o executável
   no bundle. Sem `--executable`, o cliente precisa localizar `aag` no PATH.
   Mantenha os argumentos separados e os caminhos locais privados.
2. No **IntelliJ IDEA**, abra o Copilot Chat em modo Agent, selecione as
   ferramentas e **Add MCP Tools**. Mescle a entrada `servers.aag` do
   `jetbrains-mcp.json` no `mcp.json` aberto pelo plugin.
3. No **VS Code**, escolha o ambiente Copilot e abra **Chat: Open Customizations**
   → **MCP Servers** → **Global** → **Copilot Global**. Integre a entrada
   `mcpServers.aag` do `mcp-config.json` na configuração do usuário, normalmente
   `~/.copilot/mcp-config.json`. Se houver `COPILOT_HOME`, use o arquivo nesse
   diretório. Verifique se existe uma entrada local concorrente no workspace
   e se a configuração está no ambiente que executa a sessão.
4. Confira a política de MCP da organização e o servidor efetivo antes de
   começar. Mantenha só uma entrada para esse ecossistema no cliente.
   Reutilize a `project_ref` válida em cada chamada local. Para descobri-la,
   use `project_resolve` com a raiz confiável fornecida pela IDE ou selecione
   explicitamente entre os resultados de `ecosystem_projects()`. Para planos
   compartilhados, use `ecosystem_plan_status` se a colaboração estiver habilitada.
5. Em cada raiz que usar orientação do repositório, revise e incorpore
   `.github/copilot-instructions.md` e as pastas de `.github/skills/` pertinentes
   com suas referências. Preserve o `AGENTS.md`, as instruções e os checks
   próprios do projeto. O servidor não instala esses arquivos. Se a versão da
   IDE não os descobrir, indique explicitamente a skill pertinente na sessão.
   Carregue somente o contexto do alvo autorizado.

O [guia de compatibilidade](../reference/host-compatibility.md) distingue esses
formatos das projeções de workspace individual. O acesso a um ecossistema
pode ficar disponível em outras sessões do mesmo cliente. Confira a confiança
na sessão e mantenha a configuração habilitada apenas onde for apropriado.

## Usar as skills com os agentes do host

1. Integre as instruções pertinentes e as pastas das skills, preservando a
   estrutura relativa de cada uma. O manifesto registra os digests das
   fontes e das projeções antes de adaptações locais.
2. Escolha o modelo no host e peça a tarefa em linguagem natural. Para
   planejar uma migração, peça um plano portátil com a skill `planning`.
   Se faltar descoberta automática, abra o caminho da skill indicado nas
   instruções projetadas. A referência de plano fica ao lado dela em
   `references/plan-contract.md`.
3. Em outra sessão, forneça o plano JSON ou a referência registrada no
   mesmo runtime. Com a colaboração habilitada, use `plan_status` com
   `view="resume"` para um plano conhecido. Use `plan_list` apenas se precisar
   localizar o ID. Use `implementation` para retomar a tarefa pertinente.
   Nas operações governadas, siga os controles aplicáveis e a skill
   `bounded-change` para tarefas delimitadas.
4. Quando o risco ou o plano exigir revisão, forneça a base, o conteúdo
   exato e a evidência a quem usar `code-review`. Pode ser outra sessão ou
   um subagente nativo. Identifique a autorrevisão como tal. Um parecer
   favorável só se aplica ao conteúdo examinado.

## Iniciar o servidor MCP de um workspace individual

Para usar o runtime pelo host, instale o extra `mcp`. Exemplo de comando
que o cliente pode iniciar no ambiente de execução do agente.

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME mcp
```

Na configuração do host, use caminhos absolutos e argumentos separados.
Reserve stdout para o protocolo stdio. Não adicione wrappers que imprimam
banners em stdout.

Em **IntelliJ**, **Copilot CLI**, **Claude Code** e **Codex**, a projeção
individual conserva o caminho absoluto do TOML usado e a raiz do runtime
quando selecionada por argumento ou variável de ambiente. Por exemplo,
com `AAG_CONFIG_FILE` e `AAG_RUNTIME_DIR` no PowerShell, a entrada MCP inclui
`--config` e `--runtime-dir`. Assim a IDE pode recuperar os mesmos planos sem
herdar essas variáveis do terminal. Opções explícitas prevalecem. O conteúdo
do TOML permanece fora do bundle. Mantenha os caminhos locais privados.

Quando a raiz vem do TOML, basta o caminho da configuração. Os caminhos
relativos continuam sendo resolvidos a partir dela. Os diretórios padrão
da plataforma permanecem implícitos. Confira se o processo do host usa o
mesmo perfil e se há variáveis `AAG_*` que possam mudar uma opção omitida.
Repita a seleção original em `host verify`, `host diff` e `doctor --host TARGET
--bundle DIR`. Após mudar a configuração, prepare e verifique outro bundle
e reinicie o servidor MCP.

No **Copilot do VS Code**, revise a entrada `aag` de `.mcp.json` antes de
integrá-la na raiz do workspace. Defina `AAG_WORKSPACE` no ambiente que
inicia o Copilot. A projeção individual portátil usa referências a
`AAG_RUNTIME_DIR` e `AAG_CONFIG_FILE` quando os respectivos argumentos
são necessários. Defina cada variável referenciada com o caminho absoluto
efetivo nessa sessão. A verificação do bundle valida as referências, mas
a expansão e os valores dependem do cliente. Confira o workspace e os
planos visíveis antes de autorizar qualquer efeito. No **Copilot do IntelliJ**,
use o editor **Add MCP Tools** para integrar o trecho `jetbrains-mcp.json`.

Para colaboração, use `plan_register`, `plan_status` e `plan_record`.
As ferramentas de operação são `prepare`, `run_status`, `execute` e
`reconcile`. As de tarefa são `task_prepare`, `task_status`, `task_execute` e
`task_reconcile`. Aprovação de operação ou tarefa e resolução por relato do
operador permanecem na CLI.
Compartilhar shell irrestrito e o mesmo usuário com o agente pode contornar
essa separação; configure o host conforme sua necessidade de isolamento.

## Evidência de suporte

Uma normalização de eventos testada com fixtures sustenta o contrato dessas
fixtures. Uma sessão real de host exige teste próprio da versão, superfície
e controles envolvidos. Registre essas dimensões quando acrescentar uma
integração; não substitua uma capacidade ausente por um mock no relatório de
homologação.

Para exercitar a tarefa `bounded-change`, siga o
[roteiro Codex/Copilot JetBrains](bounded-change-host-pilot.md). Use a sessão
principal em modo de agente com MCP habilitado. O perfil `aag-reviewer`
fornecido pelo bundle é somente de revisão e não deve ser usado como executor.

### Preservar a prova de uma sessão do VS Code

O histórico do Copilot pode desaparecer quando a sessão é excluída. Antes de
fechar a pasta ou reverter a instalação, faça a coleta ao fim de cada chat.

1. Vincule o início da sessão à raiz exata do laboratório, ao identificador
   do chat e à solicitação do ensaio. Não selecione por ordem ou data do arquivo.
2. Confira a resposta final, os resultados das ferramentas e a conclusão de
   cada delegação pelo identificador da chamada. Mantenha as tentativas
   interrompidas separadas das aprovadas.
3. Quando permitido, guarde uma cópia privada protegida fora do checkout.
   Registre tamanho, SHA-256 e número de eventos. Releia a cópia e compare
   os resultados antes da reversão. O cliente pode acrescentar eventos
   de encerramento depois da captura.
4. Repita a conferência após a reversão e ao montar o pacote, sem depender
   do histórico ativo. Compartilhe apenas os resultados sanitizados. Se uma
   cópia faltar, estiver truncada ou divergir, registre a lacuna e repita
   apenas os casos sem prova suficiente.

## Projetar um único especialista

O bundle legado ainda gera `aag-reviewer`. Confira se o destino já existe
antes de usar [modules enable](modules.md#usar-um-especialista). A instalação
gerenciada recusa substituir arquivos alheios. A projeção nativa contém
referência e digest. A orientação completa é consultada sob demanda.
Use `--portable` para retirar os ponteiros instalados.
