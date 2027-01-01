# Escolher módulos e delegar uma revisão

Use uma instalação confiável com a [configuração do operador](../reference/configuration.md).
Os exemplos funcionam no CMD e no Git Bash dentro do projeto selecionado.
Também é possível indicar `--workspace DIRETORIO` antes do comando.
Em ecossistema, informe `--ecosystem NOME --project REFERENCIA`.
A CLI funciona sem instalar o extra MCP.

## Começar com o necessário

Peça a `initialize-aag` “mantenha o Essencial”, “quero só os roteiros neste
projeto”, “quero um revisor para esta pasta” ou “use também os prompts da
equipe”. O agente traduz a escolha, explica o que mudaria e apresenta a
prévia. A operação de configuração cabe ao operador.

| Perfil | Seletor | Recursos além das cinco skills |
|---|---|---|
| Essencial | `essential` | Nenhum. É o padrão sem configuração. |
| Desenvolvimento | `development` | Nove roteiros, quatro orientações e 22 referências sob demanda. |
| Especialistas | `specialists` | Dez agentes de engenharia em leitura. |
| Engenharia completa | `engineering` | Especialistas, desenvolvimento e onze prompts. Jira é uma escolha separada. |
| Personalizado | `custom` | A lista explícita de módulos e recursos. |

Consulte o [catálogo de engenharia](engineering.md) para escolher o especialista,
o modo de investigação ou o modelo de texto. Uma biblioteca habilitada
não comprova que o cliente consultou qualquer um dos recursos.

```text
aag modules list
aag modules inspect aag-workflows
aag modules enable --scope project --module-profile development
aag modules enable --scope project --module-profile development --confirm DIGEST
aag modules inspect feature
```

Substitua `DIGEST` pelo `plan_digest` da prévia imediatamente anterior.
Aplique esse mesmo procedimento a cada alteração abaixo. Guarde o
`run_id` de cada aplicação. Uma prévia não concede autorização.
Um perfil substitui a seleção. Sem perfil, habilitar acrescenta recursos.
Confira os campos `source`, `affected`, `modules`, `missing`, `conflicts`
e `changes`. Um erro interrompe o percurso e pede nova prévia.

```text
aag modules enable --scope user --module-profile specialists
aag modules enable --scope project --module-profile custom aag-agents/aag-reviewer
aag modules enable --scope project aag-workflows/feature aag-prompts/prepare-implementation
aag modules inspect prepare-implementation --param project=demo --param "objective=Corrigir a soma"
aag modules disable --scope project aag-agents
```

Copie o campo `text` da resposta JSON. Os parâmetros são dados JSON
literais. Não inclua segredos. Um roteiro de release termina antes da
publicação. Os workflows executáveis continuam sendo os do pack canônico,
com o percurso explícito de `bounded-change`.

## Usar um especialista

```text
aag modules enable --scope project --host codex aag-agents/aag-reviewer
aag modules doctor
aag modules enable --scope project --portable aag-agents/aag-reviewer
```

A primeira prévia mostra o arquivo de descoberta. Repita `--host` para
a lista desejada. Um destino novo exige a validação dos agentes que
precisam de arquivo e de todas as suas dependências. Isso inclui agentes
privados e agentes exigidos por outro recurso. Os corpos de roteiros e
prompts independentes ficam fora dessa verificação. Mantenha os índices
disponíveis para identificar os tipos. Os três destinos Copilot compartilham
um arquivo. Só acrescente uma superfície se puder usar a mesma lista de
ferramentas. `--portable` retira as projeções gerenciadas e conserva a orientação.
O perfil indica o recurso e a seleção de sua publicação. Confira
`projection_digest` quando presente, ou `selection_digest` para uma
publicação da seleção corrente. No MCP use sempre o identificador da
listagem atual da conexão. Um arquivo editado ou de outra origem causa
conflito. Preserve a edição e reconcilie o conteúdo antes de aplicar.
O `render` continua gerando seu revisor legado em um bundle separado.

### Vincular os especialistas ao Copilot no VS Code

Na janela do projeto, confirme o caminho exibido em **Customizations → MCP
Servers**. No VS Code 1.151.1, o chat Local também pode listar a fonte
`~/.copilot/mcp-config.json` em **User**. O nome do modo de chat e a origem
do arquivo são escolhas distintas. Para essa fonte use `--host copilot-vscode`,
`--scope project` e `--mcp-surface copilot-global` no onboarding. Verifique
o resultado e guarde o recibo privado da aplicação.

```text
aag modules enable --scope project --module-profile engineering --host copilot-vscode --mcp-run RUN_ID
aag modules enable --scope project --module-profile engineering --host copilot-vscode --mcp-run RUN_ID --confirm DIGEST
```

Repita os argumentos globais do onboarding em cada comando. O recibo precisa
identificar Copilot Global e as duas leituras. Uma instalação pessoal ou
uma entrada `servers` da superfície `vscode-local` não fornece esse vínculo.
Confira a seleção efetiva no cliente antes de depender dos especialistas.
O modo de chat, a versão do cliente e a origem das ferramentas podem mudar
a descoberta. Use uma pasta dedicada ao VS Code se outro cliente também
consumir `.github/agents`. Confira as regras de retirada na seção seguinte.

Em um mesmo projeto, o IntelliJ e o VS Code usam a mesma seção de
`.github/copilot-instructions.md` para o mesmo perfil e conjunto de
ferramentas. A parte JetBrains vale apenas nesse cliente. Cada cliente
mantém sua configuração MCP. Compartilhar instruções não torna os
filtros de agentes intercambiáveis.

Para migrar filtros legados, rode `aag modules doctor` e confira os destinos
registrados. Em um projeto dedicado, use a prévia
`aag modules enable --scope project --host copilot-vscode` para atualizar
os perfis que ainda usam os grupos inteiros `read` e `search`. Confira
também as superfícies removidas pela escolha. Confirme o digest apenas se
a lista corresponder à intenção. Se o projeto precisa de clientes com
filtros incompatíveis, prefira a orientação portátil.

### Vincular os especialistas ao Copilot no IntelliJ

Use o `run_id` de um `onboard apply` de projeto concluído com o arquivo MCP
observado. Repita os mesmos argumentos globais de workspace, configuração
e runtime. Confira a janela e o perfil antes de confirmar a seleção.

```text
aag modules enable --scope project --module-profile engineering --host copilot-jetbrains --mcp-run RUN_ID
aag modules enable --scope project --module-profile engineering --host copilot-jetbrains --mcp-run RUN_ID --confirm DIGEST
```

O recibo privado vincula a identidade física do projeto, o arquivo MCP e seu
hash. O perfil padrão usa `aag`. Um perfil nomeado usa `aag-PERFIL`. Só o
nome do servidor entra nos IDs de ferramentas do projeto. O host precisa
expor `workspace_inventory` e `module_read` pelos grupos `parallel` e
`modules`. Verifique `hosts[].mcp_binding` na prévia e a lista efetiva no
editor. O vínculo prova a configuração observada durante a instalação.
Revalide o servidor ativo após cada reconexão. Se desativar uma substituição
voltar a publicar um agente como dependência, o AAG confere o recibo na
prévia e na confirmação. Um vínculo desatualizado ainda permite retirar
perfis sem publicar outros.

Se apenas a formatação do arquivo MCP ou outra entrada legítima mudou,
confira o servidor no editor. Renove o recibo separadamente da seleção de
módulos, inclusive quando a instalação original usou Engineering.

1. Repita `onboard plan` para o mesmo projeto, host, perfil, janela e
   superfície MCP. Omita `--module-profile`, `--module`, `--jira-mode`
   e `--jira-agent` durante toda a renovação. Esses seletores reativariam
   a seleção que ainda depende do recibo anterior.
2. Confira se a entrada corresponde integralmente e se a prévia está sem
   alterações, conflitos ou admissões. Gere a prévia com
   `--renew-mcp-receipt`, confira `renew_mcp_receipt` e autorize esse digest.
   Repita a opção em `onboard apply`. Sem ela, uma aplicação sem mudanças
   continua retornando `unchanged` sem novo recibo.
3. A renovação preserva o arquivo MCP, os recibos anteriores, a seleção e
   os perfis já publicados. Para vinculá-los ao novo recibo, gere outra
   prévia com `modules enable`, os seletores desejados e `--mcp-run`
   seguido do novo `run_id`. Confira e confirme o digest dessa seleção.

Em `mcp_scope_conflict`, confira as definições concorrentes no projeto
e no perfil antes de tentar vincular ou restaurar agentes do VS Code.

No IntelliJ, abra **Configure Tools (Local)** na janela do teste. Mesmo
com uma conexão registrada em outra sessão, o servidor pode aparecer como
**Stopped**. Confira o nome e o vínculo antes de usar **Start** nesse
servidor. Aguarde **Running**, confira as ferramentas marcadas e aplique
o filtro. Em um chat novo, confirme pelo cartão e pelo resultado qual
servidor respondeu. Registre à parte as respostas anteriores sem consulta.

O filtro do Copilot seleciona ferramentas por nome. Ele não limita os
argumentos aceitos pelo servidor. Nos turnos de leitura, confira no
cartão de inventário se `refresh` está ausente ou falso. Um pedido
explícito de `refresh=true` com a observação desligada pode publicar
uma sincronização. Se o cartão for incompleto, registre a limitação.
Não use o perfil como garantia de isolamento por argumento.

Sem recibo, uma nova seleção fica em modo assistido. Recibo anterior à
introdução do vínculo, revertido, de outro projeto ou com arquivo alterado
exige nova verificação. Não edite o recibo. Use `--portable` para retirar
os agentes e consultar `modules inspect ID` localmente. A combinação de
clientes Copilot com filtros incompatíveis é recusada para evitar publicar
as ferramentas de uma sessão em outro destino. Atualize arquivos compartilhados
apenas após conferir os clientes que leem a pasta. Para desfazer, use
`modules rollback --scope project --run-id ID_DA_SELECAO`, confira a prévia,
confirme com o digest e só depois retire a instalação do host.

Em uma janela vinculada, comece com `workspace_inventory(observe="auto")`.
Omita `refresh`, `modules` e `target` nessa consulta inicial do especialista.
O campo opcional `observation.modules` lista subdiretórios observados em
cada projeto. Uma lista vazia pode coexistir com dez agentes habilitados.
Confira a janela e o projeto antes de consultar os recursos.

Liste os agentes com `module_read` passando apenas o
`work_context` conferido e, se exigido, o `project_ref` correspondente.
A opção `modules` pertence a `workspace_inventory`. Enviá-la a
`module_read` causa `invalid_contract` antes da leitura.
No checkout principal, copie o objeto `context` do projeto como veio.
Ele contém `inventory_generation`. Acrescentar o campo `generation` da
raiz do inventário também invalida a chamada. Outros tipos de contexto
podem ter campos diferentes. Preserve o objeto retornado em cada caso.
Omita `parameters`, inclusive `{}`, na listagem e ao ler agentes. Esse campo
serve para renderizar um recurso do tipo `prompt`. Se a primeira listagem
for recusada apenas pelo objeto vazio, mantenha o mesmo projeto e retire o
campo. Em caso de dúvida ou se o retorno exigir o operador, pare.

Se aparecer `invalid_contract` por formato de `project_ref`, confira também
`operator_action_required`. Uma referência que mistura o identificador do
projeto com o final de um digest falha antes da seleção do projeto. Se o
servidor orientar a correção e o vínculo estiver confirmado, use o objeto
inteiro do inventário para a leitura. Nunca reconstrua a referência por
partes, nem reenvie a mesma entrada inválida.

Quando `operator_action_required=true`, interrompa o turno, comunique o
código e aguarde o operador. O especialista e o agente principal devem
parar sem repetir a chamada, trocar de projeto ou continuar por arquivos
locais. Se `module_read` devolver `project_not_in_window`, peça ao operador
que confira a admissão na janela original. O MCP repete essa orientação em
`message` e `remediation` para clientes que mostram só a mensagem. Mesmo um
caractere diferente em `project_ref` representa outra identidade. Não tente
variantes da referência. Ao revisar a delegação, confira também os cartões
intermediários. Uma leitura posterior aceita não comprova que o especialista
respeitou o pedido de parada. O servidor recusa a referência divergente
em cada chamada. Ele não bloqueia as outras conversas da conexão.

Chame `module_read` separadamente. Quando também precisar ler um arquivo,
use outra chamada do host. O MCP recusa um lote em `tool_uses` com
`invalid_contract` e não executa as operações aninhadas.
O campo `observe` pertence a `workspace_inventory`. Em `module_read`, reserve
`context` para revalidar uma delegação recebida. Ao listar ou ler recursos,
omita esse campo. Quando a janela exigir `work_context`, copie o vínculo
original do projeto. Se o contexto da delegação for recusado e houver pedido
de intervenção, pare e informe o operador sem reconstruir o objeto.

Se o ID procurado não estiver na página, confira `next_offset` antes de
declarar ausência. Enquanto houver outra página, use o mesmo contexto e
conexão, `offset=next_offset` e `selection_id=selection`, sem `resource`.
O `resource_hint` de uma página parcial indica o deslocamento seguinte.
Ao encontrar o ID, omita `offset` na leitura do corpo.
Se o chat mostrar apenas uma referência de busca no lugar do catálogo,
confira o resultado MCP e os hooks ativos. Um resumo pode esconder um ID
presente na resposta original. Não declare o recurso ausente com base nesse
resumo. O AAG reduz as páginas de listagem pelo tamanho do JSON, mantendo
entradas inteiras. Não conceda acesso a outros servidores para recuperar
um resultado truncado.
Para o corpo, envie `resource` igual a `enabled[].id`, inclusive para aliases,
e a mesma `selection_id`. Compare `reference` com a entrada escolhida e
`loaded` com a lista de uma única referência. Compare o carimbo como descrito
acima. A versão da biblioteca pode diferir da versão do recurso. Uma referência
com barra no campo de ID é recusada. Uma seleção expirada exige parar e
revalidar a conexão. A orientação não concede permissões.

`installed[].id` identifica uma biblioteca. Use exclusivamente os IDs
de `enabled` para ler recursos. Se faltar o recurso na página, siga
`next_offset` antes de pedir o corpo. Ao receber `module_disabled` com
`operator_action_required=true`, informe o código ao operador e pare.
Não consulte outras páginas nem prossiga por leitura local. O servidor
recusa a leitura solicitada. A parada das demais ferramentas depende do cliente.

Ao receber `module_selection_changed`, pare. O operador deve revalidar o
projeto e a conexão e confrontar o campo enviado com a seleção integral da
listagem correspondente. Um valor truncado também causa essa recusa. O
código por si só não comprova alteração da configuração. Não tente completar
o identificador, usar um digest ou repetir a chamada.

Cada página MCP com recursos traz `resource_hint` junto à lista. Se o item
anuncia `id` igual a `investigate-architecture` e `reference` igual a
`aag-workflows/investigate-architecture`, envie o primeiro valor como
`resource`. A referência serve para conferir o retorno. Não tente obter o ID
cortando a referência na barra, pois o projeto pode usar outro nome.

Em um checkout individual sem vínculo de janela, a listagem direta
começa com `module_read({})`. Não invente `work_context`. Se já usa uma
rota de janela ou worktree, preserve o contexto exato do inventário
ou status. Em servidor vinculado ele é obrigatório. Em ecossistemas
inclua também o `project_ref` selecionado.

Omita `parameters` inclusive quando seria `{}` ao listar recursos ou ler
um agente, uma skill ou um fluxo. O campo serve para renderizar prompts.
Se `module_parameters` vier com `operator_action_required=true`, informe
o código ao operador e pare. Remover o campo e repetir a leitura por
conta própria ignora essa decisão. A mensagem orienta o cliente e não
bloqueia novas chamadas válidas no servidor.

Numa worktree gerenciada, use `--work-context CONTEXTO.json` antes de
`modules` com a reserva geral de implementação do destino. A prévia
pode ser consultada sem reserva. Confirmação, retirada e reversão que
alteram arquivos de agentes revalidam o escritor e a geração sob o lock
da raiz do checkout. Essa proteção alcança também `--workspace` em uma
subpasta, mesmo com manifesto próprio. A CLI compara os diretórios
ancestrais e a identidade física no índice do mesmo runtime. Um contexto
da raiz só permite publicar no projeto exato dele. Uma reserva específica
de tarefa só cobre a proposta vinculada. O onboarding direto também recusa
essa publicação numa worktree gerenciada. Outros runtimes e editores
externos não participam da exclusão cooperativa.

Para o mesmo projeto físico e configuração, CLI e onboarding reconhecem
os mesmos arquivos de agentes. Cada entrada mantém seu recibo. Em
`onboard verify`, uma seleção solicitada e ainda pendente aparece como
`selection_update`. Um agente ausente ou pendente de atualização aparece
como `agent_missing` ou `agent_update`. A verificação permanece incompleta
até aplicar as mudanças. Esses diagnósticos cobrem arquivos e seleção.
A descoberta e a invocação na IDE exigem observação no cliente.

Uma consulta de demandas dispensa especialista. Para revisão delimitada,
escolha o perfil no [host](../reference/host-compatibility.md), confira
o que ele descobriu e forneça somente os alvos e o recorte pertinentes.
Se a delegação estiver desabilitada ou ausente, leia `aag modules inspect
aag-reviewer` na sessão principal ou encaminhe o mesmo artefato a outra
sessão. Autorrevisão continua sendo autorrevisão.

### Chamar um especialista como subagente no IntelliJ

O seletor de chat abre o próprio especialista como agente principal.
Para testar delegação, mantenha **Agent** como principal. Confira a
[opção de subagentes do Copilot](https://docs.github.com/en/copilot/how-tos/copilot-in-your-ide/use-copilot-agents/use-subagents?tool=jetbrains).
No plugin 1.23.1-261, abra **Tools → GitHub Copilot → Edit Settings →
Chat → Agent → Enable Subagent**. A tela sinaliza reinício se a opção mudar.
Em **This computer → Local → Configure Tools**, verifique também
`run_subagent` no principal e o estado do servidor. Registre os valores
originais antes de mudar uma preferência.

Em um chat novo, peça uma única análise de leitura com o nome completo
do perfil, o projeto, o recorte e a evidência que deseja receber.

> Use o subagente aag-tester para comparar a regra de expiração com os
> testes neste projeto. Só leitura. Peça o ID, a referência carregada
> e as linhas que justificam a conclusão. Se não puder delegar, pare.

Expanda o cartão do especialista no chat do **Agent**. Na versão testada,
o cartão exibe o nome do perfil e `finished execution`. Confira dentro dele
o inventário, a listagem, a leitura com `resource` igual ao nome pedido e
o resultado do especialista. Se uma busca por caminho absoluto vier vazia,
confira a pasta e tente um padrão relativo ao projeto.

Espere o principal concluir e reabra o cartão se as citações parecerem
incompletas. Compare as linhas com os arquivos. As instruções projetadas
para o Copilot orientam o principal a identificar cada especialista e
preservar evidências, ressalvas e testes ausentes no resumo. Em uma
fronteira de confiança, confira quem confia em quais dados e de quem
os recebe. Se o especialista diz que não delegou, isso se refere apenas
ao trabalho dele. O principal já fez uma delegação ao chamá-lo.

Preserve a diferença entre uma implementação observada e o contrato.
Uma medição que o especialista não fez pode existir em outro lugar.
Um resumo, uma leitura de `module_read` ou outro chat com o mesmo nome
não comprovam a execução de um subagente.
Se o cliente ocultar a identidade ou as chamadas internas, marque esses
itens como não verificados.

Para testar a escolha do perfil, peça em outro chat que o Copilot delegue
a análise de lacunas de cobertura a um especialista AAG, sem dar o nome.
Compare o cartão com a responsabilidade esperada (`aag-tester`). Esse
ensaio ainda pede a delegação. Quando ela é opcional, o principal pode
responder diretamente.

Os especialistas mantêm o filtro de leitura. Habilite `run_subagent`
apenas no principal. Logo após **Apply**, reabra **Configure Tools** no
**Agent** e compare toda a seleção com o registro inicial. Em um ensaio
com o plugin 1.23.1-261, ao voltar do especialista para **Agent**, havia
14 ferramentas locais marcadas. Ao aplicar a opção de delegar e reabrir
o painel, antes de enviar a solicitação, apareceram apenas as quatro
leituras locais, as duas leituras MCP e a delegação. Em outra rodada,
as 14 ferramentas locais permaneceram marcadas junto com a delegação.
Confira o painel do principal separadamente do filtro do especialista.
Ao fim do ensaio, restaure as opções originais no mesmo modo e confira
novamente. Evite marcar ferramentas em bloco sem saber quais estavam
habilitadas.

## Importar uma biblioteca privada

Copie a [biblioteca de exemplo](../../examples/modules/team-java/manifest.json)
com seus quatro arquivos JSON para um diretório local sob controle do
operador. Mantenha uma pasta por revisão. A aquisição começa na cópia
autorizada. Use um caminho absoluto da máquina no lugar de `D:/bibliotecas/v1`.

```text
aag modules import --scope project --source D:/bibliotecas/v1
aag modules import --scope project --source D:/bibliotecas/v1 --confirm DIGEST_DA_PREVIA
aag modules approve --scope project team-java --digest DIGEST_DO_INDICE
aag modules approve --scope project team-java --digest DIGEST_DO_INDICE --confirm NOVA_PREVIA
aag modules enable --scope project team-java/java-architecture
aag modules inspect java-architecture --param project=demo --param "objective=Revisar dependências"
aag modules enable --scope project team-java/java-review --replace aag-agents/aag-reviewer
aag modules enable --scope project team-java/hotfix team-java/team-practices
```

Inspecione `inspection.manifest`, `inspection.bodies` e `inspection.digest`.
Confira manualmente procedência e revisão. O exemplo tem um revisor
Java, roteiro de correção em produção, prompt de arquitetura e orientação
corporativa. A skill da equipe é consultiva e acessível por ID. Não
substitui uma das cinco skills do pack.

A raiz contém apenas `manifest.json` e `ID.json` para cada recurso.
O digest de cada arquivo é o SHA-256 dos bytes exatos, inclusive quebras
de linha. O índice referencia dependências locais por ID e skills
canônicas por nome. Uma mudança exige recalcular os hashes e revisar
o novo índice. Instruções maliciosas podem parecer texto legítimo.
Interrompa a consulta se tentarem expandir o escopo, solicitar segredos
ou alterar a política.

```text
aag modules update --scope project --source D:/bibliotecas/v2
aag modules disable --scope project team-java
aag modules revoke --scope project team-java
aag modules remove --scope project team-java
```

A atualização desativa a versão anterior nesse escopo e aguarda nova
aprovação e seleção. A revogação cancela a aprovação. A remoção retira
o registro local, preservando a origem e os recibos. Uma seleção pessoal
herdada depende de sua aprovação original. Uma aprovação explícita no
projeto tem seu próprio ciclo de revogação.

A substituição explícita vale também para quem depende do recurso.
Use somente o ID efetivo exibido no inventário. Uma mudança incremental
conserva os recursos listados em `retained`, com os digests e os arquivos
nativos anteriores. Isso permite retirar um agente quando outra biblioteca
está indisponível. Consulte `failures` e use `modules doctor` para conferir
os corpos. A retenção não atesta integridade. Ativação, nova projeção e
restauração exigem validar novamente o conteúdo afetado.

## Preparar e retomar um recorte

Registre uma implementação com `plan record` antes de pedir revisão de
uma tarefa registrada. Use o escopo exato. Para uma investigação avulsa,
omita `plan`. Salve um pedido JSON fora do checkout e sem credenciais.

```json
{
  "schema_version": "1",
  "request_id": "r1",
  "role": "review",
  "objective": "Verificar o contrato da função",
  "scope": ["answer.txt"],
  "constraints": ["Somente leitura"],
  "acceptance": ["Dobrar qualquer inteiro"],
  "skills": ["code-review"],
  "limitations": [],
  "plan": {"plan_id": "answer", "plan_revision": 1, "task_id": "fix"}
}
```

```text
aag delegation prepare pedido.json > contexto.json
aag delegation verify contexto.json
aag delegation read contexto.json skill/code-review
aag delegation read contexto.json decision/0
aag delegation read contexto.json record/fact-0
aag delegation consolidate contexto.json resposta.json outra.json
aag delegation record contexto.json resposta.json
```

Use arquivos novos em pasta privada. Em worktree, prefixe as chamadas
com `--work-context CONTEXTO_LOCAL` obtido pelo participante na janela.
Cada participante usa sua própria sessão. O emissor entrega apenas o
artefato, as referências e, se necessário, os recortes com digest.
No ecossistema, extraia o campo `result` do envelope no projeto correto.
O destinatário sem MCP usa a CLI ou recebe o recorte portátil conferido.
Sem o mesmo estado local, a validação de atualidade cabe ao emissor.
Na ausência de evidência, devolva `partial` com a limitação.

O resultado segue o [contrato](../../src/aag/contracts/v1/delegation_result.schema.json).
Copie a identidade da solicitação, contexto, escopo, digest, tarefa,
implementação e HEAD aplicáveis. Informe achados com caminho, linha e
gravidade. Cite em `evidence` o ID da implementação examinada. Registre
testes e limites. A consolidação preserva respostas divergentes. O
participante principal com autorização de escrita registra a resposta
escolhida com `delegation record`, pelo mesmo controle de versão dos
demais fatos. `plan record` recusa metadados de delegação enviados pelo
chamador. Uma entrega parcial ou
cancelada deixa pendência. Um ID repetido com bytes divergentes falha.

## Exigir e conferir revisão independente

Inclua na tarefa do plano `"review_requirement": {"schema_version":"1",
"independence":"required"}`. A exigência acompanha a revisão imutável e
sobrevive à transferência. O campo legado `review_required` conserva
a semântica anterior. Consulte o detalhe do registro de revisão. Confira
`review_provenance.current`, `verdict`, `origin`, `independence` e
`review_digest`. Um PASS apenas declarado continua pendente.

Somente o operador pode confirmar após verificar um recibo externo
confiável, emitido fora do controle do implementador, que identifique a
invocação ou sessão distinta, o trabalho de revisão efetivamente realizado,
o escopo, a implementação exata e o parecer. Confira o vínculo com os
arquivos, testes, achados e limitações. Guarde o recibo fora do projeto.
Sem essa prova, mantenha a exigência pendente. Com ela, registre
manualmente no TOML privado a chave de 64 caracteres do parecer atual
e o identificador local do recibo. Exemplo sintético abaixo.

```toml
[review_confirmations]
"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" = "recibo-42"
```

Reconecte e confira o detalhe. Remova a entrada para revogar a decisão.
A indicação `operator_confirmed` descreve a decisão humana. AAG não
autentica pessoas ou modelos. Autorrevisão e origem não especificada
não podem ser corroboradas dessa forma. As visões v1 continuam indicando
`unverified` para verificação automática. O estado derivado leva a decisão
local em conta. Um novo registro de implementação exige outro parecer.

## Diagnosticar e reverter

- Em `module_changed`, restaure os bytes revisados ou inspecione a nova
  versão. Em `module_selection_changed`, pare. Aguarde o operador revalidar
  o projeto e a conexão antes de obter uma nova lista.
- Em `delegation_stale` ou `inventory_conflict`, confira a janela, projeto,
  geração, branch, HEAD e versão do plano. Prepare novo recorte. Verifique
  os efeitos incertos antes de repetir qualquer ação.
- Para retirar as bibliotecas ativas, use `aag modules enable --scope project
  --module-profile essential` e confirme a prévia. As aprovações privadas
  continuam disponíveis até revogação ou remoção.
- Para desfazer uma alteração use `aag modules rollback --scope project
  --run-id ID`, confira os destinos e repita com `--confirm DIGEST`.
  Confira em `effective` a origem, o perfil, a identidade e os recursos
  que voltarão a valer. Ao retirar a primeira seleção do projeto, o
  runtime considera a seleção pessoal atual ou o Essencial padrão. A
  mudança da seleção herdada invalida a prévia. Se um recurso reativado
  perder aprovação, integridade ou capacidade, a seleção atual permanece.
  Reverta em ordem inversa. Use `onboard rollback` para alterações feitas
  por onboarding. Essa entrada também verifica o que será reativado antes
  da primeira alteração.
- Se receber `incomplete` ou `module_recovery_required`, use `aag modules
  doctor --scope project`. Confira `pending` e siga o
  [procedimento de recuperação](recovery.md#publicação-parcial-de-agentes).
  Não substitua arquivos modificados para forçar reversão.

Veja o [ADR 0018](../architecture/decisions/0018-modular-capabilities.md)
e o [protocolo de pilotos](collaboration-pilots.md).
