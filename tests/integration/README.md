# integration

Testes deste contexto; execução focal local e validação ampla no GitHub Actions.

Os testes de consulta cobrem as fronteiras de cada integração.

- `test_sync_evidence.py` lê arquivos sintéticos no formato real do
  sincronizador, incluindo recibos, hashes, revisões e spans entre projetos.
- `test_notebooklm_adapter.py` usa servidores MCP controlados para qualificar
  start/polling, transporte, falhas, orçamento e checkpoints.
- `test_consultations.py` substitui o provedor e o catálogo separadamente
  e verifica compatibilidade, autorização exata, recuperação e evidências.
- `test_query_store.py` confere checkpoints, rollback, revisões e concorrência
  no SQLite com histórico de tarefas.
- `test_optional_knowledge.py` executa operações e tarefas locais em outro
  processo, bloqueando o carregamento de ambas as integrações.

`knowledge_fixture.py` constrói os mesmos formatos usados pelo serviço e
pelo leitor; não é exportador de produção. Os testes não fazem login ou
consulta em conta NotebookLM real. Pilotos e medições de custo têm roteiro
próprio em [operação de consultas](../../docs/how-to/governed-knowledge.md).

Para colaboração, `test_plan_store.py` cobre a migração v3, escrita
concorrente e histórico focal. `test_plans.py` verifica escopo, atualidade,
relatos e vínculos a tarefas. O [teste entre processos](../conformance/test_plan_interfaces.py)
exercita a retomada via CLI e MCP.
