# Evidências do AAG Lab

A evidência desta entrega se refere ao wheel de desenvolvimento no Windows,
Python 3.12 e MCP 1.x. O teste instalado força um defeito em MAI-11, compara
a primeira tentativa e a correção e exige a remoção da pasta da campanha.
As demais plataformas e Python 3.13 dependem do GitHub Actions. Não há
qualificação de modelo, estação corporativa ou IDE nesta matriz.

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

## Matriz de combinações

| Superfície | Perfil | Evidência disponível |
| --- | --- | --- |
| Produto instalado | Offline, semente 43 | CLI, stdio, registros sintéticos, injeção, reteste e limpeza |
| SDK simulado | fixture | Servidor MCP real e respostas simuladas, sem validade para um provedor externo |
| Copilot 1.0.35 | Sem conta | Importação, API e doubles. Login, modelos habilitados e faturamento pendentes |
| Codex 0.179.0 | Sem conta | Importação, API e doubles. Perfil local, ferramentas dinâmicas e cobrança pendentes |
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
