# Diagnosticar o Foundation quality

O [workflow](../../.github/workflows/ci.yml) roda em PRs, pushes para
`develop` e `main` e por acionamento manual. Um novo push no PR cancela
a execução obsoleta. Consulte **Summary** e os tempos de cada step no Actions.

## Como o trabalho se divide

| Grupo | Responsabilidade |
| --- | --- |
| `fast-checks` | Links e Ruff uma vez, arquitetura e contratos do CI antecipados. A matriz ainda exercita esses testes. |
| `quality` | Linux e macOS, Python 3.12 e 3.13. Cada par constrói e instala seu wheel, roda a suíte e as provas aplicáveis. |
| `windows-build` | Um wheel por versão de Python no Windows. Cada SHA-256 sai do job de origem por um output próprio. |
| `windows-suite` | Duas partições por versão em VMs distintas. Cada uma instala o wheel original. |
| `windows-quality` | Em paralelo às partições, coleta padrão, schemas, distribuição, kits, trabalho coordenado, benchmarks, instalação independente e smoke externo. Usa os mesmos passos de prova de Linux e macOS. |
| `lab-codex` e `windows-installer` | SDK sem credenciais em Linux e Windows e instalador x64 de desenvolvimento independente. |
| `candidate` | Confere jobs, cobertura e bytes antes de disponibilizar o pacote Windows 3.13. |

O Lab instalado roda nos três sistemas em 3.13. As condições dos benchmarks
MCP, de contexto e de continuidade e a distribuição dos shells permanecem
específicas de cada ambiente. Os jobs iniciais são independentes. Só os
consumidores de wheels Windows aguardam os builds.

## Partições e cobertura

Na [base 50f3541](https://github.com/jezreel8858/agnostic-agent-governance/actions/runs/50590856601),
as linhas de progresso de 72 itens situavam o item 936 perto de 583 dos
1.157 s em Windows 3.12 e 431 dos 858 s em 3.13. São estimativas por bloco.
O limite em [ci_tests.py](../../scripts/ci_tests.py) fica no fim de
`tests/integration/test_modules.py`. O caminho relativo, com separador
`/`, até esse módulo inclusive vai para `first`. O restante vai para
`second`. Cada grupo mantém a ordem original. Um novo teste descoberto
pelo pytest entra automaticamente, inclusive se parametrizado.

Cada VM tem checkout, usuário, temporários, configuração Git, portas,
locks, bancos e processos próprios. Mantemos o módulo inteiro para preservar
fixtures e ordem local. A separação por VM evita compartilhar recursos de
processo, Git, MCP e worktrees no mesmo host. Não há workers xdist.
Uma dependência entre módulos deve ser explicitada e mantida no mesmo grupo.

O job de provas Windows faz uma coleta independente com `--collect-only`.
O verificador exige IDs únicos, duas partes não vazias, interseção vazia
e união exata por versão. Compara hashes de nodeids completos, inclusive
parâmetros. Cada teste precisa de resultado e teardown. Falhas de coleta,
módulos ignorados e skips fora das combinações conhecidas bloqueiam o CI.
Revise o motivo e a plataforma em `allowed_skip` se a política mudar.

Os cenários de URI com unidade de disco e de busca de executável pelo
Windows precisam executar nas partições Windows. A suíte de Linux e macOS
aceita a ausência de cada um somente para o ID integral e o motivo exato
da restrição de plataforma. Um parâmetro adicional ou outro motivo exige
nova revisão.

Na base, 68 skips do Lab somavam-se a dois casos POSIX no Windows ou
11 casos Windows nos demais sistemas. Com `AAG_LAB_WHEEL=1` a seleção
explícita em 3.13 incluía os 68 e mais dois estados de limpeza já testados.
O verificador compara as identidades dessa seleção, sem congelar contagens.

Para reproduzir uma falha, use uma venv descartável com os extras `dev,mcp`
e execute apenas o recorte afetado. Por exemplo, rode
`python -m pytest -q tests/unit/test_ci.py`. Para localizar um ID divergente,
colete só o módulo suspeito com `python -m pytest --collect-only -q <módulo>`
e compare `scripts.ci.node_hash(nodeid)` com a diferença indicada. Confira
a versão, SO e parâmetros gerados. Deixe a suíte ampla para o Actions.

## Provas Codex sem credenciais

Em Linux e Windows, cada job `lab-codex` usa Python 3.12 e tem 15 minutos
para executar as duas seleções explícitas, fora da descoberta padrão.
O grupo `codex` verifica a inicialização do SDK 0.179.0 e o isolamento das
skills. O grupo `turns` exercita o roteamento, a seleção da resposta, o
cancelamento, a saída das RPCs e as ferramentas MCP locais com um servidor
sintético. As [provas do Lab](../reference/lab-evidence.md)
dispensam credenciais comerciais e inferência.

Após o sucesso das duas seleções, o job envia `codex.json` e `turns.json`
juntos em `ci-proof-<run_id>-<run_attempt>-<SO>-3.12-codex`. O job
`candidate` exige os dois grupos em cada plataforma. Confere seleções
não vazias, execução, tentativa, SHAs, sistema e versão do Python antes de
disponibilizar o wheel Windows 3.13.

Para reproduzir as duas seleções, use uma conta de teste limpa e uma venv
descartável sem credenciais. No Windows, o SDK pode descobrir skills do
perfil pessoal mesmo com `CODEX_HOME` temporário. Nesse perfil, siga apenas
a [prova nativa](lab-windows.md#codex-no-windows).

Fora do Actions, defina `RUNNER_TEMP` como um diretório temporário vazio e
`GITHUB_STEP_SUMMARY` como um arquivo nele. Use `RUNNER_OS` igual a `Windows`
ou `Linux`, IDs fictícios em `GITHUB_RUN_ID` e `GITHUB_RUN_ATTEMPT` e SHAs
fictícios em `GITHUB_SHA` e `PR_HEAD_SHA`. Deixe `CI_WHEEL_SHA256` ausente.
Na raiz do checkout, execute cada comando em um processo separado.

```shell
python -m pip install ".[lab-codex,dev]"
python -m pip check
python -m scripts.ci_tests codex -s tests/integration/lab_codex_compatibility.py
python -m scripts.ci_tests turns tests/integration/lab_codex_turns.py tests/integration/lab_codex_messages.py tests/integration/lab_codex_rpc.py
```

Os arquivos em `ci-results/` no diretório temporário servem apenas para
diagnóstico local.

## Tempos e custo

O resumo por seleção usa as durações do pytest, agregando parâmetros e fases
por teste e módulo. A preparação inclui imports e coleta. JUnit e a saída de
`--durations` podem expor parâmetros e não são necessários para essa medição.
Os arquivos intermediários contêm hashes e contagens, sem logs ou fixtures.
A tabela final usa a API dos jobs da tentativa, com segundos por etapa e
soma por SO. A espera inicial inclui agendamento. O intervalo observado vai
do primeiro início ao último término disponível antes do job final.
Para fechar a conta, inclua também o job final pela API do Actions.
A soma mede ocupação dos runners, sem conversão em valor faturado.

Compare revisões, eventos, escopo e cache equivalentes. Use medianas quando
possível. Os alvos de 180 s para feedback e 720 s totais e as medianas
históricas de 1.539 e 5.271 s são informativos. Uma diferença persistente
entre partições justifica mover o limite com base nos módulos mais lentos.

| Oportunidade | Impacto esperado | Esforço e risco | Tratamento |
| --- | --- | --- | --- |
| Git temporário, subprocessos CLI/MCP, worktrees e polling | Alto no Windows | Médio | Módulos em VMs paralelas, mantendo esperas, locks e cleanup. |
| Venvs limpas, instalação por nome, SDK e shells | Alto | Alto ao compartilhar estado | Separar das partições e preservar a instalação real por ambiente. |
| Instalação de dependências | Variável | Baixo | Cache de downloads e nova instalação com verificação. |
| Links e lint repetidos | Baixo no total, alto no feedback | Baixo | Antecipar uma vez. |
| Fixtures, coleta e imports | Medir por seleção | Alto ao compartilhar estado | Manter escopos e contabilizar o custo extra dos jobs. |

## Cache, integridade e recuperação

O [cache pip do setup-python](https://github.com/actions/setup-python/blob/v7.1.0/README.md#caching-packages-dependencies)
usa um diretório próprio no temporário do runner durante preparação e instalação.
A [chave](https://github.com/actions/setup-python/blob/6d4fd22b20465ccc0f7354476588e8df7c9ca0e0/src/cache-distributions/pip-cache.ts)
inclui sistema, arquitetura, Python e hash dos manifestos. Ausência de acerto
exato pode incluir restauração parcial. Envs, wheel local, perfis e evidências
ficam fora. As provas de distribuição e instalação usam ambientes isolados,
sem reutilizar esse diretório. O cache nunca comprova origem.

`ci-wheel-*` e `ci-proof-*` têm retenção de um dia e incluem execução e
tentativa no nome. Cada consumidor confere a origem e o digest independente
antes de instalar e novamente após as provas. O job final exige os jobs
obrigatórios aprovados na própria tentativa, inclusive instalador e Codex.
Uma reexecução parcial serve para diagnóstico. Para obter outro candidato,
execute todos os jobs juntos. Em caso de falha na API ou evidência ausente,
a publicação fica bloqueada.

No Windows 3.13 o job final baixa os bytes originais, confere o ambiente
de qualificação e chama [lab_candidate.py](../../scripts/lab_candidate.py)
para verificar novamente o hash, metadados e extras. O ZIP contém somente
o wheel, `candidate.json` e `SHA256SUMS`. Confira o SHA testado e o da
branch conforme o [guia Windows](lab-windows.md). Esta cadeia pressupõe
workflow e código revisados. O pacote de desenvolvimento não tem assinatura.

Para reverter, reverta o commit do CI com os scripts, testes e documentação
em uma branch a partir de `origin/develop`. Preserve eventuais provas Codex
integradas depois. Valide o diff com actionlint e os contratos focais. A
matriz anterior volta a executar em série por par e pode expor o candidato
antes do sucesso global. Exija o resultado completo antes de usá-lo.
