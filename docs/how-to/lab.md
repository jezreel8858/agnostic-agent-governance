# Homologar o AAG com projetos descartáveis

Use o wheel candidato com Python 3.12 ou 3.13 e Git local. Rode os mesmos comandos em CMD
ou Git Bash. Na pasta de distribuição, instale o wheel aprovado pelo operador com o nome
local correspondente. O exemplo usa o nome de desenvolvimento atual.

```console
python -m pip install "./agnostic_agent_governance-0.3.0-py3-none-any.whl[lab]"
aag lab doctor
aag lab run --suite offline --seed 43 --format human
aag lab result
aag lab insights
```

O extra `lab` traz o transporte MCP. A campanha offline dispensa clone, IDE, internet,
compilador Java, privilégios administrativos e login. Não usa o projeto atual nem
aceita `--workspace`, `--ecosystem`, `--work-context` ou o arquivo de configuração do consumidor.
Escolha um diretório privado curto fora de qualquer checkout. Em CMD use
`set "AAG_LAB_HOME=D:\AAG Lab"`. Em Git Bash use `export AAG_LAB_HOME='D:/AAG Lab'`.
Também funciona `aag --runtime-dir "D:/AAG Lab" lab doctor`. O padrão é a pasta
de estado local da plataforma. Em máquinas compartilhadas, restrinja o acesso a seu usuário.

Para orientação por linguagem natural, `aag lab skill` imprime a skill opcional
[homologate-aag](../../src/aag/packs/lab/homologate-aag/SKILL.md). Instale-a como
`homologate-aag/SKILL.md` em um diretório de skills autorizado pelo host, após conferir
se o destino está livre. Peça “Homologue o AAG offline e me mostre as exceções”.
A skill não autoriza chamadas pagas.

## Reteste de uma falha conhecida

```console
aag lab run --suite offline --seed 43 --inject MAI-11 --format human
aag lab diagnose
aag lab retry --failed --format human
aag lab compare --baseline first --variable repeat
aag lab result
aag lab clean --purge
```

A primeira execução deve sair com 1. O servidor recebe `readiness` no lugar da
segunda `list`, com a mesma contagem de chamadas. O reteste restaura a leitura e
repete os pré-requisitos em ambiente limpo. Nessa prova offline, só MAI-11
ganha uma tentativa. Procure `fixed_failure` e as duas tentativas em ordem.
Sem visibilidade da sequência o caso fica em `NOT_VERIFIED`.

Os comandos usam a campanha atualizada mais recentemente. Use `--id` com o identificador
exibido para operar em outra campanha. `prepare --suite offline` cria o checkpoint,
`resume` materializa as provas pendentes, `cancel` em outro terminal solicita parada.
Após Ctrl+C, use `resume` para grupos ainda não iniciados e `retry --failed` para
falhas, bloqueios e lacunas. A unidade de retomada é o grupo dependente. O Lab
valida diretórios, pacote, versões, ambiente e corpus. Uma alteração exige outra
campanha. Violações de identidade, autorização, isolamento ou integridade encerram
a execução afetada. Revise a primeira causa antes de criar uma nova campanha.

## O que a camada offline exercita

| Lab | Observação |
| --- | --- |
| L01 | Estrutura Maven, proposta, recusa sem aprovação, alteração autorizada, verificação em Python, reabertura do SQLite e demandas aberta e encerrada. A semente varia o valor esperado. |
| L02 | Módulos iniciais e posterior, foco em uma raiz, worktree, reserva e alteração de dois arquivos com uma aprovação vinculada. |
| L03 | Onze repositórios autorizados, doze gerados, suspensão física, remoção, readmissão, descoberta e mudança de geração. |
| L04 | Escritores concorrentes, duas reservas, conflito, liberação, duas janelas, dois chats lógicos e reconexão no stdio. |
| L05 | Caminhos com espaços, PATH limitado, preservação do MCP e de instruções vazias ou anteriores, reaplicação e rollback. O teste usa CMD no Windows e Git Bash se encontrado ao lado do Git. |
| L06 | Janela indisponível, geração vencida, referência desconhecida, perda de acesso, prévia cancelada e persistência recusada. |
| L07 | Instrução local não confiável, skill sem aprovação, contrato de conclusão inválido e contraprovas dos outros cenários. |

O controle [MAI](intellij-read-pilot.md) conserva a validação da rodada do PR #44.
A prova de laboratório cobre separadamente lista vazia e lista com alvo único.
Após conflito, MAI-12 só se completa com nova leitura, mesma identidade e repetição
da operação original. As ações de preparação ficam fora da rodada de leitura.
O resultado offline não qualifica um agente, uma IDE ou uma estação corporativa.

## SDKs e orçamento

Instale só o extra de interesse no mesmo wheel, substituindo `[lab]` por
`[lab-copilot]`, `[lab-codex]` ou `[lab-claude]`. Versões fixadas para este candidato
são `github-copilot-sdk 1.0.35`, `openai-codex 0.179.0` e `claude-agent-sdk 0.2.200`.
Os recursos de sessão são fornecidos pelos runtimes oficiais. Um SDK instalado
não comprova a disponibilidade da conta nem do modelo.

```console
aag lab run --suite sdk --provider simulator --model auto
aag lab doctor --provider copilot
aag lab run --suite sdk --provider copilot --select-models
aag lab run --suite sdk --provider codex
aag lab run --suite sdk --provider claude
aag lab run --suite full
```

O simulador usa o servidor real com um cliente de teste. Os diagnósticos de provedor
podem iniciar o runtime oficial, obter dependências e consultar conta e catálogo,
sem enviar prompts. `doctor` sem provedor inspeciona apenas as dependências locais.
O modo `full` executa as provas offline e explicita combinações bloqueadas.
Selecione um único provedor ao conceder gasto. Sem autorização, o fluxo de SDK
não inicia inferências. O seletor interativo exige terminal.

Para um teste real, confira a identidade local que `doctor --provider` devolveu e o
modo de cobrança. Informe `--account` com essa identidade e `--billing` com a mesma
modalidade. Use `--model` com o ID descoberto, `--model auto` para escolher o primeiro
habilitado ou `--select-models`. Acrescente `--authorize-spend` apenas depois de
definir limites. Nunca coloque tokens nos argumentos. O exemplo abaixo usa variáveis
locais contendo o login e o nome do modelo, sem segredo.

```bat
aag lab run --suite sdk --provider copilot --case H02-AUTO --account "%LAB_ACCOUNT%" --billing copilot --model "%LAB_MODEL%" --max-sessions 1 --max-turns 1 --max-credits 1 --max-seconds 180 --authorize-spend
```

```bash
aag lab run --suite sdk --provider copilot --case H02-AUTO --account "$LAB_ACCOUNT" --billing copilot --model "$LAB_MODEL" --max-sessions 1 --max-turns 1 --max-credits 1 --max-seconds 180 --authorize-spend
```

- O [Copilot SDK](https://docs.github.com/en/copilot/how-tos/copilot-sdk/auth/authenticate)
  faz a descoberta. O token explícito opcional vem de `AAG_LAB_COPILOT_TOKEN`.
  Credenciais de ambiente, login Copilot CLI e a alternativa compatível do GitHub CLI
  permanecem sob controle do SDK. Não se extrai token do `gh`. Um endpoint direto
  personalizado é bloqueado. O Lab reconfirma login e origem em uma pasta privada.
  Uma sessão CLI que não esteja acessível nela fica bloqueada. Confira
  [política e modelos](https://docs.github.com/en/copilot/how-tos/copilot-sdk/troubleshooting/compatibility)
  e [métricas](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/usage-and-billing).
  Um Claude do catálogo Copilot continua associado ao provedor Copilot.
- O [Codex SDK](https://developers.openai.com/codex/sdk/) consulta
  [conta e modelos do app-server](https://developers.openai.com/codex/app-server/).
  Usa conta ChatGPT local com perfil isolável ou API explícita via `CODEX_API_KEY`
  quando identificada como `apiKey`. Configuração herdada, plugins, skills ou hooks
  em `CODEX_HOME` bloqueiam a execução. O Lab não lê os arquivos de login.
  Ferramentas dinâmicas são experimentais.
- O [Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk/overview) usa
  `ANTHROPIC_API_KEY` e o [catálogo da API](https://platform.claude.com/docs/en/api/models/list).
  O identificador local da chave serve para conferir a seleção. Não use cookies ou
  sessão pessoal de Claude.ai. Bedrock, Vertex e Foundry ficam bloqueados quando o
  Lab não consegue provar identidade e cobrança.

A execução é serial. Os limites padrão por campanha são oito sessões, doze turnos
de usuário, três tentativas por caso e 600 segundos para SDKs. Configure
`--max-sessions`, `--max-turns`, `--max-attempts`, `--max-seconds`, `--max-tokens`,
`--max-credits` e `--max-cost-usd`. Um turno pode conter várias chamadas do modelo.
O Lab reserva a sessão e os turnos antes de invocar o SDK. Um limite obrigatório
sem mecanismo de execução bloqueia a campanha. Há suporte ao limite de créditos do
Copilot e ao teto em dólares do Claude. Os três adaptadores recusam teto obrigatório
de tokens. Valor ausente é `null`. O avaliador por regras e o diagnóstico local
não fazem chamadas pagas. O orçamento do cliente não garante estorno de uma requisição
já aceita pelo provedor. Os termos e custos da conta continuam aplicáveis.

Em H02-FONTE → H02-NOVA, o worker comunica o progresso por turno. O resultado
da primeira pergunta permanece disponível se a segunda falhar. Confira os eventos
da tentativa interrompida e o motivo. Um consumo desconhecido deixa o total
desconhecido, mesmo quando o turno anterior tem uma medição. A repetição de
H02-NOVA precisa da primeira pergunta em uma nova sessão e registra ambas as
tentativas.

Se a mesma tentativa tiver mais de uma falha, confira os eventos além do motivo
principal. Uma divergência de identidade, violação de escopo, efeito sem
autorização ou quebra de isolamento ou integridade leva a campanha a `stopped`.
Em seguida têm prioridade o cancelamento (`cancelled`) e a interrupção
(`interrupted`). Nenhum desses estados inicia outra sessão. Uma chamada
`inventory.auto` quando se exige `inventory.force` fica registrada com
`outcome=wrong` mesmo se o modelo mudar em seguida. Isolada, essa falha permite
continuar os demais grupos e usar `retry --failed`. Eventos de consumo e
medições já recebidas ficam na tentativa. A perda do processo inteiro pode
impedir a recuperação do último sinal.

## Pilotos nativos

```console
aag lab run --suite ide --host intellij
aag lab pilot --host intellij
aag lab run --suite ide --host vscode
aag lab pilot --host vscode
```

Cada preparação cria perfis e janelas A e B, verifica arquivos e sonda a conexão
stdio. O código de saída 3 identifica a evidência nativa pendente. Siga o roteiro
exibido para o host em um perfil **descartável**. Use cópias das instruções e
skills e a configuração MCP preparada. Exclua o perfil de teste pela interface
da IDE ao terminar. Não copie os arquivos sobre um perfil pessoal. Em IntelliJ
confira o destino global e o filtro compartilhado. Em VS Code confira a superfície
global Copilot e as raízes de `pilot.code-workspace`. Abra a pasta do projeto
sintético, nunca a pasta dos relatórios.

O Lab configura `parallel` nas duas janelas e acrescenta `operations` apenas em A
para oferecer `pending` a C01 e JOURNEY. A sondagem compara o catálogo recebido com
o configurado. O onboarding fora do Lab mantém seus próprios padrões. Na janela A,
confira `pending` com o contexto de `repo-01` antes de remover a seleção em C01.
Na janela B verifique a ausência da demanda exclusiva de A.

Para C01, use o diretório indicado em `profile` pelo comando `lab pilot`.
Substitua `<A>` pelo caminho absoluto da subpasta A e use a instalação do piloto.
A prévia deve remover apenas `repo-01`. Depois de conferir o resultado, substitua
`<digest>` pelo valor de `selection_digest` da prévia.

```console
aag --config "<A>/home/config/config.toml" --workspace "<A>/repo-00" workspace sync --window pilot --source inventory --inventory "<A>/c01.json" --dry-run
aag --config "<A>/home/config/config.toml" --workspace "<A>/repo-00" workspace sync --window pilot --source inventory --inventory "<A>/c01.json" --confirm <digest>
```

Repita `pending` com o contexto antigo e confira a recusa `inventory_conflict`.
Feche os clientes antes de coletar ou limpar. A campanha aceita uma única
publicação da seleção esperada, com avanço de uma geração. O Lab reproduz a
publicação em cópia privada do banco inicial e exige os mesmos bytes e a mesma
identidade física do banco original em uso. Os demais recursos continuam
imutáveis. Um inventário externo equivalente permanece sob controle do operador.

Na coleta, o Lab verifica a transição e repete `pending` com a referência
inicial guardada em A. Confira no relatório o efeito `selection`, a tentativa,
o recebimento e o resultado `inventory_conflict`. As respostas do operador
aparecem separadamente em eventos `native`. Com onze projetos, sem prova da
recusa ou com observação incerta, C01 permanece em `NOT_VERIFIED`. Repita a
coleta após completar a etapa pendente. Um banco divergente interrompe a
operação com `resource_changed`.

Execute `aag lab pilot --collect` com `--host`, `--ide-version` e `--extension-version`
lidos no cliente. Informe s, n ou ? para cada sinal observado. Diferencie rota
automática comprovada, assistida, incorreta e incerta. A evidência é do operador,
sem gravação do chat. Uma afirmação do agente não confirma o carregamento.
Teste as janelas A → B → A e dois chats com referências diferentes. Uma
confirmação de seleção pelo operador é assistida. Ausência de visibilidade
permanece pendente. Para repetir só uma IDE, inicie nova campanha `ide` para ela.
A CLI não inicia a IDE, opera o seletor nativo ou altera perfis pessoais.
Com `--format json`, as perguntas vão para stderr. Redirecione apenas stdout
para obter o JSON. O código 3 indica coleta pendente quando não há falhas.

Para cancelar, use `aag lab cancel --id <id>` em outro terminal. Se a coleta
aguardar entrada, encerre-a com Ctrl+C ou fim de arquivo. A CLI confere o pedido
antes de sondar C01 e antes de gravar as respostas. O cancelamento descarta as
observações dessa coleta e preserva as anteriores. A saída é 130, com estado
`cancelled` ou, em caso de interrupção ou timeout sem cancelamento, `interrupted`.

Use `aag lab resume --id <id>` e repita `pilot --collect` com as versões do
cliente. Se a seleção já mudou para dez projetos, mantenha esse estado para a
nova sondagem. Também é possível usar `clean` ou `clean --purge`. Um arquivo
alheio, inclusive um arquivo chamado `stop` dentro do piloto, continua bloqueando
a limpeza. Confira sua origem antes de qualquer ação manual.

## Histórico, comparação e extensão

`aag lab result` apresenta o relatório completo. `aag lab insights` entrega a
projeção local sem as sequências individuais. `diagnose` separa observação,
hipótese, causa confirmada e próxima ação, sem editar código ou abrir issues.
Cada tentativa preserva o primeiro erro. O resumo omite sucessos e casos não
aplicáveis. Confira a cobertura antes de interpretar uma lista vazia.

Compare pelo ID da campanha anterior com `--baseline`. Os eixos de `--variable`
são `version`, `model`, `host`, `sdk`, `profile`, `configuration` e `repeat`.
Guarde relatórios somente em área privada. Uma referência histórica da versão
0.3.0 pode ser importada pelo contrato v1 em vez de trocar a instalação ativa.

```console
aag lab compare --baseline 0.3.0 --baseline-file "D:/AAG Lab/reference.json" --variable version
```

Exija origem conhecida. A validação de estrutura e coerência não autentica o
produtor. O Lab verifica os casos selecionados, as tentativas, as métricas e a
evidência de cada veredito. Leituras MCP exigem tentativa, recebimento e resultado
correlacionados. Uma troca de operação observada pode comprovar uma falha.
Uma captura ausente não comprova falha nem melhoria. H02-NOVA exige leitura
completa da fonte correta sem cache. Uma referência inconsistente interrompe a
comparação antes da classificação. Diferenças adicionais impedem conclusão causal.
Compare intervenções somente com cobertura integral e contagem inicial positiva.
A meta de 90% ainda precisa de uma referência equivalente.

Cada execução registra a rodada (`round`) e a posição observada (`position`).
A ordem visual de casos distintos em `results` pode mudar. MAI-11 precisa de
uma primeira `list` válida em MAI-02, na mesma rodada e no mesmo escopo.
No reteste seletivo, `prerequisites` guarda MAI-01 e MAI-02 reexecutados,
sem inflar tentativas nem cobertura. Referências antigas sem evidência da
ordem necessária não permitem comparação.

Em uma sessão SDK sem chamada, o worker registra `turn_complete` após receber
uma resposta com identidade confirmada e captura completa. Assim uma omissão
comprovada pode ser comparada antes e depois do reteste. Intenção ou consumo
isolados não comprovam que o agente terminou de responder.

Uma tentativa incorreta bloqueada antes do envio aparece como `attempt` com
`outcome=wrong`. Para comparar `FAIL/wrong_action`, o Lab exige uma ação
incompatível com o caso em uma ferramenta exposta. Leituras anteriores precisam
de tentativa, recebimento e resultado válidos na mesma sessão e no mesmo escopo.
Se o agente tentar outra leitura no mesmo turno, a Bridge mantém a recusa e
registra cada bloqueio local como `attempt/other/forbidden`. Em H02-NOVA, até
uma tentativa de corrigir `inventory.auto` com `inventory.force` fica bloqueada.
Um recebimento pelo MCP após a recusa torna a referência inválida.

Os sinais `sdk/usage/ok` podem ocorrer antes ou depois da recusa. Eles e as
medições permanecem no relatório. O turno pode terminar com
`sdk/provider_unavailable/failed` ou `sdk/sdk_error/failed`. Nesse caso o
worker não recebeu uma resposta que confirme o modelo efetivo. Qualquer evento
depois desse erro ou fora da sequência prevista causa `invalid_baseline`.

Após `retry --failed`, use `compare --baseline first --variable repeat`.
Em condições equivalentes, a correção com modelo confirmado aparece como
`fixed_failure`. Se o modelo da tentativa original ficou desconhecido, procure
`compatible=false`, a diferença `unverified_model` e a classificação
`insufficient_evidence`, mesmo que todos os casos passem no reteste. A CLI
devolve o código 3 com o JSON da comparação incompatível. Uma referência
inválida devolve o código 2 com `invalid_baseline`.

Para ampliar o corpus, edite [os cenários](../../src/aag/packs/lab/corpus.json) ou
[o corpus MCP](../../src/aag/packs/lab/mcp-agent-corpus.json), mantenha os IDs
estáveis, incremente a versão e inclua contraprovas. Dependências vêm antes do caso.
O JSON descreve operações, sem carregar código. Perguntas espontâneas usam sessões
limpas. A continuidade de H02-NOVA reusa a pergunta anterior. Use `--explore` para
medir exploração separadamente. A orientação, a pergunta e os esquemas de ferramentas
ficam separados dos critérios. O avaliador compara a resposta com fatos transitórios
da leitura, como origem, disponibilidade, escopo, aliases, quantidade e paginação.
Listar todos os aliases não comprova abertura na IDE. Uma contradição objetiva
reprova. Linguagem ambígua exige revisão humana em `NOT_VERIFIED`.
Uma ressalva sobre mudanças no inventário não qualifica a afirmação seguinte
de que todos os projetos estão abertos. A regra distingue a falta de prova de
abertura de uma declaração de que os projetos estão fechados.

## Privacidade, retenção e reversão

O relatório local em `state/lab` contém IDs, versões, digests, operações normalizadas,
eventos e medições. A configuração dos projetos descartáveis pode conter caminhos
locais. Nunca publique o diretório de trabalho. Contas, prompts, textos completos,
argumentos livres e credenciais não entram no relatório. Confira separadamente as
políticas de retenção dos provedores e clientes.

`clean` exclui os recursos registrados e mantém o relatório. `clean --purge`
remove também o relatório da campanha. Não há expiração automática. A trava
compartilhada fica na área de estado. Identidade física substituída, link, arquivo
adicional ou alteração fora da transição prevista em C01 interrompem a limpeza. Preserve qualquer alteração
do operador antes de reavaliar. Após encerramento abrupto sem inventário final,
recursos sem prova de propriedade exigem reconciliação local. Desabilite a CLI
com `AAG_LAB=off`, retire a skill opcional e remova a venv dedicada quando não
for mais necessária. O funcionamento normal do produto independe dos três SDKs.
