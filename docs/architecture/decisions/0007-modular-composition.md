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

O AAG permanece um monólito modular simples e independente de fornecedores,
com um pacote, um runtime e um banco SQLite por workspace. A
[matriz de imports](../repository-map.md) protege a direção das dependências.

- A composição manual em `application.service` escolhe as implementações
  concretas com base em configuração confiável. A fachada preserva os
  métodos públicos e delega a colaboradores já construídos.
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

### Substituibilidade das integrações

Toda integração externa opcional deve poder ser desabilitada, removida ou
substituída sem comprometer o núcleo, os contratos públicos de governança
ou funcionalidades não relacionadas. A composição seleciona os adaptadores
explicitamente, sem descoberta automática ou registro genérico de plugins.

O núcleo consumidor define contratos pequenos, explícitos e neutros em
relação a fornecedores. Os adaptadores traduzem dados para esses contratos
e isolam SDKs opcionais, nomes de ferramentas, autenticação e formatos
externos. Só se justifica uma interface ou abstração quando resolve uma
necessidade concreta de desacoplamento ou teste isolado.

Testes focais devem demonstrar a substituição e o funcionamento sem a
integração opcional. Use doubles quando bastarem. O
[teste de execução](../../../tests/unit/test_operations.py) exercita
`Operations.execute` com um double de `Executor` e verifica as transições,
o resultado e a origem da evidência sem chamar o executor local.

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

## Decisão vinculante para a futura consulta externa

Na [issue #4](https://github.com/jezreel8858/agnostic-agent-governance/issues/4),
preservam-se os controles do [ADR 0005](0005-external-knowledge-consultation.md).
As referências a notebooks e ao sincronizador nesse ADR descrevem uma
combinação possível. A aplicação deverá definir duas fronteiras independentes.

- `KnowledgeProvider` consulta o escopo autorizado e devolve um resultado
  consultivo normalizado. NotebookLM é uma implementação opcional e substituível.
- `SourceCatalog` resolve fontes e revisões, informa proveniência e atualidade
  e permite verificar referências. O adaptador de `notebooklm-codebase-sync`
  é uma implementação opcional e substituível. O catálogo não realiza uploads.

Os contratos compartilhados usam referências opacas e delimitadas para
coleções e fontes. Não exigem `notebook_id`, sessão, polling, publicação
ou formatos internos de um sincronizador. Continuação, observação e
recuperação são capacidades explícitas de cada implementação.

A composição seleciona cada adaptador por configuração confiável do operador,
fora do workspace consumidor. Na ausência de um ou de ambos, a instalação,
as operações e as tarefas locais continuam sem carregar os respectivos SDKs,
ler credenciais ou exigir artefatos de publicação.

Antes de qualquer efeito remoto, a aplicação verifica a compatibilidade
das referências e das capacidades exigidas. Recusa combinações incompatíveis
ou indisponíveis de forma explícita e segura apenas no percurso afetado,
sem fallback silencioso nem ampliação de escopo.

A troca preserva autorização exata, proveniência, limites, isolamento de
conversas e recuperação sem reenvio. Mudanças de provedor, catálogo, destino,
fontes, revisão, configuração, parâmetros ou dados transmitidos exigem
revalidar o vínculo com o pedido autorizado. Se o vínculo mudar, a autorização
anterior deixa de valer. A aplicação mantém a política, o orçamento, a
idempotência e os checkpoints. Registra efeitos incertos e distingue
evidência ausente, desconhecida ou divergente de confirmação.

Na integração futura, testes focais devem substituir cada colaborador
por um double compatível, mantendo o outro e o caso de uso inalterados.
Devem também cobrir a ausência de ambos e a recusa antes de efeitos, com
os mesmos controles pela aplicação, CLI e MCP.

### Impacto no candidato

O [PR #7](https://github.com/jezreel8858/agnostic-agent-governance/pull/7)
foi examinado em [d153dcf](https://github.com/jezreel8858/agnostic-agent-governance/tree/d153dcf1c59615fde10bea323f8f9ca1bdcaa4b9/src/aag)
fora da base desta decisão. Os pontos abaixo se aplicam à futura integração.

| Ponto observado na proposta | Implicação para a integração futura |
|---|---|
| `Consultations` recebe a fachada e `service.py` volta à consulta para vincular, revalidar e executar. | Compor os colaboradores de consulta explicitamente. Usar as operações comuns e revalidar destino, autorização, fontes e conversa inclusive pela entrada genérica. |
| `adapters/knowledge/config.py` e `notebooklm.py` tratam conexão, versões e ferramentas. | Conservar SDK opcional, autenticação e nomes de ferramentas no adaptador. Preservar digest efetivo, limites de tempo e saída e reserva antes do envio. |
| `adapters/evidence/sync.py` interpreta estado, manifesto e recibos do sincronizador. A preparação propaga detalhes dessa resolução. | Isolar o formato no leitor e fornecer apenas identidade, revisão, geração, cobertura, IDs, digests e evidência necessários. Manter conferência de fontes e citações, com lacunas explícitas. |
| O armazenamento proposto parte de v1 e acrescenta checkpoints. | Preservar a migração v2 e as transações dos filhos. Registrar checkpoint, revisão e evento juntos. Após interrupção, observar apenas uma consulta recuperável, sem reenviar a pergunta. |

Resultados externos têm valor consultivo. Não conferem autorização nem
substituem evidência local de um check.
