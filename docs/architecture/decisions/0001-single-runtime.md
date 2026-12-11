# ADR 0001 — Um runtime para a base

**Status:** adotada na fundação.

## Contexto

Uma governança consumida por hosts diferentes precisa conservar as mesmas
decisões, sem exigir o SDK de cada fornecedor ou uma cadeia de subprocessos
apenas para avaliar política.

## Decisão

Implementar domínio, aplicação e CLI em um pacote Python. O núcleo não
importa SDKs de IA. MCP é um transporte opcional que usa os mesmos casos de
uso. Distribuir um wheel instalável; não exigir o checkout para operar.

## Consequências

O runtime inicial exige Python. Adapters de outras linguagens podem usar
contratos JSON, sem reimplementar a política. Não há pacote Node, servidor
HTTP ou binário autossuficiente na primeira entrega. Sua introdução depende
de um consumidor concreto.
