# Planejar, implementar e revisar em sessões diferentes

Vamos corrigir uma linha em um cache sintético. O valor deve expirar no
instante exato do prazo. O exemplo usa ferramentas nativas para a edição
e o teste, com autorização para trabalhar apenas no projeto descartável.
O AAG registra o plano e confere os arquivos. Não há conta externa,
provider de IA ou agente personalizado obrigatório.

## Preparar uma vez

Use Python 3.12 ou 3.13 em um ambiente dedicado. Na raiz do AAG, escolha
diretórios irmãos novos. O primeiro comando Python extrai do
[corpus](../../benchmarks/collaboration-corpus.json) a fixture e um plano
já escrito para que o exemplo possa ser repetido sem modelo.

```console
python -m pip install .
python -c "import json,pathlib; d=json.loads(pathlib.Path('benchmarks/collaboration-corpus.json').read_bytes()); p=pathlib.Path('../cache-demo'); p.mkdir(); (p/'cache.py').write_bytes(d['fixture']['cache.py'].encode()); (p/'plan.json').write_bytes(json.dumps(d['plan']).encode())"
aag --workspace ../cache-demo init --project-id cache-demo
aag --workspace ../cache-demo --runtime-dir ../cache-state render --host copilot-vscode --output ../cache-bundle
```

Para IntelliJ, use `copilot-jetbrains` em outra saída. Confira as opções
para [outros hosts](../reference/host-compatibility.md). Revise o bundle
e integre apenas instruções e skills pertinentes, com as referências.
Preserve arquivos existentes. Sem descoberta automática, aponte para
`.github/skills/planning/SKILL.md` no Copilot. Use a skill da responsabilidade
atual e leia as referências indicadas quando necessário.

A CLI basta para o exercício. Para operar diretamente por MCP, instale
`python -m pip install ".[mcp]"` e siga o [guia de integração](../how-to/host-bundles.md).
No VS Code, configure `AAG_WORKSPACE` e `AAG_RUNTIME_DIR` com os caminhos
absolutos de `cache-demo` e `cache-state` no ambiente que inicia a IDE.
Revise a entrada do servidor antes de integrá-la. Confira qual workspace
e runtime o servidor efetivamente usa. Não instale hooks para este exercício.

## Sessão de planejamento

Abra o projeto `cache-demo` no host e escolha o modelo. Em uma demanda real,
peça por exemplo “Planeje a migração de Hazelcast para Redis seguindo as
diretrizes do projeto. Registre decisões, tarefas e testes para a próxima
sessão.” Para o exercício, examine o plano existente e confirme a condição
de expiração em `cache.py`. Os comandos restantes partem de `cache-demo`.

```console
aag --runtime-dir ../cache-state plan register --file plan.json
aag --runtime-dir ../cache-state plan status cache --export markdown
```

Guarde o digest e compartilhe a referência `cache`, revisão 1.
`--export json` entrega o plano portátil. Em outra máquina, confirme a
base e envie o JSON ao destinatário autorizado. O plano pode ser lido
diretamente. A exportação não transfere o banco, aprovações ou fatos locais.

## Sessão de implementação

Escolha o modelo para a tarefa delimitada. Peça “Retome o plano cache,
implemente a próxima tarefa e encaminhe a unidade para revisão.” O modelo
pode usar `plan_status` ou os comandos equivalentes.

```console
aag --runtime-dir ../cache-state plan status cache
aag --runtime-dir ../cache-state plan status cache --plan-revision 1 --task-id expiry
```

Confira a base, o escopo e a versão 0. Em `cache.py`, substitua
`now <= expires` por `now < expires`. Crie `test_cache.py` com o conteúdo abaixo.

```python
import unittest
from cache import lookup


class Expiry(unittest.TestCase):
    def test_boundary(self):
        entries = {"k": ("hit", 5)}
        self.assertEqual([lookup(entries, "k", t) for t in (4, 5, 6)], ["hit", None, None])
```

Execute `python -B -m unittest test_cache`. Se passar, salve o fato abaixo
em `implementation.json`. Os JSONs deste tutorial servem de entrada local.
Em um projeto real, mantenha-os em local apropriado fora do código.

```json
{
  "schema_version": "1", "plan_id": "cache", "plan_revision": 1,
  "task_id": "expiry", "expected_version": 0, "record_id": "fix-1",
  "kind": "implementation", "summary": "Expiração no limite corrigida",
  "declared_tests": ["python -B -m unittest test_cache passou na sessão"]
}
```

```console
aag --runtime-dir ../cache-state plan record --file implementation.json
```

O serviço guarda hashes dos dois arquivos. O teste fica como relato.
Se a política exigir execução mediada, use o [percurso governado](local-change.md)
e vincule a proposta ao [plano](../reference/contracts.md#colaboração)
antes de registrar sua implementação. Preserve a aprovação exata do operador.

## Revisão e continuidade

Use a revisão nativa do host ou abra outra sessão. Peça para examinar o
diff, a condição de expiração e a regressão, incluindo contraprovas.
O revisor pode consultar o manifesto e comparar os arquivos com a base.

```console
aag --runtime-dir ../cache-state plan status cache --record-id fix-1
```

Se o parecer for favorável, copie o `binding_digest` da observação para
`review.json` no lugar de `DIGEST`. Use a origem verdadeira. O exemplo
representa uma segunda sessão que recebeu apenas o relato do teste.
Em autorrevisão, use `self_review`.

```json
{
  "schema_version": "1", "plan_id": "cache", "plan_revision": 1,
  "task_id": "expiry", "expected_version": 1, "record_id": "review-1",
  "kind": "review", "implementation_id": "fix-1", "binding_digest": "DIGEST",
  "summary": "O limite e os três casos correspondem ao critério",
  "origin": "other_session", "verdict": "PASS", "findings": [],
  "limitations": ["Sem execução própria do teste"],
  "declared_tests": ["Resultado recebido do implementador"]
}
```

```console
aag --runtime-dir ../cache-state plan record --file review.json
aag --runtime-dir ../cache-state plan status cache
```

Espere `reported`, parecer atual e independência `unverified`. Para testar
a validade, restaure a comparação inclusiva na fixture e consulte de novo.
A tarefa reaparece em `next_task_id` com `stale`. O parecer continua
acessível por `--record-id review-1`.

Se o revisor identificar um defeito, registre `CHANGES_REQUESTED` com os
achados. Corrija o problema, valide, registre a implementação com outro ID
e peça novo parecer sobre seu vínculo. Use a versão devolvida pela última
consulta em cada acréscimo. O [roteiro de pilotos](../how-to/collaboration-pilots.md)
permite avaliar esse percurso em IDEs reais.
