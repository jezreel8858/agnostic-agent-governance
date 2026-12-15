# ADR 0007 — Composição explícita e operações compartilhadas

**Status** Adotada para a [issue #8](https://github.com/jezreel8858/agnostic-agent-governance/issues/8).

## Contexto

Em [develop@09fd318](https://github.com/jezreel8858/agnostic-agent-governance/commit/09fd3182b07885bf623257ca22c9458086c36a80),
a fachada construía a tarefa e a tarefa recebia a própria fachada.
O import de retorno era apenas de tipagem. Em execução a tarefa conhecia
quatro métodos privados, o banco, o workspace, o lock e as capacidades.
Também repetia a montagem dos registros e parte da admissão dos filhos.
Isso obrigava a considerar o ciclo de colaboração até para mudar o executor.

## Decisão

Manter um pacote, um runtime e um banco SQLite por workspace. Simplicidade,
baixo acoplamento e manutenção localizada orientam as mudanças. A
[matriz de imports](../repository-map.md) protege a direção das dependências.

- `application.service` escolhe as implementações locais. A fachada preserva
  os métodos públicos e delega a colaboradores já construídos.
- `OperationContext` reúne a configuração que vinculou os pedidos. A
  preparação usa a mesma política para decidir, calcular o digest e montar
  o registro. O contexto é recarregado nas verificações posteriores.
- `Operations` concentra as decisões sobre cada run e o protocolo de efeitos.
  O protocolo estrutural `Executor` descreve as três operações que o
  módulo de execução já oferece e identifica as fontes dos eventos.
  Funções simples bastam para carregar contexto, observar inputs e obter a hora.
- `BoundedChange` controla o conjunto finito de filhos, as observações e a
  aprovação conjunta. O domínio calcula o vínculo da verificação, as razões
  de conclusão e a validade atual a partir dos dados observados.

## Consequências

O mesmo lock reentrante protege a tarefa até a última observação e a gravação
da conclusão. A execução de um filho confere o vínculo persistido com a
revisão. A entrada avulsa não permite aprovar ou executar esse filho.
Reconciliação e resolução pelo operador continuam disponíveis para recuperação.

`RunStore` mantém migração v1→v2, revisões, eventos, runs e tarefas juntos.
A criação e o aceite vinculam várias tabelas na mesma transação. Separar
repositórios exigiria coordenação adicional. O acesso de leitura compartilha
o fechamento das conexões e o tratamento de falhas. O lock é cooperativo e
um efeito externo continua separado da transação SQLite.

Os [testes de arquitetura](../../../tests/unit/test_architecture.py) verificam
imports estáticos e ciclos. Testes de integração exercitam efeitos locais
e recuperação. Nenhum desses resultados homologa uma IDE.

## Consulta externa ainda planejada

O [PR #7](https://github.com/jezreel8858/agnostic-agent-governance/pull/7)
foi examinado em [d153dcf](https://github.com/jezreel8858/agnostic-agent-governance/tree/d153dcf1c59615fde10bea323f8f9ca1bdcaa4b9/src/aag)
fora da base desta decisão. Ao integrar a
[issue #4](https://github.com/jezreel8858/agnostic-agent-governance/issues/4),
preservar o [ADR 0005](0005-external-knowledge-consultation.md) e conciliar os seguintes pontos.

| Ponto observado na proposta | Implicação para a integração futura |
|---|---|
| `Consultations` recebe a fachada e `service.py` volta à consulta para vincular, revalidar e executar. | Compor os colaboradores de consulta explicitamente. Usar as operações comuns e revalidar destino, autorização, fontes e conversa inclusive pela entrada genérica. |
| `adapters/knowledge/config.py` e `notebooklm.py` tratam conexão, versões e ferramentas. | Conservar SDK opcional, autenticação e nomes de ferramentas no adaptador. Preservar digest efetivo, limites de tempo e saída e reserva antes do envio. |
| `adapters/evidence/sync.py` interpreta estado, manifesto e recibos do sincronizador. A preparação propaga detalhes dessa resolução. | Isolar o formato no leitor e fornecer apenas identidade, revisão, geração, cobertura, IDs, digests e evidência necessários. Manter conferência de fontes e citações, com lacunas explícitas. |
| O armazenamento proposto parte de v1 e acrescenta checkpoints. | Preservar a migração v2 e as transações dos filhos. Registrar checkpoint, revisão e evento juntos. Após interrupção, observar apenas uma consulta recuperável, sem reenviar a pergunta. |

Resultados externos têm valor consultivo. Não conferem autorização nem
substituem evidência local de um check.
