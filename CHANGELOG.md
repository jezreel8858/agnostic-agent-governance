# Changelog

O histórico registra alterações observáveis e limites relevantes. Uma seção
de versão não implica publicação automática em um registry.

## Não lançado — Consulta governada de conhecimento externo

### Adicionado

- Capability `knowledge.query` com efeito remoto explícito, fontes resolvidas
  por configuração confiável e autorização vinculada ao pedido completo.
- Leitor dos manifestos, estado ativo, artefatos e recibo conjunto reais do
  `notebooklm-codebase-sync`, sem um segundo extrator ou exportador.
- Adapter opcional NotebookLM por MCP stdio ou streamable HTTP, com
  start/polling delimitados, checkpoints e recuperação sem replay incerto.
- CLI e ferramentas MCP de preparação, execução, status, reconciliação e
  conferência focal de citações.
- Relatório histórico separado da validade atual de fontes e arquivos
  citados; coordenadas propostas produzem observação suplementar.
- Contratos públicos de consulta e citações, tutorial, referência de fontes
  e roteiro de piloto com medição observável.
- Pack `software-engineering` 1.1.0 para a capacidade adicional. A versão
  do pacote Python permanece 0.1.0; identifique esta entrega pelo commit.

### Limites declarados

- Conteúdo externo é consultivo e não aprova alterações ou satisfaz checks.
- Provider, autenticação e configuração externa ao checkout cabem ao operador.
- Correspondência de fonte, hash e literal não prova correção semântica.
- Orçamento de saída não limita memória do SDK, tráfego ou cobrança.
- Fixtures não representam homologação de contas ou hosts; ganhos de custo
  e qualidade ainda dependem de piloto real.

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
