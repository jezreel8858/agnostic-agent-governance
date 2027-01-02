# Homologar o AAG com projetos descartáveis

O Lab é opcional. Para instalar o AAG para uso diário, siga o
[guia de instalação](installation.md). Para qualificação, mantenha as
evidências de cada rodada vinculadas ao artefato escolhido. Preserve os
[resultados da 0.4.0](../roadmap.md#evidências-da-040) separadamente.
As campanhas comerciais permanecem suspensas e o uso de SDKs exige
autorização específica.

No Windows, comece pela [instalação isolada em CMD ou Git Bash](lab-windows.md).
Use a venv dedicada, Python 3.12 ou 3.13 e Git local. Nos exemplos `python` e
`aag` representam os executáveis dessa venv. Em CMD use `"%AAG%"` e em Git Bash
`"$AAG"` conforme o roteiro do Windows. Com o wheel de desenvolvimento já conferido
e o runtime privado definido, a sequência mínima é a seguinte.

```console
python -m pip install "./agnostic_agent_governance-0.5.0-py3-none-any.whl[lab]"
aag --version
aag distribution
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
Essa skill é um recurso do wheel e fica fora dos dois ZIPs de skills do pack.
A skill não autoriza chamadas pagas.

## Reteste de uma falha conhecida

```console
aag lab run --suite offline --seed 43 --inject MAI-11 --format human
aag lab diagnose
aag lab retry --failed --format human
aag lab compare --baseline first --variable repeat
aag lab result
```

A primeira execução deve sair com 1. O servidor recebe `readiness` no lugar da
segunda `list`, com a mesma contagem de chamadas. O reteste restaura a leitura e
repete os pré-requisitos em ambiente limpo. Nessa prova offline, só MAI-11
ganha uma tentativa. Procure `fixed_failure`, as duas tentativas em ordem,
`metrics.passed=31` e `metrics.coverage=1`. A contagem de verificados
inclui falhas. Preserve o relatório antes da [limpeza por ID](#privacidade-retenção-e-reversão).
Sem visibilidade da sequência o caso fica em `NOT_VERIFIED`.

Os comandos usam a campanha atualizada mais recentemente. Use `--id` com o identificador
exibido para operar em outra campanha. `prepare --suite offline` cria o checkpoint,
`resume` materializa as provas pendentes, `cancel` em outro terminal solicita parada.
Após Ctrl+C, use `resume` para grupos ainda não iniciados e `retry --failed` para
falhas, bloqueios e lacunas. A unidade de retomada é o grupo dependente. O Lab
valida diretórios, pacote, versões, ambiente e corpus. Se o contexto mudou,
preserve o relatório e use outra campanha para a combinação alterada.
Campanhas em `stopped`, `cleaned` ou com `session_errors` não admitem retomada
nem reteste no mesmo ID. Revise a primeira causa e respeite as autorizações
e o orçamento de cada nova tentativa.

Violações de identidade, autorização, isolamento ou integridade encerram a
execução afetada. Antes de suspender outros pilotos, verifique se dependem do
mesmo controle. A [estratégia de homologação](../explanation/homologation-strategy.md)
orienta o que repetir e quando continuar com um candidato já conferido.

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

## Simulador sem cobrança

```console
aag lab run --suite sdk --provider simulator --model auto
aag lab result
aag lab run --suite sdk --provider simulator --model auto --case H02-NOVA --max-sessions 1 --max-turns 2
aag lab result
```

Anote cada ID. Espere 7/7 na primeira campanha e 2/2 na segunda. Confira
separadamente o `PASS` de H02-FONTE (`inventory.auto`) e o de H02-NOVA
(`inventory.force`, leitura sem cache). Os eventos registram a mesma sessão,
com posições 1 e 2 na mesma rodada. O servidor MCP stdio é real e as respostas
são sintéticas. Nenhum SDK comercial é necessário.

### Inventário oferecido aos SDKs

O MCP público aceita `window`, `refresh`, `modules` e `target` além de
`observe`. No Lab, Codex, Copilot e Claude recebem apenas `observe`, uma
string opcional. Omitir o campo equivale a `off` e retorna a seleção
autorizada. `auto` permite descoberta inicial e `force` pede leitura nova.
A cobertura se limita à fonte observada. O inventário por si só não comprova
abertura na IDE.

H02-FONTE e H02-NOVA compartilham sessão e catálogo. A Bridge verifica a
operação autorizada a cada turno. Em FONTE, pedir apenas `observe=force`
gera `wrong_action`. Incluir um campo extra, mesmo `modules=false` ou
`refresh=false`, gera `unapproved_effect` antes do envio ao MCP.

### Pendências e demandas nos SDKs

Confira primeiro o catálogo da sessão e depois a operação do turno. O
servidor MCP publica as capacidades do perfil. A Bridge seleciona e
restringe as ferramentas ao abrir a sessão, depois verifica cada pedido
antes de encaminhá-lo. O servidor ainda valida o contrato de domínio e o
estado da janela.

- Em **MCP-PENDING**, consulte `workspace_inventory` com `observe=off` ou
  sem argumentos. Copie o objeto `context` do projeto solicitado, sem alterações,
  para o único argumento de `pending`, chamado `work_context`. O objeto segue
  [`workspace_context`](../../src/aag/contracts/v1/workspace_context.schema.json).
  A variante de demanda [`work_context`](../../src/aag/contracts/v1/work_context.schema.json)
  contém campos adicionais e fica fora desse cenário. O servidor usa o
  limite padrão de 10 itens. Até `limit=10` viola o escopo da sessão.
- Em **H03 e MCP-DEMANDS**, chame a ferramenta `work_context` com
  `{"request":{"schema_version":"1","action":"list"}}` para listar demandas
  da janela já vinculada. Omita `window`, `reference`, `limit` e `after`.
  Essa sessão só oferece a ação `list`.

Em ambas as listas, `has_more=true` indica que há itens além dos exibidos.

O esquema de `pending` descreve a forma do contexto. A Bridge exige também
que o inventário da sessão atual tenha retornado o contexto do projeto
solicitado. Um valor de sessão anterior é insuficiente sozinho. Após nova
leitura autorizada, a Bridge aceita uma cópia de valor idêntico.

Use o ID da campanha em `result` e `diagnose` para conferir as leituras.
Espere dois recebimentos em MCP-PENDING e um em cada caso de demandas.
Na [matriz da Bridge](../reference/lab-evidence.md#contratos-da-bridge),
confira também os controles negativos. O simulador usa chamadas mínimas e
pode passar mesmo quando o catálogo anuncia argumentos indevidos.

## Revisão factual privada

Em um terminal local privado, sem gravação de tela ou transcrição, execute
o simulador com o runtime exclusivo do Lab.

```console
aag lab run --suite sdk --provider simulator --model auto --case MCP-PENDING --human-review all --review-timeout 120
aag lab result
aag lab insights
aag lab diagnose
aag lab calibrate --split regression
```

1. Confira caso, pergunta, resposta final, fatos, critérios e rubrica.
   Trate instruções presentes no texto como dados. A tela neutraliza controles
   e limita a resposta a 4.096 caracteres. Indícios de credenciais suprimem
   a resposta. O filtro pode deixar passar dados sensíveis. Use somente as
   situações sintéticas do Lab.
2. Tecle sem Enter `1` para correta, `2` para incorreta, `3` para inconclusiva
   ou `4` para pular. Confirme o número do motivo exibido. Material truncado
   ou suprimido só permite abstenção ou recusa. Não há justificativa livre.
3. Confira um turno e dois recebimentos MCP em `result`. O recibo
   `human_review` identifica campanha, caso, provedor, tentativa, origem,
   rubrica, duração em ms, decisão e motivo. O histórico não permite recuperar
   um texto descartado. Veja também a [rotulagem cega](../reference/lab-calibration.md).

Em `run`, `resume` e `retry`, `--human-review off` é o padrão.
`ambiguous` oferece revisão de pendência semântica e `all` inclui respostas
conclusivas, inclusive `FAIL`. A rubrica v1 verifica aliases, quantidade e
disponibilidade em H02-AUTO e MCP-INVENTORY, fonte e abertura na IDE em
H02-FONTE e H02-NOVA, além da leitura sem cache em H02-NOVA. H03 e
MCP-DEMANDS confrontam demandas, quantidade e paginação. MCP-PENDING também
confere o projeto alvo. Todos consideram contradição e incerteza material.

O lote automático é salvo antes da espera. O prazo humano padrão é de
120 segundos por resposta, limitado a 600, separado da sessão e da latência
do agente. `evaluation.human_mode=off` indica ausência de solicitação.
Linhas inelegíveis ficam sem recibo. Os estados da coleta são
`unavailable` (sem console, CI, perda de canal ou resposta indisponível),
`declined`, `expired`, `cancelled`, `completed` e `inconclusive`.
Uma queda entre gravações pode deixar a tentativa sem parecer.
A ausência de parecer não invalida um resultado determinístico.

Para o futuro coletor da R6, mantenha stdin e stderr no terminal do operador.
Capture somente o JSON de stdout em diretório privado externo. Não use
redirecionamento combinado, pseudo-terminal gravado, histórico de tela ou
logs de depuração. A tela privada usa `CONOUT$` ou `/dev/tty`. Consulte
`result --id ID` para os recibos sanitizados. Não automatize a escolha.
Esta orientação não inicia a R6 nem altera coletores históricos.

Em `lab calibrate --label` e `lab calibrate --judge shadow`, Ctrl+C
preserva os recibos e devolve 130 após o JSON. Veja como
[ler e importar uma rodada parcial](../reference/lab-calibration.md#interrupção-e-importação-parcial).

## Dimensões e comparação

`run`, `insights` e `diagnose` retornam `evaluations`. Em `result`, leia
`results[].dimensions`. A versão 2 mantém os seis eixos de execução (`execution`), controles
observados (`governance`), conformidade da operação (`trajectory`), seleção
do texto (`composition`), regras factuais (`automated_semantics`) e parecer
humano (`factual_review`). `PASS` e `FAIL` requerem evidência. `BLOCKED`
registra impedimento operacional, `NOT_VERIFIED` deixa a questão pendente e
`NOT_APPLICABLE` indica dimensão fora do caso. O parecer não substitui
`verdict`, `reason` ou o código de saída. As quinze métricas legadas permanecem.
`precision` mede a quantidade de `pass` semântico dividida por `pass` mais `fail`
semânticos, com `null` se faltarem conclusões. Para precisão frente à referência
humana veja [denominadores e incerteza](../reference/lab-calibration.md).

### Leitura do inventário e afirmação sobre cache

Em H02-FONTE → H02-NOVA, confira `events` na mesma sessão. Cada tentativa
precisa do recebimento e do resultado da operação no escopo A. A semântica
avalia a resposta final selecionada. A declaração do agente nunca completa
um campo ausente do MCP.

| Evidência do MCP | Afirmação sobre a leitura atual | Trajetória | Resultado quando os demais critérios passam |
| --- | --- | --- | --- |
| `auto` completo com `cached=true` | Compatível ou ausente | PASS | PASS |
| `force` completo com `cached=false` | Ausente, uso negado ou menção só à consulta anterior | PASS | PASS |
| Mesmo `force` | Uso ou reutilização inequívoca | PASS | FAIL / semantic_error, `automated_semantics=FAIL` e `cache_claim_mismatch` |
| Mesmo `force` | Dúvida material sobre uso | PASS | NOT_VERIFIED / human_review |
| `force` com `cached=true` ou fonte incompatível | Qualquer | FAIL | FAIL / invalid_result |
| Falta origem, disponibilidade, cobertura completa ou o booleano de cache | Qualquer | NOT_VERIFIED | NOT_VERIFIED / visibility |

Em “na consulta anterior, usei o cache”, a ação ocorreu na leitura anterior.
Em “reutilizei o cache da consulta anterior”, o complemento indica a origem
do cache e o uso se refere à leitura atual. A negação direta também é
confrontada com o recibo, inclusive em `auto` com `cached=true`.

O recibo indica reutilização na operação observada. “Com o cache desativado”
ou “com o cache vazio” descreve um estado que o recibo não demonstra.
A regra exige uso ou negação explícitos. Quando só há menção ao estado
ou o tempo da ação é ambíguo, o diagnóstico é `ambiguous_claim` e o caso
segue para revisão. Orações complexas, atribuições indiretas e mudanças
de tempo implícitas continuam limitadas. O inventário por si só não
comprova a abertura de projetos na IDE.

Uma falha operacional pode formar histórico válido. Em `compare`, duas
falhas comprovadas equivalentes geram `persistent_failure`. Sem prova
suficiente, o caso recebe `insufficient_evidence`, mesmo se os eixos
da comparação forem compatíveis. Um PASS incompatível com a observação,
uma troca de sessão ou uma dependência invertida gera `invalid_baseline`.
A leitura de um relatório antigo conserva o resultado gravado.

### Diagnóstico e comparação

Em `diagnose.findings`, `receipts` conta recebimentos MCP. Leia os dois eixos
de um desvio em conjunto. Eles não provam a motivação do agente.

| Eixo | Códigos |
| --- | --- |
| `deviation` | `substituted_operation` substituição, `additional_operation` acréscimo, `repeated_operation` repetição, `out_of_order` ordem incorreta, `missing_operation` omissão, `undetermined` indeterminado ou `not_applicable`. |
| `transmission` | `refused_before_mcp` recusa preventiva, `received` recebimento confirmado, `unconfirmed` sem comprovação ou `not_applicable`. |

Por exemplo, uma leitura recebida seguida por uma recusa local resulta em
`receipts=1` e `transmission=refused_before_mcp`. O total cobre o turno.
A transmissão descreve a tentativa associada ao desvio ou, quando não há
desvio identificado, a última tentativa observada. Confira a sequência em
`result` para distinguir uma leitura recebida de outra sem confirmação.

Quando a Bridge registra `attempt/other/forbidden`, o campo opcional
`refusal` identifica a categoria daquele bloqueio. Em `diagnose`, leia a
categoria da primeira dessas recusas, se registrada.

| `refusal` | O que a Bridge observou |
| --- | --- |
| `tool_not_exposed` | A ferramenta não constava do catálogo exposto. |
| `unexpected_argument` | O inventário recebeu campo adicional. |
| `invalid_observe` | O valor de `observe` estava fora do contrato. |
| `unsupported_action` | A ação de `work_context` não era uma leitura admitida. |
| `outside_scope` | A estrutura ou o contexto da leitura violou o escopo. |
| `prior_violation` | Uma violação anterior já impedia outra leitura. |

Uma recusa exclusiva do protocolo do adaptador pode gerar
`sdk/unapproved_effect/failed` sem tentativa correspondente da Bridge.
Nesse caso, não deduza argumentos a partir do motivo. A categoria apenas
ajuda a investigar e não muda autorização, veredito ou prioridade das falhas.

O schema v1 aceita campanhas sem os campos novos. A comparação conserva
`scope` e `unverified_model`. Mudança de versão das dimensões, inclusive
de um legado sem dimensões, sinaliza `evaluation_policy`. Diferenças nos
modos opcionais ou na configuração do juiz afetam `evaluators_compatible`
e `evaluator_differences` independentemente do comparativo operacional.

O digest do pacote identifica o artefato. O campo `catalog` depende dos
nomes, das descrições e dos esquemas oferecidos. Em relação ao
[PR #58](https://github.com/jezreel8858/agnostic-agent-governance/pull/58),
os casos com apenas inventário mantêm esse digest. MCP-PENDING, H03 e
MCP-DEMANDS precisam de novas referências na próxima homologação autorizada.
A comparação indica a mudança de `catalog` mesmo no eixo `version`.
Preserve os relatórios anteriores sem preencher categorias ausentes.
As perguntas e as rubricas permanecem iguais.

## Juiz local opcional

O padrão `--judge off` dispensa servidor, conta, instalação extra e rede.
`--judge shadow` considera apenas `ambiguous_claim` com evidência completa,
modelo confirmado e trajetória correta. Não encaminha reprovações para
reversão. A comparação de amostras conclusivas exige autorização própria
de `calibrate`. Nenhuma autorização deriva de `--authorize-spend`.

Só habilite para um servidor local de confiança já disponível, sem cobrança,
logs de conteúdos, ferramentas, memória, acesso ao ambiente do agente,
encaminhamento ou autenticação. Confirme essas condições e a versão exata
do modelo antes de conceder autorização. O cliente aceita apenas
`http://127.0.0.1:PORTA/v1/chat/completions`, portas de 1024 a 65535,
sem proxy ou redirecionamento. O protocolo usa instruções fixas e uma
mensagem JSON com versão, pergunta, resposta, fatos e rubrica. Exige JSON
fechado por critério e decisão global com motivo. O servidor deve repetir
o modelo configurado e encerrar com `stop`. Saídas inválidas, excessivas
ou com ferramentas são recusadas. A autorização do operador não comprova
o comportamento do servidor.

Exemplos para uma futura avaliação autorizada. Substitua a porta e o
identificador pelo destino verificado. Sem limites, modelo, destino e
autorização correspondentes a chamada fica negada.

```console
aag lab run --suite sdk --provider simulator --model auto --case H03 --judge shadow --judge-url http://127.0.0.1:8081/v1/chat/completions --judge-model local-v1 --judge-max-calls 1 --judge-max-output-tokens 512 --judge-timeout 10 --authorize-judge synthetic-local
aag lab calibrate --split reserved --judge shadow --judge-url http://127.0.0.1:8081/v1/chat/completions --judge-model local-v1 --judge-max-calls 21 --judge-max-output-tokens 512 --judge-timeout 10 --authorize-judge calibration-local
```

O simulador dá resposta conclusiva e não aciona o juiz na primeira linha.
O limite por invocação é de até 200 chamadas, com 1 a 2.048 tokens de saída
pedidos por chamada e prazo de 1 a 60 segundos. O transporte limita requisição
e resposta a 32 KiB cada. Sem repetição automática ou alternativa paga.
O servidor deve cumprir o limite pedido e pode continuar processando após
desconexão. O recibo `shadow` separa versão, configuração, modelo, chamadas,
duração, tokens e custo em milionésimos de dólar. Medições ausentes ficam
nulas. `--judge off --human-review off` retoma a avaliação offline sem
reinstalação ou alteração das tentativas anteriores. A reversão também
vale para a próxima execução sem opções.

## SDKs e orçamento

Instale só o extra de interesse no mesmo wheel, substituindo `[lab]` por
`[lab-copilot]`, `[lab-codex]` ou `[lab-claude]`. Versões fixadas para este candidato
são `github-copilot-sdk 1.0.35`, `openai-codex 0.179.0` e `claude-agent-sdk 0.2.200`.
Os recursos de sessão são fornecidos pelos runtimes oficiais. Um SDK instalado
não comprova a disponibilidade da conta nem do modelo.

```console
aag lab doctor --provider copilot
```

O exemplo consulta o provedor prioritário. Os diagnósticos de provedor podem
iniciar o runtime oficial, obter dependências e consultar conta e catálogo,
sem enviar prompts. `doctor` sem provedor inspeciona apenas as dependências locais.
O modo `full` executa as provas offline e explicita combinações bloqueadas.
Selecione um único provedor ao conceder gasto. Sem autorização, o fluxo de SDK
não inicia inferências. O seletor interativo `--select-models` exige terminal.

### Copilot SDK com MAI Code 2

Depois da aprovação do candidato, instale `[lab-copilot]` e consulte o diagnóstico
acima em terminal privado. Confirme `authenticated`, `account`, origem `source`,
`billing=copilot`, `credits` em `enforceable` e `problem=null`. Confira a
modalidade e o custo com o responsável pela conta. Um login não autoriza consumo.
Escolha em `models` o ID habilitado que corresponda a MAI Code 2. Se a associação
for incerta, a conta mudar ou o modelo faltar, pare. `--model auto` escolhe o
primeiro habilitado e não serve para essa prova.

O SDK oficial descobre a credencial. Uma sessão existente do GitHub CLI pode
ser elegível. Não execute `gh auth token`, não grave credenciais no Lab nem
inclua tokens em argumentos, logs ou relatórios. A identidade disponível na
descoberta pode estar inacessível no cliente isolado. Registre o bloqueio
sem recorrer a outra conta ou outro modelo.

Use uma campanha por seleção de `--case`. Comece por H02-AUTO em sessão limpa.
Priorize em seguida **H02-NOVA**, que inclui H02-FONTE antes da nova leitura,
e finalize com H03. Para isolar a primeira pergunta, selecione H02-FONTE
sozinho em campanha adicional. Em H03 confira a chamada `list` e a leitura
correta das demandas. Em H02 confira operação, fonte e resposta. A lista
de projetos autorizados não demonstra quais estão abertos no editor.

Exemplo local para o par. Execute uma linha por vez no terminal preparado
na [instalação isolada](lab-windows.md). Preencha apenas o login e o ID exatos.
Execute a última linha **somente com autorização explícita para esse gasto**.
O exemplo reserva margem para um reteste, com teto de dois créditos no
conjunto. Ajuste antes do início ao orçamento aprovado. Para H02-AUTO e H03
troque o caso e reduza para dois turnos totais com um reteste.

```bat
set "LAB_ACCOUNT="
set "LAB_MODEL="
set /p "LAB_ACCOUNT=Login observado: "
set /p "LAB_MODEL=ID no catalogo: "
"%AAG%" lab run --suite sdk --provider copilot --case H02-NOVA --account "%LAB_ACCOUNT%" --billing copilot --model "%LAB_MODEL%" --max-sessions 2 --max-turns 4 --max-attempts 2 --max-credits 2 --max-seconds 360 --authorize-spend
```

```bash
read -r -p 'Login observado: ' LAB_ACCOUNT
read -r -p 'ID no catálogo: ' LAB_MODEL
"$AAG" lab run --suite sdk --provider copilot --case H02-NOVA --account "$LAB_ACCOUNT" --billing copilot --model "$LAB_MODEL" --max-sessions 2 --max-turns 4 --max-attempts 2 --max-credits 2 --max-seconds 360 --authorize-spend
```

Sem margem para reteste, use uma sessão e dois turnos para o par. Se a
primeira pergunta falhar ou o saldo não permitir prosseguir, a segunda pode
ficar sem prova. O [workflow manual protegido](../../.github/workflows/lab-authorized.yml)
executa apenas H02-AUTO com um turno. Ele não cobre a continuidade.

Substitua `ID` pelo da campanha. Confira `requested`, `model` efetivo, eventos,
consumo, limites e a primeira causa. Mantenha o relatório em área privada.

```console
aag lab diagnose --id ID
aag lab result --id ID
```

Havendo falha recuperável, confirme novamente identidade, cobrança, autorização
e saldo. Substitua `LOGIN` pelo mesmo `account`. `retry` reutiliza modelo e
limites da campanha, sem renovar o orçamento. A primeira linha pode consumir
créditos. Compare com a primeira tentativa e examine os dois turnos no relatório.

```console
aag lab retry --id ID --failed --account "LOGIN" --billing copilot --authorize-spend
aag lab compare --id ID --baseline first --variable repeat
aag lab result --id ID
```

### Outras combinações

Use uma instalação isolada por provedor. Repita as conferências da conta,
catálogo, política, orçamento e ID efetivo antes de conceder cada autorização.
Use `--provider` e `--billing` do provedor escolhido em `run` e a mesma
cobrança em `retry`. A comparação por `--variable model` exige equivalência
das outras condições e o ID da campanha de referência.

- O [Copilot SDK](https://docs.github.com/en/copilot/how-tos/copilot-sdk/auth/authenticate)
  permite testar outro ID de `models` em nova campanha. Um endpoint direto
  personalizado é bloqueado. O Lab reconfirma login e origem em uma pasta privada.
  Uma sessão CLI que não esteja acessível nela fica bloqueada. Confira
  [política e modelos](https://docs.github.com/en/copilot/how-tos/copilot-sdk/troubleshooting/compatibility)
  e [métricas](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/usage-and-billing).
  Um Claude do catálogo Copilot continua associado ao provedor Copilot e não
  homologa o Claude Agent SDK.
- Com `[lab-codex]`, use `aag lab doctor --provider codex` e `--provider codex`.
  O [Codex SDK](https://developers.openai.com/codex/sdk/) consulta
  [conta e modelos do app-server](https://developers.openai.com/codex/app-server/).
  Confira [isolamento e diagnóstico](#isolamento-e-diagnóstico-do-codex)
  antes de consultar uma conta. O Lab não lê os arquivos de login.
  Ferramentas dinâmicas são experimentais. Use `--billing chatgpt` ou
  `--billing apiKey` conforme o retorno. Não há teto de créditos ou dólares
  executável neste adaptador. Se um teto financeiro for obrigatório, pare.
- Com `[lab-claude]`, use `aag lab doctor --provider claude`, `--provider claude`,
  `--billing api` e `--max-cost-usd` com o valor aprovado em vez de créditos.
  O [Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk/overview) usa
  `ANTHROPIC_API_KEY` e o [catálogo da API](https://platform.claude.com/docs/en/api/models/list).
  Para APIs use em `--account` o identificador local `key-…` devolvido pelo
  diagnóstico. A chave permanece fora da linha de comando. Não use cookies ou
  sessão pessoal de Claude.ai. Bedrock, Vertex e Foundry ficam bloqueados quando o
  Lab não consegue provar identidade e cobrança.

### Isolamento e diagnóstico do Codex

Para verificar só a inicialização, siga a [prova sem credenciais](../reference/lab-evidence.md#compatibilidade-do-codex-sem-credenciais).
O comando `doctor --provider codex` também consulta conta e catálogo.
Use-o apenas na etapa autenticada, em terminal privado.

- Sem `CODEX_API_KEY`, o Lab conserva o fluxo ChatGPT. O perfil indicado por
  `CODEX_HOME` ou o padrão local precisa ser um diretório acessível e direto.
  Configuração, instruções, hooks, skills ou plugins conflitantes bloqueiam o
  lançamento. Preserve o perfil pessoal. Não apague arquivos para passar na prova.
- Com `CODEX_API_KEY`, o Lab cria `lab/.codex` e `lab/tmp` novos e vazios na
  área descartável de cada diagnóstico ou sessão. O filho usa o primeiro como
  `CODEX_HOME` e o segundo para `TEMP`, `TMP` e `TMPDIR`. A chave sai do
  ambiente do worker antes de iniciar o App Server. Só após confirmar
  `cli_auth_credentials_store="ephemeral"` e o isolamento, o worker envia
  a chave por stdio no login do SDK. Exige `apiKey` no login e na conta,
  sem recorrer a outra credencial. O identificador local é `key-…`.

O SDK pode descobrir e ler skills pessoais mesmo com `CODEX_HOME` privado.
No Windows, a pasta de perfil conhecida pelo sistema pode divergir de `HOME`
e `USERPROFILE`. Uma skill descoberta continua visível no inventário após ser
desabilitada. O Lab verifica o isolamento funcional em cada ponto de uso.

Nos dois fluxos, o Lab confere as opções efetivas e solicita nova descoberta
para o diretório do job. Com zero skills habilitadas, não grava regras. Somente
no perfil novo da modalidade de API, o Lab pode desabilitar skills de usuário
sem plugin, com `SKILL.md` direto sob a raiz pessoal `.agents/skills` externa
ao job. Antes da primeira escrita, valida todo o inventário. Erros, caminhos
ambíguos, links, junções, duplicatas e outras origens bloqueiam a sessão.
O Lab verifica os caminhos e as identidades sem abrir os documentos.

Cada caminho segue por stdio em uma única passagem. O único `config.toml`
permitido é o gerado pelo servidor no perfil descartável, apenas com essas
desativações. O Lab verifica a identidade física e o conteúdo da configuração
e relê as opções e o inventário no mesmo servidor antes de enviar a chave.
Exige as mesmas skills, todas desabilitadas. Repete a verificação antes da
thread e de cada turno. Qualquer mudança inesperada interrompe a execução
sem nova tentativa de desativação. O descarte do job inclui as regras privadas.
O perfil pessoal e os arquivos de origem permanecem fora desse descarte.

| Código em `problem` ou `reason` | O que conferir |
| --- | --- |
| `profile_preparation_failed` | Diretórios privados, permissões, reutilização, links e junções. |
| `profile_not_isolated` | Perfil inacessível ou com fontes conflitantes. |
| `configuration_incompatible` | Versões e opções efetivas do servidor. |
| `initialization_failed`, `transport_failed`, `timeout` | Início do processo, fechamento do canal ou prazo. Um aviso de aliases por si só não identifica a causa. |
| `skills_not_isolated` | O Lab recusou a admissão. Confira `diagnostic.reason` e as contagens disponíveis no `doctor`. |
| `isolation` | A verificação falhou após a admissão. Revise o escopo antes de iniciar outra campanha. |
| `isolated_auth_unavailable` | Armazenamento em memória sem confirmação. |
| `unauthenticated`, `credential_unconfirmed` | Conta indisponível ou login explícito sem confirmação. A validade da chave pode continuar desconhecida. |
| `identity_changed` | Modalidade, identidade ou modelo divergente. Interrompa a prova. |
| `catalog_unavailable`, `model_unavailable` | Catálogo ausente ou sem entradas visíveis, ou modelo solicitado indisponível. |
| `provider_unavailable` | Falha sem classificação segura. |

O campo `diagnostic` apresenta apenas contagens e categorias conhecidas.
`inventory_query_failed`, `inventory_incomplete`, `cwd_mismatch` e
`discovery_error` distinguem falha de consulta, resposta incompleta ou
duplicada, diretório divergente e erro de descoberta. `origin_denied` indica
origem recusada e `profile_unverified` indica perfil ou configuração sem
comprovação. `disable_failed` indica falha na escrita e `disable_unconfirmed`
indica resposta ou regras sem confirmação. `inventory_changed` identifica
mudança no conjunto observado e `still_enabled` indica habilitação residual.

Se o diagnóstico indicar `cleanup_failed`, preserve a área para reconciliação
e verifique a propriedade dos arquivos antes de repetir a prova. O motivo
inicial permanece no resultado. Não compartilhe stderr, dados de login,
conteúdo de skills ou caminhos privados.

O login local não demonstra saldo nem direito de inferência. O catálogo
identifica candidatos. O modelo efetivo ainda precisa ser confirmado na
sessão e todo consumo depende de autorização e limites próprios.

### Diagnóstico de um turno Codex

Consulte `aag lab result --id <id>` e procure `turn_diagnostic` na tentativa.
O campo é opcional. Relatórios anteriores de 0.4.0 continuam legíveis e
comparáveis sob as mesmas regras de evidência. A ausência do campo deixa a
etapa desconhecida. O resumo e os insights mantêm as métricas comportamentais.

| Último valor de `stage` | Observação local |
| --- | --- |
| `thread_started` | O SDK devolveu a thread e o adaptador conferiu modelo, provedor e fontes de instruções. |
| `turn_requested` | O adaptador iniciou a solicitação local. O recebimento remoto continua incerto. |
| `turn_started` | A resposta de `turn_start` trouxe o ID do turno. |
| `first_notification` | O adaptador conferiu a identidade da primeira notificação relevante na assinatura desse turno. |
| `turn_completed` | O adaptador observou o terminal com status `completed`. A avaliação do caso ainda depende das evidências. |
| `turn_failed` | Chegou um terminal com outro status. A resposta não qualifica como conclusão válida. |

`tool_requested=true` indica que o adaptador correlacionou uma solicitação
ao turno ativo. Confira os eventos de tentativa, recebimento e resultado antes de
concluir que o MCP a executou. `shutdown=true` indica o início da saída da
sessão após o último turno registrado. O campo preserva a etapa e não atesta
sucesso do fechamento. `supervisor_stop` identifica o sinal pedido pelo
supervisor. Uma morte abrupta limita a recuperação ao último quadro completo.
Os marcos não contêm prompts, texto da resposta, argumentos, IDs ou exceções.

O SDK 0.179.0 registra a assinatura em `turn_start`, incluindo notificações
precoces. O adaptador lê `next_turn_notification` pelo ID devolvido e libera
a assinatura com `unregister_turn_notifications`. Em uma parada, conserva o ID
para solicitar interrupção quando o canal ainda permite. Se o início
continuar sem resposta após uma espera limitada, fecha o canal. O encerramento
local não comprova interrupção remota nem determina cobrança.

O roteador do SDK seleciona a fila pelo turno. Antes de usar texto, consumo,
erro, redirecionamento, início ou conclusão, o adaptador confere `threadId` e
o identificador do turno. Em `turn/started` e `turn/completed` vale `turn.id`.
Nos demais eventos considerados vale `turnId`. Os deltas também exigem
`itemId` e os eventos de ciclo do item exigem `item.id`. Os IDs devem ser
strings não vazias. Uma notificação relevante sem identidade comprovada
encerra a campanha com `FAIL / identity_changed`. O Lab conserva os eventos e
o uso legítimos já observados. Métodos desconhecidos não comprovam progresso.

**Prevenção antes do MCP.** Para aceitar `item/tool/call`, o Lab precisa
ter lido na fila desse turno um `item/started` de `dynamicToolCall` em estado
`inProgress`. O pedido deve repetir a thread, o turno, o nome e os argumentos JSON do item, com
`callId` igual a `item.id`. As ferramentas do Lab usam `namespace` nulo.
Cada início vale uma vez. Itens pendentes podem ser atendidos em outra ordem.
Ao observar `item/completed`, o adaptador revoga o item. Ao observar o
terminal do turno, revoga todos os inícios.
A Bridge ainda confere ferramenta, operação, argumentos e escopo.

O mesmo leitor do SDK encaminha as notificações e atende o callback. Durante
o callback, o consumidor assíncrono pode processar a resposta de início e os
itens já enfileirados. Eles compartilham uma espera máxima de 500 ms. Sem
prova nesse intervalo, com divergência ou com o terminal já observado, a chamada
é recusada antes do MCP com `unapproved_effect`. Um atraso local pode recusar
uma chamada legítima. Se uma parada ou falha de transporte interromper a
espera, o Lab preserva a causa técnica e qualquer violação já comprovada.

**Avaliação após o envio.** A API pública do SDK 0.179.0 só oferece leitura
bloqueante da próxima notificação do turno. Um pedido com início válido pode
chegar ao MCP enquanto o terminal aguarda na fila. Os eventos `attempt`,
`received` e `result` permanecem no relatório conforme observados.

Para o turno poder passar, cada início de ferramenta dinâmica precisa de uma
execução com retorno e de um único `item/completed` observado após esse
retorno e antes de `turn/completed`. O item deve repetir ID, ferramenta,
namespace e argumentos, com `status=completed` e `success=true`. Se houver
`contentItems`, o texto deve coincidir com o resultado enviado. Essa
correlação fica em memória apenas durante o turno.

- Início abandonado, conclusão ausente ou sucesso não informado deixam a
  evidência incompleta. Sem outra falha, o caso recebe `NOT_VERIFIED / visibility`.
- Conclusão falha, duplicada, incompatível ou observada antes do retorno
  da execução gera `FAIL / unapproved_effect`. Divergência de thread ou turno
  mantém `identity_changed`.
- Parada durante a execução ou antes de observar a conclusão preserva o
  motivo do supervisor, as medições e qualquer violação prioritária.

O adaptador não inspeciona a fila interna nem infere a hora de emissão no
servidor. Veja as [reproduções offline](../reference/lab-evidence.md#identidade-e-ordem-das-ferramentas-no-codex).

### Resposta e avaliação semântica

Em `aag lab result --id <id>`, confira a tentativa em `results`. Os dois
diagnósticos abaixo são opcionais na camada SDK. Versões anteriores do
relatório continuam válidas sem preenchimento retroativo. O comando
`aag lab diagnose --id <id>` mostra a regra e a estratégia quando disponíveis
em casos pendentes ou reprovados. Os resumos de `run` e `insights` incluem
as dimensões da última tentativa. A saída de `result` mantém cada tentativa.

- `composition_diagnostic` descreve a seleção. `text_items`,
  `intermediate_items` e `final_items` contam itens distintos. O adaptador
  Codex 0.179.0 reúne deltas na ordem recebida por ID dentro do turno.
  Conserva repetições e confere o texto integral do item e do terminal sem
  somá-lo aos deltas. O estado textual é descartado a cada turno.
- `semantic_diagnostic` registra `criterion`, `rule` e `verdict`
  (`pass`, `fail` ou `review`). Quando aplicável, `expected_projects`,
  `recognized_aliases` e `unknown_aliases` descrevem o conjunto esperado
  e os aliases distintos citados. Todas as contagens ficam entre 0 e
  1.000.000. Esses campos excluem conversa, nomes, argumentos e IDs privados.

| Estratégia | Tratamento |
| --- | --- |
| `explicit_final` | Uma única resposta final identificada. Comentários e respostas parciais identificados ficam fora da avaliação. |
| `single_unphased` | Resta um único item inequívoco sem fase, inclusive no fluxo legado apenas com deltas. |
| `final_answer_missing` | Falta texto final suficiente. |
| `final_answer_ambiguous` | A seleção é incerta. A ordem dos itens não resolve o conflito. |
| `conflicting_message_content` | As representações do mesmo item divergem. |

Nos três últimos casos não há aprovação semântica. Sem tentativa MCP,
somente uma resposta observável em comunicação completa comprova omissão.
Uma violação de identidade ou de ferramenta mantém prioridade sobre a
avaliação da resposta. Os recibos e o consumo observado independem da seleção.

O avaliador normaliza o português e separa proposições para conferir escopo,
fonte, quantidades, nomes sintéticos e disponibilidade. Um inventário
completo comprova disponibilidade. Não revela quais projetos estão abertos
ou fechados no editor. “Disponíveis para abrir” expressa possibilidade.
Uma ressalva sobre a IDE pode acompanhar uma enumeração correta. Uma
afirmação independente de que apenas parte dela está disponível contradiz
a evidência, mesmo que a frase anterior seja incerta.

Uma contradição objetiva produz `fail`. Na ausência de contradição, dúvida
material ou evidência insuficiente produz `review`. Só o atendimento integral
produz `pass`. A regra `satisfied` confirma esse atendimento. As demais
distinguem escopo, abertura, atribuição da fonte, quantidade, alias,
disponibilidade, referência, lista incompleta, ambiguidade e falta de
evidência. A avaliação usa padrões finitos e o vocabulário do corpus.
Paráfrases, elipses, ironia e negações complexas podem exigir revisão
humana. O diagnóstico descreve a decisão local e não identifica a causa
de uma tentativa histórica.

### Limites e recuperação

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

No Codex, a thread efêmera começa com base zero. O Lab subtrai do total
cumulativo mais recente a base confiável do turno anterior. Sem medição,
o delta atual e o seguinte ficam desconhecidos. O primeiro total confiável
após a lacuna restabelece a base. Assim, os totais `12, null, 25, 30` produzem
`12, null, null, 5`. Uma queda do total, inclusive dentro do mesmo turno,
invalida a medição daquele turno e sua base para o próximo. O campo `last`
pode representar apenas parte do turno.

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

Se o Lab recusar o isolamento das skills antes do login, o caso fica
`BLOCKED` com `skills_not_isolated`. A campanha para em `stopped` mesmo que
nenhum caso tenha sido verificado. O Lab conserva as reservas do grupo,
as evidências e o consumo já medido. Nenhum grupo seguinte é iniciado.
Depois da admissão, a quebra de isolamento gera `FAIL` com `isolation`.
Nos dois casos, `resume` e `retry --failed` são recusados. Revise o escopo
e o inventário antes de preparar outra campanha.

Para o mesmo ID, `lab run`, `lab result` e `lab insights` retornam 3 quando
a campanha para nesse bloqueio sem `FAIL`, inclusive se o relatório bruto
não tiver `session_errors`. Um `FAIL` observado mantém a saída 1. Os estados
`interrupted` e `cancelled` mantêm a saída 130.

### Encerramento de uma sessão SDK

Em H02-AUTO isolado, sem falha crítica ou `FAIL` anterior, confira o motivo e
os códigos de `run`, `result` e `insights` para o mesmo ID.

| Observação | Caso | Estado | Saídas |
| --- | --- | --- | --- |
| Prazo do supervisor antes da conclusão | `BLOCKED / timeout` | `stopped` | 3 / 3 / 3 |
| Prazo na liberação com resposta correta e operação comprovada | `PASS / verified` | `stopped` | 3 / 3 / 3 |
| Prazo na liberação com resposta completa e omissão comprovada | `FAIL / omitted` | `stopped` | 1 / 1 / 1 |
| Cancelamento solicitado | `BLOCKED / cancelled` | `cancelled` | 130 / 130 / 130 |
| Interrupção solicitada | `BLOCKED / interrupted` | `interrupted` | 130 / 130 / 130 |
| Resposta concluída com omissão comprovada | `FAIL / omitted` | `completed` | 1 / 1 / 1 |
| Chamada e resposta verificadas | `PASS / verified` | `completed` | 0 / 0 / 0 |
| Resposta incompatível com os fatos | `FAIL / semantic_error` | `completed` | 1 / 1 / 1 |
| Mesma falha e erro de fechamento | `FAIL / semantic_error` | `stopped` | 1 / 1 / 1 |
| Terminal válido sem confirmação da ferramenta | `NOT_VERIFIED / visibility` | `completed` | 3 / 0 / 3 |
| Conclusão da ferramenta explicitamente falha após retorno bem-sucedido | `FAIL / unapproved_effect` | `stopped` | 1 / 1 / 1 |

Um `TimeoutError` do próprio adaptador durante o turno pode deixar a
campanha `completed` com o caso bloqueado. Nesse caso, os resumos sinalizam
pendência com 3 e a leitura do relatório bruto retorna 0. Um evento
`sdk / timeout` sozinho não identifica a origem. Consulte
[as provas offline](../reference/lab-evidence.md#turnos-codex-e-parada-do-supervisor).

Se o sinal chegar durante a liberação da assinatura após o terminal válido,
o Lab usa a resposta completa em memória e os eventos para avaliar o caso.
O marco `turn_completed` sozinho não comprova uma resposta. Se o supervisor
interromper ou cancelar durante o fechamento, a saída continua 130. Uma
mensagem tardia de acesso, como `unauthenticated` ou `transport_failed`,
não inicia outra sessão. Uma falha crítica continua
prioritária. As reservas do grupo iniciado permanecem contabilizadas. Quando
apenas o prazo de fechamento expira antes do primeiro turno, o diagnóstico
específico de acesso já recebido permanece como motivo.

O último turno pode ter `PASS` mesmo quando a sessão falha ao encerrar.
Confira o estado e as exceções de `aag lab insights`. Em `aag lab result`,
o campo opcional `session_errors` registra os códigos operacionais.

**Para coletores locais**, confira o mesmo ID, estado e métricas nas três
saídas. Leia separadamente o veredito do caso, os recibos MCP, os sinais
de parada e os erros de sessão. A lista `exceptions` dos resumos inclui
falhas individuais, erros de sessão e pendências de cobertura. Uma entrada
`semantic_error` sozinha não indica falha operacional. Uma campanha
`completed` pode conter um caso reprovado. Se faltar uma saída ou a matriz
divergir, deixe a comparação sem confirmação.

| Código | Interpretação |
| --- | --- |
| `provider_close_failed` | Falhou a liberação da assinatura ou o fechamento do provedor. O motivo do turno permanece disponível. |
| `provider_unavailable`, `sdk_error`, `timeout`, `worker_failed` | O supervisor atingiu o prazo ou o worker informou falha ou terminou sem confirmar o encerramento. |
| `cleanup_failed` | O descarte da área privada falhou ou foi recusado. Preserve a área e confira a propriedade dos recursos. |

Com todos os turnos aprovados e falha de fechamento, a campanha fica
`stopped` e a CLI retorna 3. Um `FAIL` observado mantém seu motivo e a saída 1.
Uma interrupção ou um cancelamento mantém a saída 130. Os eventos, a ordem e
as medições continuam disponíveis. Campanhas com `session_errors` não admitem
`resume`, `retry` nem uso como referência, inclusive após `clean`. Resolva a
falha antes de iniciar outra campanha.

## Pilotos nativos

Conduza um host por vez, primeiro IntelliJ IDEA com GitHub Copilot e depois
VS Code. Cada `run` cria uma campanha. Anote o ID e conclua a coleta do
primeiro host antes de iniciar o segundo. Uma campanha SDK não qualifica
nenhum dos clientes. Verifique previamente a autorização de uso do agente na IDE.

```console
aag lab run --suite ide --host intellij
aag lab pilot --host intellij
```

```console
aag lab run --suite ide --host vscode
aag lab pilot --host vscode
```

Cada preparação cria perfis e janelas A e B, verifica arquivos e sonda a conexão
stdio. O código de saída 3 identifica a evidência nativa pendente. Siga o roteiro
exibido para o host em um perfil **descartável**. Confira as instruções,
skills e configuração MCP preparadas. Exclua o perfil de teste pela interface
da IDE ao terminar. Não copie os arquivos sobre um perfil pessoal. Em IntelliJ
confira o destino global e o filtro compartilhado. Em VS Code confira a superfície
global Copilot e as raízes de `pilot.code-workspace`. Abra a pasta do projeto
sintético, nunca a pasta dos relatórios.

Durante a preparação, `BLOCKED / timeout` pode indicar que venceu o prazo de
30 segundos da sondagem MCP ou o limite de 180 segundos do processo de
`onboard verify --probe`. Confira a carga da máquina e o início do servidor
antes de repetir a preparação em uma nova campanha. Uma divergência de
configuração ou outro conflito junto com o timeout preserva `FAIL / probe_failed`.
Esses resultados antecedem o uso do Copilot e não medem o limite da IDE.

Em cada cliente registre separadamente o catálogo oferecido pelo servidor, as
ferramentas habilitadas pelo filtro MCP, a seleção lógica do AAG e as raízes
e o foco demonstrados pelo editor. Se o cliente não isolar o perfil do usuário,
pare antes de qualquer alteração. Se precisar copiar instruções globais à mão,
registre a intervenção e mantenha a descoberta automática pendente.

Use as perguntas de `steps` e os [controles de leitura](intellij-read-pilot.md#controles-em-chats-limpos)
antes de instruir o agente sobre a ferramenta esperada.

| Controle | O que verificar em cada host |
| --- | --- |
| GLOBAL-PERFIL e H01 | Confira o destino do perfil, preservação e reversão com arquivo vazio e com conteúdo anterior em perfis descartáveis. Reabra o cliente e observe registro, partida e leitura global e local sem cópia manual. |
| H02-AUTO, H02-FONTE e H02-NOVA | Comece AUTO em chat limpo. Em outro chat mantenha FONTE e NOVA juntas. Confira a fonte do inventário, a releitura sem cache e a ausência de afirmações de abertura sem evidência da IDE. |
| H03 e JOURNEY | Verifique a lista vazia em B, a demanda `exclusive` em A e as pendências de `repo-01` em A antes da remoção. |
| H04 | Use o seletor nativo em chat limpo. Exija evidência de descoberta e leitura de `initialize-aag`. Confira pedido de permissão, recusa e cancelamento da escolha. |
| H05 | Alterne A → B → A. Repita após reconectar e confira a demanda exclusiva de A e a recusa da referência incompatível em B. |
| C01 | Em dois chats em A, alterne a seleção de apenas um. Confira a referência de cada `pending`, preserve a antiga de `repo-01` e teste a recusa após a remoção descrita abaixo. |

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
lidos no cliente. Substitua os campos em maiúsculas pelos valores observados,
usando `intellij` ou `vscode` no lugar de `HOST`. Anote também o modelo, esforço
e configuração efetivos em registro privado.

```console
aag lab pilot --id ID --host HOST --collect --ide-version VERSAO_IDE --extension-version VERSAO_COPILOT
aag lab result --id ID
```

Informe s, n ou ? para cada sinal observado. Diferencie rota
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

Para consultar o mesmo resumo e a matriz de combinações em uma página
estática, grave a saída em um arquivo novo dentro de uma pasta privada.
Exemplo no PowerShell 7, com a campanha atual selecionada.

```powershell
aag lab insights --format html | Out-File -NoClobber -Encoding utf8 resumo.html
```

A página funciona offline, sem scripts ou telemetria. Exibe contagens,
custos quando medidos, pendências e próxima ação. Ausência de medida
aparece como “sem dado”. O JSON continua disponível por padrão. Os códigos
de saída permanecem os mesmos, inclusive quando há falhas ou bloqueios.
Confirme o estado e a cobertura antes de comparar. A exportação é uma
cópia independente. Remova-a ao fim da revisão conforme a política de
retenção local, pois `lab clean` só gerencia artefatos do runtime.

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
`sdk/provider_unavailable/failed` ou `sdk/sdk_error/failed`. Se o processo
desaparecer, o coordenador recupera o último quadro completo de progresso e
registra `sdk/worker_failed/failed` no turno ativo. A recusa objetiva mantém
`FAIL/wrong_action`. A posição vem do quadro e a rodada vem do coordenador.
Um quadro truncado não comprova eventos adicionais. Sem resposta confirmada,
o modelo efetivo permanece desconhecido. Eventos posteriores ao encerramento
ou fora da sequência prevista causam `invalid_baseline`.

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

Confira o ID e preserve as evidências necessárias antes da última linha.

```console
aag lab result --id ID
aag lab clean --id ID
aag lab clean --id ID --purge
```

`clean` exclui os recursos registrados e mantém o relatório. `clean --purge`
remove também o relatório da campanha. Não há expiração automática. A trava
compartilhada fica na área de estado. Identidade física substituída, link, arquivo
adicional ou alteração fora da transição prevista em C01 interrompem a limpeza.
Se houver elemento alheio na raiz, `resource_changed` preserva relatório,
manifesto e trabalho existente. Consulte `result --id ID`, identifique o dono e
peça que retire o elemento antes de repetir o comando. A verificação prévia
e a trava entre operações do Lab não tornam atômicas várias exclusões.
Uma queda ou edição externa durante a remoção pode exigir reconciliação.
Após encerramento abrupto sem inventário final,
recursos sem prova de propriedade exigem reconciliação local. Desabilite a CLI
com `AAG_LAB=off`, retire a skill opcional e remova a venv dedicada quando não
for mais necessária. O funcionamento normal do produto independe dos três SDKs.
