# Operar, recuperar e avaliar consultas governadas

Pela CLI ou pelo servidor MCP do AAG, a consulta passa pela mesma política,
aprovação e execução de operações. O `SourceCatalog` resolve as fontes e
verifica referências. O `KnowledgeProvider` consulta apenas a seleção
autorizada e normaliza a resposta consultiva. Este guia usa os adaptadores
opcionais do Codebase Sync e do NotebookLM. Uma chamada direta do host ao
MCP do NotebookLM segue um [percurso separado](notebooklm-consultation.md).

Para executar uma consulta, siga o [tutorial](../tutorials/knowledge-consultation.md).
Para conhecer as decisões, consulte o
[ADR 0008](../architecture/decisions/0008-governed-knowledge-runtime.md).

## Instalação e configuração

Para operar e executar tarefas locais pela CLI, basta instalar o AAG sem
extras e omitir a seção `knowledge`. Nenhum SDK, credencial ou arquivo de
publicação é necessário nesse percurso. Para suspender uma conexão, defina
`enabled = false` na tabela correspondente de `knowledge.connections`.

Para usar o adaptador NotebookLM, instale o AAG com `[mcp]`. Para o transporte
stdio, instale o pacote `notebooklm-mcp-cli` em ambiente separado e mantenha
seu executável acessível pelo caminho absoluto configurado.
A configuração admite declarações `package_version = "0.16.9"` ou `"0.18.2"`
para `contract_version = "0.16.9"`. Consulte os formatos reais e o exemplo
TOML em [fontes do sincronizador](../reference/knowledge-sources.md).

O operador prepara previamente a autenticação conforme a
[documentação do pacote comunitário](https://github.com/jacob-bd/gemini-notebook-mcp-cli/blob/d639213634c2f850e90c8f086aaf1f88a5d146a3/docs/AUTHENTICATION.md).
O AAG não instala o provedor, não lê seus arquivos de credenciais e não
inicia login ou troca de perfil. Não coloque segredos no pedido, no manifesto do projeto
ou em arquivos versionados. Proteja o `config.toml` com as permissões locais
adequadas. Ele pode conter ambiente de processo ou cabeçalhos HTTP.

O arquivo com `knowledge` precisa estar fora do workspace consumidor.
Um caminho de configuração explícito precisa apontar para um arquivo TOML
válido, mesmo que outra opção sobrescreva o diretório de runtime.

### Escolher os adaptadores

Em `[knowledge.connections.notes]`, por exemplo, defina o destino
`destination_id = "nome-operador"`. A conexão fica habilitada por padrão.
O pedido usa apenas o alias `notes` para selecioná-la. Configure suas subtabelas
no arquivo do operador, usando o [exemplo completo](../reference/knowledge-sources.md).

| Subtabela | Decisão do operador |
| --- | --- |
| `provider` | Selecione `adapter = "notebooklm-mcp"` e configure transporte, versões e intervalo de observação. |
| `catalog` | Selecione `adapter = "notebooklm-codebase-sync"` e configure `notebook_id`, estado e arquivos de publicação aplicáveis. Mapeie os projetos em `catalog.projects`. |
| `limits` | Defina os tetos para pergunta, resposta, prazo e número total de chamadas. |

Cada adaptador valida seus próprios parâmetros. Um substituto pode ser
selecionado independentemente quando estiver disponível na composição do
AAG. Nesta entrega há uma implementação de produção para cada papel. O
modelo não fornece executável, endpoint, credenciais, IDs de fontes ou
caminhos de publicação. O AAG recusa referências de coleção ou fontes
incompatíveis e capacidades insuficientes antes do envio. Se um adaptador
faltar, a consulta afetada falha sem mudar de destino ou ampliar a seleção.

Revise o destino configurado e a coleção efetiva em `run.request.remote`.
Alterar o provedor, catálogo, configuração efetiva, revisão, fontes,
parâmetros ou dados transmitidos invalida o vínculo anterior. Prepare e
revise o novo pedido antes de aprová-lo.

### Escolher transporte

| Opção | Configuração | Recuperação e limite |
| --- | --- | --- |
| `stdio` | Executável absoluto, `args` e `env` opcionais. | O início e as observações usam o mesmo processo. Após encerrá-lo, o identificador local da consulta deixa de permitir retomada. |
| `streamable-http` | URL HTTPS, ou HTTP de loopback, e `headers` opcionais. | Permite observar a mesma consulta identificada no mesmo serviço, se ainda existir e dentro do prazo e orçamento originais. |

URLs com credenciais embutidas, parâmetros de consulta ou fragmentos são rejeitadas.
O cliente HTTP não segue redirecionamentos nem herda proxies e credenciais de
ambiente. O operador prepara a autenticação e o comportamento do servidor
HTTP. Sua configuração interna fica fora do controle do AAG.

O processo stdio inicia no diretório da configuração confiável. Esse caminho
integra o digest de lançamento. Proteja o diretório, o executável e os arquivos
referenciados pelos argumentos. O AAG não autentica os bytes do executável.
O adaptador NotebookLM fixa estas variáveis em stdio.

```text
NOTEBOOKLM_DISABLE_HEADLESS_REFRESH=1
NOTEBOOKLM_RPC_TRANSPORT=http
NOTEBOOKLM_RATE_LIMIT_MAX_RETRIES=0
```

Esses valores desabilitam a renovação automática de login por navegador
sem interface e as novas tentativas por limite de taxa nesse processo.
A sessão ainda pode expirar e os efeitos remotos iniciados podem persistir.

### Fixar um orçamento

| Valor | Padrão efetivo | Máximo configurável |
| --- | --- | --- |
| Pergunta em UTF-8 | 16.384 bytes | 65.536 bytes |
| Prazo | Menor entre 180 segundos e o teto da conexão | 300 segundos |
| Resposta mais citações em JSON UTF-8 | 32.768 bytes | 131.072 bytes |
| Chamadas totais (`max_calls`) | 101 | 101 |

O pedido só pode reduzir os tetos da conexão. `max_calls` admite de 1 a 101
chamadas, incluindo o início. O NotebookLM precisa de pelo menos duas para
iniciar a consulta e verificar seu estado. Só nesse adaptador configure
`provider.poll_interval_seconds` entre 0,1 e 10 segundos, com padrão de 2.
`max_output_bytes` limita resposta e citações **depois** da adição de
metadados de verificação local. Metadados de proveniência, estado e métricas
têm limites próprios. O SDK recebe a mensagem antes da normalização. O
orçamento não limita o stdout completo, o tráfego, a memória do SDK ou os
tokens cobrados.

Até 64 citações são normalizadas. Detalhes omitidos, resposta cortada e
referências fora da seleção ficam explícitos em métricas e lacunas.
O relatório suplementar de `consultation verify` também respeita o teto
de conteúdo do pedido e informa truncamento.

## Recuperação sem novo envio implícito

Preserve `run_id`, `request_digest`, estado, eventos e progresso do adaptador.
Não use outro `request_id` apenas para esconder um resultado incerto.

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG consultation status RUN_ID
```

| Estado ou problema | Conduta |
| --- | --- |
| `pending_approval` | Revise e aprove o digest pela CLI do operador. A preparação não envia a pergunta. |
| `ready` | Execute a tentativa original. O AAG confere novamente os vínculos de configuração e fontes. |
| `succeeded` ou `failed` | A execução já terminou. Uma repetição devolve o resultado existente sem novo envio. |
| `needs_reconciliation` em HTTP | Use `consultation reconcile RUN_ID` para observar a consulta previamente identificada com orçamento e prazo originais. |
| `needs_reconciliation` após sessão stdio encerrada | O identificador pertence ao processo encerrado. O AAG não reenvia a pergunta para reconstruí-lo. |
| `running` após suspeita de interrupção | Confirme que o executor parou e avalie a resolução explícita pelo operador. Não presuma cancelamento remoto. |
| Login expirado, cota esgotada ou identificador perdido | Registre a lacuna. O operador recupera o ambiente separadamente. Um novo envio precisa de decisão e pedido novos. |

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG consultation reconcile RUN_ID
```

Cada checkpoint grava progresso, revisão do run e evento em uma transação
SQLite antes da próxima chamada. Uma reserva pode ter sido gravada mesmo
sem resposta do serviço. Timeout não comprova cancelamento. O servidor MCP do NotebookLM
mantém os identificadores em memória do processo e pode perdê-los após
reinício ou expiração. Sem identificação observada e capacidade de recuperação,
não há retomada remota segura. A [coordenação do workspace](recovery.md)
impede outro envio até a resolução. Uma consulta em `needs_reconciliation`
com vínculo íntegro permite operações e tarefas locais independentes.

A reconciliação HTTP só pode observar o envio identificado na conexão
aprovada. Recuperar uma resposta não torna as fontes atuais. Se a evidência
for insuficiente, mantenha a incerteza ou use a
[resolução do operador](recovery.md), após parar o executor. Um
`operator_report` não fabrica resposta do provedor, conversa ou citação
confirmada, nem habilita continuação baseada em resposta observada.

### Registros experimentais de `d153dcf`

O formato anterior de conexão é recusado com `legacy_knowledge_config`.
A [migração do SQLite para v4](../reference/configuration.md#adoção-de-estado-v1-a-v3)
preserva registros e eventos, sem converter o
contrato experimental de consulta. Se receber `legacy_knowledge_run`,
use o comando genérico para ler o histórico persistido.

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG status RUN_ID
```

Arquive o histórico e a configuração com acesso restrito. Não reaproveite
a autorização, o identificador de conversa ou o progresso antigo. Antes de
considerar novo envio, esclareça os efeitos pendentes, pare qualquer executor
antigo e siga o [guia de recuperação](recovery.md). Não apague o estado para
liberar o workspace.

Reconfigure a conexão com `destination_id` e as tabelas `provider`,
`catalog` e `limits`. Transfira os parâmetros específicos do NotebookLM para
`provider` e os campos de `sources` para `catalog`. Troque o antigo
`max_polls` por `max_calls`, contando também o início. Se outra consulta
for segura e necessária, use novo `request_id` e aprove o novo digest.

## Conferência focal e histórico

Use `consultation verify RUN_ID --file citations.json` para verificar
coordenadas propostas de referências que apareceram na resposta observada.
É uma leitura suplementar sem novo envio remoto. O resultado inclui
`proposal_digest`, `request_digest` e instante da observação. Não substitui
o resultado original nem persiste essas coordenadas no run.

O status reavalia fontes configuradas e citações já presentes na análise
persistida, preservando o histórico em `run.result`. `valid: true` não afirma
que toda citação foi confirmada, que todo o checkout coincide com o commit
ou que a hipótese é correta. Refaça a verificação suplementar quando precisar
atualizar sua própria observação.

## Pilotos reais pendentes

Os testes determinísticos de protocolo, aplicação e fontes dispensam uma
conta NotebookLM real. Registre a evidência de cada piloto separadamente.

| Combinação | Estado nesta entrega |
| --- | --- |
| Codex, versão e SO a registrar, MCP AAG habilitado | Piloto real pendente. |
| IntelliJ + Copilot, versões e SO a registrar, modo Agent | Piloto real pendente. |
| Outros hosts projetados | Sem inferência de homologação a partir dos dois pilotos. |

Registre commit AAG, versão do pacote, Python, SO, host/IDE/plugin, modelo,
transporte e versões declarada e observada do provedor. A versão do pacote
AAG continua `0.1.0` nesta entrega. O commit distingue a implementação.

Prepare a configuração fora do consumidor e gere um bundle com `--config`.

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG render --host codex --output BUNDLE_CODEX --host-version HOST_VERSION
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG render --host copilot-jetbrains --output BUNDLE_JETBRAINS --host-version HOST_VERSION
```

Revise e instale os arquivos seguindo o [guia de bundles](host-bundles.md).
No IntelliJ, use o editor MCP próprio e modo **Agent**, com o servidor AAG
habilitado. Reserve `aag-reviewer` para revisão. Descobrir o servidor não
prova que suas ferramentas foram usadas.

Substitua os campos e use esta instrução na sessão.

```text
Investigue <SINTOMA> usando a conexão AAG <ALIAS>, os projetos <ALIASES>
e as revisões completas <REVISOES>. Use consultation_prepare com pergunta
delimitada e orçamento explícito. Mostre o run_id e o request_digest para o
operador aprovar pela CLI. Só execute após a aprovação válida.
Use o servidor AAG para este percurso. Não chame diretamente o NotebookLM.
Trate resposta e fontes como consultivas. Separe fatos, hipóteses e lacunas.
Confira referências decisivas no código e proponha coordenadas explícitas
para consultation_verify, sem inferir caminhos de chunk_id. Relate as recusas,
truncamento e incerteza. Esta consulta não autoriza alterar código ou fontes.
```

Em cada combinação, registre os seguintes cenários com dados autorizados
e um escopo pequeno.

1. Descoberta das ferramentas AAG habilitadas, ausência de `approve`/`resolve` no MCP
   e execução recusada antes da aprovação local.
2. Preparação com projetos/revisões explícitos, aprovação exata e uma
   resposta com proveniência, lacunas e orçamento observado.
3. Recusa de fontes divergentes ou publicação parcial. Uma mudança entre
   preparação e execução impede o novo envio. Use uma configuração de teste
   com cópias locais de evidência para simular divergência, sem alterar a
   publicação real.
4. Referência sem trecho confirmado e coordenadas propostas conferidas ou
   recusadas por hash/literal. Mudança local posterior é observada em nova
   conferência. Não apresente confirmação mecânica como diagnóstico correto.
5. Timeout ou interrupção controlada sem reenvio. Diferencie a recuperação
   de uma consulta HTTP da leitura de uma conclusão já persistida.
6. Continuação dentro da mesma investigação e escopo, com recusa de
   reutilização após mudança de revisão. Cada investigação começa com conversa nova.

Mantenha os registros fora do checkout consumidor quando contiverem perguntas
ou respostas privadas. Remova segredos de qualquer material compartilhado.

## Medir utilidade e consumo

Compare investigações semelhantes e registre correção dos achados,
confirmações locais, lacunas, retrabalho, leituras adicionais e tempo.
Uma análise só é útil se seus pontos decisivos sobreviverem à conferência.

No adaptador NotebookLM, `metrics` informa `start_attempts`, `poll_attempts` e `call_count` como
tentativas reservadas antes do envio. Uma falha entre reserva e chamada
significa que esses contadores não provam processamento remoto.
`duration_seconds` mede a duração desta invocação local.
`response_bytes` mede o JSON reconstruído do conteúdo decodificado.
`output_bytes` mede resposta e citações após normalização.
Uso de tokens e custo ficam nulos quando o contrato não os informa.

Registre créditos/tokens somente a partir de dados efetivamente fornecidos
pelo host ou provedor, identificando a origem. Bytes, número de perguntas e
latência não são conversões de cobrança. Compare os resultados com e sem
apoio externo apenas em cenários autorizados e equivalentes. Não execute
consultas duplicadas automaticamente para criar um benchmark.

Não há resultado real de economia ou qualidade semântica nesta entrega.
O [benchmark de política](../../benchmarks/README.md) mede outro objeto e
não serve como evidência desses benefícios.
