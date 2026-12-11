# Changelog

O histórico registra alterações observáveis e limites relevantes. Uma seção
de versão não implica publicação automática em um registry.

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
