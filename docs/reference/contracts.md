# Contratos públicos

## Lab v1

[lab_corpus](../../src/aag/contracts/v1/lab_corpus.schema.json) é o corpus
materializado, incluindo os casos MCP compartilhados. Valide dependências e
IDs na ordem do pack. [lab_report](../../src/aag/contracts/v1/lab_report.schema.json)
é um histórico de tentativas por campanha. Ambos usam JSON Schema 2020-12,
objetos fechados e versão textual `1`. Não atribuem autorização.

`results` preserva cada tentativa. A chave é camada, provedor, host e ID de
cenário. Use `trial` crescente, `events.seq` local e o último veredito para
cobertura. `PASS` e `FAIL` foram verificados. `BLOCKED` e `NOT_VERIFIED`
continuam aplicáveis. `NOT_APPLICABLE` fica fora do denominador. `null`
identifica medição indisponível. `matrix` separa combinações de SDK, modelo,
perfil e cliente. A primeira falha continua consultável mesmo após correção.

O contrato local de Insights v1 é a projeção de `aag lab insights`, reutilizável
por `aag.application.lab.insights(report)` para relatórios validados. Expõe
`schema_version`, `id`, `state`, `metrics`, `matrix` e `exceptions`. As exceções
trazem motivo e próxima ação, sem a conversa nem os eventos individuais. Veja
a [matriz de rastreabilidade](lab-evidence.md).

O runtime carrega cada contrato v1 usado e suas dependências transitivas a
partir do pacote. Confere dialeto, identidade, estrutura e referências locais
antes de publicar os validadores no processo. Uma falha descarta a carga
incompleta. Não há download de schemas. `schema()` devolve uma cópia. A
validação dos objetos e os diagnósticos seguros continuam por chamada.
O build em CI verifica também os contratos fora do perfil ativo no wheel.

## Onboarding v1

`intent` identifica uma prévia orientada à intenção. Em `parallel`,
`focal_check` informa o nome solicitado e se consta do manifesto da
âncora. Presença é distinta de prontidão para executar. Na verificação,
`catalog` separa nomes esperados, sondados e relatados, versões e diferenças.
`comparison` compara o relato ao esperado e vale `NOT_VERIFIED` na ausência
do relato. Campos de medição ausentes aparecem como `null`.

O campo opcional `skills[].responsibility` no manifesto do pack descreve
quando consultar uma skill. O cliente recebe a orientação de descoberta
para o nome projetado. O ID interno e a política de aprovação são preservados.

| Contrato | Semântica |
|---|---|
| [onboarding_windows](../../src/aag/contracts/v1/onboarding_windows.schema.json) | `anchor_windows` lista os vínculos da âncora nesta configuração, sem abrir os outros projetos. |
| [onboarding_inspection](../../src/aag/contracts/v1/onboarding_inspection.schema.json) | Ambiente observado, capacidade atual e proposta, destino, escopo, arquivos, seleção, problemas e integração assistida. |
| [onboarding_plan](../../src/aag/contracts/v1/onboarding_plan.schema.json) | Prévia com SHA-256 do JSON canônico sem `plan_digest`. `inputs_digest` vincula entradas, saídas e inventário. `before=null` identifica criação. |
| [onboarding_result](../../src/aag/contracts/v1/onboarding_result.schema.json) | Execução, arquivos alterados, conflitos e geração quando aplicável. `unchanged` dispensa novo recibo. `incomplete` pede reconciliação. |
| [onboarding_verification](../../src/aag/contracts/v1/onboarding_verification.schema.json) | Evidências distintas para bytes, configuração de descoberta, inventário, transporte e observação nativa. |

Inspeção, plano e verificação usam o mapa de strings `assisted` para o
diagnóstico local. `instructions_scope` distingue `user` e `project`.
`instructions_kind` indica `personal`, `project` ou `custom`. Quando resolvido,
`instructions_file` identifica o único destino. Em JetBrains, compare
`instructions_default` (quando disponível) e `instructions_global`.
`instructions_state` distingue arquivo ausente (`missing`), vazio (`empty`),
sem bloco (`absent`), bloco vigente (`present`), divergente (`modified`)
e verificação indisponível (`unverified`). O caminho é privado.
O booleano `evidence.instructions` continua referindo-se aos bytes locais.
O carregamento permanece `not_verified` até conferência no cliente.

Em uma operação incompleta de módulos pelo onboarding, `error` preserva
a causa e `recovery` identifica o recibo, a ação, o escopo e os parâmetros
de instalação conhecidos. `remediation` orienta a retomada. O recibo não
substitui a autorização de escrita. A CLI aceita `--work-context` no
`onboard rollback` de agentes de projeto para a recuperação após adoção.

A decisão para aplicar arquivos é separada da admissão do conjunto exato.
A CLI conserva o digest de admissão da prévia e o apresenta ao sincronizar.
Nenhuma ferramenta MCP faz aprovação administrativa. O resultado local
não atesta o carregamento nativo de uma skill nem a continuidade em outro chat.

Na inspeção e no plano, `projects[].status=previously_admitted` identifica
um vínculo histórico válido fora da seleção ativa. Readmiti-lo exige a
decisão de admissão do onboarding. O diagnóstico `inventory_update` indica
que a seleção de módulos do inventário privado precisa ser aplicada.
Essa atualização preserva os contextos dos mesmos projetos.

Em `selection`, compare `selected`, `recognized`, `pending` e `to_admit`
com os projetos agrupados em `projects`. A última contagem identifica
inclusões previstas na janela, antes de considerar bloqueios. Examine
`removals` separadamente. `window_bound` e `anchor_windows` descrevem o
vínculo atual. `coverage=complete` vale para o inventário declarado ou
arquivo de workspace lido sem lacunas. Outros casos permanecem `unknown`.
Essa declaração não certifica o que a IDE abriu. `parallel_tools` deriva
do grupo canônico. Compare `current_capabilities` e `capabilities`.

Em inspeção, plano e verificação, `mcp_check` expõe o nome esperado
da entrada, o estado e os nomes de diferenças permitidas pelo schema.
Para `copilot-vscode`, inclui também `surface` com `copilot-global`,
`vscode-local` ou `unknown`. A superfície integra o digest do plano.
Em inspeção e plano, `mcp_proposal` contém apenas a entrada gerada pelo
AAG quando houver alteração automática, ou `null`. No fluxo assistido,
`assisted.mcp` contém apenas o trecho para o editor quando há um formato
confirmado. Sem superfície confirmada ou com formato incompatível no VS
Code, não há trecho. O formato Local exige edição pelo editor.

| Estado | Interpretação local |
|---|---|
| `unknown_target` | O editor ainda precisa identificar o destino. |
| `invalid_json`, `invalid_toml` | O formato não pôde ser verificado com o parser estrito. Preserve comentários no editor. |
| `missing`, `disabled` | Falta a entrada ou o cliente a desativou. Respeite a política do host. |
| `mismatch` | Os campos de lançamento divergem. Confira o executável e o escopo pretendidos. |
| `conflict` | Há ambiguidade, campos não gerenciados ou colisão com outra definição. |
| `match` | Os campos conferem com a projeção local. A sessão do cliente ainda precisa de prova. |

`environment.path_status` compara o launcher do terminal com o selecionado
(`missing`, `match`, `mismatch`). O probe usa a instalação invocada, sem
executar valores lidos da configuração compartilhada.

Leia `readiness` em inspeção, plano e verificação v1.
`initialization`, `mcp` e `project_selection` distinguem `verified` de
`not_verified`. `planning` e `parallel_coordination` informam configuração
observada ou ausência de verificação. `worktree_implementation` também
admite `blocked`. Consulte `git_available`, `coordination_index`,
`worktree_dir` e a sugestão opcional `worktree_suggestion`. Nenhum desses
campos autoriza efeitos. Um resultado geral `verified` continua descrevendo
o onboarding e pode coexistir com edição bloqueada.

`worktree_check` descreve o destino proposto, configurado ou sugerido.
`exists=null` indica que a existência não foi conferida. `write_access`
é uma estimativa (`estimated`), impedimento (`blocked`) ou falta de prova
(`not_verified`). No onboarding geral, `git_base` permanece sem verificação.
`evidence.transport` registra apenas o teste stdio. `client_discovery`,
`host_call`, `native_skills` por ID, `new_chat` e `provenance` permanecem
`not_verified` na CLI. Registre a observação independente no
[piloto](../how-to/onboarding-pilot.md). Consumidores estritos devem atualizar
os schemas juntos e recalcular a prévia ao trocar de versão.

## Documentos de trabalho paralelo

Os schemas fechados v1 são instalados com o pacote e aceitos por
`aag validate`. As identidades são locais ao runtime. A validade de uma
referência exige conferência no serviço selecionado.

| Contrato | Papel |
|---|---|
| [workspace](../../src/aag/contracts/v1/workspace.schema.json) | Descritor YAML v1 com âncora relativa e ID portátil. |
| [workspace_inventory](../../src/aag/contracts/v1/workspace_inventory.schema.json) | Inventário explícito de pastas e sinal de cobertura. |
| [workspace_observation](../../src/aag/contracts/v1/workspace_observation.schema.json) | Resumo de diferenças no campo `observation` da ferramenta MCP. Não altera `workspace_context`. |
| [workspace_context](../../src/aag/contracts/v1/workspace_context.schema.json) | Seleção de projeto por janela e geração para leitura ou planejamento. |
| [work_request](../../src/aag/contracts/v1/work_request.schema.json) | Ações e campos aceitos pelo serviço. O MCP oferece um subconjunto. |
| [work_context](../../src/aag/contracts/v1/work_context.schema.json) | Seleção de demanda, sessão, projeto, worktree e gerações. |
| [work_handoff](../../src/aag/contracts/v1/work_handoff.schema.json) | Referência de handoff, branch, commit observado e divergências. |
| [plan_transfer](../../src/aag/contracts/v1/plan_transfer.schema.json) | Origem, destino, digests e remapeamentos pendentes. |
| [integration_report](../../src/aag/contracts/v1/integration_report.schema.json) | Riscos consultivos, limites, lacunas e checks a repetir. |

O validador da CLI recebe a representação JSON dos documentos. A leitura
de YAML ocorre durante setup e sincronização. Os contratos anteriores de
plano, orientação, retomada e resposta de tarefa permanecem inalterados.

### Catálogo autorizado e exposição sob demanda

O AAG mantém uma lista fixa das ferramentas habilitadas por instância. A
[negociação MCP](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle)
define a revisão da conexão, independente do campo `schema_version` dos
contratos AAG. O [SDK Python 1.30.0](https://github.com/modelcontextprotocol/python-sdk/blob/v1.30.0/src/mcp/shared/version.py)
aceita as revisões [2024-11-05](https://modelcontextprotocol.io/specification/2024-11-05/server/tools),
[2025-03-26](https://modelcontextprotocol.io/specification/2025-03-26/server/tools),
[2025-06-18](https://modelcontextprotocol.io/specification/2025-06-18/server/tools)
e [2025-11-25](https://modelcontextprotocol.io/specification/2025-11-25/server/tools).
Elas preveem `tools/list` paginável, `tools/call` e aviso de alteração
`notifications/tools/list_changed` ligado à capacidade `tools.listChanged`.
O ensaio stdio negociou 2025-11-25 e usou `structuredContent`. As versões
anteriores não foram exercitadas nessa jornada.

O servidor prepara as definições uma vez com os contratos v1 e a configuração
ativa. A primeira frase descreve a finalidade da ferramenta para clientes
que indexam descrições. A instrução inicial conserva a chamada de demandas
e as restrições de edição. Nenhuma chamada desbloqueia novas ferramentas.
Somente o host decide se o modelo recebe uma definição habilitada e quando.

O [cliente de referência](../../benchmarks/progressive_client.py) recebe a
listagem completa por conexão. No modo `progressive`, a intenção explícita
seleciona um nome do índice e só então o consumidor recebe a definição integral.
Em `full`, recebe todas. Na falta de descrições o cliente expõe a lista
completa já validada. É possível fazer essa transição durante a conexão com
`full()`. Uma listagem incompleta, ambígua ou invalidada exige nova descoberta.
Uma ferramenta ausente continua ausente em ambos os modos.

A identidade inclui revisão negociada, grupos, vínculo, instruções e catálogo.
Cada listagem produz novos contratos imutáveis. Ao mudar o perfil, reconecte.
Ao receber aviso de alteração, descarte a vista e solicite nova listagem fora
do receptor de mensagens. Não execute com a anterior. O cliente não guarda
contextos operacionais para reutilização. O `DiscoveryCache` do servidor
continua dedicado às observações do workspace. A seleção local não aprova
efeitos nem suprime as verificações atuais do servidor.

A recuperação automática do exemplo cobre somente `pending` sobre um contexto
de inventário com diagnóstico de releitura. Há no máximo uma releitura e uma
repetição, ambas na seleção original. Janela, identidade e referência devem
coincidir em um alvo único, com avanço apenas da geração do inventário.
Um segundo conflito encerra a tentativa. Falhas de entrada, contexto de
worktree, preparação persistente e execução incerta nunca acionam esse caminho.
Confira os [limites por host](host-compatibility.md#descoberta-progressiva-por-host).

### Descoberta e recuperação pelo MCP

**A ferramenta `work_context`** recebe `request`. Em servidor vinculado,
liste as demandas da janela com a chamada abaixo.

```json
{"request":{"schema_version":"1","action":"list"}}
```

Uma lista vazia é um resultado válido para a consulta. Nunca crie uma demanda
para testar acesso. Para inspecionar uma demanda, substitua o marcador
abaixo pelo `work_id` de um item retornado. Sem vínculo, acrescente a
`window` selecionada dentro de cada `request`. Com vínculo, omita a janela
ou informe exatamente a mesma.

```json
{"request":{"schema_version":"1","action":"status","work_id":"<work_id retornado>"}}
```

Para verificar a criação de um destino sem criar demanda, envie
`{"request":{"schema_version":"1","action":"readiness","project_ref":"<referência do inventário>"}}`.
Se já tiver a demanda, acrescente `project_ref` ao `status`. Nesse caso,
`work_id` continua obrigatório e o diagnóstico vem em `readiness`. A seleção
focal limita os destinos e vínculos ao projeto. Sem esse campo o formato
anterior de `status` permanece disponível.

- No `status` focal, `project_match=confirmed` requer ao menos um destino ou
  vínculo visível no projeto. `unconfirmed` exclui a demanda das opções de
  retomada local sem distinguir falta de cadastro de vínculo fora do escopo.
  A prontidão do repositório é independente dessa correspondência.
- `mcp` informa os grupos configurados. `admitted` identifica a seleção,
  `git_available` a disponibilidade local, `repository` a identidade Git
  verificada e `worktree_dir` e `write_access` a estimativa do destino externo.
- `git_base=verified` inclui em `base` o OID do commit apontado diretamente
  pela referência local exata `refs/remotes/origin/develop`. A ausência produz
  `missing_develop`. Outro tipo de objeto produz `invalid_git_revision`.
  A atualidade remota, a aprovação de proposta e o destino de edição nativa
  permanecem `not_verified` nessa consulta. Em `missing_develop`, solicite
  intervenção do operador antes de preparar uma nova worktree.
  O destino já preparado conserva sua própria base e validação.
- `next` indica a ação sugerida. Sem destino, `operator_prepare` só orienta a
  criação administrativa quando solicitada explicitamente. Uma consulta de
  retomada não pede a criação. Não existe contexto de edição até a preparação.
  Siga [`targets[].next`](../how-to/parallel-work.md#decidir-sobre-a-reserva)
  para cada destino. Confira `reason`, `occupied`, `expired`, o papel
  da sessão e a validade da proposta na tarefa. A resposta não autoriza efeitos.

| Identidade | Uso |
|---|---|
| `request_id` | Idempotência de uma solicitação de criação ou participação. Repetir com dados incompatíveis gera conflito. |
| `session_ref` | Participação declarada. A conexão e o chat não autenticam participantes. |
| `work_id` e `worktree_ref` | Demanda e destino físico vinculado, respectivamente. |
| `inventory_generation` e `revision` | Geração da seleção e revisão do checkout observado. |
| `generation` | Geração da reserva. Um novo titular exige novo contexto, inclusive no retorno ao anterior. |
| `proposal_revision` e `proposal_digest` | Revisão da proposta de `task_id` e identidade do conteúdo congelado para aprovação. |

**O argumento `work_context`** de uma ferramenta de projeto recebe um objeto
`context` devolvido pelo servidor. Reutilize-o sem montar identificadores.
Na janela vinculada, consulte `workspace_inventory(observe="auto")`, sem
`refresh`, e selecione um único projeto admitido. Use seu contexto de
inventário em `pending` quando disponível ou em `plan_list` para descobrir
planos. Esse contexto dispensa `work_id`. Para uma worktree, peça `status`
com a participação legítima em `session_ref` e confira `targets[].context`.
A autorização depende da operação, da sessão, da reserva e das verificações
atuais do serviço. `linked=false` pode identificar o checkout principal e
independe da admissão. Reavalie evidência com `validity=historical` antes
de usá-la como prova atual.

| Servidor com `parallel` | Ferramentas de projeto |
|---|---|
| Individual sem vínculo | Contexto opcional. Sem ele, permanece a rota individual configurada. |
| Individual vinculado | Contexto obrigatório da janela vinculada. Nunca substitua uma seleção inválida pelo checkout principal. |
| Ecossistema sem vínculo | Envie o `project_ref` de `ecosystem_projects` ou `project_resolve`. Ao enviar contexto, use a referência desse mesmo contexto de janela. |
| Ecossistema vinculado | Envie o contexto e o `project_ref` correspondente. A seleção respeita o registro e a admissão na janela. |

Sem `parallel` não há vínculo, ferramenta de demanda ou argumento de contexto.
O [catálogo por perfil](host-compatibility.md#grupo-mcp-parallel) inclui
`pending` com `operations` ou `tasks`. Cada fluxo conserva o contrato v1
da sua entrada. `prepare`, `task_prepare` e `consultation_prepare` recebem,
respectivamente, pedidos de operação, tarefa delimitada e consulta externa.
`consultation_verify` recebe propostas de citações. `plan_register`,
`plan_record` e `ecosystem_plan_status` recebem plano, registro e plano
transversal. Para `plan_status` reutilize o handoff devolvido ou selecione
referências documentais revisadas conforme a vista. Os resumos de tipos,
campos e discriminadores não substituem a validação integral da aplicação.

O diagnóstico identifica o argumento e o local no contrato. Em
`request.changes[].content`, complete o item de `changes` que perdeu
`content`. Adicioná-lo na raiz viola `additionalProperties`. Para
`request.remote.connection_id`, corrija o objeto `remote`. Em
`request.previous.handoff`, recupere a referência completa devolvida
pelo servidor. `[]` identifica um elemento de lista e `*` uma entrada
de mapa, sem reproduzir índices ou chaves da instância.

Siga a variante da ação no catálogo ativo. Sem `collaboration`, omita
os campos de plano de `claim`. Sem `documents`, omita referências opcionais.
Um handoff completo conserva a lista obrigatória vazia nesse perfil.
Nunca edite evidência recebida para contornar uma capacidade desabilitada.

| Falha | Conduta do consumidor |
|---|---|
| Versão, campo ou argumento incorreto | Corrija a entrada pela regra indicada e pelo catálogo ativo. `operator_action_required=false` com `retryable=false` exige mudança na chamada. |
| `inventory_conflict` em leitura com recuperação indicada | Faça no máximo uma releitura e uma nova tentativa da leitura original conforme a origem abaixo. Pare diante de ambiguidade, mudança de identidade, segundo conflito ou efeito incerto. |
| `workspace_busy` em leitura segura | Aguarde e tente uma vez no mesmo contexto. A indisponibilidade genérica de um serviço não basta para repetir. |
| Janela, projeto ou worktree divergente, aprovação pendente ou efeito incerto | Pare. Confirme o destino e o estado original com o operador. Preserve a aprovação exata e reconcilie a incerteza antes de prosseguir. Nunca repita efeitos automaticamente. |

**Cancelamento de leituras.** Em `work_context` com `request.action="handoff"`
e em `consultation_verify`, o Git local pode estar validando a worktree.
Uma notificação `notifications/cancelled` com o `requestId` original sinaliza
apenas aquela leitura. O fechamento normal do stdio sinaliza as leituras
ativas da conexão. A confirmação pode preceder a liberação dos arquivos.
Veja os [limites do cancelamento](../../benchmarks/README.md#cancelamento-de-leituras-na-revisão-do-pr-31).

Para essas duas operações, `inventory_conflict` e `workspace_busy` continuam
exigindo intervenção do operador (`operator_action_required=true`,
`retryable=false`). Pare e confira o estado original. As instruções de
releitura abaixo só se aplicam quando o diagnóstico indicar essa recuperação.

**Janela de recuperação.** Com vínculo, omita `window`. Sem vínculo, passe
explicitamente a janela original na releitura. Omiti-la pode consultar outra
janela antes mesmo da comparação de identidade.

| Origem do conflito | Releitura e condição para prosseguir |
|---|---|
| Ferramenta de projeto com contexto de inventário | Consulte `workspace_inventory` com `observe="auto"` e, sem vínculo, `window` de `work_context.window`. Exija uma única correspondência de janela, `project_ref` e `project_id`. |
| Ferramenta de projeto com contexto de worktree | Consulte `work_context` com `request.action="status"`, versão 1, os mesmos `work_id` e `session_ref` e, sem vínculo, `request.window` de `work_context.window`. Em `targets[].context`, confira também janela, `project_ref`, `worktree_ref`, `revision` e `generation` da reserva. |
| `work_context` com `list`, `status` ou `integration` | Observe o inventário com `observe="auto"` e, sem vínculo, `window` de `request.window`. Confirme a seleção e repita o mesmo `request` integralmente. |
| `workspace_inventory` sem atualização | A única repetição com os mesmos argumentos já é a releitura. Preserve a janela original, inclusive se foi omitida. Se a observação já fazia parte de uma recuperação, pare. Nunca repita `refresh=true`. |
| Outras leituras sem contexto | Com vínculo, observe o inventário da janela vinculada, confira a seleção e repita a leitura sem mudar os argumentos. Sem uma janela identificável, pare e confirme com o operador. |

Somente as ferramentas de projeto recebem o argumento `work_context`.
Reutilize o contexto único devolvido, sem reconstruí-lo. Apenas
`inventory_generation` pode avançar. Preserve também o `project_ref`
do argumento de ecossistema. A recuperação não se aplica a mutações,
reservas, aprovações ou efeitos externos.

O servidor responde uma vez por chamada. O limite de recuperação cabe ao
cliente. O erro mantém `code`, `message`, `component`, `remediation`,
`retryable`, `operator_action_required` e `correlation_id` em
`structuredContent.error`. O texto inclui o código e a orientação segura.
As métricas opcionais usam a mesma correlação, sem registrar argumentos.

### Identidade e alcance da edição

O JSON de reserva no índice de coordenação v1 guarda em `claim` a seleção
original. Inclui demanda, projeto, worktree, revisão do vínculo, identidade
física do banco e diretório, sessão, geração e modalidade. Para tarefas,
conserva o ID lógico e, quando aplicáveis, versão esperada dos fatos e
referências de plano e proposta com ID, revisão e digest. O titular, a geração
atual e a expiração evoluem separadamente. Somente o pedido original pode
ser repetido antes de uma transferência ou recuperação. `renew` altera o
prazo. `release` remove o escopo ativo e avança a geração. Registros antigos
ocupados sem `claim` exigem [recuperação](../how-to/recovery.md#reserva-anterior-sem-identidade-completa).

As entradas abaixo convergem em `GovernanceService` sob o lock do destino.
As condições indicadas são adicionais à política, ao vínculo do projeto,
às aprovações e ao controle de versão. O operador usa a CLI para aprovar
ou resolver. Essas duas ações ficam fora do MCP.

| Entradas CLI e MCP | Métodos da aplicação | Regra em worktree coordenada |
|---|---|---|
| `prepare`, `approve`, `execute` e variantes de consulta externa | `prepare`, `approve`, `execute` | Efeitos avulsos exigem reserva geral. A leitura local `workspace.read` com efeito `read` usa o contexto sem reservar escrita. |
| `task prepare/approve/execute`, `task_prepare`, `task_execute` | `prepare_task`, `approve_task`, `execute_task` | Reserva geral ou proposta exata da tarefa reservada. Os runs filhos executam pelo fluxo da proposta. |
| `plan register/record`, `plan_register`, `plan_record` | `register_plan`, `record_plan` | Na reserva específica, a revisão vinculada e os fatos da tarefa selecionada. |
| `reconcile`, `task reconcile`, `task_reconcile`, `consultation_reconcile`, `resolve` | `reconcile`, `reconcile_task`, `resolve` | Recuperação do efeito existente pelo titular e geração atuais, inclusive após expiração. |

Na [descoberta por MCP](../how-to/workspace-discovery.md), a atualização
distingue `projects`, `candidates`, `pending`, `outside_policy` e `suspended`.
`operator_action` orienta a prévia local quando houver candidatos. O digest
confirmável vem da CLI. A alteração da composição revisada exige nova prévia.

Em `observe="auto"` ou `"force"`, os contextos autorizados permanecem
em `projects` e as suspensões em `suspended`. O objeto `observation` v1
contém `source`, `coverage`, `available`, `cached`, `changed`, `issues`,
`changes` e `operator_required`. A cobertura vale para a fonte consultada.
Uma observação indisponível pode retornar `changed=false` sem comprovar
estabilidade. Uma ausência parcial não encerra a autorização.

Em uma consulta inicial da janela sem contexto suficiente use `auto`.
Uma leitura nova explícita ou um alvo desconhecido pede `force` uma vez.
`{}` e `off` omitem `observation`. `refresh` pode publicar alterações e
fica fora desse fluxo. `available` refere-se à disponibilidade da fonte.
`cached=false` indica leitura sem reuso. Mesmo com `coverage=complete`,
`source=inventory` descreve o arquivo configurado e não comprova abertura
dos projetos na IDE. Nenhum desses modos de observação admite candidatos.

| Evidência | Interpretação |
|---|---|
| `new_candidate`, `previously_admitted` | Rever nova admissão ou reativação de um vínculo. Nenhum desses itens fornece contexto. |
| `module_added`, `module_removed` | Diferença em relação à sincronização, com contagem. A remoção exige cobertura completa. |
| `not_observed` | Projeto ainda autorizado que faltou na resposta. Confira cobertura e disponibilidade. |
| `identity_changed`, `ambiguous`, `outside_policy`, `pending`, `unavailable` | Verificar o código em `reason`. A observação não corrige o problema. |
| `worktree` | Consultar `work_context` com a ação `status` da demanda e confirmar a worktree e a sessão. |

`modules=true` acrescenta `modules`, que associa aliases a caminhos
relativos observados. Quando o cliente indica um arquivo ou diretório
local, `target` pode retornar `resolved` com um alias, `worktree` com
`work_id` e `worktree_ref`, ou um impedimento. O agente seleciona o
contexto de cada projeto solicitado em `projects`. Um alvo sinalizado
como worktree exige a rota própria da demanda.

Os schemas JSON Schema 2020-12 ficam em
[`src/aag/contracts/v1/`](../../src/aag/contracts/v1/) e são distribuídos no
wheel. A validação usa os recursos empacotados; não depende de buscar schemas
na rede.

| Contrato | Responsabilidade |
|---|---|
| [`doctor`](../../src/aag/contracts/v1/doctor.schema.json) | Contexto efetivo, instalação, inventário e itens de diagnóstico com evidência, impacto e recuperação. |
| [`project_resolution`](../../src/aag/contracts/v1/project_resolution.schema.json) | Uma raiz registrada, inicializada e com identidade válida. |
| [`plan_list`](../../src/aag/contracts/v1/plan_list.schema.json) | Página de revisões mais recentes com cursor estável por ID. |
| [`plan_resume`](../../src/aag/contracts/v1/plan_resume.schema.json) | Fatos de retomada, dependências, evidências e referências para detalhe. |
| [`plan_resume_with_reuse`](../../src/aag/contracts/v1/plan_resume_with_reuse.schema.json) | Retomada v1 e cobertura da verificação da tarefa selecionada em uma única consulta. |
| [`pending`](../../src/aag/contracts/v1/pending.schema.json) | Referências operacionais históricas limitadas ao projeto. |
| [`memory`](../../src/aag/contracts/v1/memory.schema.json) | Revisão de conhecimento de engenharia com procedência, condições de validade e referências. |
| [`specification`](../../src/aag/contracts/v1/specification.schema.json) | Requisitos, regras, critérios e vínculos declarados por revisão funcional. |
| [`reviewed_document_ref`](../../src/aag/contracts/v1/reviewed_document_ref.schema.json) | Identidade exata de uma revisão no workspace correspondente. |
| `operation_request` | Identidade, capability, efeito, alvos e parâmetros do pedido. |
| `policy` | Efeitos permitidos, paths protegidos, controles e aprovação. |
| `host_capabilities` | Host, superfície, versão, plataforma, capacidades e controles declarados. |
| `authorization` | Autorização emitida pela aplicação para o digest de um pedido. |
| `decision` | Decisão `allow`, `require_approval` ou `deny`, com razões e obrigações. |
| `pack_manifest` | Identidade e caminhos exatos dos recursos de um pack empacotado. |
| [`skill_manifest`](../../src/aag/contracts/v1/skill_manifest.schema.json) | Proveniência, regras de admissão e relatório imutável de uma candidata externa. |
| `workflow` | Sequência declarativa de capabilities, skills e evidências de conclusão. |
| `run` | Pedido persistido, snapshots, estado, revisão e detalhes opcionais da resposta. |
| `operation_result` | Resultado observado, evidências, verificação e detalhes de erro. |
| `consultation_request` | Pergunta, conexão autorizada, aliases de projetos, revisões e orçamento. |
| `consultation_report` | Run, proveniência, análise consultiva e validade atual delimitada. |
| `citation_proposals` | Coordenadas explícitas propostas para referências observadas. |
| `citation_report` | Conferência suplementar de coordenadas, com origem, digest e limites. |
| `task_request` | Objetivo, revisão da proposta, alterações e checks declarados de uma tarefa. |
| `input_manifest` | Identidade e hashes dos arquivos abrangidos por uma observação de entradas. |
| `task` | Proposta preparada, aprovação, runs, conclusão histórica e verificação atual. |
| `plan` | Plano portátil por revisão, decisões e tarefas com escopo explícito. |
| `plan_record` | Acréscimo de progresso, implementação ou revisão ao plano registrado. |
| `ecosystem_plan` | Composição de planos locais exatos e dependências entre suas tarefas. |

Todos os contratos públicos exigem `schema_version` com a string `"1"`,
inclusive os envelopes `run` e `operation_result`. Essa versão é distinta
da versão do pacote e do banco. Valores aninhados também preservam a versão
de seus respectivos contratos. Campos desconhecidos são rejeitados.
Referências entre schemas são resolvidas
por um registro local empacotado, sem recuperação de schemas na rede. O domínio
aplica invariantes adicionais; validação de schema não concede permissão.

A [retomada](../how-to/session-continuity.md) e as vistas compactas são
optativas. Os contratos de pedido, autorização, resultado e os vínculos
históricos de SQLite v4 permanecem inalterados. A versão da distribuição
alimenta `--version`, o diagnóstico e as capacidades de execução. Um wheel
sem revisão comprovada não anuncia SHA. Uma troca de versão não recalcula
digests persistidos nem transfere autorização.

## Identidade de uma skill

O digest da candidata é `canonical_digest` do manifesto completo, em JSON
UTF-8 compacto com chaves ordenadas, sem escapes ASCII obrigatórios. O
`snapshot_digest` identifica o registro de aquisição. `source_digest` e
`curated_digest` identificam, cada um, um objeto com chave `resources` e a
respectiva lista ordenada por caminho. Cada texto vincula bytes, tamanho
e SHA-256. O campo `oid` conserva o identificador Git quando disponível.
Exclusões preservam caminho, tipo, tamanho e eventual OID, sem hash declarado
de bytes não obtidos. A revisão local é o digest desse inventário.

O manifesto inclui versão de admissão, licença, atribuição, método, findings
da origem e do resultado, alterações, dependências resolvidas, compatibilidade,
riscos e decisões por etapa e código. Nomes e descrições entram pelos bytes
exatos de `SKILL.md`. Datas, aprovação e revogação são fatos separados.
O [guia do operador](../how-to/skill-imports.md) descreve a validação semântica.

## Documentos de engenharia

`memory` e `specification` v1 identificam uma revisão imutável por
`kind`, `id` e `revision`. O ID tem até 96 caracteres. O documento JSON
canônico tem até 64 KiB. Uma proposta deve suceder a última revisão
esperada. O runtime observa no máximo oito arquivos relativos em `inputs`.

A referência v1 contém também o digest SHA-256 do objeto canônico
`{namespace, document, inputs}`. O namespace vincula a localização do
banco e a identidade física do workspace. Os inputs são observações locais
e o documento é portátil. Parecer, aceite, substituição e retirada são
fatos separados, vinculados à revisão e ao digest. Reabrir um documento
exportado em outro workspace não transporta o aceite.

Em uma especificação, mantenha o ID do requisito e o ID do critério dentro
dele. A comparação associa `R1/C1` às referências de evidências possivelmente
afetadas. `validation` é `not_verified`, inclusive quando há nomes de testes
ou evidências declarados. A aceitação é consultiva. Consulte o
[guia de revisão e retirada](../how-to/reviewed-documents.md).

## Colaboração

A visão optativa `plan_guidance` informa elegibilidade, dependências, bloqueios,
papel sugerido, próximo passo e classificação `engineering_risk`. A seleção
legada `next_task_id` continua separada de `selected_task_id`. A referência
`plan_handoff` transporta vínculos e IDs sem conteúdo do projeto.
`handoff_check` devolve a referência reobservada, diferenças e orientação.
Veja o [procedimento de retomada](../how-to/session-continuity.md).

O contrato fechado `plan_resume` v1 exclui `reuse`. Em
`plan_resume_with_reuse` v1, `resume` segue integralmente o schema original.
O campo irmão `reuse` segue `verification_reuse` ou vale `null` quando não há
relatório governado para a tarefa selecionada. O status compacto da tarefa
mantém seu próprio campo `reuse`.

O digest `workspace_binding` em cada check vincula o workspace e o arquivo
do banco. A ausência desse campo mantém a conclusão no histórico com
`current_verification.valid=false`. Essa mesma avaliação governa o reuso,
os registros de implementação e revisão e a validade dos pré-requisitos
locais e do ecossistema. O diagnóstico nunca autoriza repetir a operação.

### Contratos auxiliares de inspeção

| Entrada ou resultado v1 | Interpretação |
| --- | --- |
| `host_inventory` e `host_registration` | Inventário local imutável e recibo do registro por digest, vinculados ao host, origem e destino físico. |
| `host_comparison` | Comparação de duas ou três versões. Sem origem confiável, não atribui autoria das diferenças. |
| `skill_audit` | Estado do catálogo e achados por regra, gravidade e cópia conhecida. |
| `test_snapshot` e `test_integrity` | Arquivos e checks explícitos e [sinais estruturais limitados](../how-to/test-integrity.md). Não há execução dos alvos. |
| `engineering_risk` | Perfil derivado, motivos e recomendações consultivas. Nenhum pedido recebe um campo para substituir o perfil. |
| `behavior_corpus` e `behavior_result` | Casos versionados e [medições offline](../../benchmarks/README.md) com identidade do corpus, traços e controles sintéticos. |

O manifesto do pack aceita `skills[].references` opcional, com até 16 caminhos
distintos em `skills/<id>/references/<nome>.md`. O limite de leitura é
64 KiB por recurso. A [referência de planejamento](../../src/aag/packs/software-engineering/skills/planning/references/plan-contract.md)
traz um JSON mínimo. O [schema do plano](../../src/aag/contracts/v1/plan.schema.json)
fecha a estrutura em campos conhecidos, sem objetos recursivos.

### Identidade e escopo

Use `plan_id`, `task_id` e `record_id` de até 64 caracteres ASCII, iniciados
por letra ou dígito, permitindo também ponto, hífen e sublinhado depois.
`plan_revision` começa em 1 e avança um inteiro por alteração material.
O digest SHA-256 cobre o JSON canônico completo, inclusive a ordem das listas.
Uma revisão nova começa sem fatos herdados. A revisão antiga aceita leitura
e repetição idêntica de um registro já persistido.

O limite é 256 KiB de JSON canônico UTF-8, 64 tarefas e 128 arquivos no plano.
Cada tarefa declara até 32 arquivos do plano, com até 256 entradas somadas.
Use caminhos relativos portáteis e explícitos de até 512 caracteres.
As dependências em `depends_on` apontam para tarefas do plano e não podem
formar ciclos. `baseline` identifica a base declarada pelo autor. Confira
repositório, versão e permissões no host ao retomar.

No modo orientado, o runtime verifica a permissão de leitura e observa arquivos
regulares existentes de até 1 MiB cada, sem links nem caminhos protegidos.
Registre arquivos novos depois de criá-los. Para associar uma proposta
governada, use `bounded_change` com a identidade, revisão e digest exatos da
proposta já preparada. Inclua no escopo seus arquivos e entradas de checks.
O runtime acrescenta `.aag/project.yaml` ao manifesto governado.
A mesma proposta só pode ser referenciada pela mesma tarefa do mesmo plano.

### Fatos e continuidade

Cada [fato](../../src/aag/contracts/v1/plan_record.schema.json) contém
`schema_version`, `plan_id`, `plan_revision`, `task_id`, `record_id`,
`expected_version`, `kind` e `summary`. Limites de 16 KiB por fato, até 256
por revisão, 32 itens por lista de notas e 2.048 caracteres por texto.
Use a `version` global daquela revisão como `expected_version`, inicialmente
zero. Em conflito, releia o estado e confira o que mudou. Repetir o mesmo
ID e conteúdo devolve a posição original, sem renovar a evidência.

| `kind` | Dados e significado |
|---|---|
| `progress` | Resumo e lista opcional `pending`. A atualização mais recente substitui a lista e uma nova implementação encerra a pendência anterior. |
| `implementation` | O serviço observa o escopo da tarefa. Devolve `binding_digest` ligado a plano, revisão, tarefa, fato, manifesto e estado local. No modo governado exige conclusão válida. |
| `review` | Informe `implementation_id` e `binding_digest` da última implementação, `verdict`, `origin`, `findings`, `limitations` e `declared_tests`. O serviço reconfere os arquivos antes de aceitar o parecer. |

Use `PASS`, `CHANGES_REQUESTED` (com achado) ou `INCONCLUSIVE`. As origens
declaradas são `self_review`, `other_session`, `native_subagent`, `external`
ou `unspecified`. A independência permanece `unverified`. Quando disponível,
informe o hash Git completo em `git_revision` (40 ou 64 dígitos hexadecimais
minúsculos). A origem é declarada.
Testes recebidos em `declared_tests` permanecem relatos. Só o percurso
governado pode fornecer IDs em `observed_check_runs`.

O serviço deriva a identidade local da raiz física do workspace e do caminho
resolvido do [banco de estado](configuration.md#estado-de-workspace).
Sessões no mesmo workspace e banco compartilham o vínculo. Os caminhos
absolutos ficam fora do recibo e o digest do plano continua portátil.
O vínculo não autentica o autor.

Pareceres de outro workspace ou banco são recusados com
`review_binding_mismatch`. Ao copiar o banco para outro local ou abrir
registros experimentais sem vínculo local, a implementação e os pareceres
continuam no histórico, sem validade atual. Uma repetição idêntica preserva
a observação original. Para renovar a evidência, registre a implementação
com outro `record_id` e solicite novo parecer.

### Como ler o resultado

`implementation_current` indica correspondência com a última implementação.
`review.favorable` descreve o parecer, e `review.current` exige revisão do
plano vigente, implementação correspondente e observação atual compatível.
A alteração de conteúdo, uma implementação posterior ou uma verificação
indisponível impede reutilizar o parecer. O histórico mantém achados e vínculos.

O resumo distingue `implementation_pending`, `pending`, `stale`,
`review_pending`, `changes_requested`, `inconclusive` e `reported`.
Uma revisão solicitada ou já iniciada exige novo parecer favorável para
prosseguir após correções. `reported` indica progresso registrado.
A conclusão governada continua em `task status`. A primeira pendência com
pré-requisitos satisfeitos orienta a retomada, sem disparar trabalho.

Ao consultar a revisão vigente, o serviço mantém o lock do workspace durante
as observações e reconfere a revisão e a versão global dos fatos na mesma
leitura do banco. Se alguma delas mudou, a consulta devolve `revision_conflict`
sem sugerir próxima tarefa. Releia o estado, mesmo em consultas por tarefa
ou registro. Revisões anteriores continuam disponíveis como histórico.
O lock coordena clientes que usam o mesmo estado. Edições externas podem
ocorrer durante a leitura dos arquivos.

## Plano de ecossistema

O host mantém o [documento JSON](../../src/aag/contracts/v1/ecosystem_plan.schema.json)
em local autorizado. A consulta recebe o conteúdo e devolve o SHA-256 canônico
em `plan_digest`. Guarde o digest junto à referência da revisão para conferir
a retomada. A cada mudança material, avance `plan_revision` e recalcule o
digest. Sem um histórico central, a comparação com versões anteriores cabe
ao host.

| Campo | Regra |
|---|---|
| `schema_version`, `ecosystem_id` | Use `"1"` e o identificador do ecossistema selecionado. |
| `plan_id`, `plan_revision`, `objective` | Identidade, revisão positiva e objetivo transversal, com os limites do plano local. |
| `projects` | De 1 a 32 projetos distintos. Cada entrada associa `project_ref` ao recibo local exato com `plan_id`, `plan_revision` e `plan_digest`. |
| `dependencies` | Lista opcional de até 256 relações entre projetos distintos. Cada relação contém `task` e seu pré-requisito `depends_on`. Cada ponta informa `project_ref`, `plan_id` e `task_id`. |

O limite é 256 KiB de JSON canônico e 128 tarefas somando os planos.
A consulta confere as referências e os limites antes de observar evidências.
Recusa relações duplicadas, tarefas inexistentes em planos acessíveis e
ciclos que combinem dependências locais e transversais. As referências
qualificadas são locais à instalação e ao runtime. Para mudar de máquina,
registre os planos JSON portáteis e vincule os novos recibos e referências
em outra revisão. As aprovações e evidências permanecem no estado local.

### Interpretação da consulta

`projects` preserva o vínculo solicitado, a versão observada dos fatos e
os resumos das tarefas disponíveis, com a mesma procedência da consulta
local. Uma referência inválida, um plano ausente ou um digest divergente
deixa o projeto com `unavailable` e sem evidência atribuída. Uma revisão
substituída fica marcada como `plan_superseded` e só fornece histórico.

`partial` indica observação incompleta ou desatualizada, inclusive evidência
`stale`. Mesmo com `partial: false` pode haver trabalho pendente. A leitura
é sequencial por projeto (`atomic: false`), sem conclusão global.

Cada tarefa lista em `blocked_by` os pré-requisitos diretos ainda
insatisfeitos. Para liberar uma dependência, a tarefa precisa estar
`reported` no plano vigente, com os próprios pré-requisitos satisfeitos.
Uma revisão favorável obsoleta impede a continuidade em toda a cadeia,
preservando os relatos locais. `ready_tasks` sugere pendências acessíveis
sem esses bloqueios, inclusive em projetos independentes de uma falha.
Confira cada destino ao retomar. Nenhuma sugestão autoriza efeitos ou
substitui a verificação de conclusão governada.

## Pedido de leitura

```json
{
  "schema_version": "1",
  "request_id": "read-example-1",
  "capability": "workspace.read",
  "effect": "read",
  "targets": ["example.txt"],
  "parameters": {}
}
```

Os alvos das operações locais são paths lógicos relativos, com `/` como separador. Precisam apontar
para arquivos regulares permitidos no workspace. Caminhos absolutos, traversal
e links que ultrapassem a fronteira suportada são rejeitados.

Em `workspace.read`, `parameters` aceita somente o campo opcional booleano
`metadata_only`. Com `true`, cada item de `result.evidence` contém apenas
`path`, `bytes` e `sha256` dos bytes integrais até 1 MiB por arquivo. Esse
modo de preimagem recusa caminhos protegidos pela política. Omitir a opção
ou usar `false` preserva a consulta comum com trecho de conteúdo.
Use um novo `request_id` para uma nova observação, confira `succeeded` e
correlacione o caminho exato. Nunca calcule o hash sobre conteúdo exibido.
Falha de leitura ou de acesso não comprova ausência. Reserve
`before_sha256: null` exclusivamente para criar arquivo inexistente.

## Pedido de escrita

```json
{
  "schema_version": "1",
  "request_id": "create-example-1",
  "capability": "workspace.write",
  "effect": "write",
  "targets": ["example.txt"],
  "parameters": {
    "changes": [
      {
        "path": "example.txt",
        "before_sha256": null,
        "content": "Conteúdo aprovado.\n"
      }
    ]
  }
}
```

`before_sha256: null` exige que o arquivo não exista. Para alterar um arquivo,
informe o SHA-256 dos bytes anteriores, em hexadecimal minúsculo, obtido na
leitura. Os paths em `changes` devem corresponder exatamente aos `targets`,
sem duplicatas. O executor admite de 1 a 32 mudanças; cada conteúdo UTF-8
tem limite de 1 MiB. O pai do arquivo deve existir.

A verificação posterior compara os hashes dos bytes escritos. O resultado
declara `semantic_review: false` e `tests_executed: false`; essa operação não
executa testes de software implicitamente.

Uma atualização prepara conteúdo em staging e substitui o arquivo existente
por `replace`. A criação de um arquivo novo usa criação exclusiva (`O_EXCL`)
para não sobrescrever um arquivo criado concorrentemente. Uma interrupção
durante a criação pode deixar conteúdo parcial; o readback e a reconciliação
determinam o resultado observado. Não há atomicidade entre vários arquivos.

## Pedido de verificação por comando

```json
{
  "schema_version": "1",
  "request_id": "check-example-1",
  "capability": "process.execute",
  "effect": "execute",
  "targets": ["test_calculator.py"],
  "parameters": {"check": "focused-tests"}
}
```

O check precisa estar definido no manifesto. `prepare` associa o pedido ao
`argv`, timeout e digest da configuração. A aprovação se refere a esse pedido
enriquecido. `targets` identifica o escopo declarado; não limita por si só
as permissões do processo. O comando herda o acesso do operador no SO.

## Controles adicionais

O pedido pode incluir `required_controls`, uma lista sem duplicatas. Se o
host não declara um controle exigido, a política deve negar a operação. O
cliente não pode converter uma capability ausente em autorização adicionando
um campo à mensagem.

`external_write` é suportado para `knowledge.query`. Representa transmissão
da pergunta, possível histórico e consumo de quota, sem autorizar upload,
alteração ou exclusão de fontes. Outras capabilities não recebem suporte
remoto pela presença dessa enumeração.

## Consulta governada

O pedido público `consultation_request` exige `schema_version`, `request_id`,
`task_id`, `connection_id`, `project_ids`, `target_revisions` e `question`.
`task_revision`, `mode`, `previous_run_id` e `budget` são opcionais.
Veja o [payload completo](../tutorials/knowledge-consultation.md).

| Campo | Regra |
| --- | --- |
| `request_id` e `task_id` | De 1 a 128 caracteres, conteúdo não vazio e sem controles. |
| `task_revision` | Inteiro positivo; correlação, sem criar tarefa executável. |
| `connection_id` | Alias de conexão local confiável. |
| `project_ids` | De 1 a 16 aliases únicos, presentes na allowlist da conexão. |
| `target_revisions` | Exatamente uma revisão por projeto selecionado: commit completo de 40/64 hex ou snapshot local sem commit. |
| `question` | Texto não vazio; até 65.536 caracteres no schema e teto UTF-8 adicional da conexão. |
| `mode` | `current` por padrão; `historical` também exige correspondência exata de revisão. |
| `previous_run_id` | Continuação de resposta observada na mesma tarefa, revisão, configuração e escopo. |
| `budget` | `timeout_seconds`, `max_output_bytes` e `max_calls` (1 a 101, incluindo o envio) limitados pela conexão. |

A aplicação transforma esse documento em uma `OperationRequest` de
`knowledge.query`, `effect: "external_write"`, `targets: []` e
`remote: {connection_id, destination_id, collection_ref, source_ids}`.
O operador configura conexão e destino. O catálogo resolve a coleção e de
1 a 256 fontes distintas. As referências são opacas, com até 512 caracteres,
sem espaços ou controles. A entrada genérica também precisa corresponder
a essa seleção. O modelo não escolhe referências arbitrárias.

O digest cobre pergunta, orçamento, destino, identidades e capacidades dos
adaptadores, configuração efetiva, fontes, revisões, continuação e controles. O serviço exige
`remote_scope`, `source_provenance`, `response_budget` e
`result_observation`, além da aprovação exata. Campos remotos não alteram
o digest de operações locais que os omitem.

Repetir `request_id` com o mesmo pedido preserva idempotência. Mudar o
conteúdo exige outra identidade; não reutilize uma autorização para uma
pergunta ou seleção diferente.

## Resposta consultiva e atualidade

`consultation_report` contém `status`, `run` e `consultation`. Este último
informa tarefa/revisão de correlação, digests de pergunta e escopo, `provider`, `catalog`,
proveniência, análise ou `null` e `authority: "consultative_only"`.
O resultado histórico fica em `run.result`.

`current_verification` declara `kind: "configured_sources_and_cited_files"`,
`valid`, `reasons` e `observed_at`. O status revalida a configuração e as
fontes, e confere novamente as citações armazenadas. Uma referência antes
confirmada que deixou de corresponder acrescenta `cited_content_changed`.
O histórico continua preservado; essa observação não verifica todo o HEAD
nem garante que todas as referências tenham coordenadas confirmadas.

`analysis` conserva resposta, citações, `continuation_ref` opcional, truncamento, lacunas e
métricas. `semantic_support` é `not_evaluated`. O orçamento limita JSON UTF-8
de resposta e citações após metadados locais; não promete limite de mensagem
de transporte, memória do SDK ou cobrança.

O progresso fica em `run.result.verification.adapter_progress`. A reserva
vincula `request_digest`, `deadline`, `phase`, `call_count` e `handle`
quando observado. A extensão `details` pertence ao adaptador. Estado sem
identificador recuperável não permite novo envio. O formato experimental
de `d153dcf` tem [tratamento explícito](../how-to/governed-knowledge.md).

## Coordenadas propostas

`citation_proposals` contém `schema_version: "1"` e de 1 a 64 entradas em
`citations`. Cada entrada exige `source_id`, `quoted_text`, `path`,
`start_line` e `end_line`; `repo_identity` e `citation_number` são opcionais.
O documento completo é limitado a 128 KiB. Semântica de paths, spans e
literais está na [referência de fontes](knowledge-sources.md).

Só uma consulta `succeeded` com resposta observada aceita a conferência
suplementar. O ID e, quando informado, o número precisam aparecer nas
referências persistidas; caso contrário a citação permanece não confirmada.
O manifesto usado é o congelado no pedido e o hash local precisa coincidir.

`citation_report` associa `run_id`, `request_digest` e `proposal_digest` às
citações conferidas, com `observed_at`, `truncated` e `citations_omitted`.
`coordinate_origin: "caller_proposal"` distingue coordenadas propostas das
referências brutas. O relatório não altera o run nem persiste um novo check.
Sua autoridade continua consultiva; é necessário repetir a leitura para
observar mudanças posteriores.

## Pedido de tarefa bounded-change

Uma tarefa reúne alterações e checks em uma proposta revisável. O exemplo
abaixo pressupõe que `test_calculator.py` e o check `focused-tests` já existam;
`calculator.py` será criado pela alteração:

```json
{
  "schema_version": "1",
  "task_id": "create-calculator",
  "proposal_revision": 1,
  "objective": "Criar a função de soma e verificar seu comportamento focal.",
  "workflow": "bounded-change",
  "changes": [
    {
      "path": "calculator.py",
      "before_sha256": null,
      "content": "def add(left, right):\n    return left + right\n"
    }
  ],
  "checks": [
    {
      "name": "focused-tests",
      "inputs": ["calculator.py", "test_calculator.py"]
    }
  ]
}
```

Todos esses campos são obrigatórios. `proposal_revision` é inteiro positivo
e a primeira proposta de um `task_id` usa 1. A mesma identidade com o mesmo
conteúdo é idempotente; ela não pode designar outro pedido. Uma nova proposta
usa a revisão seguinte e substitui a anterior como atual, preservando seu
histórico. Uma autorização não é transportada para a nova revisão.

`changes` usa as mesmas pré-condições e conteúdos da escrita estruturada.
`checks[].name` referencia a configuração confiável do projeto; `inputs`
declara arquivos de código, testes e configurações relevantes. O serviço
forma um manifesto conservador unido com todas as alterações, todos os inputs
e `.aag/project.yaml`. Não descobre dependências transitivas.

Na proposta normalizada, `operations` contém os pedidos exatos dos runs,
`input_manifest` registra a situação anterior e `expected_manifest` identifica
o conteúdo esperado após a aplicação. O digest da proposta vincula os pedidos
e essas entradas. O comando efetivo e seu timeout estão resolvidos antes do
aceite. Mudanças de entradas relevantes invalidam o vínculo; não atualizam
automaticamente uma autorização existente.

Nos checks gerados pela tarefa, `targets` delimita os arquivos alterados.
Os inputs de evidência podem incluir outros arquivos somente para observação;
incluí-los no manifesto não concede autorização para modificá-los. O processo
continua herdando permissões do SO, sem sandbox do AAG.

Cada `input_manifest` contém `schema_version: "1"` e `files`, com entradas
`path`, `exists`, `sha256` e `bytes`. Um arquivo ausente tem `exists: false`,
hash `null` e zero bytes; isso representa uma pré-condição de criação, não
um arquivo vazio existente. Os paths são ordenados e a identidade deriva do
conteúdo canônico do manifesto. A observação admite até 257 arquivos e 1 MiB
por arquivo nesta entrega.

## Resultado de tarefa

O relatório apresenta `proposal_digest`, `proposal`, `approval`, `runs`,
`completion` e `current_verification`, além da identidade e do estado. Cada
item de `runs` contém `position`, `role` (`apply` ou `verify`) e o `run` completo.
`approval` identifica o aceite da proposta; cada run mantém sua autorização
exata derivada desse aceite.

Quando a tarefa termina com evidência suficiente, `status` é `completed` e
`completion` contém:

- `schema_version: "1"` e `kind: "bounded_change_v1"`.
- `task_id`, `proposal_revision` e `proposal_digest`.
- `manifest_digest`, `run_ids` e `verified_at`.

Essa conclusão é histórica. `current_verification` informa `valid`, `reasons`,
`observed_at` e `manifest` (ou `null` quando indisponível). Um `completion`
presente não garante `valid: true`: alterações posteriores, nova proposta ou
evidência insuficiente precisam permanecer distinguíveis.

O sucesso de uma escrita por hash não substitui o resultado observado dos
checks exigidos. Um relato manual do operador também não é evidência de teste.
Um check que modifica inputs abrangidos não produz verificação válida daquele
conteúdo. Veja [a explicação do ciclo](../explanation/bounded-change.md).

## Resultados e interpretação

O resultado local associa tentativa, pedido, autorização e evidência. O campo
`verification.kind` identifica o que foi observado: conteúdo de arquivo,
hash, comando nomeado ou relato do operador. A evidência deve ser interpretada
nesse limite. Veja [fronteiras de confiança](../explanation/trust-boundaries.md).

## Bibliotecas, delegação e procedência

Os [schemas v1](../../src/aag/contracts/v1/) são fechados e resolvidos no pacote.

| Contrato | Significado |
|---|---|
| `module_manifest`, `module_resource` | Índice de até 256 recursos com versão, origem, revisão, compatibilidade, SHA-256, capacidades e dependências. Raiz plana com índice de até 256 KiB e corpo de até 16 KiB. |
| `delegation_request` | Papel, objetivo, aceite, restrições, limitações, até 32 arquivos e três skills. Plano e tarefa são opcionais em conjunto. Até 12 KiB. |
| `delegation_context` | Até 24 KiB com digest canônico dos demais campos, projeto físico, política, escopo, referência Git quando disponível e handoff aplicável. |
| `delegation_result` | Até 12 KiB de retorno consultivo com referências, origem declarada, escopo, testes e achados. `runtime_observation` fica reservado a verificações de identidade pelo runtime. |
| `review_requirement` | Requisito opcional e versionado da tarefa. Faz parte do digest do plano. |
| `review_provenance` | Origem, confirmação explícita, validade, veredito, identidade examinada e digest do registro. Disponível no detalhe da revisão. |

A CLI local expõe em `modules doctor` os recibos pendentes da seleção ou
dos arquivos nativos em `pending`. Para uma operação incompleta o código
de saída é 1. Uma publicação com destinos sobrepostos indica
`module_recovery_required`. A consulta usa os recibos privados do onboarding
e não adiciona ferramentas MCP. O custo dessa inspeção e da verificação de
sobreposição depende da quantidade de recibos locais.

Na prévia de `modules rollback`, `effective` vincula ao `plan_digest` a
origem (`project`, `user` ou `default`), a identidade da seleção, o perfil,
o digest e os IDs efetivos a restaurar. A identidade padrão é nula.
O runtime revalida aprovações, limites, capacidades, digests e dependências
dos recursos reativados antes de desfazer arquivos.

A entrada pública `plan_record` aceita fatos manuais v1. A propriedade
`delegation` é exclusiva do histórico gerado pelo runtime. Para registrar
um retorno, entregue o contexto e o resultado a `delegation record`.
O runtime compara o recorte com o estado observado, confere as evidências
da tarefa e calcula a procedência sob o lock do workspace. A versão vem
do handoff. Uma retransmissão idêntica recupera a posição original.
O relato do emissor, inclusive `host_observation`, não é autenticação.
O CAS continua usando `expected_version` e `record_id`.

Em `resume` e `resume_with_reuse`, a tarefa com independência obrigatória
expõe `review_required: true` e preserva o formato fechado da tarefa v1.
A exigência completa permanece no plano canônico, no digest e na consulta
`full` da tarefa. As visões legadas preservam `unverified`.
O novo requisito se reflete no estado `review_pending`, nos pré-requisitos
locais e entre projetos e na retomada. `pending` indica referências históricas.
Revalide o conteúdo com `plan_status` antes de agir. Transferir um plano
preserva o requisito e descarta observações e decisões locais.

`module_read()` lista até 32 entradas. Para evitar que clientes substituam
uma resposta longa por um ponteiro, o servidor pode reduzir a página
conforme o tamanho do JSON em UTF-8. Cada entrada é indivisível. Uma entrada
grande com seus metadados pode exceder o orçamento, assim como uma leitura
de corpo. Não calcule o deslocamento a partir de um tamanho fixo.
Use `next_offset` em `offset` junto
de `selection_id` igual ao valor retornado em `selection`. Para obter um
corpo, envie esse ID da seleção e `resource`. Para um prompt inclua
`parameters`. Outra forma de leitura recebe `context` e um `detail`
opcional de delegação. Uma conexão ou rota diferente exige nova seleção.
As dependências usam os mesmos IDs substituídos em todas as páginas e na
leitura de corpo. A lista consulta índices e aprovações. O corpo e suas
dependências são conferidos no acesso. O catálogo MCP permanece estável. A API de prompts nativa exigiria
descoberta e atualização adicionais por cliente. A CLI e a consulta
única bastam para visualização e cópia sem pressupor esse suporte.
