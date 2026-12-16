# Laboratório offline de desenvolvimento paralelo

Com Git, o pacote instalado com os extras de desenvolvimento e MCP e o
checkout do AAG, execute da raiz do repositório.

```console
python -m pytest -q tests/integration/test_parallel_scenario.py -s
python -m pytest -q tests/integration/test_parallel_race.py tests/integration/test_parallel_cli.py
```

O [cenário](../../tests/integration/test_parallel_scenario.py) cria A, três
módulos internos, B e Angular em diretório temporário. Simula a referência
local de develop sem rede, executa dois servidores MCP por stdio e verifica
o conteúdo dos destinos, a revisão, a transferência e a recuperação.
O teste de custo imprime chamadas, bytes das respostas JSON, aberturas e
instruções SQLite para uma busca seguida de status e para a retomada focal.

Para repetir manualmente use o [guia de trabalho](../../docs/how-to/parallel-work.md).
Os dados de teste são descartáveis. Nenhuma IDE ou conta externa é necessária.
