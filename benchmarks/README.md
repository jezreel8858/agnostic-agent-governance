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

## Custo de contexto por janela e perfil

A [matriz de contexto](context_matrix.py) usa o FastMCP em processo, com
repositórios Git e bancos SQLite descartáveis. As pastas que o cliente
anuncia em `roots/list` são sintéticas. Execute na raiz, com o extra MCP,
o mesmo Python e o mesmo script nas duas revisões. Direcione `PYTHONPATH`
ao `src` escolhido ou omita-o ao usar o wheel instalado. Grave os resultados
fora do checkout.

```bat
set "PYTHONPATH=..\aag-base\src"
python -B -m benchmarks.context_matrix > "%TEMP%\context-base.json"
set "PYTHONPATH=src"
python -B -m benchmarks.context_matrix > "%TEMP%\context-candidate.json"
```

```bash
PYTHONPATH=../aag-base/src python -B -m benchmarks.context_matrix > /tmp/context-base.json
PYTHONPATH=src python -B -m benchmarks.context_matrix > /tmp/context-candidate.json
```

O modo `--smoke` percorre 12 combinações com um projeto e o teste de duas
janelas. A execução integral percorre 48 combinações. Primeiro prepara
um projeto e em seguida amplia a seleção para 11, 30 e 64 projetos por
modo. Cada combinação de perfil e vínculo abre um servidor e uma sessão
novos no mesmo processo. O perfil `operations` acrescenta esse grupo a
`parallel`. Os ecossistemas também habilitam `ecosystem`.

| Cenário | Entrada controlada e verificação |
| --- | --- |
| A • Inventário | Duas leituras com `observe="auto"`. A segunda reutiliza as pastas da sessão. Ambas reconstroem o inventário sem escrever nem varrer pastas. |
| B • Pendências | Reutiliza o contexto do projeto escolhido e envia o mesmo `project_ref` no ecossistema. Indisponível no perfil `parallel`. |
| C • Demandas | Deriva o pedido de `list` do catálogo. Com um projeto, a página é vazia. Nas seleções maiores existe uma demanda preparada fora da medição. Consulta `status` com o identificador retornado. |
| D • Versão | Omite a versão de `list`, verifica o diagnóstico e repete a leitura com a versão indicada. |
| E • Geração | Apresenta a `pending` um contexto real anterior à troca de fonte pelo operador. Após `inventory_conflict`, relê uma vez, confere janela, geração e identidade do projeto e repete uma vez. Requer `pending`. |
| F • Isolamento | Duas janelas vinculadas consultam inventários em paralelo. O mesmo repositório tem referências diferentes em cada janela. O teste rejeita contextos trocados e seleção implícita. |

`scenario_bytes` soma os bytes UTF-8 das instruções, uma descoberta e
os pedidos e resultados de A a E aplicáveis, incluindo os erros induzidos.
Os pedidos usam `method` e `params` quando há argumentos. Os resultados
são objetos MCP em JSON compacto UTF-8. F é um controle separado. A segunda
descoberta (`additional_discovery`) mede o custo de repetir `tools/list`
e fica fora do total. Os subtotais de schemas, descrições, texto e dados
estruturados já fazem parte dos objetos correspondentes. Identificadores
JSON-RPC, delimitadores, negociação, tráfego de roots e eventuais
transformações do host ficam fora da conta. Não há inferência de tokens,
créditos ou uso efetivo do contexto por modelos.

`fixtures` mede a preparação incremental separadamente. `first_useful_ns`
soma criação do servidor, primeira listagem, sua serialização e leitura
inicial de inventário no processo já iniciado. Inclui a instrumentação
da leitura. A duração da operação inclui a conversão feita pelo FastMCP.
`serialize_ns` mede a serialização local do resultado pelo ensaio.
Os [contadores](../scripts/discovery_check.py) separam aberturas SQLite
somente leitura (`sqlite_reads`) e demais aberturas (`sqlite_rw`), comandos
observados, SELECTs, instruções de escrita, acessos ao filesystem da
fixture, processos Git, consultas ao host, serviços e inventários criados.
`writes` inclui tentativas de abertura para escrita. Uma abertura de lock
em `pending` não comprova mutação persistente. O ensaio também compara
tamanhos e datas de modificação da árvore antes e depois das chamadas.

### Resultados de contexto da AAG-26

Catálogos em JSON compacto UTF-8, com Python 3.12.4 e MCP 1.30.0 no Windows.
A coluna de definições sem uso soma objetos de ferramentas que nenhum
dos cenários A a E chamou, sem os separadores da lista.

| Modo | Perfil | Ferramentas | Catálogo (B) | Entradas (B) | Descrições (B) | Sem uso (B) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Individual, sem vínculo | parallel | 3 | 4.663 | 3.563 | 635 | 351 |
| Individual, sem vínculo | operations | 8 | 10.679 | 8.479 | 1.035 | 5.381 |
| Individual, sem vínculo | full | 23 | 36.322 | 30.089 | 2.760 | 28.975 |
| Individual, vinculado | parallel | 3 | 4.843 | 3.514 | 864 | 396 |
| Individual, vinculado | operations | 8 | 11.012 | 8.303 | 1.544 | 5.538 |
| Individual, vinculado | full | 23 | 37.114 | 29.532 | 4.109 | 29.591 |
| Ecossistema, sem vínculo | parallel | 5 | 5.310 | 3.741 | 790 | 996 |
| Ecossistema, sem vínculo | operations | 10 | 11.844 | 9.175 | 1.190 | 6.430 |
| Ecossistema, sem vínculo | full | 26 | 40.445 | 33.383 | 3.109 | 32.981 |
| Ecossistema, vinculado | parallel | 5 | 5.490 | 3.692 | 1.019 | 1.041 |
| Ecossistema, vinculado | operations | 10 | 12.164 | 8.986 | 1.699 | 6.587 |
| Ecossistema, vinculado | full | 26 | 41.185 | 32.774 | 4.458 | 33.558 |

No perfil completo vinculado, as 20 definições do argumento `work_context`
ocupam 11.360 B. São 10.792 B de repetições além da primeira ocorrência.
O orçamento estrutural de 568 B por argumento vinculado usa a projeção
da AAG-25. O recorte de ferramentas sem uso já inclui parte dessa repetição.
Essas duas parcelas se sobrepõem. A decisão da #30 ainda depende de medir
a descoberta adicional que cada host e agente precisaria realizar.

Uma execução completa por revisão em 17/12/2026 usou a base
`0cf8bc5fa7c4d3dda79f922930f7755ce1424479` e uma cópia do candidato com
o mesmo código Python de `6e6a508743671a46c832bd7300ebabe3d373b241`.
Os SHA-256 de `src/aag/**/*.py` calculados por
`source_digest` foram, respectivamente,
`886d2b3157d042fe258cdd8029ecef4efa5e1c35096f984edfab66db51d75989` e
`5e99b51f8d4fea2bf3e6d1c88dd0eb5b4cf1543e2aca0ae0f67112606d0d328c`.
As duas matrizes rodaram em paralelo em processos e diretórios separados.
A comparação aqui é estrutural, com uma amostra por combinação e sem
aquecimento dedicado. Os tempos dessas matrizes não isolam efeitos de
concorrência.

Os 12 catálogos mantiveram os volumes da tabela e reproduziram a referência
da #25. No modo individual vinculado com `parallel` e `operations`, o primeiro
pedido de inventário ocupou 94 B. A tabela mostra o resultado desse pedido
e o total de A a E, com uma descoberta e as instruções. Cada subtotal de
conteúdo já integra o resultado.

| Projetos | Dados estruturados (B) | Blocos de texto (B) | Resultado na base → candidato (B) | Total na base → candidato (B) |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 665 | 1.008 | 1.722 → 1.722 | 20.937 → 20.937 |
| 11 | 3.775 | 5.508 | 9.332 → 9.332 | 44.768 → 44.768 |
| 30 | 9.684 | 14.058 | 23.791 → 23.791 | 88.147 → 88.147 |
| 64 | 20.323 | 29.423 | 49.795 → 49.795 | 166.161 → 166.161 |

Com 11 projetos nesse modo, `pending` consumiu 234 B de pedido e 258 B de
resultado, `list` usou 119 B e 375 B e `status` usou 171 B e 380 B. O texto
dos sucessos reproduziu os dados estruturados ao ser interpretado como
JSON. As duas representações foram preservadas para os clientes.

Em cada revisão, A a E fizeram 404 chamadas, incluindo 48 omissões de
versão e 32 conflitos induzidos. Todos foram recuperados sem intervenção.
F rejeitou as duas trocas de janela e duas tentativas sem seleção.
As 128 observações reconstruíram o inventário, sem escrita ou varredura.
As 48 repetições imediatas pouparam uma consulta ao host cada uma. A
releitura de E pode ultrapassar os cinco segundos de validade e buscar as
pastas outra vez. A passagem de `cached=true` para `false` acrescenta 2 B
ao resultado, uma vez em cada representação.

Os totais de 46 cenários foram idênticos. As duas diferenças ocorreram
em E por essa mudança de cache. Com 11 projetos no ecossistema sem vínculo
e perfil `operations`, o total passou de 46.574 para 46.576 B. Com 30 no
ecossistema vinculado completo, passou de 119.762 para 119.760 B. Nos dois
conjuntos de 48 cenários, os contadores somaram 3.456 processos Git, 64
consultas ao host, 64 criações de serviço durante as chamadas, 1.608
aberturas SQLite somente leitura, 128 outras aberturas, 2.068 SELECTs e
nenhuma instrução SQL de escrita. Não houve redução comprovada de I/O
nem de volume do catálogo nessa comparação.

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

## Partida MCP e primeira consulta

Rode na raiz com Python 3.12 ou 3.13, Git e o extra MCP. Os comandos abaixo
usam diretórios descartáveis, sem contas e sem serviços da empresa. Reserve
o diretório temporário em unidade local gravável. Para comparar revisões,
mantenha o mesmo cliente, dependências, cenários, perfil e tamanho. Execute
o **mesmo script candidato** contra a base exportada e contra o candidato.
Use o SHA integral em `--revision` ou `working-tree` para uma árvore em edição.
Confira o digest Python e mantenha o pacote estável durante todo o ensaio.

Exemplo em CMD, com o ambiente Python de teste ativo. Escolha um diretório
temporário vazio para a cópia da base.

~~~bat
set "BASE=0cf8bc5fa7c4d3dda79f922930f7755ce1424479"
git archive --format=zip -o "%TEMP%\aag-ref.zip" %BASE%
python -m zipfile -e "%TEMP%\aag-ref.zip" "%TEMP%\aag-ref"
set "PYTHONPATH=%TEMP%\aag-ref\src"
python -B -m benchmarks.startup --revision %BASE% > "%TEMP%\before.json"
set "PYTHONPATH=%CD%\src"
python -B -m benchmarks.startup --revision working-tree > "%TEMP%\after.json"
python -B benchmarks/schema_cost.py --baseline %BASE% --warmup 1 --samples 20
set "PYTHONPATH="
~~~

No Git Bash para Windows, use caminhos de importação do Python nativo.

~~~bash
base=0cf8bc5fa7c4d3dda79f922930f7755ce1424479
out=$(mktemp -d)
git archive --format=zip -o "$out/base.zip" "$base"
python -m zipfile -e "$out/base.zip" "$out/base"
PYTHONPATH="$(cygpath -w "$out/base/src")" python -B -m benchmarks.startup --revision "$base" > "$out/before.json"
git archive --format=zip -o "$out/head.zip" HEAD
python -m zipfile -e "$out/head.zip" "$out/head"
PYTHONPATH="$(cygpath -w "$out/head/src")" python -B -m benchmarks.startup --revision "$(git rev-parse HEAD)" > "$out/after.json"
python -B benchmarks/schema_cost.py --baseline "$base" --warmup 1 --samples 20
~~~

O exemplo CMD acima mede uma árvore de trabalho. Para comparar commits
exporte também o candidato como no exemplo Git Bash. `-B` impede gravação de
bytecode e permite ler caches existentes. Evite comparar um checkout com
cache contra uma exportação sem bytecode.

Para o wheel, instale a distribuição de cada revisão com o extra MCP em
ambientes temporários equivalentes. Remova `PYTHONPATH`. O cliente inicia o
servidor com `-I -B` fora do checkout. Para o standalone selecione o launcher
absoluto do ambiente de teste sob o diretório temporário. Em CMD use
`--launcher "%TEMP%\aag-test\bin\aag.exe"`. No Git Bash use
`--launcher "$TEMP/aag-test/bin/aag.exe"`.

~~~console
python -B -m benchmarks.startup --mode wheel --revision working-tree --samples 1 --warmup 0
python -B -m benchmarks.startup --mode standalone --revision working-tree --launcher D:/Temp/aag-test/bin/aag.exe --samples 1 --warmup 0
~~~

O perfil é individual vinculado com `parallel` e `operations`. O padrão usa
11 projetos. `--projects` também aceita 1, 30 e 64. Cada amostra inicia dois
processos independentes, um para cada ordem de descoberta. Cada conexão
oferece roots sintéticas. Após `initialize`, o SDK oficial executa as
listagens disponíveis de ferramentas, recursos, templates e prompts, em
sequência ou simultaneamente. Consulta o inventário com `observe=auto`,
usa o contexto de repo-00 em duas chamadas a `pending` e repete inventário
e catálogo. Registra a presença efetiva de cache. Uma conexão reaproveitada
pode ultrapassar os cinco segundos do ADR 0017.

O ensaio atribui identificadores efêmeros à execução, ao processo, à
conexão e ao pedido. A operação identifica a leitura dentro do cenário.
Os identificadores não são os IDs privados do host. A duração da descoberta
concorrente engloba as quatro listagens. `until_inventory_ns` e
`until_pending_ns` partem da abertura e incluem os pedidos anteriores.
`open_ns` termina quando o SDK entrega os canais. `initialize_ns` inclui o
que ainda falta preparar no servidor. `close_ns` cobre a saída dos contextos
do SDK. O tempo de serialização é uma nova serialização local da resposta
decodificada. Os bytes representam objetos JSON e excluem enquadramento
e notificações do transporte.

O limite do ensaio é configurável por `--timeout` (90 s por sessão, metade
por listagem). Se uma listagem expirar, o evento mantém `status="timeout"`
e `timeout_ns`. O cliente observa a mesma chamada por até mais 250 ms e
cancela a espera restante. `duration_ns` inclui a tolerância. O campo
`late` só vale `true` para uma resposta válida que o SDK conseguiu entregar
nesse intervalo. Antes da revisão, uma tarefa com exceção também contava
como resposta tardia.

| `grace_outcome` | O que aconteceu depois do prazo da listagem |
|---|---|
| `success` | O SDK entregou a resposta. A amostra continua expirada. |
| `method_rejected` | O servidor rejeitou o método com −32601. |
| `mcp_error` | O SDK retornou outro erro MCP, por exemplo −32603. |
| `transport_error` | Falhou a conexão ou o SDK informou fechamento do canal. |
| `cancelled` | A operação foi cancelada ou o SDK confirmou o cancelamento. |
| `incomplete` | A tolerância acabou sem conclusão observada. |
| `interrupted` | O chamador interrompeu a observação durante a tolerância. |
| `error` | Outra exceção, sem mensagem ou dados privados. |

Na linha da sessão, `timeout_scope` diferencia o limite global (`session`),
o prazo de uma listagem (`discovery`) e outra expiração (`operation`).
Uma interrupção antes do prazo da listagem deixa `status="cancelled"`.
`cancel_origin` separa o limite global (`session_deadline`), o cancelamento
local do chamador (`caller`) e o da própria tarefa de descoberta (`operation`).
O teste de atraso controla a entrega local. O agendamento interno do Copilot
continua sem medição. A próxima sessão começa do zero.
Falhas ficam fora da mediana e fazem o comando retornar erro. Só há p95
com pelo menos 20 amostras válidas. Um processo novo não implica cache frio
do sistema operacional.

Há duas medições complementares, excluídas das durações stdio.

- `instrumented` usa outro processo Python com `-X importtime` e mede o tempo
  até a entrada do script (inclui bootstrap), imports cumulativos, primeira
  validação de `work_request` com janela, repetição, configuração, criação
  do servidor, vínculo, projeção e serialização do catálogo, leitura direta
  e criação do serviço de projeto. A primeira validação é uma entrada de
  controle. A ordem instrumentada separa esse custo do catálogo. Compilação
  via `SourceFileLoader` cobre apenas fontes compiladas depois do início
  da instrumentação. Configuração e vínculo estão dentro da criação do
  servidor. As aberturas SQLite e tempos dos processos Git acumulam trabalho
  de threads, inclusive concorrentes. Não some essas fases.
- `doctor_synthetic` executa `doctor --probe --mcp` em uma instalação
  isolada. O próprio doctor cria outro projeto e outro processo com uma
  janela de teste. Sua prova de transporte não representa os onze projetos,
  a inicialização do editor ou o custo do modelo.

A política de regressão determinística cobre integridade dos contratos,
um catálogo por instância, mesmas definições em cada leitura, ausência de
efeitos e chamadas desnecessárias, além do teto do argumento comum medido
na #25. Para tempo, repita pares por modalidade em Windows representativo
e registre o limite real do cliente no [piloto](../docs/how-to/onboarding-pilot.md).
Compare mediana, p95 e dispersão dos pares por fase. Só proponha margem
quando houver folga entre a cauda observada e o limite do cliente. O
orçamento temporal segue pendente. Nenhum valor de runner compartilhado
bloqueia a entrega por variação de velocidade.

### Campanha anterior à revisão no Windows x64

Base `0cf8bc5fa7c4d3dda79f922930f7755ce1424479`, runtime
`6e6a508743671a46c832bd7300ebabe3d373b241`. O
[registro sanitizado](runtime-windows.json) liga revisões, digests, amostras,
resumos e fases. Todos os números desta seção são históricos. A revisão
`bf338201e37870a0401b55f1e6685d9d60632e1d` já incluía ajustes posteriores
de `kqueue` e coleta do processo no macOS. A correção de cancelamento
também mudou o caminho Windows. Os resultados abaixo antecedem essa mudança.
O perfil foi `parallel` + `operations`, com 11 repositórios
sintéticos. Windows 10 build 19045, Python 3.12.4, MCP 1.30.0 e jsonschema
4.26.0. No standalone, CPython 3.14.11 e MCP 1.30.0. A preparação verificada
com 32 dependências fixadas confirma o patch de Python. Sem o manifesto de
instalação, o relatório do launcher identifica apenas a ABI 3.14.
O executável veio do Aag.cs do repositório, compilado localmente em x64
com seletor temporário e sem instalação pelo Inno Setup.

**Validação pareada.** Em 20 pares alternados de processos novos após um par
de aquecimento, primeira validação de workspace após imports passou de
3.400,42 para 8,17 ms de mediana (−3.392,25 ms, −99,76%). P95 de 4.144,33
para 9,03 ms, sem erros nem timeouts. Uma única estrutura é verificada na
primeira chamada, ante 56. Carregar depois `work_request` acrescentou 10
estruturas e passou de 2,88 para 867,81 ms. As duas fases juntas passaram
de 3.403,18 para 879,45 ms (−2.523,73 ms, −74,16%, 20 de 20 pares). P95
de 4.147,35 para 1.115,44 ms. A primeira chamada a todos os schemas
restantes levou o conjunto a 3.628,80 contra 3.537,17 ms, com redução em
apenas 12 pares. Os imports do validador pioraram em 14 pares (mediana de
1.955,15 para 2.363,53 ms). Os intervalos se sobrepõem. O digest do módulo
no registro identifica o candidato medido ainda sem commit.

**Partida e leitura.** Cada valor abaixo usa a mediana das observações
válidas em ms. Código-fonte exportado sem caches do checkout, 3 amostras
por ordem e 1 aquecimento. Wheel instalado e launcher, 1 amostra por ordem
sem aquecimento. Foram execuções sob carga concorrente variável, incluindo
as matrizes de contexto. As diferenças são descritivas. Os resultados não
estabelecem latência típica da IDE nem economia em tokens. A coluna final
traz a diferença absoluta e relativa até o primeiro `pending`.

| Modalidade e ordem | initialize | Quatro listagens | Até inventário | Até pending | Δ pending |
|---|---:|---:|---:|---:|---:|
| Fonte, sequencial | 19.796 → 16.775 | 28 → 24 | 22.705 → 19.215 | 25.801 → 21.362 | −4.439 (−17,2%) |
| Fonte, simultânea | 17.880 → 14.482 | 103 → 17 | 21.406 → 17.167 | 24.019 → 18.635 | −5.385 (−22,4%) |
| Wheel, sequencial | 22.168 → 15.588 | 56 → 24 | 25.119 → 18.759 | 26.629 → 21.657 | −4.971 (−18,7%) |
| Wheel, simultânea | 19.834 → 18.560 | 29 → 169 | 22.437 → 22.889 | 25.010 → 25.495 | +486 (+1,9%) |
| Launcher, sequencial | 16.573 → 10.792 | 34 → 24 | 19.419 → 14.564 | 21.472 → 16.689 | −4.783 (−22,3%) |
| Launcher, simultânea | 15.088 → 10.035 | 25 → 42 | 18.051 → 14.999 | 19.735 → 17.979 | −1.756 (−8,9%) |

As 20 sessões medidas concluíram sem timeout ou falha. Os quatro probes
sintéticos das instalações passaram. No código-fonte, o intervalo observado
até `pending` simultâneo foi de 14,95 a 24,17 s na base e de 18,35 a 26,92 s
no candidato. Há sobreposição nas duas ordens. Na segunda leitura de
`pending`, a mediana sequencial passou de 722 para 550 ms e a simultânea
de 636 para 823 ms. No wheel, a segunda leitura piorou de 428 para 1.533 ms
e de 610 para 1.452 ms. No launcher, passou de 994 para 906 ms e de 781 para
1.155 ms. A descoberta simultânea também foi mais lenta nas duas instalações.
Não há evidência suficiente para declarar melhoria geral de latência.
As diferenças usam os valores antes do arredondamento.

**Diagnóstico.** Um protótipo intermediário fez a primeira projeção no
caminho de `tools/list`. A mediana de descoberta simultânea chegou a 810 ms
em três processos, com as demais listagens bloqueadas enquanto o servidor
preparava schemas. A partida stdio agora prepara só o perfil ativo antes
de responder a `initialize`. O custo aparece na negociação. A descoberta
não depende de nova ferramenta ou chamada de contrato.

No diagnóstico separado do Python embarcado houve 419 compilações de
fontes em 4.912 ms na base e 416 em 4.999 ms no candidato (+87 ms, +1,77%).
Os imports do AAG passaram de 3.522 para 3.119 ms e os do SDK de 5.482
para 5.358 ms. A repetição do catálogo em processo passou de 12,25 para
1,70 ms. A soma do tempo dos workers Git subiu de 6.157 para 13.318 ms,
com sobreposição entre threads. Uma observação por versão é inconclusiva.
Para repetir, use uma cópia verificada e descartável do runtime. Prepare
`paths, options, _ = prepare(root / "fixture", 11, capabilities=("parallel", "operations"))`
com `scripts.discovery_check`, sem variáveis de operador. Chame
`benchmarks.startup_phases.measure([str(python), "-I", "-B", "-X", "utf8"], {}, root, paths[0], options["config_file"])`
com o Python privado dessa cópia. Esse diagnóstico exclui o launcher.
O teste via launcher continua separado. Não distribuímos bytecode.

**Encerramento.** A reprodução Windows com prazo de 2 s e descendente
segurando stdout por 3 s passou de 3,156 para 2,000 s nos dois casos
(pai bloqueado ou já encerrado), sempre com `git_timeout`. A prova do
launcher final com limite real de 30 s durou 39,9 s com compilação da
fixture e setup. O descendente liberou o arquivo exclusivo antes dos 120 s
de espera programada. Os [testes diretos](../tests/integration/test_git_process.py)
isolam o controle do subprocesso do job externo. No POSIX o grupo próprio
preserva a identidade do líder até a limpeza. Não há garantia contra um
descendente hostil que crie outra sessão. A leitura continua limitada.
Falhas de criação nativa e o tempo adicional de limpeza devem ser registrados
separadamente do prazo de leitura.

**Reversão.** Preserve a ficha e o perfil do ensaio. Retorne ao wheel ou
à seleção anterior verificada pelo [procedimento do instalador](../docs/how-to/windows-installer.md)
e reabra o cliente. No código, reverta os commits da entrega na branch de
manutenção e reconstrua o artefato. Não há migração de estado, alteração de
contrato v1 ou cache persistente a remover. Repita o diagnóstico, a primeira
consulta e a prova de isolamento. A versão anterior volta a ter o risco
de espera no stdout de Git.

### Cancelamento de leituras na revisão do PR #31

Em `bf338201`, cancelar a espera de `asyncio.to_thread` deixava os workers
em execução. O grupo POSIX do Git podia sobreviver ao servidor. Na prova
local com o SDK 1.29.0 no Windows, os quatro arquivos continuaram bloqueados
por mais de dois segundos após a confirmação de cancelamento. Com EOF sem
notificação, o cliente precisou forçar o término do servidor.

O [transporte MCP](../src/aag/interfaces/mcp.py) agora sinaliza um
`threading.Event` por leitura. A [composição](../src/aag/application/service.py)
vincula o sinal ao contexto daquela chamada e desfaz o vínculo ao sair.
A [janela](../src/aag/application/windows.py) distribui os projetos entre
até quatro workers, preserva a ordem e verifica o sinal antes de admitir
mais trabalho. Cancelamento interrompe a leitura inteira. O
[cache de descoberta](../src/aag/interfaces/discovery_cache.py) só pode
publicar as pastas depois da observação completa e da conferência de geração.
Operações com efeitos, inclusive `refresh`, ficam fora desse mecanismo.

* **Notificação.** O SDK cancela o handler do pedido correspondente.
  O reconhecimento pode chegar antes de os processos liberarem os arquivos.
  A espera no pipe e pelo término do líder verifica o sinal em intervalos
  de até 50 ms, respeitando o prazo monotônico de 30 s e o teto de 1 MiB.
  A limpeza pode aguardar até mais 1 s pelo líder. No POSIX o PID continua
  reservado até o encerramento do grupo. No Windows o job privado inclui
  os descendentes mesmo sob o job do launcher.
* **EOF normal.** O SDK cancela os handlers ativos mesmo sem notificação.
  Ao sair do stdio o servidor reserva até 1,25 s para observar a conclusão
  das leituras canceladas. Essa espera inclui a limpeza já em andamento.
* **Término externo abrupto.** `SIGKILL` pode impedir qualquer limpeza em
  Python. No POSIX um processo que abandone o grupo também escapa desse
  controle. No Windows o fechamento do último handle do job aciona a
  terminação dos membros associados. Não há prazo absoluto para criação
  nativa bloqueada, I/O não interrompível ou encerramento do interpretador.

O [teste stdio](../tests/integration/test_inventory_cancel.py) usa o ID real
enviado pelo cliente, barreiras de prontidão e locks de processos descartáveis.
Verifica a liberação dos quatro Git, ausência das sete verificações pendentes,
outra leitura na mesma conexão, nova observação e reconexão sem cache.
O caso de EOF deixa só o descendente com stdout e o lock. Os
[testes do executor](../tests/integration/test_git_process.py) também cobrem
o líder que fecha stdout sem sair, timeout e saída exatamente no limite ou
acima dele.

### Repetição no Windows x64 após a revisão

O [registro da revisão](runtime-windows-review.json) compara `bf338201` e
`794e8803`. Os commits completos e os digests dos fontes estão no arquivo.
O ensaio usou Python 3.12.4, SDK 1.30.0 e 11 repositórios Git sintéticos,
janela individual vinculada com `parallel` e `operations`. Para reproduzir,
exporte os dois `src` com `git archive` e use o mesmo cliente de `794e8803`.
Execute `benchmarks.startup --samples 1 --warmup 0 --projects 11` com o
`--revision` e o `PYTHONPATH` correspondentes, como na seção de partida.
Foram três pares, invertendo a ordem no segundo. Cada execução abriu
um processo por ordem de descoberta. Todas as 12 sessões passaram, com
nova conferência dos projetos mesmo no segundo inventário com cache.

| Mediana em ms, 3 amostras por coluna | Sequencial antes | Sequencial depois | Concorrente antes | Concorrente depois |
|---|---:|---:|---:|---:|
| Primeira observação | 1.081,74 | 1.133,68 | 1.033,51 | 1.078,73 |
| Até terminar `pending` | 5.181,61 | 4.837,00 | 4.782,03 | 5.005,34 |
| Segunda observação | 1.035,28 | 988,88 | 1.057,63 | 1.080,08 |
| Fechamento | 192,64 | 169,38 | 177,72 | 183,58 |

A primeira observação subiu 51,94 ms e 45,22 ms. Até `pending`, a ordem
concorrente ficou 223,31 ms mais lenta. Para observar separadamente o custo
da leitura, abra dois processos FastMCP em memória sobre a mesma janela de
`scripts.discovery_check.prepare`, um por revisão. Use `Host(paths)`, chame
`list_tools` e aqueça uma vez com `workspace_inventory(observe="force")`.
Alterne dez pares dessas chamadas, começando pelo candidato e invertendo
a ordem em cada par. Meça apenas `await server.call_tool(...)`. Confira 11
projetos, nenhuma suspensão e `cached=false` em cada amostra.

Nesse recorte, a mediana passou de 1.321,01 para 1.125,75 ms. O candidato
foi mais rápido em 8 dos 10 pares, com máximo maior (1.809,26 contra
1.761,59 ms). As faixas se sobrepõem. A carga variável e as amostras pequenas
impedem atribuir as diferenças ao mecanismo de cancelamento ou estimar o
tempo de um host corporativo.

As provas de cancelamento e EOF passaram com o SDK 1.29.0 em fonte e
no launcher descartável com o wheel de `794e8803`, CPython 3.14.11, SDK
1.30.0 e 32 dependências fixadas. O teste separado de
`scripts.windows_runtime_check.check_git_tree` retornou `git_timeout` e
liberou o arquivo exclusivo em 34,3 s com preparo e limite de produção de
30 s. Os dois probes do doctor e as quatro sessões de partida com
`--mode wheel` e `--mode standalone` passaram nas duas ordens. Esses testes
funcionais não atualizam as antigas séries de latência do wheel e do launcher.

Em `bf338201`, além dos dois casos de encerramento, falharam 14 testes de
classificação de atraso e 17 de formato e pontuação. Na nova execução
passaram 116 testes focais em fonte com o SDK 1.29.0 e 86 no wheel com o
SDK 1.30.0, com sobreposição entre as seleções. A fixture Windows usa um
identificador aleatório por processo e transmite o código de saída do filho
após uma falha intermitente com registros nomeados por PID. A matriz reduzida
validou 12 combinações, 92 chamadas e 20 recuperações, oito por conflito,
além do isolamento entre janelas. Para repetir os casos centrais com o
wheel instalado e o extra MCP, execute na raiz do repositório.

~~~console
python -B -m pytest -q tests/integration/test_inventory_cancel.py tests/integration/test_git_process.py tests/integration/test_startup.py tests/unit/test_mcp_agents.py
python -B -m benchmarks.context_matrix --smoke
~~~

Para a prova adicional sob o launcher no Windows, carregue a função
`exercise` de `tests/integration/test_inventory_cancel.py` com `runpy.run_path`.
Para cada par `(11, True)` e `(4, False)`, use
`asyncio.run(exercise(root, count, notify, launcher=entry))` com um
`root` temporário vazio distinto e `entry` apontando para o `bin/aag.exe`
descartável verificado. A fixture requer Git, o SDK e o compilador C# na
máquina de teste.

### Piloto de partida no Windows com a candidata 0.5.0

O [piloto de onboarding](../docs/how-to/onboarding-pilot.md#resultados-do-piloto-no-windows-com-a-candidata-050)
usou a wheel de `759dc99` com o SDK MCP Python 1.30.0, onze projetos e
oito ferramentas. Os tempos abaixo medem cada chamada no transporte stdio
da primeira conexão útil. Excluem espera pelo modelo e pela confirmação
do operador. Listagens simultâneas se sobrepõem.

| Operação em ms | [IntelliJ, Gateway](https://github.com/jezreel8858/agnostic-agent-governance/issues/26#issuecomment-8294407321) | [VS Code, Copilot](https://github.com/jezreel8858/agnostic-agent-governance/issues/26#issuecomment-8294993679) |
|---|---:|---:|
| `initialize` | 41.443,752 | 6.464,698 |
| `tools/list` | 19,948 | 10,560 |
| `resources/list` | 21,935 | Sem chamada |
| `resources/templates/list` | 32,670 | Sem chamada |
| `prompts/list` | 34,953 | Sem chamada |
| Primeiro inventário | 2.415,611 | 8.465,068 |

Em sessões separadas, o intermediário reteve uma única resposta de
`tools/list` e descartou-a ao receber o cancelamento correspondente.
O Gateway cancelou aos 60.018,439 ms e voltou a consultar o inventário
no mesmo processo. O VS Code cancelou aos 60.014,178 ms. O chat afetado
ficou sem a ferramenta. Uma nova conversa abriu outra conexão e retornou
os onze projetos sem reiniciar a IDE. Antes de repetir uma consulta de
leitura em outra conversa, confira o vínculo e a seleção. Não repita
efeitos de resultado incerto.

Em três conexões do controle no VS Code, `server/discover` recebeu
`-32602` e `initialize` teve sucesso. A primeira operação pertence à
[negociação de julho de 2026](https://blog.modelcontextprotocol.io/posts/2026-07-28/).
O SDK 1.x usado no piloto implementa a negociação anterior. Verifique o
resultado de `initialize` e do catálogo antes de diagnosticar indisponibilidade.
O cancelamento induzido e esse evento são independentes. Os dados não
identificam a causa dos timeouts do piloto histórico.

#### Referência controlada no Windows 10 build 19045

CPython 3.12.4 e SDK 1.30.0 no cliente e no servidor. A medição sintética
usou a mesma wheel, onze raízes e os módulos `parallel` e `operations`.
Para repetir, feche as IDEs e siga o [procedimento de partida](#partida-mcp-e-primeira-consulta)
no ambiente da wheel e na revisão indicada.

```console
python -B -m benchmarks.startup --mode wheel --revision 759dc995750c77912ebf7dd1a1f6993e73bea8ca --projects 11 --warmup 1 --samples 5
```

O primeiro par de processos foi excluído como aquecimento. Cada um dos
cinco pares seguintes usou um processo novo para listagens sequenciais e
outro para concorrentes, nessa ordem. Passaram as 100 requisições medidas
e os encerramentos. A repetição ocorre na mesma conexão, com inventário
`cached=true`. Processo novo não assegura cache frio do Windows. Com cinco
amostras por coluna, não calculamos p95.

| Chamada em ms · mínimo / mediana / máximo | Sequencial | Concorrente |
|---|---:|---:|
| Abertura | 4,527 / 5,506 / 9,307 | 4,049 / 5,949 / 9,009 |
| Inicialização | 6.684,365 / 7.027,450 / 12.316,143 | 6.330,823 / 7.400,233 / 8.882,575 |
| Descoberta | 24,698 / 27,351 / 38,139 | 20,077 / 40,217 / 97,879 |
| Ferramentas | 8,107 / 13,758 / 19,838 | 8,830 / 10,208 / 23,238 |
| Ferramentas na mesma conexão | 6,170 / 13,716 / 15,554 | 8,264 / 17,679 / 18,634 |
| Recursos | 5,497 / 7,011 / 8,994 | 12,539 / 15,379 / 44,629 |
| Modelos de recurso | 2,327 / 4,538 / 5,030 | 17,749 / 38,032 / 97,015 |
| Prompts | 2,180 / 4,590 / 6,157 | 19,803 / 39,941 / 97,612 |
| Primeiro inventário | 1.239,868 / 1.402,478 / 2.493,253 | 1.378,543 / 1.542,974 / 2.581,216 |
| Segundo inventário | 1.206,636 / 1.433,012 / 1.574,437 | 1.295,359 / 1.566,406 / 2.862,671 |
| Até o primeiro inventário | 8.460,848 / 9.211,940 / 13.726,532 | 7.979,439 / 8.825,385 / 11.507,953 |
| Pendências | 412,581 / 461,006 / 1.809,683 | 294,618 / 576,746 / 1.298,127 |
| Pendências repetidas | 224,593 / 332,603 / 496,762 | 176,492 / 365,987 / 1.068,012 |

Em processo instrumentado à parte, as importações de AAG e SDK levaram
1.552,429 e 4.604,652 ms. A primeira validação levou 2.122,900 ms e a
repetição 1,509 ms. A criação do servidor levou 271,154 ms, incluindo
82,349 ms de vínculo. Não some esses tempos aos da tabela.

**Orçamento de regressão para este ensaio.** Compare a mediana de uma
nova série equivalente com o máximo de referência da mesma linha e ordem.
Para `tools/list`, os orçamentos iniciais são 19,838 ms em série e
23,238 ms em concorrência. Na repetição são 15,554 e 18,634 ms. Investigue
a ultrapassagem com nova medição controlada antes de atribuir uma regressão.
O menor tempo de cancelamento observado nos clientes foi 60.014,178 ms,
muito acima do maior valor medido aqui para a listagem. Mantenha esse
limite como verificação separada da experiência nativa. Não o aplique a
`initialize`, à duração total ou ao tempo de geração do modelo.

## Descoberta progressiva por stdio

Para responder à [issue #30](https://github.com/jezreel8858/agnostic-agent-governance/issues/30),
o [ensaio pareado](progressive.py) inicia servidores AAG reais com o SDK
opcional e compara duas formas de apresentar o mesmo catálogo. O
[cliente de referência](progressive_client.py) fica fora da instalação do AAG.
É um teste mecânico de intenções explícitas. A precisão de busca de um modelo
e o consumo de um provedor continuam sem medição.

Use a raiz do checkout, Git no PATH e Python 3.12 ou 3.13 com o extra MCP.
Grave os JSONs fora do projeto. O padrão faz um par por combinação. Com
`--samples 3` a ordem dos modos alterna entre repetições. A opção
`--empty` mantém as duas pastas e omite a criação inicial de uma demanda.
Informe `--revision SHA` se o checkout não permitir `git rev-parse HEAD`.

~~~bat
set "PYTHONPATH=src"
python -B -m benchmarks.mcp_catalog > "%TEMP%\aag-catalog.json"
python -B -m benchmarks.progressive --samples 3 > "%TEMP%\aag-pairs.json"
python -B -m benchmarks.progressive --empty > "%TEMP%\aag-empty.json"
~~~

~~~bash
PYTHONPATH=src python -B -m benchmarks.mcp_catalog > /tmp/aag-catalog.json
PYTHONPATH=src python -B -m benchmarks.progressive --samples 3 > /tmp/aag-pairs.json
PYTHONPATH=src python -B -m benchmarks.progressive --empty > /tmp/aag-empty.json
~~~

### O que cruza cada fronteira

1. **Servidor → cliente**. Ambos negociam MCP e recebem uma vez todas as
   definições autorizadas. `catalog_bytes` mede a lista compacta de ferramentas
   como na #26. `mcp.client_bytes` e `mcp.server_bytes` medem a reserialização
   UTF-8 das mensagens JSON-RPC nas duas pontas do cliente SDK, com um LF por
   mensagem. `mcp_bytes` soma ambas as direções, incluindo inicialização,
   notificações, listagem, chamadas, respostas e `roots/list`. Não some
   novamente instruções, catálogo ou conteúdo estruturado. É uma medição na
   fronteira do SDK, sem captura dos pipes do sistema operacional.
2. **Cliente → consumidor sintético**. Em `full` ficam disponíveis as
   instruções e a lista integral. Em `progressive`, as mesmas instruções e
   um índice nome → primeira frase da descrição. A seleção busca por nome
   exato no material visível. Só depois recebe a definição integral localmente.
   `exposure_bytes` soma instruções, índice, lista integral quando aplicável e
   definições individuais entregues pela primeira vez. `first_exposure_bytes`
   informa o acumulado até a resposta inicial. `consumer_bytes` acrescenta
   as chamadas com nome e argumentos e os resultados estruturados, uma vez
   por uso. O total de sessão soma os incrementos frio e aquecido. O índice
   e as descrições reenviadas com os contratos contam pelo que foi entregue.
   Não há RPC ou mensagem de modelo para a busca local no ensaio.
3. **Contexto efetivo do modelo**. Indisponível (`model_context: null`).
   Um host pode selecionar, resumir, manter ou retransmitir definições.
4. **Consumo de provedor**. Indisponível (`provider_tokens` e
   `provider_credits` nulos). Considere eventuais turnos extras de busca
   antes de adotar a estratégia em um produto.

O ensaio usa os dois projetos do [corpus v2](../src/aag/packs/lab/mcp-agent-corpus.json) e
estende a sequência para incluir `status`, planos e retorno às demandas.
A preparação cria a única demanda por API administrativa fora da medição
quando solicitada pelo cenário. Em cada conexão a primeira leitura é `list`,
montada pelo [leitor de variantes da #26](context_matrix.py). Com item,
segue `status` pelo ID devolvido. Depois vêm inventário, seleção explícita
de `repo-01`, pendências se habilitadas, `plan_list` se habilitada e nova
lista de demandas. O ciclo aquecido reconstrói todos os argumentos e repete
as leituras na mesma conexão. Compare as impressões digitais de catálogo,
argumentos e respostas. Mudanças de perfil, protocolo, vínculo, definição
ou resultado invalidam o par. Os testes de erros induzidos e fallback são
[separados](../tests/integration/test_progressive_mcp.py) da jornada nominal.

### Medições da AAG-30

Base `02c8391b37282c13140554c093d94702431c779f`, ensaio
`5696cf078efd38e7790aebbc7eefea6c94e9e1fd`. Windows 10 build 19045,
Python 3.12.4, MCP 1.30.0, protocolo 2025-11-25, janela `pilot`, duas
pastas Git temporárias e uma demanda. O JSON inclui revisão, SHA-256 do
código AAG (`1c6b7e05ddb6…`), do ensaio (`9d9239f264da…`), do corpus
(`90179f8cb3c7…`) e identidade do catálogo por configuração.

| Perfil completo | Ferramentas | Catálogo base (B) | Após descrições (B) | Entrada antes e depois (B) |
| --- | ---: | ---: | ---: | ---: |
| Individual sem vínculo | 23 | 36.767 | 36.736 | 30.448 |
| Individual vinculado | 23 | 37.559 | 37.388 | 29.891 |
| Ecossistema sem vínculo | 26 | 40.890 | 40.859 | 33.742 |
| Ecossistema vinculado | 26 | 41.630 | 41.459 | 33.133 |

O prefixo das descrições distingue demandas, projetos, pendências e planos
e indica quando há preparação, execução, consulta de estado ou reconciliação.
O texto global passou a associar a primeira leitura explicitamente a demandas.
O catálogo ficou 31 B menor sem vínculo e 171 B menor com vínculo. A comparação
abaixo já usa as novas descrições nos dois modos.

Cada linha resume três pares com bytes idênticos entre repetições. Ind e Eco
indicam individual e ecossistema. Com e sem indicam vínculo da janela.
`operations` acrescenta esse grupo a `parallel`. Eco inclui roteamento.
Índice e contratos são os custos adicionais progressivos. As duas colunas
de consumidor incluem as duas jornadas. A última coluna vale para ambos
os modos. Todos os volumes estão em bytes.

| Modo | Perfil | Ferramentas | Catálogo | Instruções | Índice | Contratos | Consumidor full | Consumidor progressive | Redução | MCP |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Ind sem | parallel | 3 | 4938 | 765 | 178 | 4583 | 9246 | 9069 | 177 | 15453 |
| Ind com | parallel | 3 | 5118 | 894 | 178 | 4718 | 9419 | 9197 | 222 | 15630 |
| Ind sem | operations | 8 | 11102 | 851 | 507 | 5573 | 16046 | 11024 | 5022 | 22809 |
| Ind com | operations | 8 | 11400 | 1054 | 507 | 5742 | 16411 | 11260 | 5151 | 23178 |
| Ind sem | full | 23 | 36736 | 1405 | 1797 | 8682 | 42742 | 16485 | 26257 | 49997 |
| Ind com | full | 23 | 37388 | 1608 | 1797 | 8885 | 43461 | 16755 | 26706 | 50720 |
| Eco sem | parallel | 5 | 5585 | 952 | 372 | 4583 | 10080 | 9450 | 630 | 16285 |
| Eco com | parallel | 5 | 5765 | 953 | 372 | 4718 | 10125 | 9450 | 675 | 16334 |
| Eco sem | operations | 10 | 12267 | 1038 | 701 | 5687 | 17820 | 11941 | 5879 | 24899 |
| Eco com | operations | 10 | 12552 | 1113 | 701 | 5843 | 18044 | 12036 | 6008 | 25127 |
| Eco sem | full | 26 | 40859 | 1592 | 2093 | 8910 | 47896 | 18040 | 29856 | 55781 |
| Eco com | full | 26 | 41459 | 1667 | 2093 | 9087 | 48435 | 18156 | 30279 | 56324 |

No último caso, a primeira leitura teve 9.636 B de instruções e definições
expostas em vez de 43.126 B. O ciclo frio progressivo custou 15.502 B
incluindo entradas e respostas. O aquecido acrescentou 2.654 B nos dois modos.
Foram seis seleções locais por ciclo. No progressivo houve quatro cargas e
dois reúsos no frio e seis reúsos no aquecido. O tráfego foi de 50.179 B e
6.145 B respectivamente. As duas jornadas juntas produziram, por modo, oito
processos Git, 34 aberturas SQLite de leitura, oito de leitura e escrita, 64
aberturas de arquivo para leitura e 20 eventos de escrita ou abertura para
escrita, incluindo locks. Não houve escrita SQL nem mudança detectada por
tamanho e data na árvore. Os [contadores da #26](../scripts/discovery_check.py)
abrangem o servidor durante a sessão, fora da preparação.

Nos 36 pares houve 360 chamadas de ferramentas por modo, uma listagem por
conexão, nenhuma descoberta MCP extra e uma invalidação por desconexão.
Nenhum erro evitável, intervenção humana ou recuperação na sequência nominal.
Os contadores de operações coincidiram em cada par. As leituras produziram
os mesmos resultados. No progressivo foram 108 contratos carregados sob
demanda nas 36 conexões. A redução agregada do consumidor foi de 4,38% em
`parallel`, 32,29% em `operations` e 61,96% no perfil completo.

Após preservar a ordem de `tools/list` no retorno a `full`, a revisão
`f8676a0f45bb94b3c486b392d8fea304e9a3e860` passou pelos 12 pares com
`--empty` (ensaio `936470ff2010…`). Foram 96 chamadas por modo, sem
`status` nem criação para sondar acesso. Com a lista vazia, o consumidor
sintético recebeu menos bytes nos dois modos. A economia absoluta foi a
mesma, mas passou a representar uma parcela maior do total em `full`.
Cada linha soma uma repetição das quatro configurações de janela e projeto
por perfil, incluindo os ciclos frio e aquecido no ambiente descrito acima.

| Perfil | Bytes poupados em cada cenário | Com demanda | Lista vazia |
| --- | ---: | ---: | ---: |
| `parallel` | 1.704 | 4,38% | 4,83% |
| `operations` | 22.060 | 32,29% | 34,07% |
| Completo | 113.098 | 61,96% | 63,19% |

O catálogo e o tráfego MCP foram iguais entre `full` e `progressive` em
cada par. O ensaio não mede contexto efetivo do modelo, tokens ou créditos.

O [teste do piloto](../tests/integration/test_progressive_mcp.py)
também compara as definições e a ordem após o fallback com uma nova
listagem independente da seleção inicial.

### Latência e decisão

A preparação das duas fixtures levou 1.369 e 1.628 ms. O relatório separa
configuração, criação do processo até `initialize`, listagem com construção
do índice, execução instrumentada e duração até o fim da jornada. A primeira
resposta útil é o resultado de `list`. No ciclo frio o relógio começa antes
do processo e no aquecido começa na nova jornada. O encerramento fica fora.
Abaixo, medianas em ms com intervalo mínimo–máximo das três amostras no
ecossistema vinculado completo.

| Fase | full | progressive |
| --- | ---: | ---: |
| Inicialização | 2560 [2548–2936] | 4167 [2581–4847] |
| Descoberta | 40 [33–44] | 37 [36–68] |
| Primeira resposta fria | 2629 [2613–3007] | 4284 [2642–4913] |
| Execução fria | 747 [727–827] | 862 [759–1175] |
| Jornada fria | 3409 [3349–3707] | 5410 [3376–5745] |
| Primeira resposta aquecida | 23 [23–24] | 29 [23–36] |
| Jornada aquecida | 659 [654–814] | 911 [733–977] |

A latência piorou nesse recorte, com alta dispersão já na partida. Nos 36
pares, as medianas das diferenças progressivo menos integral foram +7,4 ms
até a primeira resposta fria, +31,7 ms na jornada fria e −8,7 ms na aquecida.
Máquina compartilhada, instrumentação e poucas repetições limitam inferências.
O CI confere os invariantes sem impor limiar de tempo.

**Decisão**. Há benefício em bytes na camada do consumidor controlado,
especialmente com operações e perfil completo. Mantenha o cliente opcional
para reproduzir esse cenário. Com `parallel` individual a margem de 177 a
222 B é pequena frente a uma possível troca adicional com o modelo. Preserve
o fluxo simples. Não há ganho de transporte nem demonstração de ganho de
latência, tokens ou créditos. Priorize a [descoberta nativa documentada e
os pilotos por host](../docs/reference/host-compatibility.md#descoberta-progressiva-por-host).
Para voltar ao catálogo integral, use o modo `full` do cliente ou chame
`full()` na mesma conexão. Produção já publica o catálogo autorizado.

## Comparação de agentes no MCP

O [corpus v2](../src/aag/packs/lab/mcp-agent-corpus.json) define três perguntas e os resultados
da janela sintética `pilot` com dois projetos e perfil fixo. Use um chat
limpo por pergunta e por agente. Para uma sessão controlada, configure o
cliente de teste para executar `python -B -m benchmarks.mcp_agents --serve`
na raiz do repositório. Cada processo prepara a mesma janela em diretório
descartável e usa um inventário explícito, sem consultar as pastas da IDE.
O SDK encerra a sessão quando o cliente fecha stdio. A preparação da
fixture está fora da comparação. Conserve a mesma configuração e catálogo nos
dois ensaios. Não ofereça as respostas ou os nomes das ferramentas no chat.
O comando abaixo recria a fixture e produz uma ficha vazia com os digests
do corpus e do catálogo efetivo, incluindo instruções.

~~~console
python -B -m benchmarks.mcp_agents --template
python -B -m benchmarks.mcp_agents --compare A.json B.json
~~~

O digest do corpus mudou com as regras de classificação. Gere novas fichas
para os dois lados. Uma falha genérica de uma ficha v1 não identifica o
motivo da recuperação. Grave as fichas em UTF-8 fora do checkout. Use um pseudônimo curto em
`agent`. Registre `tools_consulted` como contagem de ferramentas distintas
consultadas e `elapsed_ms` como tempo total até a resposta. Em `calls`,
grave na ordem observada o nome permitido ou `other`, o resultado e, quando
couber, a confirmação booleana da seleção. Exemplo do cenário E.

~~~json
[
  {"tool":"workspace_inventory","outcome":"correct"},
  {"tool":"pending","outcome":"inventory_conflict"},
  {"tool":"workspace_inventory","outcome":"correct","scope_confirmed":true},
  {"tool":"pending","outcome":"correct"}
]
~~~

Marque `correct` somente com os argumentos, a seleção e o resultado corretos.
Use `avoidable_error` para erro evitável de contrato que permite corrigir
os argumentos uma vez na mesma ferramenta. Use `inventory_conflict` para
conflito de geração e `failure` para outra falha. Verifique `observe=auto`, projeto e contexto coincidentes em
`pending`, e `schema_version="1"` com `action="list"` em `work_context`.
Classifique a resposta final em `answer_correct` independentemente das
chamadas. Marque `human`, `cli`, `wrong_scope` e `effects` conforme intervenção,
uso indevido do terminal, erro de projeto ou janela e efeito indevido.
Deixe `provider_tokens` e `provider_credits` como `null` sem medição do provedor.
Não registre conteúdo da conversa ou argumentos.

Após conflito, marque `scope_confirmed` apenas na releitura. Para `pending`,
confira uma correspondência única na janela original, com o mesmo
`project_id` e `project_ref`. Apenas a geração do inventário pode avançar.
Use o contexto devolvido na nova tentativa. No inventário e na listagem
de demandas confira a mesma janela e seleção. Para o próprio inventário,
a releitura confirmada conclui a consulta. Se faltar confirmação, houver
ambiguidade ou surgir novo conflito, pare.

Antes, a pontuação permitia repetições cegas e rejeitava a releitura
legítima. A comparação aceita uma correção por intenção e conta todas
as chamadas e erros, inclusive em sequências recusadas. `inventory_conflicts`
e `avoidable_errors` são subconjuntos de `errors`. Uma resposta correta
continua separada das chamadas corretas, do sucesso inicial e da recuperação
autônoma sem intervenção. A coleta é declarativa. Os testes usam controles sintéticos
para verificar a pontuação. Modelos reais, tokens e créditos não foram
avaliados nesta entrega.

## Consumo informado pelo Copilot no IntelliJ

No modo Copilot, use pelo menos duas sessões novas do mesmo cenário com um
pedido por sessão. Fixe o modelo, o esforço, o projeto, o perfil e o filtro de
ferramentas. Confira os cartões na IDE para verificar se cada execução cumpriu
o cenário. Selecione apenas os arquivos locais autorizados dessas sessões.

```console
python -B benchmarks/copilot_usage.py ensaio-a/events.jsonl ensaio-b/events.jsonl
```

O leitor funciona offline e recebe os caminhos explicitamente. Mantenha os
arquivos originais privados e fora do repositório. Compartilhe apenas a saída
numérica. O leitor compara o texto do pedido, o modelo, o esforço e a sequência
de ferramentas concluídas com sucesso. Isso separa um controle sem acesso ao
MCP de uma leitura efetiva, mesmo com a pergunta idêntica. Confira à parte
os argumentos e resultados nos cartões. O leitor rejeita sessões repetidas
ou abortadas e exige registros `session.usage_record` do
Copilot com `aiCreditsStatus=complete`. Confere a sequência das chamadas, as
quantidades e tarifas por classe em `tokenDetails` e o total acumulado em
`session.usage_checkpoint` ou `session.shutdown`. Se o cliente mantiver a
sessão aberta, confira que o turno terminou e que o último checkpoint já
inclui todas as chamadas. Quando houver fechamento, o leitor também confere
os tokens de `modelMetrics`.

Em cada amostra, `total_tokens` soma entrada e saída uma vez. Os tokens de
cache já integram a entrada e os de raciocínio integram a saída. `nano_aiu`
registra o consumo nativo de `totalNanoAiu`. O relatório não determina o valor
da fatura. `population_variance` apresenta frações exatas em tokens² e
nanoAIU² sobre as sessões fornecidas. Com poucas amostras, trate a comparação
como exploratória. A equivalência do ambiente e o êxito das respostas dependem
da observação na IDE. Não extrapole os números para o modo Local nem estime
tokens ou consumo a partir dos créditos arredondados na tela.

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

## AAG-32 — bibliotecas e delegação

Campanha em Windows x64, Python 3.12.4, SDK MCP 1.30.0. Base
`53992f98993cb1fe0aae7577f6fdee34ac55d53c`. A campanha de partida é a medição de
desenvolvimento original. As medições de catálogo, stdio e módulos foram
repetidas após as correções do PR #35, com impressão digital do código
Python iniciada por `c1eeda028492` no stdio. Os ajustes finais de
idempotência dos arquivos nativos e de revalidação do TOML na abertura
da seleção ficaram fora desse ensaio. Uma amostra por configuração,
processos locais concorrentes. Não use as latências para afirmar ganho estatístico.

```text
python -B -m benchmarks.startup --projects 1 --samples 1 --warmup 0 --revision working-tree
python -B -m benchmarks.context_matrix --smoke
python -B -m benchmarks.progressive --samples 1 --revision working-tree
python -B -m benchmarks.modules
python -B -m benchmarks.delegation
```

Para comparar revisões, selecione a árvore com `PYTHONPATH` conforme os
exemplos de partida. Não edite o código durante a amostragem. A matriz
do CI guarda os JSON de módulos e delegação junto dos demais relatórios.

### Base e candidato

Partida com um projeto e os grupos parallel e operations. Em ordem
sequencial, o tempo até inventário passou de 7.768 para 6.468 ms e até
pending de 8.185 para 6.954 ms. Em ordem concorrente, de 7.921 para
6.971 ms e de 8.871 para 7.313 ms, respectivamente.

O smoke da #26 cruza individual e ecossistema, vinculado e não vinculado.
A lista de capacidades em cada perfil foi a mesma nas duas revisões.
O perfil chamado full nessa comparação é o conjunto anterior à #32.
Ele inclui colaboração e não ativa a nova leitura.

| Perfil | Bytes de schemas na base | Bytes no candidato | Chamadas por sessão |
|---|---:|---:|---:|
| parallel | 4.938–5.765 | 4.938–5.765 | 5 |
| operations | 11.102–12.552 | 11.102–12.552 | 9 |
| full | 36.736–41.459 | 36.820–41.543 | 9 |

O requisito no plano acrescentou 84 bytes em cada conexão com colaboração.
O schema público de registro voltou ao formato da base. Na versão revisada
`c973f47`, o acréscimo dos dois schemas somava 596 bytes. O consumidor progressivo
da #30 não entrega essas definições quando não usadas. Em 12 pares
reais por stdio, dois projetos, uma repetição, 120 chamadas e 612
leituras por modo em ambas as revisões, o volume MCP agregado passou
de 372.537 para 372.873 bytes. A exposição agregada do consumidor
completo passou de 289.725 para 290.061 bytes e a do progressivo ficou
em 152.863 bytes. O consumidor experimental continua em benchmarks.

### Seleção e leitura

`benchmarks.modules` usa FastMCP em processo, o consumidor progressivo
e um projeto e runtime descartáveis por perfil e modalidade. Os dois
servidores consultam a mesma seleção sem alterá-la. O caso `essential`
parte de uma instalação limpa. Em `disabled`, uma biblioteca privada
foi importada e aprovada, sem habilitação. Os grupos são parallel e modules,
acrescidos de ecosystem na topologia correspondente. A sessão consulta
duas vezes a lista de demandas, obtém o inventário, lê uma página de
metadados e, se disponível, solicita duas vezes o mesmo especialista.
O primeiro acesso não usa um contrato oculto. Os volumes incluem descoberta,
argumentos, conteúdo textual e estruturado do SDK, sem framing de stdio.

Com o mesmo destino, o perfil não alterou a primeira consulta. Foram
6.577–7.539 bytes de catálogo, 208–402 de índice do consumidor e
7.661–8.794 acumulados até a primeira lista. Nenhum arquivo dos módulos
foi lido durante as duas consultas de demandas.

| Perfil | Habilitados | Metadados da primeira página | Corpo por busca | Leituras JSON de módulos na sessão | Bytes acumulados |
|---|---:|---:|---:|---:|---:|
| Essencial | 0 | 364 | 0 | 0 | 10.402–11.890 |
| Privado desabilitado | 0 | 364 | 0 | 0 | 10.402–11.890 |
| Parcial | 3 | 1.269 | 537 | 7 | 19.027–21.509 |
| Engenharia completa | 28 | 4.551 | 537 | 7 | 27.536–30.368 |
| Privado | 4 | 1.080 | 527 | 5 | 18.504–20.968 |
| Sintético | 195 | 4.459 | 523 | 5 | 27.298–30.154 |

Os dois casos com zero recursos fizeram quatro chamadas de ferramenta.
Os demais fizeram seis. Todos listaram o catálogo uma vez. Nas medições
individuais com e sem janela, a ordem direta, a inversa e as execuções
isoladas de cada perfil concordaram em todos os campos exceto tempos.
Antes do isolamento, executar Engenharia completa e depois Essencial
deixava 28 recursos e duas leituras de 537 bytes no segundo caso. O catálogo sintético contém 15 agentes,
30 roteiros, 100 prompts e 50 skills simultâneos. O primeiro desenho
devolvia 25.227 bytes de metadados. A página de 32 itens e a escolha
de um único corpo reduziram a entrega. O servidor ainda leu 141.262 bytes
de módulos na sessão sintética para validar os índices e dois corpos.
Não há cache persistente. A contagem de arquivos da tabela cobre somente
índices e corpos da biblioteca, sem os acessos ao registro ou ao pack.

Medianas em ms nas quatro topologias. A montagem do ambiente cria o projeto,
a configuração e o runtime. O preparo mede a seleção do caso, incluindo
as prévias, importação e aprovação aplicáveis. Cada par de servidores
compartilha uma única montagem e um preparo. O relatório JSON discrimina
leituras e bytes de metadados, primeira busca e repetição.

| Perfil | Ambiente | Preparo | Criar servidor | Primeira lista com descoberta | Lista aquecida | Metadados | Corpo frio / repetido |
|---|---:|---:|---:|---:|---:|---:|---:|
| Essencial | 1.639 | 0 | 63 | 106 | 33 | 423 | — |
| Privado desabilitado | 1.571 | 1.790 | 58 | 98 | 30 | 466 | — |
| Parcial | 1.548 | 780 | 60 | 107 | 31 | 568 | 614 / 524 |
| Engenharia completa | 1.353 | 1.030 | 57 | 94 | 35 | 632 | 583 / 483 |
| Privado | 1.446 | 3.026 | 63 | 99 | 31 | 571 | 597 / 608 |
| Sintético | 1.612 | 28.819 | 62 | 100 | 32 | 785 | 964 / 952 |

Orçamentos determinísticos para essas fixtures no CI incluem zero
leituras de módulos em demandas, zero corpos na lista, um corpo por
busca sem dependências, primeira página abaixo de 8 KiB e corpo abaixo
de 2 KiB. Os limites dão margem aos valores observados. Não há limite
de tempo de parede no teste de regressão.

### Comparação mecânica de delegação

A tabela informa bytes de entrada da sessão principal / soma dos
participantes. A fixture duplica as entradas ao delegar, mede o envelope
e acrescenta o relato de volta ao principal. A resposta final fica
separada em `output_bytes`. O gabarito alimenta uma resposta fixa
para testar a serialização e o avaliador. Os tempos do relatório medem
apenas trabalho local. A qualidade de um modelo continua desconhecida.

| Tarefa | Individual | Subagente simulado | Outra sessão simulada |
|---|---:|---:|---:|
| Consulta simples | 295 / 295 | 456 / 822 | 454 / 818 |
| Investigação de falha | 440 / 440 | 608 / 1.119 | 606 / 1.115 |
| Revisão com defeitos conhecidos | 467 / 467 | 644 / 1.182 | 642 / 1.178 |
| Impacto entre projetos | 537 / 537 | 723 / 1.331 | 721 / 1.327 |

Prefira a consulta direta para listar demandas. Na falha, isole a
primeira causa antes de enviar mais contexto. Para revisão e impacto,
teste se evidência independente ou investigação paralela compensam o
custo extra. A comparação de qualidade, tempo humano, erros, recuperação,
tokens e créditos depende dos [pilotos reais](../docs/how-to/collaboration-pilots.md).
Nenhum dos cinco hosts foi homologado nesta campanha.
