# Operar, recuperar e avaliar consultas governadas

Este guia trata do percurso **host → AAG → NotebookLM**. A consulta direta
pelo MCP do provider é um [percurso separado](notebooklm-consultation.md).
Para executar a primeira consulta governada, siga o
[tutorial](../tutorials/knowledge-consultation.md).

## Instalação e configuração

Instale o AAG com `[mcp]`. Instale o pacote `notebooklm-mcp-cli` em ambiente
separado e mantenha seu executável acessível pelo path absoluto configurado.
A configuração admite declarações `package_version = "0.16.9"` ou `"0.18.2"`
para `contract_version = "0.16.9"`. Consulte os formatos reais e o exemplo
TOML em [fontes do sincronizador](../reference/knowledge-sources.md).

O operador prepara previamente a autenticação conforme a
[documentação do provider qualificado](https://github.com/jacob-bd/gemini-notebook-mcp-cli/blob/d639213634c2f850e90c8f086aaf1f88a5d146a3/docs/AUTHENTICATION.md).
O AAG não instala o provider, lê seus arquivos de credenciais ou chama login
e troca de perfil. Não coloque segredos no pedido, no manifesto do projeto
ou em arquivos versionados. Proteja o `config.toml` com as permissões locais
adequadas: ele pode conter ambiente de processo ou headers HTTP.

O arquivo com `knowledge` precisa estar fora do workspace consumidor.
O projeto escolhe seu pack e checks; não controla o destino externo da consulta.
Configuração explícita ausente ou inválida é erro, mesmo que outra opção
sobrescreva o path de runtime.

### Escolher transporte

| Opção | Configuração | Recuperação e limite |
| --- | --- | --- |
| `stdio` | Executável absoluto, `args` e `env` opcionais. | Start e polling usam o mesmo processo. Ao encerrá-lo, o handle local do provider não pode ser retomado. |
| `streamable-http` | URL HTTPS, ou HTTP de loopback, e `headers` opcionais. | Pode consultar o mesmo handle no mesmo serviço, se ainda existir e dentro do prazo e contagem originais. |

URLs com credenciais embutidas, query string ou fragmento são rejeitadas.
O cliente HTTP não segue redirects nem herda proxies e credenciais de
ambiente. O servidor HTTP deve ter autenticação e comportamento preparados
pelo operador; AAG não controla sua configuração interna.

Em stdio, o adapter fixa:

```text
NOTEBOOKLM_DISABLE_HEADLESS_REFRESH=1
NOTEBOOKLM_RPC_TRANSPORT=http
NOTEBOOKLM_RATE_LIMIT_MAX_RETRIES=0
```

Isso evita recuperação headless de login e retries de rate limit pelo
provider nesse processo. Não torna a sessão imune a expiração ou a efeitos
remotos já iniciados.

### Fixar um orçamento

| Valor | Default efetivo | Máximo configurável |
| --- | --- | --- |
| Pergunta em UTF-8 | 16.384 bytes | 65.536 bytes |
| Prazo | Menor entre 180 segundos e o teto da conexão | 300 segundos |
| Resposta mais citações em JSON UTF-8 | 32.768 bytes | 131.072 bytes |
| Chamadas de polling | 100 | 100 |
| Intervalo de polling | 2 segundos | De 0,1 a 10 segundos |

O pedido pode reduzir os tetos da conexão; não pode ampliá-los.
`max_output_bytes` limita resposta e citações **depois** da adição de
metadados de verificação local. Metadados de proveniência, estado e métricas
têm limites próprios. Não é um limite do stdout completo, tráfego, memória
do SDK ou tokens cobrados: o SDK recebe a mensagem antes da normalização.

Até 64 citações são normalizadas. Detalhes omitidos, resposta cortada e
referências fora da seleção ficam explícitos em métricas e lacunas.
O relatório suplementar de `consultation verify` também respeita o teto
de conteúdo do pedido e informa truncamento.

## Recuperação sem novo envio implícito

Preserve `run_id`, `request_digest`, estado, eventos e progresso do adapter.
Não use outro `request_id` apenas para esconder um resultado incerto.

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG consultation status RUN_ID
```

| Estado ou problema | Conduta |
| --- | --- |
| `pending_approval` | Revise e aprove o digest pelo CLI do operador. Nenhuma pergunta foi enviada pelo percurso normal de preparação. |
| `ready` | Execute a tentativa original; vínculos de configuração e fontes serão conferidos novamente. |
| `succeeded` ou `failed` | Estado terminal: repetir execução retorna o resultado existente, sem novo envio. |
| `needs_reconciliation` em HTTP | Use `consultation reconcile RUN_ID` para tentar observar o mesmo handle, com orçamento e prazo originais. Não cria outra pergunta. |
| `needs_reconciliation` após sessão stdio encerrada | Handle submetido pertence ao processo encerrado. Não há retomada automática nem replay para reconstruí-lo. |
| `running` após suspeita de crash | Confirme que o executor não está ativo. Não é o caminho de retomada automática de polling; avalie resolução explícita do operador. |
| Login expirado, quota ou handle perdido | Registre a falha/lacuna. O operador recupera o ambiente fora desta operação. Um novo envio precisa de decisão e pedido novos. |

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG consultation reconcile RUN_ID
```

Um timeout não prova que o NotebookLM cancelou a pergunta. O provider guarda
handles em memória do processo; reinício ou expiração pode impedir recuperar
um resultado que chegou a ser produzido. O checkpoint persiste a reserva de
start, o handle conhecido, polls e deadline; não cria durabilidade no serviço
remoto.

A reconciliação HTTP pode observar um envio já autorizado mesmo se as fontes
mudaram depois dele; essa observação não torna sua proveniência atual válida.
A conexão ainda deve corresponder à aprovada. Se não houver evidência
suficiente, mantenha a incerteza ou use a
[resolução do operador](recovery.md), após parar o executor. Um
`operator_report` não fabrica resposta do provider, conversa ou citação
confirmada, nem habilita continuação baseada em resposta observada.

## Conferência focal e histórico

Use `consultation verify RUN_ID --file citations.json` para verificar
coordenadas propostas de referências que apareceram na resposta observada.
É uma leitura suplementar sem novo envio remoto. O resultado inclui
`proposal_digest`, `request_digest` e instante da observação; não substitui
o resultado original nem persiste essas coordenadas no run.

O status reavalia fontes configuradas e citações já presentes na análise
persistida, preservando o histórico em `run.result`. `valid: true` não afirma
que toda citação foi confirmada, que todo o checkout coincide com o commit
ou que a hipótese é correta. Refaça a verificação suplementar quando precisar
atualizar sua própria observação.

## Piloto real por host: ainda pendente

As fixtures de protocolo, aplicação e fontes não usam uma conta NotebookLM
real. O roteiro abaixo é para registrar evidência futura, sem declarar PASS
antes de executá-lo.

| Combinação | Estado nesta entrega |
| --- | --- |
| Codex, versão e SO a registrar, MCP AAG habilitado | Piloto real pendente. |
| IntelliJ + Copilot, versões e SO a registrar, modo Agent | Piloto real pendente. |
| Outros hosts projetados | Sem inferência de homologação a partir dos dois pilotos. |

Registre commit AAG, versão do pacote, Python, SO, host/IDE/plugin, modelo,
transporte e versões declarada e observada do provider. A versão do pacote
AAG continua `0.1.0` nesta entrega; o commit distingue a implementação.

Prepare a configuração fora do consumidor e gere um bundle com `--config`:

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG render --host codex --output BUNDLE_CODEX --host-version HOST_VERSION
aag --workspace WORKSPACE --runtime-dir RUNTIME --config CONFIG render --host copilot-jetbrains --output BUNDLE_JETBRAINS --host-version HOST_VERSION
```

Revise e instale os arquivos seguindo o [guia de bundles](host-bundles.md).
No IntelliJ, use o editor MCP próprio e modo **Agent**, com o servidor AAG
habilitado. `aag-reviewer` é um perfil de revisão, não o executor deste
percurso. Descobrir o servidor não prova que suas tools foram usadas.

Prompt para a sessão, após substituir os campos:

```text
Investigue <SINTOMA> usando a conexão AAG <ALIAS>, os projetos <ALIASES>
e as revisões completas <REVISOES>. Prepare uma consultation com pergunta
delimitada e orçamento explícito. Mostre o run e o request_digest para o
operador aprovar pelo CLI. Só execute após a aprovação válida.
Use o servidor AAG para este percurso; não chame diretamente o NotebookLM.
Trate resposta e fontes como consultivas. Separe fatos, hipóteses e lacunas.
Confira referências decisivas no código e proponha coordenadas explícitas
para consultation_verify, sem inferir paths de chunk_id. Relate as recusas,
truncamento e incerteza. Esta consulta não autoriza alterar código ou fontes.
```

Em cada combinação, registre os seguintes cenários com dados autorizados
e um escopo pequeno:

1. Descoberta das nove tools AAG, ausência de `approve`/`resolve` no MCP
   e execução recusada antes da aprovação local.
2. Preparação com projetos/revisões explícitos, aprovação exata e uma
   resposta com proveniência, lacunas e orçamento observado.
3. Recusa de fontes divergentes ou publicação parcial; mudança entre
   preparação e execução impede o novo envio. Use uma configuração de teste
   com cópias locais de evidência para simular divergência, sem alterar a
   publicação real.
4. Referência sem span não confirmada; coordenadas propostas conferidas ou
   recusadas por hash/literal. Mudança local posterior é observada em nova
   conferência. Não apresente confirmação mecânica como diagnóstico correto.
5. Timeout/interrupção controlada e ausência de replay incerto; diferencie
   recuperação de handle HTTP de reconexão após conclusão já persistida.
6. Continuação dentro da mesma tarefa/escopo e recusa de reutilização após
   mudança de revisão; nova investigação começa com conversa nova.

Mantenha os registros fora do checkout consumidor quando contiverem perguntas
ou respostas privadas. Remova segredos de qualquer material compartilhado.

## Medir utilidade e consumo

Compare investigações semelhantes e registre correção dos achados,
confirmações locais, lacunas, retrabalho, leituras adicionais e tempo.
Uma análise só é útil se seus pontos decisivos sobreviverem à conferência.

`metrics` informa `start_attempts`, `poll_attempts` e `call_count` como
tentativas reservadas antes do envio. Uma falha entre reserva e chamada
significa que esses contadores não provam processamento remoto.
`duration_seconds` mede a duração desta invocação local.
`response_bytes` é o JSON reconstruído do payload decodificado, não tráfego
de rede. `output_bytes` mede resposta e citações após normalização.
Uso de tokens e custo ficam nulos quando o contrato não os informa.

Registre créditos/tokens somente a partir de dados efetivamente fornecidos
pelo host ou provider, identificando a origem. Bytes, número de perguntas e
latência não são conversões de cobrança. Compare os resultados com e sem
apoio externo apenas em cenários autorizados e equivalentes; não execute
consultas duplicadas automaticamente para criar um benchmark.

Não há resultado real de economia ou qualidade semântica nesta entrega.
O [benchmark de política](../../benchmarks/README.md) mede outro objeto e
não serve como evidência desses benefícios.
