# ADR 0003 — Contratos versionados e fontes canônicas

**Status:** adotada na fundação.

## Contexto

Interfaces diferentes precisam interoperar sem depender de texto livre ou
copiar enums, decisões e regras de autorização em cada host.

## Decisão

Publicar contratos JSON Schema versionados no pacote, validar as fronteiras
e manter packs e manifesto como fontes das projeções. O domínio conserva
as invariantes semânticas. A versão do contrato é independente da versão do
pacote e do schema de persistência.
Cada contrato público inclui `schema_version: "1"`, inclusive os envelopes
de execução e de resultado; a versão não depende apenas do schema escolhido.

## Consequências

Uma mensagem estruturalmente válida ainda pode ser negada pela política.
Mudanças incompatíveis precisam de versão e tratamento explícitos. Schemas
locais e fixtures canônicas permitem testar adapters sem credenciais de IA.
Não é necessário criar um registry remoto para essa finalidade.
