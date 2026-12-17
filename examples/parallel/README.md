# Laboratório offline de desenvolvimento paralelo

Com Git, o pacote instalado com os extras de desenvolvimento e MCP e o
checkout do AAG, execute da raiz do repositório.

```console
python -m pytest -q tests/integration/test_parallel_scenario.py -s
python -m pytest -q tests/integration/test_parallel_race.py tests/integration/test_parallel_cli.py
python -m pytest -q tests/integration/test_edit_readiness.py tests/integration/test_governed_journey.py
python -m pytest -q tests/integration/test_work_recovery.py tests/integration/test_work_isolation.py
```

O [cenário](../../tests/integration/test_parallel_scenario.py) cria A, três
módulos internos, B e Angular em diretório temporário. Simula a referência
local de develop sem rede, executa dois servidores MCP por stdio e verifica
o conteúdo dos destinos, a revisão, a transferência e a recuperação.
O teste de custo imprime chamadas, bytes das respostas JSON, aberturas e
instruções SQLite, operações Git e tempo para busca, status e diagnóstico.
Na [jornada](../../tests/integration/test_governed_journey.py), o operador
simulado usa a CLI pública. Dois clientes stdio compartilham a instalação
temporária. A sobreposição de escritas é testada separadamente com uma
barreira na publicação dos arquivos e locks reais.

## Montar o piloto offline

Em uma pasta nova e privada, crie três repositórios sintéticos A, B e
Angular. Os comandos servem para CMD e Git Bash com Git e AAG no PATH.
Use diretórios graváveis pelo usuário. Ajuste D: para a unidade disponível
ou use caminhos absolutos equivalentes em outros sistemas. Repita para B e Angular
com nomes e IDs próprios. Em A, crie também as pastas api, domain e infra.

```console
git init -b develop D:/lab/projects/A
aag --workspace D:/lab/projects/A init --project-id A
```

No editor, crie `answer.txt` com `before` e três arquivos de referência
`bug.txt`, `feature.txt` e `backend.txt` com os respectivos marcadores.
Use UTF-8 sem BOM, sem quebra final. No manifesto sintético
`.aag/project.yaml`, substitua `checks: {}` pela configuração abaixo.

```yaml
checks:
  bug:
    argv: [git, diff, --no-index, --quiet, --no-ext-diff, --, answer.txt, bug.txt]
  feature:
    argv: [git, diff, --no-index, --quiet, --no-ext-diff, --, answer.txt, feature.txt]
  backend:
    argv: [git, diff, --no-index, --quiet, --no-ext-diff, --, answer.txt, backend.txt]
```

```console
git -C D:/lab/projects/A add .aag/project.yaml answer.txt bug.txt feature.txt backend.txt
git -C D:/lab/projects/A -c user.name=AAG -c user.email=lab@example.invalid commit -m base
```

Em `D:/lab/operator.toml`, use exclusivamente recursos descartáveis.

```toml
runtime_dir = "D:/lab/runtime"
[parallel]
allowed = ["D:/lab/projects", "D:/lab/wt"]
worktree_dir = "D:/lab/wt"
[mcp]
capabilities = ["parallel", "operations", "tasks"]
```

Cadastre a janela com a âncora A e revise a prévia antes de admitir os
demais projetos. Use o digest retornado pelo operador local para o lote
exato. Confira a seleção com `workspace status --window loja`.

```console
aag --config D:/lab/operator.toml workspace setup --window loja --anchor D:/lab/projects/A
aag --config D:/lab/operator.toml workspace sync --window loja --source roots --root D:/lab/projects/A --root D:/lab/projects/B --root D:/lab/projects/Angular --dry-run
aag --config D:/lab/operator.toml workspace sync --window loja --source roots --root D:/lab/projects/A --root D:/lab/projects/B --root D:/lab/projects/Angular --admit DIGEST
```

Verifique `missing_develop` em A. **Somente neste laboratório sem remoto**,
simule a referência com `git -C D:/lab/projects/A update-ref refs/remotes/origin/develop HEAD`
e repita nos outros dois diretórios sintéticos. Consulte novamente. Inicie
o servidor no cliente com `aag --config D:/lab/operator.toml --workspace D:/lab/projects/A mcp --window loja`.
Siga o [piloto por IDE](../../docs/how-to/parallel-work.md#piloto-com-copilot).
Use o check `bug`, `feature` ou `backend` para a respectiva proposta,
declarando o arquivo de referência correspondente em `inputs`. Preserve o
manifesto e os arquivos de referência. A matriz automatizada acima funciona
sem IDE, conta de provedor ou remoto Git.
