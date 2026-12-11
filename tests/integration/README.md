# integration

Testes deste contexto; execução focal local e validação ampla no GitHub Actions.

As consultas têm três fronteiras de integração:

- `test_sync_evidence.py` lê arquivos sintéticos no formato real do
  sincronizador, incluindo recibos, hashes, revisões e spans entre projetos.
- `test_notebooklm_adapter.py` usa servidores MCP controlados para qualificar
  start/polling, transporte, falhas, orçamento e checkpoints.
- `test_consultations.py` e `test_query_store.py` exercitam o serviço e a
  persistência compartilhados, com autorização, histórico e observação atual.

`knowledge_fixture.py` constrói os mesmos formatos usados pelo serviço e
pelo leitor; não é exportador de produção. Os testes não fazem login ou
consulta em conta NotebookLM real. Pilotos e medições de custo têm roteiro
próprio em [operação de consultas](../../docs/how-to/governed-knowledge.md).
