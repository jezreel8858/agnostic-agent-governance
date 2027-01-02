# Inicializar, atualizar e reparar o AAG

O fluxo descrito usa o **AAG 0.5.0**. Confirme a disponibilidade da versão
e dos ZIPs no canal aprovado. Quem ainda usa a versão 0.2.0
pode seguir a [instalação manual](installation.md).
Use a mesma distribuição aprovada para o agente e o runtime. O pack
`software-engineering` tem versão própria (1.9.0). Seus cinco diretórios
de skills incluem `initialize-aag`. A skill opcional `homologate-aag`
é distribuída com o [Lab](lab.md), fora desses ZIPs.

## Primeira vez

No Windows, se a organização disponibilizou o [instalador autossuficiente](windows-installer.md)
e você selecionou o seu cliente, comece pelo passo 2. Se o assistente
indicou uma colisão, confira a pasta preservada antes de usar a skill.
O instalador prepara as skills pessoais. O vínculo com o servidor MCP e a
admissão dos projetos aguardam a seleção da janela e a sua autorização.

1. Obtenha `aag-initialize-skill-0.5.0.zip` do canal aprovado, inclusive
   do espelho interno. Compare o SHA-256 do arquivo com a referência independente
   antes de extrair. Preserve a pasta `initialize-aag` com `SKILL.md` e
   `references/`. Se o cliente oferece instalação nativa compatível, selecione
   essa pasta. Caso contrário, copie-a para o diretório de skills pessoais
   efetivamente lido pelo host. Evite duplicatas. O ZIP completo
   `aag-skills-0.5.0.zip` conserva os nomes canônicos para distribuição
   interna e projetos. O onboarding gera os nomes pessoais a partir do pack.
2. Abra a raiz principal. Solicite `/skill:initialize-aag` quando o cliente oferecer
   esse atalho ou escreva “Utilize a skill initialize-aag para configurar o
   AAG neste ambiente”. O agente deve conferir o host e a superfície, o shell
   disponível, o executável de confiança e as permissões. Sem descoberta
   nativa, peça a leitura do SKILL.md verificado no caminho escolhido.
3. Confira em conjunto os aliases, caminhos, acréscimos, remoções, arquivos
   afetados e capacidades. Autorize somente as mudanças desejadas. Decida
   separadamente a admissão dos projetos. O agente reaproveita os digests
   e as referências validadas. Uma prévia isolada não concede permissão.
4. Acompanhe o relatório. Se aparecer `assisted`, revise só o trecho indicado
   no editor oficial. Reinicie o servidor ou o cliente quando indicado.
   Faça o [teste em chat novo](onboarding-pilot.md).

O percurso normal pode dispensar comandos manuais se o agente já tiver
terminal, permissão e pré-requisitos. Aprovar instalação, ampliar a seleção,
escolher entre raízes ambíguas ou habilitar recursos do cliente continua
sendo decisão do usuário. Um agente com shell da mesma conta pode invocar a
CLI. A separação de decisões não autentica a pessoa.

### Escolher a instalação, a janela e o alcance

Antes de executar qualquer comando, confira o shell ativo, os perfis de
terminal e a política informada. Prefira o perfil ativo permitido. Se faltar
evidência, pergunte uma vez e conserve a resposta. Com PowerShell proibido,
não o inicie nem para sondagem. Não contorne bloqueios. Se o terminal for
indisponível, entregue ao operador apenas o próximo passo permitido e
registre as verificações pendentes.

Use as [fontes locais de instalação](../../src/aag/packs/software-engineering/skills/initialize-aag/references/installation.md),
inclusive o registro por usuário do standalone. Compare o executável absoluto,
`distribution`, o launcher do terminal e a entrada do servidor. Resolva
ambiguidades entre uv e standalone com o operador. Mantenha o PATH global.
Para uma build de teste, confira a [origem, o commit e o SHA-256 do instalador](windows-installer.md).
Registre a procedência como não verificada quando faltar evidência.

Repita a seleção de `--executable` em `inspect`, `plan`, `apply` e `verify`.
No Windows, confira o [destino do launcher](installation.md#configurar-a-ide-e-os-projetos)
na proposta MCP. Se o executável mudar, revise uma nova prévia antes de autorizar.

Consulte `onboard windows` antes de sugerir uma janela nova. Se houver mais
de uma correspondência, escolha pelo objetivo e pelos projetos. Nomear a
janela preserva o perfil que identifica a entrada do host. Alterar o perfil
é outra escolha. Exiba ambos na prévia.

Agrupe os módulos da mesma raiz e diferencie nomes repetidos por caminho.
Com uma âncora e dez adicionais elegíveis, ofereça primeiro **Todos os 10
adicionais · 11 projetos no total**, sem pré-seleção. Ofereça também escolher
individualmente ou conservar só a âncora. Um gesto pode selecionar todos.
Deixe revisar a lista e desmarcar exceções. Se o formulário for limitado,
aceite por texto “todos menos 3 e 7” sobre a mesma lista numerada e mostre
os nove projetos resultantes. Confirme a inspeção da seleção nessa escolha.
Indique a página ou subconjunto em listas parciais. A decisão vale somente
para os itens exibidos. Preserve exclusões e inventários restritos.

Com cobertura desconhecida, recomende revisar os nomes exatos e explique
por quê. Não recomende confirmar confiança, admitir ou ampliar acesso.
Se a seleção mudar ou a prévia for recusada, descarte os consentimentos
dependentes e os digests. Recalcule o plano antes de pedir decisões.

## Usar a janela no dia a dia

Depois da primeira configuração, peça diretamente “Analise a integração
entre A e D”. Em um chat novo, o agente usa o servidor vinculado à janela e
consulta `workspace_inventory(observe="auto")` se precisar de contexto.
Cada projeto selecionado tem seu próprio contexto. Enquanto a seleção for
válida e não houver indício de mudança, o agente pode reutilizá-la.
Você pode trabalhar sem informar a janela, opções de atualização ou digests.

| Pedido | O que conferir |
|---|---|
| “Quais projetos estão abertos e quais posso consultar?” | O agente informa a fonte e sua cobertura. Ele separa os projetos disponíveis, suspensos, candidatos e ausentes da resposta. Se a fonte for apenas o registro, não há evidência da IDE. |
| “Anexei C em A. Analise esse módulo.” | O agente verifica a raiz Git de A e, quando necessário, solicita detalhes dos módulos. C permanece no contexto de A se pertencer ao mesmo checkout. |
| “Adicione o projeto E que abri.” | O agente observa novamente, identifica o candidato quando a fonte permite e apresenta a prévia local. Revise as mudanças e decida sobre a admissão. Uma lista explícita exige revisão da seleção. |
| “Configure outra janela no VS Code.” | Confirme o ambiente caso haja dúvida. Reutilize um perfil já comprovado ou autorize uma configuração distinta. Preserve o servidor do IntelliJ. |

A [referência de reconciliação](../../src/aag/packs/software-engineering/skills/initialize-aag/references/reconciliation.md)
orienta o agente. Ele pode retomar o pedido original após conferir os
contextos atualizados. O [guia da janela](workspace-discovery.md) explica as
fontes, as prévias e os casos em que será preciso selecionar um alvo.
Uma mudança de pastas, por si só, dispensa reinstalação, `doctor` e `self-test`.

### Reaplicar uma seleção com várias raízes

Em `onboard plan`, repita `--root` para as pastas da seleção completa.
A âncora continua sendo a de `--workspace` ou `--anchor`. Cada `--alias`
acompanha o caminho indicado. Se a única diferença for a ordem, a aplicação
retorna `unchanged`, sem novo recibo ou gravação. Isso vale também para um
inventário privado íntegro gravado na ordem antiga.

Se A e D têm repositórios próprios e B e C são pastas do Git de A, incluir
B, incluir C e depois retirar B atualiza os módulos de A. Os dois projetos
conservam os contextos e a geração. Confira `inventory_update` e os caminhos
na prévia. Use o novo `plan_digest` e `--authorize` para aplicar a atualização,
inclusive ao voltar a um arquivo privado que já existe. Nesse caso a lista
de arquivos a gravar pode estar vazia. Com `admission_required=false`,
omita `--admit`.

Incluir, retirar ou readmitir um projeto independente, mudar de fonte ou
selecionar outro inventário externo exige revisar a composição e autorizar
`--admit` separadamente. Após a mudança, obtenha os novos contextos. Se D
apenas reapareceu na IDE, siga o [procedimento de readmissão](workspace-discovery.md#admitir-uma-pasta-descoberta-pelo-mcp).

## Instalação pessoal e corporativa

Selecione um único destino. Copilot usa preferencialmente
`~/.copilot/skills`, Codex usa `~/.agents/skills` e Claude Code usa as skills
do perfil Claude. Confira os [detalhes por host](host-bundles.md), inclusive
diretórios substituídos. Se necessário, informe `--skills-dir` e habilite o
caminho exato no cliente. A inicialização instala todas as skills do
manifesto e suas referências. As de trabalho recebem prefixo `aag-` no modo
pessoal. A skill de inicialização mantém o nome original.

No Windows com o instalador autossuficiente use `bin\aag.exe` do diretório
aprovado, mesmo quando o terminal encontrar outra instalação. A skill pode
consultar a localização da instalação por usuário. Confira no relatório de
`distribution` o campo `installation.manager` com valor `standalone`, o
`executable` estável e o `interpreter` privado. Mantenha esse executável no
MCP e use o mesmo diretório em `--home`. Não é necessário instalar Python,
pip ou uv. Para reparar o runtime, abra o instalador aprovado. Prepare apenas
os hosts que serão usados. As três superfícies Copilot costumam compartilhar
uma pasta pessoal. Uma instalação em outro perfil ou gerenciador conserva seu
próprio inventário e pode exigir conciliação manual.

Nos canais que exigem Python, escolha um Python 3.12 ou 3.13 aprovado, uma
pasta temporária gravável e um runtime privado fora de todos os checkouts.
A skill consulta o executável absoluto, inclusive em instalações uv, pipx,
venv ou kit. Na falta de uma instalação compatível, siga o [procedimento
online ou offline](installation.md). O kit offline com MCP requer o ZIP
correto para ABI e arquitetura, com checksum validado antes do uso. Não é
preciso instalar GitHub CLI, editar o PATH global ou elevar privilégios.
Git é necessário para comprovar repositórios adicionais. Executáveis,
índices, extra MCP e atualizações precisam de autorização. Nunca instale
Python ou Git por conta própria.

## Instalação no projeto

Escolha explicitamente `--scope project`. Confirme no diff o destino do host,
os IDs canônicos sem prefixo e a seção gerenciada de instruções. O MCP e os
parâmetros privados permanecem fora do checkout. O cadastro governado da
janela pode criar `.aag/workspace.yaml` e `.aag/project.yaml` mesmo com skills
pessoais. A prévia lista esses arquivos. A configuração pessoal, sozinha,
não inclui nem autoriza outros projetos.

Skills externas exigem `--skill ID@DIGEST` no projeto e aprovação válida para
a versão exata. A seleção registrada é conferida novamente. Sementes e
propostas não aprovadas ficam fora. Após revogação, faça [auditoria e retirada
das cópias](skill-imports.md) antes de selecionar outra versão.

## Alternativa manual e diagnóstico

Exemplos de leitura em uma instalação standalone sintética. Em CMD, use

~~~bat
"D:\Ferramentas AAG\bin\aag.exe" onboard inspect --help
"D:\Ferramentas AAG\bin\aag.exe" --workspace "D:\Fontes\API café" onboard inspect --host copilot-jetbrains --home "D:\Ferramentas AAG" --mcp-file "D:\Perfil\mcp.json"
~~~

No Git Bash, use caminhos Windows absolutos com barras normais.

~~~bash
'D:/Ferramentas AAG/bin/aag.exe' --workspace 'D:/Fontes/API café' onboard inspect --host copilot-jetbrains --home 'D:/Ferramentas AAG' --mcp-file 'D:/Perfil/mcp.json'
~~~

Se houver erro de sintaxe, consulte a ajuda específica e corrija uma vez
a chamada de leitura. Uma rejeição de argumento ou versão numérica isolada
não justifica trocar a instalação. Reconcilie todo efeito incerto.

Exemplo PowerShell apenas para ambientes onde é permitido. As variáveis e
caminhos abaixo são sintéticos. Substitua pelo executável aprovado do AAG
e pelo arquivo informado pelo editor MCP do Copilot.
Para a instalação gráfica, use o executável em `bin\aag.exe` e seu próprio
diretório de instalação em `--home`.

~~~powershell
$aag = 'D:\Ferramentas AAG\entry\Scripts\aag.exe'
$base = @('--workspace','D:\Fontes\api','onboard')
$perfil = @('--host','copilot-jetbrains','--home','D:\Dados AAG',
            '--mcp-file','D:\Perfil\mcp.json','--window','equipe')
$selecao = @('--root','D:\Fontes\api','--root','D:\Fontes\web')
& $aag @base inspect @perfil @selecao
$plano = & $aag @base plan @perfil @selecao | ConvertFrom-Json
$plano | ConvertTo-Json -Depth 12
~~~

Após conferir a saída sem conflitos e obter as duas decisões, o agente
pode invocar a linha seguinte. Omita `--admit` em reparos sem admissão.

~~~powershell
$resultado = & $aag @base apply @perfil @selecao --plan-digest $plano.plan_digest --authorize --admit | ConvertFrom-Json
$resultado
& $aag @base verify @perfil @selecao --probe
& $aag @base inspect @perfil @selecao
~~~

Em Bash, Git Bash, CMD ou PowerShell 7, use a mesma CLI com argumentos
separados. No Git Bash confira a conversão para o caminho absoluto nativo.
Em modo ecossistema selecione `--ecosystem ID` em vez de `--workspace` e passe
`--anchor ABS`. Veja [opções completas](../reference/cli.md).

Na janela de um ecossistema, use o mesmo `project_ref` e o contexto de
`workspace_inventory(observe="auto")`. Só ficam acessíveis os projetos registrados,
admitidos e disponíveis nessa janela. `ecosystem_projects` e `project_resolve`
devolvem as referências da janela. Um plano agregado pode usar a referência
qualificada original, sujeita à mesma validação. A presença de um projeto
externo ou suspenso recusa a consulta inteira. Um servidor iniciado sem
`--window` continua com o contrato do registro global.

O agente pode reutilizar o inventário registrado, informar `--inventory`
com JSON ou .code-workspace, ou consultar `--source jetbrains` com endpoint
do operador. Limite a inspeção a caminhos conhecidos por `--allow` ou TOML.
Não use a pasta pai para inferir autorizações. Uma fonte parcial, inclusive
`--source roots`, serve para revisão. Se faltarem caminhos, peça a seleção
direta das raízes, confirme aliases com `--alias nome=ABS` e repita `--root`
para o conjunto completo, incluindo a âncora. Isso cria um inventário privado
sem edição de JSON. Uma prévia com `needs_admission` ou `would_initialize`
pode prosseguir após as decisões. Resolva `pending` ou divergências primeiro.

### Conferir a entrada do servidor

No VS Code, [confirme a superfície](host-bundles.md) antes de selecionar
o arquivo. Repita `--mcp-surface copilot-global` ou `--mcp-surface vscode-local`
conforme o editor. Use o destino pessoal aberto pelo editor oficial e
repita `--mcp-file` nas ações. Compare o [resultado local](../reference/contracts.md#onboarding-v1)
em `mcp_check`. Nunca cole no chat a configuração compartilhada, cópias ou
logs completos. Revise apenas a projeção AAG. `mcp_editor_required` solicita
uma ação no editor. A conexão é testada separadamente. Se o destino antes
informado faltar, a inspeção conserva o vínculo do perfil e registra a
lacuna. Reponha o argumento e compare a seleção, o escopo, o perfil, a
janela e os destinos antes de considerar uma nova aplicação.

Perfis antigos podem guardar somente hashes. Um arquivo preexistente
já correto pode nunca ter sido gravado pelo AAG. Sem destino MCP observado,
o AAG conserva referências que os registros locais não permitem classificar.
Isso pode reter uma referência obsoleta até uma prévia com destino explícito.
Essa proteção impede remoções indevidas em perfis compartilhados e não
atribui propriedade, autoriza edições ou exige migração.

## Escolher o trabalho e comparar catálogos

Use a mesma seleção de janela, host, escopo e intenção em `inspect`,
`plan`, `apply` e `verify`. Estes exemplos só preparam ou conferem.

```console
aag onboard plan --host codex --intent query
aag onboard plan --host codex --intent parallel --check focused
aag onboard verify --host codex --intent query --probe --client-version "cliente 1" --client-tools workspace_inventory,workspace_roots,work_context
```

Em configuração nova, `query` solicita o grupo mínimo de descoberta
`parallel`. Ele inclui `work_context` e não equivale a uma permissão
de somente leitura. A intenção `parallel` acrescenta `collaboration`
e `tasks`. O ecossistema requer também seu próprio grupo. Nenhuma
intenção revoga grupos de uma configuração já existente. Confira
`current_capabilities`, `capabilities`, `changes` e `conflicts` antes de
decidir. Sem intenção explícita vale o fluxo anterior.

Para o trabalho paralelo, confira o diretório de worktrees, o grupo
de tarefas e `focal_check` no manifesto da âncora. O nome identifica
uma entrada de `checks`, sem instalar dependências ou executar comandos.
Se o check estiver ausente, configure-o no projeto, depois gere nova
prévia. A seleção de módulos, a autorização da prévia, a admissão de
projetos e a aprovação de cada tarefa continuam decisões separadas.

Na verificação, use os nomes efetivamente vistos **na conversa** para um
só servidor, sem o prefixo do cliente. A lista no exemplo é ilustrativa.
`catalog.expected` deriva do perfil proposto, `probed` da sondagem stdio
e `client` do relato do operador. Omitir `--client-tools` preserva
`NOT_VERIFIED`. Uma string vazia indica uma conversa observada sem
ferramentas. `missing` e `unexpected` comparam o relato ao esperado.
Um relato compatível não comprova descoberta nativa, uso ou transporte.
Registre as versões do cliente e da extensão em `--client-version`.

Se o catálogo divergir ou aparecer `ecosystem_changed`, confira o perfil
e o vínculo. Reconecte só o servidor afetado uma vez, abra uma conversa
nova, confirme a janela e os projetos por leitura e confira o catálogo.
Se a diferença persistir, guarde o diagnóstico e interrompa. Reconcilie
qualquer efeito de resultado incerto antes de considerar nova ação.

## Prontidão para trabalhar

Confira `readiness` na inspeção, na prévia e em `verify --probe`. Leia
separadamente inicialização, comunicação MCP, seleção de projetos,
planejamento, implementação em worktrees e coordenação paralela. O probe
confere a seleção via stdio e, no ecossistema, compara também a lista de
projetos. Uma operação ainda sem prova continua como `not_verified`.
Uma capacidade `configured` indica pré-requisitos observados. Fazer um plano,
obter uma reserva e autorizar um efeito continuam decisões distintas.

Se aparecer `worktree_dir_missing` ou `worktree_dir_invalid`, você pode
continuar só com consultas. Para editar, confira Git e o caminho atual no
[TOML do operador](../reference/configuration.md#coordenação-opcional).
O agente pode sugerir `worktree_suggestion` e incluir `--worktree-dir ABS`
na prévia. Confira `worktree_check`, inclusive a localização, existência e
estimativa de escrita. A aplicação autorizada altera o TOML. Não cria a
pasta, demanda, reserva, branch ou worktree.
Prefira uma pasta externa gravável, inclusive em outra unidade local.
Reinicie o servidor com permissão e repita a verificação. A inspeção de
permissões é indicativa. O teste efetivo de criação fica para a demanda
autorizada, com base Git, branch e destino próprios.

O grupo `parallel` disponibiliza `workspace_inventory` para consultar
o contexto e atualizar explicitamente, `workspace_roots` para sincronizar
raízes permitidas e `work_context` para demandas, sessões e reservas.
Confira o grupo atual e a proposta ao escolher o destino. Sem esse grupo,
o servidor não pode usar a janela vinculada. Recusar a edição permite
manter as consultas disponíveis. Sob intenção de edição, consulte
`work_context` com `action=readiness` e um único `project_ref` admitido.
Em demanda existente, use `status` com esse projeto e o `work_id`.
Se faltar a [base local](worktrees.md), peça ao operador a atualização
autorizada. Não faça fetch ou troca de branch implícitos.

## Atualização, reparo e reversão

Peça “Verifique meu AAG”, “Atualize as skills” ou “Repare a associação com o
MCP”. Para revisar a instalação, repita a inspeção com o mesmo perfil.
Uma prévia sem mudanças dispensa aplicação. Para outro servidor use outra
janela e outro perfil, confira o destino do host e mantenha uma configuração
por escopo. Uma simples mudança na fonte configurada pode ser resolvida
com a [sincronização da janela](workspace-discovery.md#vs-code-com-copilot).

| Sinal | Ação focal |
|---|---|
| Executável ausente ou diferente | Compare `distribution` e o comando real do cliente. Invoque a instalação correta diretamente. |
| Extra ausente ou falha de transporte | Confirme versão e extra com `doctor --mcp --probe` e `self-test --offline`. Corrija o ambiente aprovado e repita `verify --probe`. |
| Configuração inválida ou sem escrita | Escolha diretórios permitidos, ajuste o TOML no editor do operador e gere nova prévia. |
| `private_path_in_workspace` | Mova o destino privado para fora de todos os checkouts. Revise `--home`, TOML, ambiente e arquivos pessoais da IDE. Não use `.gitignore` como proteção. |
| Janela ausente, inventário incompleto ou projeto suspenso | Confira `workspace status`, identidade física e banco original. Use a [descoberta delimitada](workspace-discovery.md). |
| Skill ausente, alterada ou duplicada | Compare a origem e o inventário. Reponha só o que falta. Preserve edições e resolva colisões antes da atualização. |
| Bundle antigo ou divergente | Use `host verify`, `host diff` e o inventário de `host register` conforme o [guia de bundles](host-bundles.md). |
| Argumentos inválidos, seção editada ou JSONC complexo | Faça a integração assistida e preserve as demais entradas e comentários. Reabra o cliente e confira novamente. |

Guarde o `run_id`. Em `incomplete`, confira o recibo privado e o estado real
da janela antes de decidir entre completar por nova prévia e reverter. Após
autorizar a reversão, use `& $aag @base rollback @perfil --run-id $resultado.run_id --authorize`.
Reverta perfis e reparos em ordem inversa. O diário novo registra a
operação inversa da entrada MCP. Outras edições no mesmo arquivo permanecem
quando a entrada e a identidade física podem ser confirmadas. Alteração da
entrada, substituição do arquivo ou backup inconsistente pede reconciliação.
Para instalações em runtimes distintos confira manualmente o uso compartilhado.
Backups podem conter dados sensíveis. Proteja o diretório com as permissões
do operador.

A reversão preserva descritores e manifestos de governança, inventários,
registros, bancos, demandas, worktrees e dados posteriores. Pode ser preciso
restaurar a configuração do operador para voltar a consultar uma janela.
O [rollback ou a desinstalação do executável](installation.md) é outra
operação. Não há transação única entre arquivos, Git, SQLite e processos.

## Escolher orientação opcional

Mantenha o Essencial na primeira instalação ou diga “quero apenas os
roteiros neste projeto”. A skill inclui `--module-profile development`
na prévia e na aplicação. Para uma combinação diga “só o revisor e o
prompt de implementação”. O agente usa `--module-profile custom` e
repete `--module` com os seletores do [guia](modules.md). Confira a origem,
o escopo e a seleção antes de decidir. O onboarding continua usando
`--profile` para a configuração do host. A instalação dos perfis nativos
tem prévia separada. Consultas e reconciliações rotineiras dispensam essa escolha.
