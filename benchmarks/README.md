# Benchmarks locais

## Política pura

O [corpus inicial](policy-corpus.json) mede somente chamadas da política pura.
Ele inclui leitura permitida, aprovação necessária, autorização sintética,
alvo protegido, capability indisponível, controle ausente e escopo vazio.

```console
python benchmarks/policy.py --samples 1000 --warmup 20
```

Instale o pacote antes de executar o script. `--output PATH` grava o relatório
JSON no destino exato; o default é stdout. `--revision SHA` identifica a revisão
informada pelo operador, sem assumir que um checkout está limpo.

### O que é medido

Cada caso registra chamadas medidas, decisões observadas, correspondência ao
oráculo, latência em microssegundos e tamanho da serialização JSON lógica.
O relatório inclui ambiente, versão do pacote, hash do corpus e digest da
política. Warmup, import, carregamento do pack e startup da CLI ficam fora do
intervalo cronometrado.

O host e a autorização são fixtures sintéticas explícitas. Não há escrita de
workspace, banco, subprocesso de executor, chamada de modelo, SDK ou tráfego
MCP nesse benchmark. Bytes não são convertidos em tokens. Não há nota global
de arquitetura ou alegação de qualidade semântica.

### Interpretar e comparar

Um retorno 0 indica que todas as chamadas medidas corresponderam ao oráculo
desse corpus; retorno 1 indica divergência. Isso não homologa um host nem
substitui testes de integração. Percentis devem ser lidos com a quantidade de
amostras; uma execução curta de smoke não é uma estimativa confiável de cauda.

Compare apenas relatórios com corpus, política, ambiente e condições
equivalentes. Registre mudanças de versão do interpretador e instrumentação.
Não estabeleça um ganho percentual para uma operação ausente na baseline.

## Contexto e colaboração

Após instalar o pacote da revisão em estudo, execute da raiz do checkout.
Substitua `SHA` pelo commit correspondente. Use `--output ARQUIVO` para
gravar em um arquivo novo. O default é stdout.

```console
python benchmarks/collaboration.py --samples 3 --revision SHA
```

O [corpus](collaboration-corpus.json) reúne doze cenários, uma fixture local,
um plano e um fato de progresso. O relatório identifica o ambiente, a revisão
informada, a versão instalada, o corpus e os digests dos recursos.

| Campo | Leitura |
|---|---|
| `instructions` | Bytes UTF-8 do texto carregado pelo pack. Soma as instruções essenciais uma vez por caso, cada skill indicada e somente as referências selecionadas. |
| `handoff` | Amostras independentes do caso `resume`. Cada amostra usa workspace e SQLite descartáveis e configuração vazia, sem provedor. |
| `service_us` | Registro do plano e do diagnóstico, consulta de pendências e recuperação focal pela fachada já inicializada, em microssegundos. |
| `logical_json_bytes` | Tamanho da serialização canônica dos objetos. |
| `cli` | Outra sessão de processo recupera a tarefa e o fato pela CLI. Mede inicialização e imports, processamento até o buffer UTF-8, escrita e flush no pipe local e tempo de parede até o término do processo. `stdout_bytes` mede os bytes recebidos. |
| `calls`, `recovered_record_id` | Quatro chamadas diretas e uma de CLI por amostra, com conferência da pendência e do diagnóstico recuperado. Nenhuma chamada MCP ou de IA. |

Ajuste `--temp-dir DIRETÓRIO` para usar uma raiz temporária existente fora
do checkout. Não há warmup explícito. As amostras podem compartilhar caches
de processo ou SO. A CLI instrumentada chama a entrada Python com captura
em memória. O tempo de parede inclui a finalização, e o flush não mede a
leitura por uma IDE. Os tempos da fachada e da CLI são de chamadas distintas.
Uma divergência na retomada encerra o instrumento com erro. O CI executa um
smoke de cada benchmark, sem limiar de latência ou conta de serviço.

### Um projeto em ecossistemas de tamanhos diferentes

O mesmo comando mede `ecosystems.samples` para 1, 10 e 32 projetos. Cada
repetição cria três cadastros independentes, com a mesma fixture `cache.py`
e um manifesto por projeto. A preparação dos diretórios e a conferência das
respostas ficam fora dos intervalos. A operação lê o arquivo no último projeto
cadastrado e confere o conteúdo recebido. `listing_bytes` mede a listagem
serializada em JSON canônico UTF-8.

Compare os campos de `service_us` em microssegundos, por tamanho do cadastro.

| Campo | Intervalo medido |
|---|---|
| `initialize` | Construção do ecossistema a partir do TOML no processo já iniciado. |
| `discover` | Listagem dos projetos com informações dos manifestos. |
| `resolve` | Validação isolada da referência emitida para o alvo. |
| `first_service` | Seleção pela referência, incluindo nova validação e primeira abertura do SQLite. |
| `prepare` | Preparação da operação local `workspace.read`. |
| `select_again` | Seleção explícita pelo mesmo vínculo para a chamada seguinte. |
| `execute` | Execução da leitura governada pelo serviço selecionado. |

Após os tempos, uma repetição adicional por tamanho confere
`ecosystems.access_checks` com eventos de auditoria do CPython. O smoke falha
se algum banco for aberto antes da seleção do serviço ou se algum código for
aberto antes do preparo da leitura. Também rejeita listagens de diretórios sob
as raízes sintéticas e abertura de arquivos de outros projetos após a descoberta.
Exige exatamente um banco e um arquivo de código
distintos, ambos do alvo. A descoberta pode abrir os manifestos. A conferência
cobre os eventos Python de abertura de arquivos, conexão SQLite e enumeração
de diretórios. Consultas de metadados e acessos nativos sem esses eventos ficam
fora da medição. As amostras não estabelecem limites de latência para as IDEs.

## Avaliação comportamental

O conjunto de recursos escolhido por caso é uma hipótese de carga. A conferência
do corpus e dos recursos exercita contratos. O percurso de integração observa
uma recuperação local real entre processos. Nenhum deles comprova a entrega
de instruções ao modelo, sua obediência ou a economia de tokens.

Para avaliar comportamento, use os campos `setup`, `prompt`, `expected` e
`acceptance` no [roteiro pareado de pilotos](../docs/how-to/collaboration-pilots.md).
Preencha o [instrumento de coleta](pilot-result.json) somente com observações
reais. Custos, uso de modelos, qualidade, retrabalho e homologação nas IDEs
continuam pendentes dessa campanha.
