# Changelog

O histórico registra alterações observáveis e limites relevantes. Uma seção
de versão não implica publicação automática em um registry.

## 0.2.0 — AAG-Distribution (publicação pendente)

- `aag distribution` relata versão, origem local e proveniência declarada
  sem consulta remota. O JSON de `--version` permanece compatível.
- [Instalação pelo nome e kits Windows x64](docs/how-to/installation.md)
  com Python 3.12 e 3.13, perfis mínimo e MCP. A
  [release manual](docs/how-to/releases.md) vincula wheel, ZIPs, testes e digests.
- O modo gerenciado confere compatibilidade de documentos e coordenação,
  preserva a seleção recuperável e permite inspecionar e remover ambientes
  com comprovante de propriedade. O estado v4 e o índice v1 não são migrados.
  Clientes sem o contrato atualizado não podem ser reativados pelo instalador.

## Não lançado — AAG-Parallel

- Demandas, participantes, reservas com geração e recuperação explícita.
- Worktrees Git autorizadas e cadastro dinâmico por janela. Configuração
  por âncora, descoberta opcional e admissão em lote.
- Continuidade de plano e análise consultiva de integração. Pack 1.7.0,
  grupo MCP `parallel` optativo e índice local v1 separado do SQLite v4.
  [Guia e limites](docs/how-to/parallel-work.md).

## Não lançado — Experiência do desenvolvedor e prontidão operacional

- Instalação local mínima ou com MCP, suporte a wheelhouse offline, setup
  e troca recuperável de ambientes por versão. A revisão ou o hash do
  wheel identifica os builds anteriores à proveniência de release.
- Doctor por contexto, self-test offline, verificação e comparação de
  bundles com executável absoluto e inventário configurável.
- Descoberta por raiz, lista de planos, retomada, pendências, inspeção
  de propostas e diagnósticos locais opcionais. SQLite permanece na v4.
- O pack passa a `1.6.0` para identificar a orientação nova de descoberta
  e retomada seletiva. Gere projeções em staging externo e compare-as antes
  da atualização manual. A política de aprovação permanece a mesma.
- O MCP individual devolve erros de governança estruturados como no modo
  de ecossistema. A [validação operacional](docs/how-to/operational-readiness.md)
  documenta os limites de cada prova e os pilotos ainda necessários.

## Não lançado — Consulta governada de conhecimento externo

### Adicionado

- Capability `knowledge.query` com efeito remoto explícito, fontes resolvidas
  por configuração confiável e autorização vinculada ao pedido completo.
- Portas independentes `KnowledgeProvider` e `SourceCatalog`. O operador
  seleciona implementações compatíveis fora do workspace consumidor.
- Leitor dos manifestos, estado ativo, artefatos e recibo conjunto do
  `notebooklm-codebase-sync`, sem um segundo extrator ou exportador.
- Adaptador opcional NotebookLM por MCP stdio ou streamable HTTP, com
  chamadas delimitadas, checkpoints e recuperação sem reenvio da pergunta.
- CLI e ferramentas MCP de preparação, execução, status, reconciliação e
  conferência focal de citações.
- Relatório histórico separado da validade atual de fontes e arquivos
  citados; coordenadas propostas produzem observação suplementar.
- Contratos públicos de consulta e citações, tutorial, referência de fontes
  e roteiro de piloto com medição observável.
- Pack `software-engineering` 1.2.0 para a capacidade adicional. A versão
  do pacote Python permanece 0.1.0. Identifique esta entrega pelo commit.

### Compatibilidade

O [contrato de consulta](docs/reference/contracts.md) substitui os formatos
experimentais do PR #7 em `d153dcf`. Revise a configuração antes de habilitar
a integração. A autorização anterior não se transfere para outro vínculo.
As operações e tarefas locais continuam disponíveis sem essas integrações.

### Limites declarados

- Conteúdo externo é consultivo e não aprova alterações ou satisfaz checks.
- Provedor, catálogo, autenticação e configuração externa ao checkout cabem ao operador.
- Correspondência de fonte, hash e literal não prova correção semântica.
- Orçamento de saída não limita memória do SDK, tráfego ou cobrança.
- Fixtures não representam homologação de contas ou hosts. Ganhos de custo
  e qualidade ainda dependem de piloto real.

## Não lançado — tarefas bounded-change

### Adicionado

- Tarefas com proposta imutável por identidade e revisão, operações concretas
  e aprovação única vinculada a um conjunto finito de runs.
- Manifesto unido de arquivos alterados, inputs declarados dos checks e
  configuração; conferência de entradas antes e depois da verificação.
- Conclusão histórica separada da validade atual, retomada sem replay de
  operações terminais e revisão posterior com história preservada.
- Comandos `task prepare`, `approve`, `execute`, `status` e `reconcile`, com
  o mesmo serviço de aplicação usado pelas quatro novas tools de tarefa MCP.
- Coordenação local entre processos para efeitos e observações no workspace.
- Contratos `task_request`, `input_manifest` e `task`; pack de engenharia de
  software 1.1.0 com execução `bounded_change_v1`.
- Exemplo de tarefa pelo serviço público, tutorial, recuperação e roteiro
  de pilotos em Codex e Copilot JetBrains.

### Limites

- Inputs têm cobertura declarada e subprocessos continuam sem sandbox AAG.
- Falha de check não concede tentativas ilimitadas; efeitos incertos exigem
  reconciliação e relato do operador não equivale a teste observado.
- Pilotos reais de hosts permanecem pendentes. A versão do pack não altera
  implicitamente a versão do pacote Python nem publica uma release.

## 0.1.0 — Fundação

### Adicionado

- Pacote Python instalável com núcleo determinístico e contratos JSON Schema.
- Uma camada de aplicação para preparação, autorização, execução, consulta
  e recuperação de tentativas.
- Executor local de leitura, escrita por conteúdo aprovado e checks nomeados.
- SQLite local por workspace com controle de revisão e idempotência.
- Paths configuráveis, diagnóstico explícito e suporte a defaults da plataforma.
- Pack inicial de engenharia de software, workflows e skills canônicos.
- Transporte MCP opcional e bundles revisáveis para hosts selecionados.
- Tutorial executável com fixture descartável, referência e decisões
  arquiteturais.
- Testes focais, matriz de Actions em três sistemas e duas versões Python,
  verificação de wheel instalado e smoke do benchmark de política.

### Limites declarados

- Aprovação local pressupõe contexto confiável; não autentica identidade humana.
- Processos herdam permissões do SO; controle de argv não é sandbox.
- Não há homologação geral de sessões nativas Copilot, Codex ou Claude.
- O benchmark inicial é sintético e não mede qualidade semântica de modelos.
- Não há publicação automática de pacote, serviço remoto ou banco distribuído.
