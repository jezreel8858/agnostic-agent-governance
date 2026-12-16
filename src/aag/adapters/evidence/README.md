# evidence

Coleta delimitada de evidências, com revisão, origem e limitações identificadas.

`sync.py` consome os arquivos reais do `notebooklm-codebase-sync`. Não extrai
código, sincroniza fontes ou chama NotebookLM.

- `SyncCatalog` valida o mapeamento do operador, fornece referências
  `notebooklm-source-v1` e projeta revisões e identidades sem expor os
  caminhos de publicação no pedido. A verificação usa a mesma seleção observada.
- `resolve_sources` associa aliases a repositório, revisão, snapshot, geração,
  artefato e ID remoto, conferindo estado e publicação conjunta quando exigida.
- `verify_citations` confere referências explícitas contra spans publicados,
  hashes e bytes locais; mantém `unconfirmed` quando faltam dados.

O digest exclui apenas o instante da observação, permitindo revalidação
determinística. Limites de leitura e contenção de paths restringem o trabalho;
não constituem isolamento contra um proprietário hostil do filesystem.
`verified_coordinates` nunca significa avaliação semântica.

Os formatos, pins upstream e limites estão na
[referência de fontes](../../../../docs/reference/knowledge-sources.md).
