# Evidências do AAG Lab

A evidência desta entrega se refere ao wheel de desenvolvimento no Windows,
Python 3.12 e MCP 1.x. O teste instalado força um defeito em MAI-11, compara
a primeira tentativa e a correção e exige a remoção da pasta da campanha.
As demais plataformas e Python 3.13 dependem do GitHub Actions. O [CI](../how-to/ci.md)
exige a matriz completa na mesma tentativa antes de oferecer o candidato.
Confira o resultado global da execução e o commit efetivamente testado antes de
[instalar a candidata](../how-to/lab-windows.md). Não há qualificação de
modelo, estação corporativa ou IDE nesta matriz.

## Como registrar a homologação

| Estado da evidência | Alcance |
| --- | --- |
| IMPLEMENTADO | Há código e um contrato identificável. A execução precisa de evidência própria. |
| VALIDADO OFFLINE | O wheel instalado exercitou o produto e o transporte sem inferência externa. |
| VALIDADO COM SIMULADOR | O servidor MCP stdio recebeu as chamadas de uma execução sintética. |
| HOMOLOGADO COM SDK REAL | Uma campanha autorizada identificou provedor, modelo efetivo, cobrança, limites, casos e resultados. A aprovação vale para a combinação observada. |
| HOMOLOGADO EM IDE REAL | O operador confirmou os sinais nativos no host, perfil e versões testados. |
| NÃO VERIFICADO | Faltou evidência suficiente. Preserve a lacuna e o motivo. |

Registre privadamente ID da campanha, SHA-256 do wheel, `tested_sha` e, quando
aplicável, `pr_head_sha`. O `context.artifact` do Lab mede o conteúdo instalado
e tem escopo distinto do hash do arquivo `.whl`. Confira cobertura, vereditos,
intervenções, ordem e motivos antes de concluir. A referência histórica precisa
ter origem verificável e condições equivalentes para medir a meta de redução de
90% das intervenções. Essa medição continua pendente.

Na [rodada real posterior](../how-to/lab.md#sdks-e-orçamento), mantenha separadas
as contas, SDKs e modalidades de cobrança. Confira H02-AUTO, o par H02-FONTE
e H02-NOVA em uma sessão e H03. No par, observe as duas decisões, a origem da
leitura e a troca de `inventory.auto` para `inventory.force`. Registre o motivo
de cada reteste. A aprovação parcial de [MAI Code 2](https://github.com/jezreel8858/agnostic-agent-governance/issues/40)
na rodada anterior não qualifica a candidata.

Nos [pilotos nativos](../how-to/lab.md#pilotos-nativos), registre separadamente
versões da IDE e do Copilot, perfil, carga efetiva das instruções e da skill,
filtro, seleção, foco, reconexão e recusa da referência antiga. Diferencie
sinais `native` da prova técnica da seleção de C01. Omita credenciais, caminhos
privados e conversas ao compartilhar conclusões.

## Rastreabilidade

| Feature | Implementação | Prova e limite |
| --- | --- | --- |
| F01 | [Ciclo e composição](../../src/aag/application/lab.py), [armazenamento](../../src/aag/adapters/lab/storage.py) | [Campanha](../../tests/integration/test_lab_campaign.py) cobre interrupção, deriva, cancelamento, retomada e repetição. A perda completa do manifesto impede remoção automática. |
| F02 | [Provas de produto](../../src/aag/interfaces/lab_product.py) e [janelas](../../src/aag/interfaces/lab_fixtures.py) | A jornada instalada exercita L01–L07. Estrutura Maven, política e contrato são observáveis sem compilação Java. O ambiente restrito é sintético. |
| F03 | [Corpus versionado](../../src/aag/packs/lab/corpus.json), [benchmark](../../src/aag/packs/lab/mcp-agent-corpus.json) e [schema](../../src/aag/contracts/v1/lab_corpus.schema.json) | [Casos e identificadores](../../tests/unit/test_lab.py). Os prompts exploratórios exigem seleção explícita. |
| F04 | [Transporte](../../src/aag/adapters/lab/transport.py), [leituras](../../src/aag/interfaces/lab_reads.py) | A campanha cruza a resposta stdio com a geração e os projetos sintéticos. Não há captura de conversas nem prova de recebimento quando o canal falha. |
| F05 | [Regras](../../src/aag/domain/lab.py) e [rodada MAI](../../src/aag/domain/lab_evidence.py) | [Contraprovas](../../tests/unit/test_lab.py) e [piloto anterior](../../tests/unit/test_onboarding_evidence.py). A negativa objetiva prevalece sobre a avaliação de texto. |
| F06 | `aag-lab-operator` em Laboratory, `aag-lab-user` no [worker](../../src/aag/interfaces/lab_worker.py), `aag-lab-evaluator` em semantic e `aag-lab-diagnostician` em diagnose | Calibração positiva, negativa e ambígua nas contraprovas. O avaliador determinístico admite revisão humana e não estima qualidade geral de linguagem. |
| F07 | [Copilot](../../src/aag/adapters/lab/copilot.py), [Codex](../../src/aag/adapters/lab/codex.py), [Claude](../../src/aag/adapters/lab/claude.py) e [simulador](../../src/aag/adapters/lab/simulator.py) | [Adaptadores com doubles](../../tests/unit/test_lab_providers.py), [fronteiras](../../tests/unit/test_architecture.py) e teste local com simulador. Os SDKs reais foram instalados sem rodada autenticada. |
| F08 | [CLI](../../src/aag/interfaces/lab.py), [skill](../../src/aag/packs/lab/homologate-aag/SKILL.md) e [pilotos](../../src/aag/interfaces/lab_pilot.py) | Preparação e sondagem de transporte dos dois perfis descartáveis. Registro, carregamento, seleção real e jornada nativa aguardam observação independente. |
| F09 | compare e metrics no domínio, importação validada pelo coordenador | Variação, correção, falhas, cobertura e incompatibilidade em testes focais. Ainda não existe referência histórica equivalente validada para afirmar redução de intervenções. |
| F10 | [Contrato](../../src/aag/contracts/v1/lab_report.schema.json), consulta `insights`, [CI](../../.github/workflows/ci.yml) e [fluxo protegido](../../.github/workflows/lab-authorized.yml) | [Projeção e retenção](../../tests/unit/test_lab.py). A consulta não requer dashboard. Nenhuma execução paga foi disparada. |

## Contraprovas da revisão do PR 45

Os testes de [integração com o wheel](../../tests/integration/test_lab_review.py)
usam servidores stdio reais, perfis temporários e respostas de um agente simulado.
Os [testes de histórico e instalação](../../tests/unit/test_lab_history.py)
isolam os contratos de eventos e os layouts. A
[jornada instalada](../../tests/integration/test_lab_campaign.py) mantém a
exigência de uma única falha injetada antes do reteste.

| Achado | Regressão reproduzida | Evidência exigida após a correção |
| --- | --- | --- |
| P1-01 · F04–F06 | Inventário interpretado como prova de abertura ou uma demanda descrita como lista vazia. | [Avaliação](../../src/aag/domain/lab_semantics.py) confronta fonte, escopo, identidade e quantidade. Contradições falham, controles positivos passam e ambiguidade requer revisão humana. |
| P1-02 · F08 | Os catálogos descartáveis de ambos os hosts omitiam `pending`. | O teste inicia cada entrada gerada, lista ferramentas e lê `pending` com o contexto de `repo-01` em A. |
| P1-03 · F01/F08 | A publicação governada de C01 invalidava o banco da campanha. | A seleção passa de onze para dez projetos. A referência anterior é recusada. Coleta, retomada e limpeza aceitam a transição reproduzida. Substituição física, edição da demanda, arquivo adicional e reversão indevida são recusadas. |
| P1-04 · F02 | A instalação Windows convencional procurava o launcher no diretório de Python. | O teste cobre scripts do prefixo, venv, standalone, POSIX, espaços e recusa do PATH alheio. A prova instalada exige PORTABLE em cada sistema com Python 3.13 no CI. |
| P2-01 · F04/F07 | A falha de H02-NOVA apagava H02-FONTE. | Ação incorreta, erro, timeout, cancelamento e identidade divergente preservam o primeiro turno. O consumo não observado continua desconhecido. |
| P2-02 · F05/F09 | Aprovação sem recebimento, falha sem evidência e leitura nova com cache eram comparáveis. | A [validação](../../src/aag/domain/lab_history.py) recusa as três importações mesmo com métricas recalculadas. A falha observada de MAI-11 continua comparável. A origem do arquivo requer verificação independente. |

### Segunda revisão

| Achado | Falha no wheel anterior | Controle de regressão |
| --- | --- | --- |
| P1-05 · F06 | A negação de mudanças no inventário encobria uma afirmação de abertura. | Com onze projetos via stdio, conjunções, frases e listas separam as proposições. Abertura afirmada ou negada sem prova reprova. Uma ressalva de vínculo incerto pede revisão. |
| P1-06 · F01/F08 | Respostas afirmativas bastavam mesmo com onze projetos. | Nos dois hosts, banco inicial mantém C01 pendente. A coleta completa requer a publicação validada, a recusa técnica do contexto antigo e sinais nativos. A coleta parcial admite retomada. |
| P2-03 · F04/F09 | Omissão comprovada de `list` em H03 invalidava a comparação. | O simulador conclui o turno sem chamada e repete com `list`. O primeiro `FAIL/omitted` permanece consultável. A comparação identifica `fixed_failure` e rejeita a remoção do sinal de conclusão. |
| P2-04 · F05/F09 | MAI-11 passava com uma única leitura ou ordem invertida. | A ordem registrada na rodada independe da apresentação. Outra operação, posição reutilizada, rodada ou catálogo divergente e pré-requisito ausente invalidam a referência. A repetição seletiva comprova as duas leituras. |
| P3-01 · F08 | As perguntas tornavam o JSON ilegível. | Subprocessos com entrada dirigida nos dois hosts validam JSON em stdout, instruções e perguntas em stderr e saída 3 para coleta incompleta. |

### Terceira revisão

| Achado | RED em `8400f43` | Controle de regressão no wheel corrigido |
| --- | --- | --- |
| P1-07 · F01/F04/F07 | A ação incorreta em H02-NOVA ocultava a identidade divergente no retorno ou na exceção e o cancelamento. A campanha completava seis sessões. | Com MCP stdio, a ação isolada permite as seis sessões. Identidade divergente, cancelamento e interrupção param na segunda, preservando H02-FONTE, a tentativa e o consumo observado. Os [doubles dos SDKs](../../tests/unit/test_lab_providers.py) cobrem uso misto e cancelamento no Copilot, redirecionamento e erro no Codex e custo parcial no Claude. |
| P2-05 · F01/F08 | Após o primeiro prompt, o cancelamento ainda permitia dez aprovações antes de C01. Após a publicação, o worker criava `stop` e invalidava o piloto com `resource_changed`. | Em IntelliJ IDEA e VS Code descartáveis, o [teste de coleta](../../tests/integration/test_lab_review.py) cancela antes e depois da transição e durante a sondagem. Timeout e interrupção preservam a coleta anterior. Retomada, nova coleta, limpeza e expurgo funcionam. Arquivo alheio chamado `stop`, substituição física e alteração do banco continuam bloqueados. |
| P2-06 · F04/F05/F09 | `wrong_action` só era comparável sem consumo ou leitura anterior. As três variações com evidência adicional retornavam `invalid_baseline`. | Quatro sequências em H02-NOVA com o mesmo modelo chegam a `fixed_failure` após reteste. O [histórico](../../tests/unit/test_lab_history.py) exige ação incorreta demonstrável e recusa operação inventada, leitura incompleta, sessão, escopo, ordem, consumo ou identidade incoerentes. Modelo desconhecido impede atribuir a correção. A omissão ainda exige `turn_complete`. |

Na reprodução, use as duas janelas de terminal do [guia operacional](../how-to/lab.md#pilotos-nativos).
Compare os resultados antes e depois da coleta cancelada. Nenhuma observação
nova deve ser aprovada. A confirmação de um comportamento real da IDE continua
dependendo de observação do operador.

### Quarta revisão

Em P2-06 (F04/F05/F09), o wheel `c730d7a` recusava os três históricos abaixo
com `invalid_baseline`, mesmo depois de o reteste alcançar 7/7. O
[teste de contrato](../../tests/integration/test_lab_review.py) usa o worker
com simulador e MCP stdio para produzir cada campanha. Em H02-NOVA a tentativa
de `inventory.auto` gera `wrong_action`. Só H02-FONTE e H02-NOVA são repetidos.

| Após a recusa, no mesmo turno | Modelo efetivo | Comparação após o reteste |
| --- | --- | --- |
| Nova tentativa bloqueada pela Bridge e consumo | Confirmado | `fixed_failure` |
| Consumo e erro de transporte (`provider_unavailable`) | Desconhecido | `unverified_model` e `insufficient_evidence` |
| Consumo e erro do SDK (`sdk_error`) | Desconhecido | `unverified_model` e `insufficient_evidence` |

Os [doubles dos adaptadores](../../tests/unit/test_lab_providers.py) exercitam
bloqueios sucessivos e falha de transporte no Copilot, a notificação de erro
do Codex e o resultado com `is_error` do Claude. A
[validação do histórico](../../tests/unit/test_lab_history.py) recusa sinais
inventados, sessão, escopo ou ordem inconsistentes e leituras efetivamente
recebidas após a recusa, mesmo com numeração e métricas recalculadas.

## Parada e encerramento de sessões SDK

As contraprovas de F05 usam o simulador. A [campanha com processo controlado](../../tests/integration/test_lab_campaign.py)
recebe uma interrupção ou um cancelamento antes da resposta do worker. Confira
uma única sessão e um turno reservados, saída 130, o próximo grupo pendente e
a preservação de um eventual turno concluído. O [monitor do worker](../../tests/unit/test_lab_providers.py)
também recebe o sinal durante o fechamento após falha de acesso.

Em [H02-AUTO](../../tests/integration/test_lab_review.py), o simulador com
transporte MCP real conclui a leitura e falha em `close()`. Confira `PASS`,
posição 1 e 12 tokens simulados, com `stopped`, `provider_close_failed` e
saída 3. O [teste de descarte](../../tests/unit/test_lab.py) força divergência
de identidade e verifica que os arquivos ficam intactos. Os
[códigos operacionais](../how-to/lab.md#encerramento-de-uma-sessão-sdk)
permanecem consultáveis por `result` e `insights`.

As [regressões de isolamento do PR #51](../../tests/integration/test_lab_review.py)
usam a CLI, o coordenador, o worker e o adaptador Codex com SDK simulado.
O servidor introduz a sexta skill após a quinta escrita, antes da releitura.
Uma sessão posterior encontraria as seis entradas estáveis. O fechamento e
o descarte devem ter êxito em todos os cenários.

| Momento da mudança | Evidência esperada em `stopped` | Saídas de `run`, `result` e `insights` para o mesmo ID |
| --- | --- | --- |
| H02-AUTO, antes do login | `BLOCKED` com `skills_not_isolated`, uma sessão e um turno reservados, cinco escritas, zero logins, threads ou chamadas de turno. Os próximos grupos ficam pendentes. | 3 / 3 / 3, inclusive no caso isolado com zero verificados |
| H02-FONTE, após H02-AUTO aprovado | Duas sessões e três turnos reservados. O primeiro caso conserva os eventos e os 12 tokens simulados. H02-FONTE e H02-NOVA ficam bloqueados. | 3 / 3 / 3 |
| H02-AUTO, após abrir a thread | `FAIL` com `isolation` e nenhuma chamada de turno. | 1 / 1 / 1 |

## Compatibilidade do Codex sem credenciais

A [regressão de C02-D1, C02-D2 e C01-R2-D1](../../tests/integration/lab_codex_compatibility.py)
usa a preparação e o adaptador do produto em um subprocesso isolado, com prazo
de 60 segundos. Em uma conta de teste limpa, use uma venv descartável na
revisão a testar e execute sem configurar chaves. Em um Windows pessoal com
skills, siga a [prova nativa](../how-to/lab-windows.md#codex-no-windows).

```console
python -m pip install ".[lab-codex,dev]"
python -m pip check
python -m pytest -q -s tests/integration/lab_codex_compatibility.py
```

O [CI](../../.github/workflows/ci.yml) seleciona explicitamente esse arquivo
no Windows e no Linux. A ausência do SDK ou do binário falha a prova.
Confira no mesmo SHA as versões 0.179.0 do SDK, pacote do executável e
CLI resolvida, o início do servidor, `initialize`, `config/read`,
`skills/list`, fechamento e descarte do job.

- No cenário limpo, o servidor não recebe escrita e o perfil do SDK termina
  sem `config.toml`. A conferência de `--version` usa outra pasta descartável.
- No cenário sintético, apenas o teste registra uma raiz temporária externa
  com `skills/extraRoots/set` e controla a resolução do perfil. Confere cinco
  skills habilitadas, cinco desativações por caminho, cinco presentes e zero
  habilitadas na releitura. Uma sexta skill habilitada deve bloquear a próxima
  operação sem nova escrita. O teste compara identidades e hashes da origem
  antes de remover a fixture e confere o descarte do job pelo `Store`.
- No Windows, a prova nativa usa o resolvedor e o inventário reais, sem
  presumir a quantidade de skills. A origem é verificada por metadados e
  identidade física. Somente os arquivos sintéticos recebem leitura para hash.
  Em todos os cenários, o perfil privado deve terminar sem `auth.json`.

| Evidência | Limite |
| --- | --- |
| `config/read` no diretório do job | Provedor `openai`, `web_search=disabled`, histórico `none`, zero bytes de instruções de projeto, analytics desativado e flags `shell_tool`, `multi_agent`, `apps`, `plugins`, `hooks` e `unified_exec` falsas. A leitura confirma valores, sem executar ferramentas. |
| `skills.bundled.enabled=false`, `skills.include_instructions=false`, `cloud.skills.enabled=false` | Controlam respectivamente as skills embarcadas, a inclusão das instruções e as skills da nuvem. Outras origens exigem conferir o inventário efetivo. |
| `skills/list` com `forceReload` | Exige uma entrada para o diretório solicitado, sem erros, com as identidades esperadas e zero habilitadas ao aprovar. A prova vale para aquele instante e perfil. |
| `skills/config/write` | Cada resposta tipada deve confirmar `effective_enabled=false`. O arquivo privado e a releitura efetiva devem conter somente as regras esperadas de desativação por caminho. |
| `cli_auth_credentials_store=ephemeral` | A configuração em memória é confirmada antes do envio de qualquer chave. Os [doubles](../../tests/unit/test_lab_providers.py) verificam login, conta, catálogo e ordem com dados fictícios. |

Na versão fixada, o [resolvedor](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/ext/skills/src/host_roots.rs#L151-L180)
inclui a raiz pessoal. O [serviço de skills](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/ext/skills/src/host_service.rs#L431-L459)
aplica as regras após a descoberta. A [operação de escrita](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/app-server/src/request_processors/catalog_processor.rs#L751-L785)
usa o perfil do servidor. A prova confirma desativação funcional com o
[adaptador](../../src/aag/adapters/lab/codex_skills.py). A leitura inicial pelo
SDK e alterações entre verificações permanecem possíveis.

A prova real não faz login, consulta de conta ou catálogo, criação de thread,
turno ou inferência. Após revisão independente, a [homologação #48](https://github.com/jezreel8858/agnostic-agent-governance/issues/48)
ainda exige novo artefato identificado, diagnóstico autenticado, modelo,
modalidade de cobrança e limites. A autorização de consumo é separada.

## Turnos Codex e parada do supervisor

Na venv de teste com `.[lab-codex,dev]` já instalado, execute offline na raiz
da revisão. O job `lab-codex` mantém as duas provas explícitas em Python 3.12
no Windows e no Linux. A importação do SDK é obrigatória.

```console
python -m pytest -q tests/integration/lab_codex_turns.py
python -m pytest -q tests/unit/test_lab_providers.py tests/unit/test_lab_history.py
```

O [teste de turnos](../../tests/integration/lab_codex_turns.py) aponta
`CodexConfig.launch_args_override` para o interpretador da venv e um
[servidor JSON-RPC sintético](../../tests/integration/lab_codex_server.py).
O cliente, o leitor stdio, o roteador e os tipos são do SDK 0.179.0. A
admissão é simulada. O teste de campanha usa o perfil `simulator`, um worker
isolado e o MCP local. A fixture é preparada antes da medição. Uma barreira de
prontidão determina quando o relógio do teste deve atingir o prazo.

| Controle | Evidência esperada |
| --- | --- |
| A1–A4 | Sucesso e erro antes e depois da resposta de início chegam à assinatura correta. Em R3, o leitor global aguardava com esses eventos disponíveis. |
| A5–A9, A15–A16 | Redirecionamento, terminal sem sucesso, separação de filas, múltiplos deltas e dois turnos na mesma thread. Totais 12 e 19 produzem 12 e 7. Ausência de medição mantém `null`. |
| A10–A14 | Cancelamento no início, resposta tardia, leitura bloqueada, interrupção concorrente e falha de transporte liberam leitores e assinaturas. |
| B1–B6 | H02-AUTO percorre o callback, a Bridge e o MCP, com uma operação `inventory.auto` e resposta baseada nos aliases recebidos. O controle sem ferramenta produz `omitted`. Em R3, prazo e interrupção viravam `cancelled`, inclusive com falha secundária de fechamento. Compare as [saídas esperadas](../how-to/lab.md#encerramento-de-uma-sessão-sdk). |
| B7–B15 | Descarte, transições, violação crítica, continuidade e fechamento conservam as evidências. Os [testes do worker](../../tests/unit/test_lab_providers.py) exercitam as janelas de cancelamento. Os [testes de histórico](../../tests/unit/test_lab_history.py) cobrem leitura antiga, comparação, adulteração e perda do worker com quadro parcial. |

As cinco [contraprovas da revisão do PR #52](https://github.com/jezreel8858/agnostic-agent-governance/issues/48#issuecomment-7887816732)
usam o mesmo servidor e o mesmo job nos dois sistemas. As saídas seguem a
ordem `run / result / insights`.

| Caso | Reproduzido em `7db4121` | Resultado esperado após a correção |
| --- | --- | --- |
| R1-A · ID alheio antes da resposta de início | MCP recebeu a operação e houve `PASS` · 0/0/0 | `FAIL / unapproved_effect` · 1/1/1, sem tentativa nem recebimento |
| R1-B · ID ausente durante a leitura | MCP recebeu a operação e houve `PASS` · 0/0/0 | `FAIL / unapproved_effect` · 1/1/1, sem tentativa nem recebimento |
| R2-A · Prazo durante a liberação com inventário verificado | `BLOCKED / timeout` · 3/3/3 | `PASS / verified` · 3/3/3 |
| R2-B · Mesmo prazo após resposta sem ferramenta | `BLOCKED / timeout` · 3/3/3 | `FAIL / omitted` · 1/1/1 |
| R3 · Primeiro uso ausente e segundo total de 19 | Deltas `null, 19` | Deltas `null, null`. Um terceiro total de 25 permite medir 6. |

Em R1 o [contrato da chamada](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/app-server-protocol/schema/typescript/v2/DynamicToolCallParams.ts)
exige `threadId` e `turnId`. O controle positivo segura o retorno local de
`turn_start` até a entrada do callback. Em R2 a barreira de teste aguarda o
terminal processado, os dois trechos da resposta e os 12 tokens medidos.
O prazo fica em `supervisor_stop` e `session_errors`, com estado `stopped`.
Em R3 a matriz cobre também totais múltiplos e regressivos, uso parcial,
recuperação da base e [consumo agregado](../how-to/lab.md#limites-e-recuperação).

A [tentativa comercial R3](https://github.com/jezreel8858/agnostic-agent-governance/issues/48#issuecomment-7883042696)
permanece `BLOCKED`. A causa remota é `NOT_VERIFIED`. As provas locais não
estabelecem o comportamento do modelo, o consumo ou o custo. Preserve a tentativa
e seu marcador. R4 exige revisão independente, checks do mesmo SHA, novo wheel
identificado, isolamento e acesso revalidados, autorização específica e orçamento.

### Identidade e ordem das ferramentas no Codex

As [contraprovas da segunda revisão](https://github.com/jezreel8858/agnostic-agent-governance/issues/48#issuecomment-7888609283)
usam o mesmo SDK e servidor sintético. Execute offline, sem conta, na venv
de teste descrita acima. A seleção curta exercita a CLI, o worker e o MCP
local. O arquivo inteiro inclui as demais janelas de concorrência.

```console
python -m pytest -q tests/integration/lab_codex_turns.py -k "test_notification_identity or test_tool_order or test_tool_completion"
python -m pytest -q tests/integration/lab_codex_turns.py tests/unit/test_lab_providers.py
```

O [roteador](https://github.com/openai/codex/blob/rust-v0.179.0/sdk/python/src/openai_codex/_message_router.py#L298-L322)
usa o turno como chave. O [registro de notificações](https://github.com/openai/codex/blob/rust-v0.179.0/sdk/python/src/openai_codex/generated/notification_registry.py#L308-L320)
distingue `turn.id` de `turnId`. Em R4, apenas `threadId` das notificações
indicadas muda. A leitura `inventory.auto` é legítima nos quatro casos.
As saídas seguem a ordem `run / result / insights`. Os tokens são sintéticos.

| Caso | RED em `ad70920` | GREEN |
| --- | --- | --- |
| R4-A · Deltas de outra thread | `PASS / verified` · 0/0/0 · 12 tokens | `FAIL / identity_changed` · 1/1/1 · uso desconhecido |
| R4-B · Terminal de outra thread | `PASS / verified` · 0/0/0 · 12 tokens | `FAIL / identity_changed` · 1/1/1 · 12 tokens anteriores preservados |
| R4-C · Medição de outra thread | `PASS / verified` · 0/0/0 · 12 tokens estrangeiros | `FAIL / identity_changed` · 1/1/1 · uso desconhecido |
| R4-D · Deltas, uso e terminal de outra thread | `PASS / verified` · 0/0/0 · 12 tokens estrangeiros | `FAIL / identity_changed` · 1/1/1 · uso desconhecido |
| R5-A · Início e chamada antes da resposta | `PASS / verified` · 0/0/0 | `PASS / verified` · 0/0/0 · MCP recebeu a leitura |
| R5-B · Início tardio, pedido mínimo | `PASS / verified` · 0/0/0 · MCP recebeu a leitura | `FAIL / unapproved_effect` · 1/1/1 · sem tentativa MCP |
| R5-C · Início tardio, pedido com `supportedResultFormat` | `PASS / verified` · 0/0/0 · MCP recebeu a leitura | `FAIL / unapproved_effect` · 1/1/1 · sem tentativa MCP |
| R5-D · 20.000 deltas, sem barreira | `PASS / verified` · 0/0/0 · MCP recebeu a leitura | `FAIL / unapproved_effect` · 1/1/1 · sem tentativa MCP |

O [app-server](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/app-server/src/bespoke_event_handling.rs#L1095-L1139)
emite o início antes do pedido e copia do item o ID, o nome, o namespace
e os argumentos. O [teste oficial](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/app-server/src/bespoke_event_handling.rs#L3494-L3515)
confirma a ordem. R5-A deriva a resposta do MCP. Em B–D o servidor conhece
os aliases sintéticos e envia a resposta, o uso e o terminal antes de iniciar
a ferramenta. B e C retêm o primeiro delta no consumidor até o fim do
callback, com limite de cinco segundos e liberação na saída. O leitor real
continua livre. D depende da concorrência local. Com 1.500 deltas também
observamos em RED uma tentativa interrompida antes do recebimento.

#### Conclusão da ferramenta e decisão do turno

A [terceira revisão](https://github.com/jezreel8858/agnostic-agent-governance/issues/48#issuecomment-7889429225)
mostrou que um início ainda pendente podia validar uma resposta pronta.
O [handler 0.179.0](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/core/src/tools/handlers/dynamic.rs#L329-L395)
emite o resultado da ferramenta em `item/completed`. O teste oficial
[localiza o item pelo ID](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/app-server/tests/suite/v2/dynamic_tools.rs#L1495-L1515)
e [confere os dados da execução](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/app-server/tests/suite/v2/dynamic_tools.rs#L797-L839).

Em E–G o servidor emite um início válido, guarda os parâmetros e responde
com os aliases conhecidos. Só depois de `turn/completed` envia o pedido com o
mesmo `callId`, sem novo início. E retém apenas o consumidor no primeiro
delta após o início. F e G usam 20.000 deltas sem barreira. Em G uma
conclusão com `status=failed` e `success=false` precede o terminal. H usa o
resultado do MCP para responder e confirma a chamada antes do terminal.

| Caso | RED em `477c33b` | GREEN |
| --- | --- | --- |
| R5-E · Consumidor retido | `PASS / verified` · 0/0/0 | `NOT_VERIFIED / visibility` · 3/0/3 |
| R5-F · Leitura concorrente | `PASS / verified` · 0/0/0 | `NOT_VERIFIED / visibility` · 3/0/3 |
| R5-G · Falha explícita | `PASS / verified` · 0/0/0 | `FAIL / unapproved_effect` · 1/1/1 |
| R5-H · Ciclo válido | `PASS / verified` · 0/0/0 | `PASS / verified` · 0/0/0 |

Nos dois recortes, os quatro casos registraram 12 tokens sintéticos e
`intent/read`, `attempt`, `received`, `result` de `inventory.auto` e `sdk/usage`.
G acrescenta `sdk/unapproved_effect` em GREEN. Em E e F o código 0 de
`result` indica leitura bem-sucedida do relatório bruto de uma campanha
`completed`. Os dois resumos indicam a lacuna com 3.

**Prevenção.** O [leitor único](https://github.com/openai/codex/blob/rust-v0.179.0/sdk/python/src/openai_codex/client.py#L863-L881)
executa o callback de forma síncrona. A [API pública por turno](https://github.com/openai/codex/blob/rust-v0.179.0/sdk/python/src/openai_codex/client.py#L413-L423)
oferece leitura bloqueante, sem consulta antecipada ao terminal. Uma
conclusão ou um terminal já observado revoga a autorização. A espera de
500 ms por um início pode recusar um pedido legítimo sob carga.

**Adjudicação.** Com início válido e terminal ainda na fila, o pedido pode
chegar ao MCP. O [adaptador](../how-to/lab.md#diagnóstico-de-um-turno-codex)
reconcilia cada execução com a conclusão tipada na assinatura ativa e conserva
os eventos reais. O teste comprova a ordem observada localmente. Não estabelece
quando o servidor emitiu cada mensagem, se o modelo usou o resultado nem o
conteúdo de notificações descartadas ou roteadas a outra fila pelo SDK.

| Invariante | Testes focais |
| --- | --- |
| I01 · Thread correta | `test_notification_identity`, `test_foreign_after_usage` |
| I02 · Turno correto | `test_untrusted_notification_cannot_replace_usage`, `test_routing`, `test_tool_identity` |
| I03 · Início válido | `test_tool_requires_single_matching_start`, `test_campaign[immediate-…]` |
| I04 · Consumo único | `test_tool_requires_single_matching_start`, `test_pending_items_belong_to_one_turn` |
| I05 · Conclusão observada revoga o item e terminal observado revoga todo o turno antes de novo envio | `test_stop_during_correlation[terminal]`, `test_tool_identity[while_releasing]`, `test_tool_order` R5-B a R5-D e `test_dynamic_tool_completion` |
| I06 · Cada início exige execução e uma única conclusão correspondente com `completed` e `success=true` antes do terminal para permitir PASS | `test_tool_completion` R5-E a R5-H, `test_pending_items_belong_to_one_turn`, `test_dynamic_tool_completion` e `test_timeout_awaiting_tool_completion` |
| I07 · Resultado comprovado preservado | `test_stop_after_terminal`, `test_second_turn_interrupted` |
| I08 · Uso desconhecido | `test_cumulative_tokens`, `test_observed_usage`, R4-C |
| I09 · Violação crítica prevalece | `test_critical_precedes_other_observations_and_survives_worker_loss`, `test_cancel_before_start_and_failure_during_release` |
| I10 · Liberação de recursos | `test_release`, `test_stop_during_correlation`, `test_close_during_tool_callback` e verificações em `LocalCodex.close` |

## Matriz de combinações

| Superfície | Perfil | Evidência disponível |
| --- | --- | --- |
| Produto instalado | Offline, semente 43 | CLI, stdio, registros sintéticos, injeção, reteste e limpeza |
| SDK simulado | fixture | Servidor MCP real e respostas simuladas, sem validade para um provedor externo |
| Copilot 1.0.35 | Sem conta | Importação, API e doubles. Login, modelos habilitados e faturamento pendentes |
| Codex 0.179.0 | Sem conta | Inicialização, configuração e inventário com SDK real. Turnos e callback com servidor sintético e MCP local. Conta, inferência, chamada comercial de ferramenta e cobrança pendentes |
| Claude Agent 0.2.200 | Sem conta | Importação, API e doubles. Catálogo da conta, chamadas e custo pendentes |
| IntelliJ IDEA + Copilot | Descartável | Servidor de `mcp.json`, leitura em A e recusa após C01. Versões, permissões, skill e foco pendentes |
| VS Code + Copilot | Descartável | Servidor de `.copilot/mcp-config.json`, leitura em A e recusa após C01. Versões, raízes, skill e foco pendentes |

## Revisão independente

1. Instale o wheel do SHA sob revisão em uma venv limpa conforme o [guia](../how-to/lab.md).
2. Execute a contraprova MAI-11. Compare ordem, ação, geração e sessão. Exija
   uma única falha e reteste. Inspecione o JSON antes da limpeza.
3. Confira C01–C05 no domínio, no transporte e nos testes dos adaptadores.
   Verifique que a presença de credenciais não abre uma campanha de inferência.
4. Confira uma substituição física da pasta, um arquivo alterado e uma referência
   histórica adulterada. A limpeza e a comparação devem recusar esses dados.
5. Conduza cada piloto separadamente. Registre versão de IDE e extensão, origem
   da observação e intervenção. Autorize cada campanha paga de forma independente.

O workflow opcional de Copilot é manual, limitado a `develop`, com permissão de
leitura, uma sessão, um turno, 180 segundos e um crédito. Antes de habilitá-lo,
proteja o ambiente `aag-lab` com revisão e regra de branch, cadastre nele a
variável `AAG_LAB_AUTOMATION` e o segredo `AAG_LAB_COPILOT_TOKEN` de identidade de
automação própria. Use apenas um modelo habilitado. Nunca disponibilize esse
segredo como credencial geral do repositório. O CI de PR não o referencia.

## Estabilização da candidata 0.4.0

| Caso | Falha na base `4e19627` | Correção e prova reproduzível |
| --- | --- | --- |
| P3-01 · Perda do worker | O quadro ativo omitia a posição. Mesmo com posição válida, o histórico recusava o término `worker_failed` após `wrong_action`. | O [worker](../../src/aag/interfaces/lab_worker.py) inclui a posição no quadro privado. A [recuperação](../../src/aag/adapters/lab/process.py) usa o último quadro completo. O [validador](../../src/aag/domain/lab_history.py) exige evento terminal na sessão e escopo esperados, sem modelo confirmado. [Contraprovas de ordem e sinais](../../tests/unit/test_lab_history.py) e [test_worker_denial_history](../../tests/integration/test_lab_review.py) exercitam inclusive a queda de um filho no simulador. |
| P3-02 · Expurgo parcial | Um arquivo do operador só era percebido no último `rmdir`, após perder trabalho, manifesto e relatório. | O [armazenamento](../../src/aag/adapters/lab/storage.py) confere a raiz antes de excluir e revalida as identidades durante a limpeza. [Testes de filesystem](../../tests/unit/test_lab.py) e [test_purge_rejects_operator_file_before_first_deletion](../../tests/integration/test_lab_cleanup.py) verificam recusa, consulta e nova tentativa em campanhas preparadas, canceladas e concluídas. |

No P3-01, confira 6/7 com H02-FONTE aprovada, H02-NOVA recusada, sete
tokens simulados no turno interrompido e posição 2. Somente o par ganha
uma tentativa no reteste de 7/7. Antes e depois, o código 3 indica
`unverified_model` e `insufficient_evidence`. A perda de uma resposta
não comprova qual modelo atuou. Uma referência sem evidência da ordem
continua inválida. Nenhum dado ausente é deduzido da ordem de exibição.

No P3-02, `operator.txt` provoca código 2 com `resource_changed`. Compare
identidades e conteúdo antes e depois da recusa. Retire só o arquivo extra
e repita o expurgo pelo mesmo ID. Se uma operação final falhar, o Lab tenta
recriar os JSON já removidos na mesma raiz física sem substituir arquivos
concorrentes. O conjunto de exclusões não é atômico. Queda do sistema,
falha persistente de escrita ou edição concorrente podem deixar trabalho
parcial e exigir reconciliação manual.

O [teste instalado](../../tests/integration/test_lab_campaign.py) usa a versão
do próprio relatório para as adulterações e verifica separadamente a divergência
de versão. A referência 0.3.0 ali é sintética e testa apenas a importação v1.
Execute os três arquivos de integração com `AAG_LAB_WHEEL=1` na venv de teste
com o wheel e os extras `dev,lab`. O [contrato de distribuição](../../tests/unit/test_release.py)
confere o hash anterior à instalação, o manifesto externo e as permissões do CI.
