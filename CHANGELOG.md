# Changelog

O histórico registra alterações observáveis e limites relevantes. Uma seção
de versão não implica publicação automática em um registry.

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
