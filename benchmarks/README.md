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
Uma divergência na retomada encerra o instrumento com erro. O CI executa
smoke dos benchmarks de política e colaboração, sem limiar de latência ou
conta de serviço.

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

Após as medições, uma repetição por tamanho registra `ecosystems.access_checks`
com eventos de auditoria do CPython. Cada cenário começa sem bancos. Por isso,
qualquer conexão SQLite antes de `first_service` faz o smoke falhar. A descoberta
pode abrir os manifestos. Em ambientes com estado anterior, fora deste cenário,
a descoberta também pode inspecionar bancos existentes para validar o vínculo
com cada workspace.

O smoke exige um único banco do projeto selecionado. Em `sqlite3.connect`,
aceita somente o caminho nativo de `service.store.database` e a URI exata
`service.store.database.as_uri() + "?mode=ro"`. A segunda seleção verifica
o vínculo físico em leitura e conta como acesso ao mesmo banco. O evento
informa o argumento da conexão, sem comprovar as flags internas do SQLite.

O único arquivo-fonte aberto deve ser o `cache.py` do alvo, a partir de
`prepare`. O smoke rejeita listagens de diretórios sob as raízes sintéticas
e abertura de arquivos de outros projetos após a descoberta. Consultas de
metadados e acessos nativos sem eventos de auditoria ficam fora da medição.
As amostras não estabelecem limites de latência para as IDEs.

## Importação e projeção de skills

Instale o wheel da revisão e execute o instrumento com o acervo nele incluído.
Use `--temp-dir DIRETÓRIO` para escolher uma raiz temporária fora do checkout.
Para gravar o relatório, indique um arquivo novo com `--output ARQUIVO`.

```console
python benchmarks/skills.py --samples 3 --revision SHA
```

Cada amostra cria uma biblioteca descartável, importa os seis candidatos
offline e confere seus digests e o estado de revisão. As aprovações são
sintéticas, restritas ao diretório temporário da amostra. O instrumento
projeta bundles Codex com zero skills externas, apenas `mattpocock-tdd`
e todas as seis. Confere os arquivos selecionados byte a byte e a ausência
das outras versões do acervo. Uma divergência interrompe o ensaio.

| Campo | Medição |
|---|---|
| `corpus` | Digest e bytes UTF-8 por versão. O snapshot inclui os textos obtidos, sem bytes de recursos excluídos. O conteúdo curado inclui licença e atribuição. A descrição é medida após decodificação. |
| `import_us` | Importação local das seis versões, incluindo leitura dos recursos empacotados, validações e persistência. |
| `validation_us` | Validação em memória dos seis manifestos, admissão dos textos finais e conferência dos findings. |
| `integrity_us` | Seleção isolada, com lock, verificação das aprovações, leitura e reconstrução das versões. Vale `null` quando não há seleção externa. |
| `selection_and_projection_us` | Renderização completa em um destino novo, incluindo seleção e verificação quando aplicáveis. |
| `guide_bytes`, `external_description_bytes` | Volume de `AGENTS.md` projetado e soma das descrições externas disponíveis para descoberta. |
| `guide_and_external_skills_bytes`, `with_references_bytes` | Guia mais os `SKILL.md` externos selecionados, já com descrições. A segunda medida inclui também suas referências Markdown. |

Os tempos são de chamadas separadas, em microssegundos. Há sobreposição
de etapas e os valores não devem ser somados. O processo e o sistema
operacional podem reutilizar caches entre chamadas. As hipóteses de carga
excluem corpos das skills internas e avisos de licença. As medições não
representam tokens, custos de rede ou contexto observado na IDE.

## Catálogo MCP e recuperação

O [ensaio de catálogo](mcp_catalog.py) usa o SDK em processo e um projeto
temporário por modo, com os sete grupos de capacidades habilitados. Requer
o extra MCP. Para comparar duas revisões, execute o mesmo script no mesmo
ambiente, apontando `PYTHONPATH` para o `src` de cada cópia.

```powershell
$env:PYTHONPATH = (Resolve-Path '..\aag-base\src').Path
python -B benchmarks/mcp_catalog.py
$env:PYTHONPATH = (Resolve-Path '.\src').Path
python -B benchmarks/mcp_catalog.py
```

`schema_bytes` mede a lista de definições do SDK em JSON compacto UTF-8,
como em [experience.py](experience.py). O relatório separa a definição
completa da ferramenta `work_context`, os `inputSchema` e as descrições.
As somas por campo incluem a codificação JSON de cada valor, sem o nome
do campo. Os schemas de projeto são os que recebem o argumento
`work_context`, já incluídos na soma de entradas.

O ensaio conta chamadas a ferramentas depois da descoberta. Mede uma
listagem válida e, separadamente, uma omissão intencional de versão seguida
de uma correção orientada pelo erro. Verifica a lista vazia nos dois casos.
O roteiro é fixo. Não mede a escolha espontânea de um modelo, latência de
transporte, tokens ou créditos.

### Comparação da entrega AAG-25

Em 17 de dezembro de 2026, no Windows com Python 3.12.4 e MCP 1.30.0,
duas execuções por revisão reproduziram os mesmos volumes e contagens.
As tabelas comparam a base `930663af6f9890b62c5daa2859eb4e9e36c95245`
com o candidato de AAG-25. Os pares indicam base → candidato em bytes.

| Modo | Ferramentas | Catálogo | Aumento | Ferramenta `work_context` |
| --- | ---: | ---: | ---: | ---: |
| Individual, sem vínculo | 23 | 15.255 → 36.322 | 21.067 (138,1%) | 737 → 5.501 |
| Individual, vinculado | 23 | 16.840 → 37.114 | 20.274 (120,4%) | 836 → 5.591 |
| Ecossistema, sem vínculo | 26 | 18.134 → 40.445 | 22.311 (123,0%) | 737 → 5.501 |
| Ecossistema, vinculado | 26 | 20.319 → 41.185 | 20.866 (102,7%) | 836 → 5.591 |

| Modo | Entradas de projeto (20) | Todas as entradas | Descrições |
| --- | ---: | ---: | ---: |
| Individual, sem vínculo | 7.729 → 24.492 | 8.461 → 30.089 | 3.321 → 2.760 |
| Individual, vinculado | 7.729 → 23.984 | 8.457 → 29.532 | 4.910 → 4.109 |
| Ecossistema, sem vínculo | 9.141 → 26.564 | 10.247 → 33.383 | 3.934 → 3.109 |
| Ecossistema, vinculado | 9.141 → 26.004 | 10.243 → 32.774 | 6.123 → 4.458 |

A maior parcela do aumento vem das entradas de projeto. Objetos genéricos
passaram a expor campos e requisitos, inclusive as duas formas de contexto.
Na ferramenta de demandas, cada ação publica os campos aceitos e suas
dependências. Cada entrada é autocontida. Em servidor vinculado, o argumento
`work_context` ocupa 568 bytes ao compartilhar os campos comuns. Um `oneOf`
com os dois schemas v1 integrais sem `$id` e `$schema` ocuparia 1.296 bytes por
ferramenta, ou 14.560 bytes adicionais no conjunto de 20.

Em ambas as revisões e nos quatro modos, a listagem prescrita usou uma
chamada e a recuperação de versão usou duas, incluindo a falha intencional.
Os [testes de cliente stdio](../tests/integration/test_mcp_client.py)
avaliam separadamente a construção do pedido pelo catálogo e a recuperação
de contexto. Após a primeira descoberta, um conflito em `pending` com
identidade preservada exige três chamadas no cenário sintético, incluindo
a falha, a releitura do inventário e uma nova consulta.

### Custo após a revisão do PR #29

A correção dos diagnósticos e da janela de recuperação manteve os quatro
totais do candidato `92593a2`, com variação de **0 bytes**. As mensagens
de recuperação só aparecem em caso de erro. Para avaliar o custo por
perfil, repetimos `measure` duas vezes com listas menores em `CAPABILITIES`,
mantendo `ecosystem` para o roteamento dos modos de ecossistema.

| Modo | `parallel` | `parallel` e `operations` | Sete grupos |
|---|---:|---:|---:|
| Individual, sem vínculo | 4.663 | 10.679 | 36.322 |
| Individual, vinculado | 4.843 | 11.012 | 37.114 |
| Ecossistema, sem vínculo | 5.310 | 11.844 | 40.445 |
| Ecossistema, vinculado | 5.490 | 12.164 | 41.185 |

Todos os perfis preservaram a primeira listagem em uma chamada e a
correção de versão em duas. O perfil mínimo inclui as demandas e o
inventário. Acrescentar `operations` disponibiliza `pending` e as operações.
Escolha apenas os grupos necessários no perfil do operador. Em hosts com
descoberta progressiva, vale medir o carregamento das ferramentas de
projeto sob demanda e a reutilização local dos schemas repetidos dentro
da mesma conexão. O host deve preservar a definição completa de cada
ferramenta e invalidar o cache quando o catálogo mudar. Isso pode reduzir
o contexto enviado ao modelo sem alterar o JSON de `tools/list`. As tabelas
medem bytes serializados. Tokens e créditos dependem do host e do modelo.

## Experiência e transporte MCP

O [ensaio offline](experience.py) abre processos reais do AAG via SDK MCP
stdio em diretórios temporários com espaços e acento. Requer o extra MCP.
Use uma segunda cópia da base para comparar o mesmo cenário, com o mesmo
Python e SDK. O argumento `--source` aponta para a pasta `src` da cópia.

```powershell
$sha = git rev-parse HEAD
python benchmarks/experience.py --samples 3 --warmup 1 --revision $sha
python benchmarks/experience.py --samples 3 --warmup 1 --source '..\aag-base\src' --baseline --revision 2acbe6c93fb9dd77664fbe53a12496b3a552049b
```

Os resultados em JSON incluem a referência declarada, mediana e p95 por
posto mais próximo a partir de 20 amostras. O digest independente da
referência usa SHA-256 sobre o JSON ordenado de caminhos relativos ao
`src` e seus SHA-256 dos arquivos Python em `aag`, normalizados para LF.
A medição recusa alterações na implementação durante o ensaio.
As asserções comparam tamanhos e leituras determinísticas. O tempo de
resposta depende da máquina e da carga.

### Medição no Windows

Em 15 de dezembro de 2026, Python 3.12.4, SDK MCP 1.30.0, três amostras e
um aquecimento descartado por perfil. A base foi
`2acbe6c93fb9dd77664fbe53a12496b3a552049b`. O código novo corresponde a
uma cópia estável da árvore de trabalho sobre essa base, identificada pelo
digest Python `0da88b20c1efc18fa61646254ff9ea48a714eb22bdfdcc3a3b1528db32724599`. Cada processo atendeu um único cliente. O perfil
local habilitou os quatro grupos sem `knowledge`. O perfil padrão incluiu
as cinco ferramentas de consulta, sem conectar um provedor.

Uma verificação posterior com uma amostra por perfil e sem aquecimento
reproduziu os volumes e as contagens de leitura no código Python de digest
`6beaeab72e4fde0b0d74482605acb44b421866c3f424f8d89fb6809416880261`.
Os tempos das tabelas correspondem à série de três amostras.

As instruções são contadas em bytes UTF-8. Os schemas correspondem à lista
de definições completas do SDK em JSON compacto. A criação inclui a entrada
no contexto do cliente stdio. A inicialização inclui o restante do arranque
do servidor até o handshake. A última coluna cronometra `list_tools`.

| Modo e perfil | Ferramentas | Instruções (B) | Schemas (B) | Criação (ms) | Inicialização (ms) | Ferramentas (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Individual, base | 16 | 1.559 | 7.556 | 13,9 | 7.001,3 | 7,4 |
| Individual, padrão | 18 | 662 | 8.722 | 15,6 | 7.591,1 | 7,8 |
| Individual, local | 13 | 515 | 6.611 | 14,7 | 7.963,4 | 6,8 |
| Ecossistema, base | 18 | 1.771 | 9.737 | 14,2 | 5.153,4 | 7,4 |
| Ecossistema, padrão | 21 | 785 | 11.439 | 14,1 | 5.418,7 | 8,5 |
| Ecossistema, local | 16 | 638 | 8.988 | 15,3 | 7.121,5 | 7,2 |

As ferramentas adicionais aumentam os schemas do perfil padrão. A seleção
local reduz a exposição. Com poucas amostras e outros processos ativos, as
variações de tempo são insuficientes para inferir ganhos de desempenho.

Os tamanhos seguintes medem o conteúdo estruturado, sem envelope de transporte
JSON-RPC. O modo ecossistema inclui `project_ref`. Cada sequência corresponde
a 1, 16 e 64 tarefas. O status completo e a seleção focal por tarefa mantiveram
os tamanhos da base nos dois perfis.

| Modo | Completo (B) | Focal (B) | Retomada (B) | Lista de 3 planos (B) | Run completo e compacto (B) |
| --- | --- | --- | --- | ---: | --- |
| Individual | 431 / 2.988 / 11.196 | 550 / 551 / 551 | 954 / 956 / 956 | 499 | 1.477 / 411 |
| Ecossistema | 549 / 3.106 / 11.314 | 668 / 669 / 669 | 1.072 / 1.074 / 1.074 | 617 | 1.595 / 529 |

Uma única tarefa pode produzir uma retomada maior devido aos critérios de
aceite e às referências. No perfil padrão, as medianas da lista foram
19,2 ms no individual e 30,1 ms no ecossistema. Para 64 tarefas, a consulta completa na base e no código novo
e a retomada no novo código mediram 19,5 / 27,5 / 22,6 ms no
individual e 47,1 / 34,7 / 33,7 ms no ecossistema.
Os cenários individuais fizeram 11 chamadas de ferramentas na base e 16 no
novo código. As cinco chamadas adicionais exercitam lista, três retomadas e
um status de run compacto. Cada cenário de ecossistema acrescentou uma
descoberta explícita. Os números descrevem o ensaio e não uma sequência
obrigatória para o agente.

Em processo separado, a fachada individual foi instrumentada com trace SQL
e contagem de aberturas do arquivo da fixture. O status completo em ambas
as versões e a retomada no código novo fizeram 7 `SELECT` e zero aberturas
nos planos sem fatos. Após um registro de implementação no plano de 64
tarefas, ambos exigiram 9 `SELECT` e uma abertura. A lista fez 2 `SELECT`
incluindo a validação da identidade, sem abrir o arquivo em nenhum dos casos.
A retomada reduz volume sem dispensar a validação atual. Esses resultados
não medem tokens, créditos, entrega de instruções nem comportamento de IDEs.

## Continuidade e verificações

O [ensaio de continuidade](continuity.py) cria um plano de 16 tarefas com
uma proposta aprovada em fixture descartável. Um check lê o arquivo
modificado e incrementa um contador, que precisa permanecer em um. Duas
sessões MCP stdio reais abrem processos distintos. A segunda revalida a
referência gerada pela primeira. O script separa o tempo de inicialização
até o handshake do tempo de cada operação. Os bytes cobrem apenas o JSON
UTF-8 compacto de `structuredContent`. Na fachada, fora dos intervalos de
transporte, um trace SQLite conta `SELECT` e a auditoria de abertura de
arquivos conta acessos aos dois inputs e ao manifesto.

Para comparar, use o mesmo script, Python e SDK em ambas as execuções.
Execute em um PowerShell temporário a partir do checkout atualizado.
Ajuste `$base` para o diretório `src` de uma cópia da revisão indicada.

```powershell
$base = 'D:\workspace\aag-base\src'
$env:PYTHONPATH = $base
python benchmarks/continuity.py --baseline --revision f0b55e383a67997a9789581cd8e6697c6d9d2560
$env:PYTHONPATH = (Resolve-Path src).Path
python benchmarks/continuity.py --revision (git rev-parse HEAD)
```

Uma execução local por versão no Windows com Python 3.12.4 e SDK MCP
1.30.0 comparou `f0b55e3` e a árvore de trabalho AAG-Evolution sobre essa
base. O objetivo combinado foi obter o progresso e conferir quais checks
nomeados ainda cobrem os inputs da proposta. Na base, o resumo do plano
já trazia IDs de runs observados. A segunda chamada recuperou o vínculo,
os checks e a validade detalhada da tarefa.

| Consulta | Chamadas | Bytes | SELECT | Aberturas |
| --- | ---: | ---: | ---: | ---: |
| Base, plano completo e tarefa | 2 | 12.601 | 21 | 8 |
| Evolution, plano completo e tarefa | 2 | 12.688 | 21 | 8 |
| Base e Evolution, `resume` v1 | 1 | 1.162 | 14 | 4 |
| Base, `resume` e tarefa | 2 | 10.659 | 21 | 8 |
| Evolution, `resume` e tarefa | 2 | 10.746 | 21 | 8 |
| Evolution, `resume_with_reuse` | 1 | 1.970 | 14 | 4 |
| Evolution, `guidance` com elegibilidade de todas as tarefas | 1 | 7.315 | 16 | 5 |

O plano completo isolado mediu 3.104 bytes em ambas as versões. A visão
`resume_with_reuse` reúne o mesmo `resume` v1 e a avaliação de cobertura
do check. O ensaio confere a igualdade dos resumos e os IDs dos runs.
Na orientação, as tarefas guiadas passam pela política de leitura e
compartilham observações de arquivos dentro da consulta. A referência
`handoff` mediu 572 bytes e sua revalidação com orientação focal em outro
processo, 2.903 bytes. Cada uma exigiu uma chamada. As amostras sob carga
não permitem concluir ganho de latência.
As medições não incluem tokens, créditos nem validação nativa de IDE.

## Avaliação comportamental

### Cenário Evolution

~~~console
python benchmarks/evolution.py --revision HEAD
python benchmarks/evolution.py --compare ANTES.json DEPOIS.json
~~~

Guarde cada resultado JSON fora dos projetos e informe o SHA da distribuição
medida em `--revision`. `--compare` exige a mesma identidade e digest do
[corpus v1](evolution-corpus.json). Recalcula omissões e divergências pelo
traço de cada caso e indica regressões, recuperações e falhas persistentes.
Uma divergência ou omissão devolve saída não zero. Os controles sintéticos
deliberadamente corretos e incorretos precisam discriminar todos os casos.
O [teste integrado](../tests/integration/test_evolution_scenario.py) executa
o cenário na matriz existente e verifica também uma regressão introduzida no
traço, a ausência de evidência e a recusa de outro corpus.

O cenário vincula o digest do [corpus de colaboração](collaboration-corpus.json)
e usa a condição de expiração de `cache.py` como input de um check.
O primeiro processo registra dois projetos com IDs repetidos e conclui uma
tarefa após a aprovação local de teste. O segundo reabre o runtime e
confere a retomada, altera um input, retira a memória e audita a cópia
revogada. A interrupção de um executor é simulada na fronteira do store.
Os demais passos usam operações locais sobre dados descartáveis. Tempo total
do processo inclui inicialização e IPC. O tempo do cenário começa após
imports e entrada. A medição de operação termina antes de serializar em JSON
canônico. Contam-se SELECT e WITH observados pelo SQLite e eventos Python de
abertura para leitura dentro da fixture. Não são todos os acessos nativos.

Na árvore Evolution sobre `f0b55e3`, uma execução em Windows com Python
3.12.4 reconheceu 14 casos do núcleo e distinguiu os 14 controles negativos.
Neste plano de três tarefas, a referência sem anexos mediu 546 bytes,
frente a 923 de full, 1.282 de resume e 1.963 de guidance. Nesse corpus,
resume usou 14 consultas e 6 aberturas. Guidance e handoff usaram 16 consultas
e 8 aberturas cada. A revalidação com documentos e orientação mediu
3.255 bytes, 24 consultas e 10 aberturas. Memória e especificação
por ID usaram uma abertura cada. Auditoria e comparação em três versões
usaram 39 e 28 aberturas. São custos de operações distintas, sem inferência
de latência, economia em créditos ou desempenho do modelo.

### Piloto nativo

O conjunto de recursos escolhido por caso é uma hipótese de carga. A conferência
do corpus e dos recursos exercita contratos. O percurso de integração observa
uma recuperação local real entre processos. Nenhum deles comprova a entrega
de instruções ao modelo, sua obediência ou a economia de tokens.

Para avaliar comportamento, use os campos `setup`, `prompt`, `expected` e
`acceptance` no [roteiro pareado de pilotos](../docs/how-to/collaboration-pilots.md).
Preencha o [instrumento de coleta](pilot-result.json) somente com observações
reais. Custos, uso de modelos, qualidade, retrabalho e homologação nas IDEs
continuam pendentes dessa campanha.
