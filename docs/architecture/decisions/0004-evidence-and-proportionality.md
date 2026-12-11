# ADR 0004 — Controles proporcionais e alegações limitadas à evidência

**Status:** adotada na fundação.

## Contexto

Uma instrução renderizada não comprova restrição de ferramentas; uma
simulação não homologa um host; um teste determinístico não mede qualidade
semântica de um modelo.

## Decisão

Vincular controles ao efeito e às capacidades efetivamente integradas.
Separar avaliação diagnóstica de preparação, aprovação e execução.
Identificar a procedência das evidências e distinguir conformidade do
núcleo, integração real e comportamento de modelo. Manter aprovação na CLI
do operador e fora da interface MCP.

## Consequências

Os relatórios podem declarar indisponibilidade ou evidência insuficiente.
A aprovação local pressupõe um contexto confiável; não autentica uma pessoa
nem isola um agente com shell irrestrito. Não haverá nota global que oculte
falha crítica, nem benchmark de modelo sem uma sessão real correspondente.
