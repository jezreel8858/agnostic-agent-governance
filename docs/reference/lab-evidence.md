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

## Matriz de combinações

| Superfície | Perfil | Evidência disponível |
| --- | --- | --- |
| Produto instalado | Offline, semente 43 | CLI, stdio, registros sintéticos, injeção, reteste e limpeza |
| SDK simulado | fixture | Servidor MCP real e respostas simuladas, sem validade para um provedor externo |
| Copilot 1.0.35 | Sem conta | Importação, API e doubles. Login, modelos habilitados e faturamento pendentes |
| Codex 0.179.0 | Sem conta | Importação, API e doubles. Perfil local, ferramentas dinâmicas e cobrança pendentes |
| Claude Agent 0.2.200 | Sem conta | Importação, API e doubles. Catálogo da conta, chamadas e custo pendentes |
| IntelliJ IDEA + Copilot | Descartável | Transporte sondado. Versões, permissões, skill e foco pendentes |
| VS Code + Copilot | Descartável | Transporte sondado. Versões, raízes, skill e foco pendentes |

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
