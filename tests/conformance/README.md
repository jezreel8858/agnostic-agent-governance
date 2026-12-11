# Conformance

As fixtures em `fixtures/native-events.json` são exemplos sintéticos dos contratos
documentados; não foram capturadas de sessões reais dos hosts.

`test_host_events.py` cobre classificação conservadora, decisão pelo núcleo e
negação nativa sem bypass de permissões. `test_projections.py` cobre formato,
origem canônica, idempotência e preservação de arquivos existentes.
`test_mcp_interface.py` usa o SDK oficial para listar o conjunto fechado de tools,
verificar delegação e realizar handshake stdio com o serviço real. O teste de
transporte executa leitura e confirma que escrita sem aprovação não ocorre.

Execução focal: `python -m pytest tests/conformance -q`. A matriz ampla pertence
ao GitHub Actions. Estes testes não qualificam um host/version/SO para produção;
os limites estão em `docs/reference/host-compatibility.md`.
