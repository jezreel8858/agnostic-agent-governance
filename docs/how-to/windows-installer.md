# Instalar o AAG no Windows x64

**Em desenvolvimento.** A versão 0.2.0 foi publicada sem este EXE.
Na 0.4.0, a [distribuição `standard`](releases.md) exclui o instalador.
Para instalação offline com Python aprovado, use o
[kit Windows x64](installation.md#b-instalar-o-kit-corporativo-offline).
Somente o perfil separado `windows-signed` pode incluir o EXE oficial assinado.
Os arquivos de teste do Actions são de desenvolvimento, sem assinatura de
produção. Use-os somente em equipamento de ensaio autorizado. Quando houver
uma release com instalador, a origem oficial será a seção
[Releases do AAG](https://github.com/jezreel8858/agnostic-agent-governance/releases).

## Primeira instalação pela interface gráfica

1. Peça à TI um Windows x64 com .NET Framework 4.8, pasta local gravável e
   permissão para executar o artefato e usar a pasta temporária. O produto
   inclui Python, CLI, servidor MCP e as skills do pack. A instalação não
   exige terminal, Python prévio, gerenciador de pacotes, Git ou acesso à
   internet depois de obter o arquivo completo. Git pode ser necessário
   posteriormente para trabalhar com o projeto.
2. Para um EXE **oficial**, confira a versão, o SHA-256 do arquivo na lista
   verificada da release e o publicador aprovado em Propriedades → Assinaturas
   Digitais. Se faltar uma assinatura esperada ou a política bloquear o arquivo,
   pare e contate a TI. Não altere SmartScreen, Defender, certificados ou políticas.
3. Abra `aag-<versão>-windows-x64-setup.exe`, leia as condições e selecione uma
   pasta pessoal vazia. A sugestão é `%LOCALAPPDATA%\Programs\AAG`. É possível
   escolher `D:\aag` se for local, exclusivo e gravável. Evite pastas sincronizadas,
   links, checkouts, ambientes Python e diretórios de outros gerenciadores.
4. Escolha instalação normal e confira os componentes. Marque somente as IDEs
   e clientes desejados. Para o piloto, use GitHub Copilot no IntelliJ IDEA ou
   no VS Code. Também há Copilot CLI, Codex e Claude Code. Os indícios locais
   ajudam a escolher. Não comprovam presença de plugin ou funcionamento da IDE.
   As opções começam desmarcadas. Sem seleção, as skills estarão no pack e
   você poderá executar o assistente novamente para projetá-las no perfil.
5. Confira o resumo, incluindo caminhos e conflitos preservados. Se os destinos
   pessoais estiverem incorretos, volte e desmarque a integração. O assistente
   não instala extensões, não muda o PATH e não registra um servidor sem projeto.
   Em caso de falha, leia a orientação antes de repetir.
6. Confira na conclusão as skills pessoais por cliente. Se houver conflito,
   revise os arquivos preservados na prévia. O perfil ainda está sem verificação.
   A configuração de instruções e do servidor ocorre na janela escolhida.
   Em JetBrains, [confira o destino Global](../reference/host-compatibility.md#github-copilot-em-jetbrains)
   antes de autorizar a gravação. Não é necessário copiar instruções.
7. Depois da validação, abra novamente a IDE na janela do projeto. **Abra sua
   IDE e solicite ao agente que utilize a skill initialize-aag.** A forma
   `/initialize-aag` depende de o cliente oferecer essa skill como comando.
   Se não aparecer, abra `SKILL.md` de `initialize-aag` no destino mostrado e
   siga o [guia de inicialização](initialize-aag.md). Confirme o caminho
   absoluto de `bin\aag.exe`, o perfil e os projetos antes da aplicação.
   O vínculo MCP, o inventário e a admissão são decisões desta etapa.

## Obter uma compilação de teste

Entre no GitHub com acesso ao repositório. Em **Actions → Foundation quality**,
abra a execução do commit do PR. Confira o job **Windows x64 standalone
(unsigned development)**. Em **Artifacts**, baixe
`aag-windows-x64-unsigned-development-<run_id>-<run_attempt>` e extraia o ZIP.
O EXE e `checks.json` devem estar juntos. Compare `commit` com o SHA da execução
e `installer_sha256` com o hash do EXE. Em um PR o GitHub pode testar um commit
de integração. A identidade usada é a do checkout do job. Um checksum de
teste não substitui a autorização do equipamento. O GitHub aplica prazo de
retenção aos [artefatos de workflow](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/download-workflow-artifacts).

## Manutenção, convivência e recuperação

- **Reexecução e atualização.** Feche os servidores AAG e selecione a pasta
  registrada em Aplicativos instalados. O mesmo manifesto íntegro reutiliza a
  versão. Uma candidata diferente recebe seu próprio diretório em `versions`.
  Selecione novamente os perfis que deseja atualizar. Skills personalizadas
  ficam pendentes. Use sempre `bin\aag.exe` nos vínculos MCP.
- **Reparo.** Use uma cópia verificada do instalador. A opção de reparo prepara
  uma nova cópia e conserva a anterior. Se o launcher estiver modificado,
  preserve-o fora da instalação após revisão e repita. Um registro interrompido
  pode exigir uma execução para recuperação e outra para instalação. Não
  apague locks ou seletores. Se o TOML estiver ausente, restaure seu backup.
- **Reversão.** Selecione a opção de reverter com os servidores fechados.
  O instalador verifica manifesto, contrato, dados e diagnóstico antes da
  troca. Só a seleção anterior compatível é oferecida. Uma versão com estado
  incompatível, banco em WAL ou journal pendente requer recuperação assistida.
  Não há restauração automática de banco nem conversão destrutiva.
  A prévia simula a restauração dos recibos em ordem inversa. Arquivos
  gerenciados compartilhados podem voltar aos bytes anteriores quando
  identidade, proprietário e hashes conferem. Em `rollback_incomplete`,
  preserve suas edições separadamente, confira o arquivo original e os
  backups e repita **Reverter**. Recriar um arquivo com conteúdo idêntico
  pode mudar a identidade. Se a reversão já começou, o launcher aguarda a
  conclusão. **Reparar** também permite retomar essa operação.
- **uv, pipx, venv e kit.** O assistente mostra indícios em caminhos conhecidos,
  variáveis e PATH, sem executar programas encontrados. Uma instalação portátil
  fora dessas localizações pode não ser detectada. Prefira manter pastas e dados
  separados. O Windows registra uma instalação standalone por usuário.
  Para migrar, pare os servidores antigos, faça backup e escolha o TOML de
  origem com `runtime_dir` explícito. Use caminhos absolutos nos projetos.
  A cópia a frio preserva os bytes do estado compatível e adapta o destino
  do runtime. Não transfere o controle de arquivos pessoais de onboarding,
  locks, cache nem diretórios de trabalho. Revise referências externas,
  caminhos relativos e autorizações com o operador. Não use os dois ambientes
  para trabalhar em paralelo sobre o mesmo projeto. Troque cada vínculo na
  janela com a prévia autorizada. O gerenciador anterior continua instalado.
  Em `migration_identity_bound`, mantenha a instalação anterior para retomar
  a demanda. Mudar o caminho do TOML altera o espaço de coordenação e copiar
  o SQLite muda a identidade física da evidência. Basta uma janela gravada,
  demanda, sessão, vínculo, worktree, reserva ou histórico operacional de
  projeto para impedir essa cópia. A verificação aceita bancos compatíveis
  vazios e dados locais sem esses vínculos. Para começar em paralelo, use
  uma instalação nova sem migração, com runtime e servidores separados.
  Uma readmissão não recupera automaticamente o trabalho antigo.
- **Remoção.** Revise primeiro as execuções de onboarding do projeto e use o
  rollback da janela para retirar instruções e entradas MCP quando desejado.
  Em Configurações → Aplicativos → Aplicativos instalados procure Agnostic
  Agent Governance e escolha Desinstalar. O desinstalador executa uma cópia
  temporária validada. Ele preserva edições, arquivos estranhos, dados, TOML,
  worktrees, backups e perfis compartilhados. Consulte `uninstall-*.txt`.
  Se houver interrupção, feche os processos AAG, corrija a permissão ou o
  bloqueio e repita a remoção. O diário `state/removing.json` identifica as
  versões retiradas. O launcher é retirado por último. Se a versão ativa
  estiver incompleta ou o launcher ausente, use **Reparar** no instalador
  verificado, escolha os hosts desejados e desinstale novamente. Uma versão
  removida externamente requer reconciliação com os arquivos originais.
  Preserve recibos e locks. A remoção não revoga aprovações.
- **Restrição corporativa.** O Windows ou o Inno podem falhar antes da abertura
  do assistente se TEMP ou TMP não permitirem extração ou execução. Registre
  código, versão e etapa, sem dados do projeto. Peça um ambiente permitido ou
  use as [alternativas de instalação](installation.md) aprovadas. O serviço
  privado precisa ler o perfil e gravar no destino. Não execute como outra conta.

## Implantação silenciosa administrada

A TI deve validar previamente origem, licença, assinatura aplicável, destinos
e aceite. Execute na conta do usuário. Exemplo de linha de comando para um
EXE já validado, com o nome substituído pela versão entregue.

```text
aag-<versão>-windows-x64-setup.exe /VERYSILENT /SUPPRESSMSGBOXES /SP- /NORESTART /DIR="D:\aag" /TASKS="jetbrains,vscode" /LOG="D:\Logs\aag.log"
```

Outras tarefas possíveis são `codex`, `claude` e `copilotcli`. A ausência de
tarefas mantém o pack local. Use `/AAGMODE=repair`, `/AAGMODE=rollback` ou
`/AAGMODE=migrate /AAGCONFIG="D:\Origem\config.toml"` somente quando autorizado.
Aguarde o processo terminar. Qualquer saída diferente de zero requer revisão.
O desinstalador registrado aceita as mesmas opções silenciosas do Inno, sem
tarefas e sem `/DIR`. Proteja logs locais, que podem conter nomes e caminhos.
Não há MSI, serviço, atualização em segundo plano ou uso de credenciais de release.

## Provas e homologação em VM corporativa

O launcher preserva `-I -B -X utf8` e o Job Object de toda a sessão.
Cada Git local recebe um job filho. O runtime cria o processo suspenso,
atribui o job e só então libera a execução. Uma política que proíba a
atribuição interrompe a tentativa com `git_unavailable`. Não há escape do
job da IDE nem encerramento por nome. A leitura e a espera compartilham o
prazo de 30 segundos. `git_timeout` indica expiração e `git_output_limit`
indica mais de 1 MiB no stdout. A limpeza pode consumir tempo adicional.
O prazo não interrompe uma chamada nativa de criação ainda em curso.
Em leituras MCP, o cancelamento do pedido ou o fechamento normal do stdio
sinaliza os workers de Git. O cliente pode receber a confirmação antes da
liberação dos arquivos. Consulte as [provas e os limites do cancelamento](../../benchmarks/README.md#cancelamento-de-leituras-na-revisão-do-pr-31).

A prova do launcher compila um Git descartável no ambiente de build.
O pai termina e o descendente mantém stdout e um arquivo exclusivo abertos.
O ensaio verifica diagnóstico e liberação do arquivo com o prazo de produção.
Não requer compilador, PowerShell ou bytecode na máquina do consumidor.
Para medir a instalação em ambiente de teste, use a
[comparação de partida](../../benchmarks/README.md) antes e depois da troca,
em diretório gravável. Registre bloqueios do endpoint e restrições de jobs
separadamente. Em regressão, siga a manutenção e recuperação acima.

O [job de CI](../../.github/workflows/ci.yml) compila o wheel e executa a
[ação Windows](../../.github/actions/windows-installer/action.yml).
Antes de obter os compiladores, o [construtor](../../scripts/build_windows_installer.py)
confere no wheel a orientação standalone de `initialize-aag` e a referência
`references/installation.md`. O [ensaio](../../scripts/windows_installer_check.py)
repete a conferência no perfil instalado fora do checkout. Se a recuperação
também falhar, o erro da verificação original permanece no relatório de
falha, com a etapa de limpeza e o código de saída quando disponível.
Confira também a [verificação do runtime](../../scripts/windows_runtime_check.py).

| Casos | Prova e limites |
|---|---|
| W01–W10 | PATH de sistema reduzido, perfil descartável, diretório Unicode e espaços, recusa de escrita, registro HKCU, indício uv, segunda execução. W04 exige outra unidade física disponível. O runner pode ter Python e conectividade. |
| W11–W20 | Identidade e caminhos privados, módulos nativos, recursos, checks, SQLite, CLI, setup, doctor, self-test e cliente MCP real via stdio. |
| W21–W28 | Projeção pessoal do pack e referências, arquivo de terceiro e MCP preservados, sem cadastrar projeto. A descoberta efetiva pela IDE depende de piloto. |
| W29–W40 | Cópia de ensaio com conteúdo sintético distinto em SKILL.md e referência, recusa de divergência, diário interrompido, reversão por hashes, estado incompatível, bloqueio pelo launcher, junction e retomada da remoção após falha de escrita. Os [testes focais](../../tests/integration/test_windows_standalone.py) cobrem também perfis compartilhados e bancos reais. |

Em uma VM limpa, sem Python, uv, pipx e Git, com conta padrão, desconecte a
rede após obter o EXE aprovado. Confirme ausência de UAC e de downloads,
instale em outra unidade com espaços e acentos, verifique permissões,
telas e relatório e repita a instalação. Refaça em imagem com uv e projeto
fictício, mantendo a origem protegida. Confira as cinco skills, um perfil
não selecionado intacto e a abertura de uma janela real. Valide o MCP e
a seleção da janela após reiniciar a IDE. Exercite atualização entre duas
versões aprovadas, bloqueio por servidor em uso, reversão e remoção com
um arquivo editado. Registre o [roteiro do piloto](onboarding-pilot.md).

O relatório mede bytes do EXE e da versão, tempos de instalação, segunda
execução, troca de candidata, CLI e inicialização MCP, além do número de
componentes. Compare medições na mesma imagem e com a mesma política de
antivírus. O tamanho da versão não inclui backups, temporários ou versões
anteriores. Mantenha espaço também para extração, reparo e desinstalação.
Consulte [runtime e licenças](../reference/windows-runtime.md),
[ADR 0016](../architecture/decisions/0016-windows-installer.md)
e [política de release](releases.md).
