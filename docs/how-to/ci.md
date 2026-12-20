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

Na base, 68 skips do Lab somavam-se a dois casos POSIX no Windows ou
11 casos Windows nos demais sistemas. Com `AAG_LAB_WHEEL=1` a seleção
explícita em 3.13 incluía os 68 e mais dois estados de limpeza já testados.
O verificador compara as identidades dessa seleção, sem congelar contagens.
Provas Codex ficam fora da descoberta padrão. Ao integrar o PR #52, mantenha
o timeout ampliado e execute também `python -m scripts.ci_tests turns
tests/integration/lab_codex_turns.py` antes do envio da evidência Codex.

Para reproduzir uma falha, use uma venv descartável com os extras `dev,mcp`
e execute apenas o recorte afetado. Por exemplo, rode
`python -m pytest -q tests/unit/test_ci.py`. Para localizar um ID divergente,
colete só o módulo suspeito com `python -m pytest --collect-only -q <módulo>`
e compare `scripts.ci.node_hash(nodeid)` com a diferença indicada. Confira
a versão, SO e parâmetros gerados. Deixe a suíte ampla para o Actions.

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
