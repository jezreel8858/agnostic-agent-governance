# Contribuir

O Agnostic Agent Governance mantém decisões de governança em um núcleo pequeno,
com contratos verificáveis e integrações que declaram seus limites. Uma mudança
deve resolver um problema concreto e manter essa separação.

## Preparar o ambiente

Use Python 3.12 ou 3.13. Em um ambiente virtual destinado ao projeto:

```console
python -m pip install -e ".[dev,mcp]"
```

O extra `mcp` instala o transporte opcional; não instala SDKs de modelos.
Consulte [instalação e caminhos](docs/how-to/installation.md) se a máquina tiver
restrições de escrita. Não é necessário alterar permissões do sistema.

## Criar a branch de trabalho

Use sempre a `develop` remota atualizada como base. Em um checkout limpo:

```console
git fetch origin
git switch -c feat/nome-da-feature origin/develop
```

Se houver trabalho em andamento, preserve-o e use uma worktree dedicada criada
a partir de `origin/develop`. Antes de publicar ou atualizar o PR, confira se
`develop` avançou e resolva os conflitos na branch de trabalho, preservando as
mudanças de ambos os lados.

## Implementar uma mudança

1. Identifique o comportamento esperado, o contrato afetado e os consumidores.
2. Implemente a menor mudança que resolva a causa. Mantenha decisões de domínio
   fora de CLI, transporte MCP e projeções de hosts.
3. Acrescente ou ajuste testes para riscos materiais: permissões, efeitos,
   transições, compatibilidade ou recuperação.
4. Atualize a referência e os exemplos quando o contrato público mudar.
5. Abra o PR com objetivo, escopo, validações focais e limitações de evidência.

Antes de editar, consulte [AGENTS.md](AGENTS.md) e o
[mapa do repositório](docs/architecture/repository-map.md). Os identificadores de
código e contratos são em inglês; a documentação principal é em português.

Após o merge confirmado em `develop`, remova a branch da demanda, local e
remota quando ainda existir. Preserve trabalho não integrado e verifique
worktrees associados antes de removê-la. Não use exclusão forçada para
contornar conteúdo pendente.

## Validar proporcionalmente

Para continuidade e revisão, escolha os casos pertinentes entre
`tests/integration/test_evolution_continuity.py`, `test_reviewed_documents.py`,
`test_engineering_review.py` e `test_evolution_scenario.py`. A última prova
abre dois processos com projetos descartáveis. Para a distribuição, use
`tests/conformance/test_host_inventory.py` e `test_skill_audit.py`.
O [avaliador offline](benchmarks/README.md) distingue traços sintéticos,
execução do núcleo e medições de transporte. Inclua contraprovas quando
alterar uma regra ou sinal. Reserve a matriz completa para o Actions.

Execute localmente os testes dos comportamentos que você modificou, usando
arquivos ou node IDs específicos. Por exemplo:

```console
python -m pytest tests/unit/test_documentation.py -q
python -m ruff check scripts/check_docs.py tests/unit/test_documentation.py
python scripts/check_docs.py
```

A suíte completa pertence à matriz do GitHub Actions. Ela exercita Python 3.12
e 3.13 em Linux, Windows e macOS, instala o wheel produzido e verifica o uso da
CLI fora do checkout. Não declare testes executados quando apenas inspecionou
seu código ou consultou um resultado de CI.

Os testes de consulta usam fontes sintéticas, doubles de provedor ou catálogo
e servidores MCP controlados. Demonstre a troca de cada integração de forma
independente e preserve os percursos locais na ausência de ambas. Esses testes
dispensam login e conta NotebookLM. Um piloto autorizado deve registrar host,
versões, commit, escopo, observações e limites conforme o
[guia operacional](docs/how-to/governed-knowledge.md).

## Regras de compatibilidade

- Uma capacidade declarada por um host não concede permissão para executar.
- Uma projeção de instruções não prova enforcement nativo do host.
- Mudanças de significado ou campos obrigatórios exigem tratamento explícito
  da versão do contrato, com casos de aceitação e rejeição.
- SDKs, credenciais e chamadas de modelos não podem ser requisitos do núcleo.
- Testes com adapters falsos devem indicar essa procedência. Adapters reais
  precisam de testes próprios para a alegação que apresentam.
- Não acrescente uma segunda máquina de estados ou fonte de políticas para
  atender a um transporte.

## Documentação e segurança

O verificador de documentação confere destinos de links Markdown locais.
Ele não valida âncoras nem a disponibilidade de URLs externas; a revisão deve
conferir esses elementos quando forem alterados.

Para uma vulnerabilidade, siga [SECURITY.md](SECURITY.md). Não inclua segredos,
caminhos privados ou conteúdo de projetos consumidores em fixtures, logs ou PRs.
