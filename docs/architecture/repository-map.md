# Mapa do repositório

## Critério de organização

Um pacote Python, com contextos separados por responsabilidade e dependências voltadas ao domínio. A estrutura foi criada antes da implementação funcional; a fundação mantém o mesmo mapa durante a entrega vertical.

| Caminho | Responsabilidade |
|---|---|
| `src/aag/domain/` | Regras puras, tipos e decisões de governança. Sem filesystem, rede, SDKs ou dependências de interfaces. |
| `src/aag/application/` | Casos de uso que coordenam política, autorização, execução, persistência e recuperação. |
| `src/aag/interfaces/` | Interfaces de entrada CLI e MCP. Traduzem entradas e saídas sem duplicar regras. |
| `src/aag/adapters/hosts/` | Projeções e tradução de eventos por host. Compatibilidade declarada por operação e controle. |
| `src/aag/adapters/evidence/` | Leitura das evidências publicadas pelo sincronizador e conferência mecânica de citações, sem repetir extração. |
| `src/aag/adapters/knowledge/` | Configuração confiável e cliente MCP opcional do provider, com orçamento, checkpoints e resultados consultivos. |
| `src/aag/adapters/execution/` | Execução de referência e limites efetivamente aplicados às operações. |
| `src/aag/adapters/storage/` | Persistência SQLite e resolução centralizada dos caminhos locais. |
| `src/aag/contracts/` | Contratos públicos JSON Schema versionados, incluídos no pacote distribuído. |
| `src/aag/packs/software-engineering/` | Workflows e skills canônicos do domínio de engenharia de software. |
| `docs/tutorials/` | Aprendizado guiado com exemplos executáveis do início ao fim. |
| `docs/how-to/` | Guias para objetivos concretos de instalação, operação, integração e recuperação. |
| `docs/reference/` | Referência exata de comandos, contratos, configuração e compatibilidade. |
| `docs/explanation/` | Explicações sobre decisões, limites, confiança e proporcionalidade. |
| `docs/architecture/decisions/` | Registros curtos de decisões arquiteturais, contexto, consequência e status. |
| `examples/` | Projetos pequenos, sem credenciais, que demonstram operações permitidas e negadas. |
| `benchmarks/` | Medições reproduzíveis do núcleo, separadas de avaliações comportamentais de modelos. |
| `scripts/` | Ferramentas de manutenção do repositório. Nenhuma lógica de runtime indispensável deve ficar aqui. |

## Direção das dependências

`interfaces → application → domain`. Adaptadores implementam as operações usadas pela aplicação. Contratos são dados públicos versionados; packs descrevem regras do domínio consumidor. O núcleo não importa interfaces nem fornecedores.

## Fontes canônicas

- Contratos: `src/aag/contracts/`.
- Políticas e workflows: `src/aag/packs/`.
- Instruções por host: projeções dos packs e do manifesto do projeto.
- Estado operacional: SQLite no diretório local resolvido, nunca no código-fonte.

## Documentação

Tutoriais ensinam um percurso; how-tos resolvem objetivos; referência descreve interfaces; explicações discutem decisões e limites. ADRs registram decisões arquiteturais materiais.
