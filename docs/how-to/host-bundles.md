# Preparar uma integração de host

As projeções conectam instruções do host às fontes canônicas do AAG. Elas
não comprovam execução nativa, interceptação de ferramentas ou permissão
preventiva na IDE.

## Gerar um bundle revisável

Instale o AAG conforme o [guia de instalação](installation.md). Para usar
apenas instruções e skills, basta gerar e revisar o bundle. Não é necessário
inicializar um projeto AAG, instalar um servidor ou escolher um perfil.
Em um workspace existente, escolha uma pasta de saída separada.

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME render --host codex --output BUNDLE
```

Substitua `WORKSPACE`, `RUNTIME` e `BUNDLE` por paths reais. O destino do bundle
é uma área de preparação explícita, distinta da raiz do workspace.
Os hosts reconhecidos são `codex`, `claude`, `copilot-cli`, `copilot-jetbrains`
e `copilot-vscode`. `--host-version` registra a versão informada pelo operador.

Leia `BUNDLE.md`, `compatibility.json` e o manifesto de digests gerados.
Inspecione conflitos antes de instalar os arquivos no host. O gerador não
sobrescreve conteúdo preexistente divergente e não ativa hooks nativos
automaticamente.

O projeto consumidor conserva suas próprias instruções e permissões. Revise
as referências e a configuração MCP junto delas, seguindo a
[matriz de compatibilidade](../reference/host-compatibility.md).

## Usar um servidor para vários projetos no Windows

Instale o extra `mcp` uma vez no ambiente local e faça o
[cadastro do ecossistema](../reference/configuration.md) no TOML do operador.
Gere o bundle da IDE escolhida fora dos workspaces. Para comparar as duas
projeções, use diretórios separados.

```powershell
$aag = 'D:\tools\aag-venv\Scripts\aag.exe'
$selecao = @('--config', 'D:\aag\config.toml', '--ecosystem', 'seguros')
& $aag @selecao projects
& $aag @selecao render --host copilot-jetbrains --output D:\aag\bundles\idea
& $aag @selecao render --host copilot-vscode --output D:\aag\bundles\vscode
```

1. Confira os aliases e o estado dos projetos. Revise `args` e o executável
   no bundle. Se a IDE não encontrar `aag` no PATH, use o caminho absoluto
   do ambiente, por exemplo `D:/tools/aag-venv/Scripts/aag.exe` em `command`.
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
   Compare `ecosystem_projects()` com a saída da CLI. Use a `project_ref`
   correspondente em cada chamada local. Na retomada, envie o conteúdo do
   plano comum a `ecosystem_plan_status` e confira o plano local exato.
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
   mesmo runtime. Use `implementation` para retomar a tarefa pertinente.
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

Na configuração do host, use paths absolutos e argumentos separados.
O transporte é stdio: stdout transporta mensagens do protocolo, não texto
de interface. Não adicione wrappers que imprimam banners em stdout.

No **Copilot do VS Code**, revise a entrada `aag` de `.mcp.json` antes de
integrá-la na raiz do workspace. Defina `AAG_WORKSPACE` no ambiente que
inicia o Copilot. Se informou `--runtime-dir` ou `--config` ao gerar o
bundle, defina também `AAG_RUNTIME_DIR` ou `AAG_CONFIG_FILE`, conforme as
referências presentes nos argumentos. Confira a expansão e o workspace
efetivo antes de autorizar qualquer efeito. No **Copilot do IntelliJ**,
use o editor **Add MCP Tools** para integrar o trecho `jetbrains-mcp.json`.
Evite publicar configurações com caminhos locais.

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
