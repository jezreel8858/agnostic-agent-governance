# Investigar, refinar e documentar em leitura

Uma pergunta como “onde está a função da amostra?” admite resposta direta.
Para reconstruir um comportamento, selecione apenas os recursos úteis.
Os cinco pontos de entrada do Essencial continuam sendo `initialize-aag`,
`planning`, `implementation`, `code-review` e `bounded-change`.
As quatro orientações opcionais vivem em `aag-workflows`. O host escolhe
como usar especialistas. A seleção de Jira é separada.

No IntelliJ, a instalação por projeto orienta o Copilot a preferir a skill
local e, se o carregamento nativo falhar, consultar o arquivo verificado em
`.github/skills/<nome>/SKILL.md`. Registre o caminho exibido pelo cartão de
leitura. Uma resposta pertinente por si só não identifica a skill utilizada.

Quando o servidor oferece `module_read`, as instruções MCP sugerem listar os
recursos em investigações complexas, conflitos de requisitos e redação técnica.
Use só os roteiros pertinentes que aparecerem na seleção. É possível consultá-los
sem delegar. Se o catálogo estiver vazio, não deduza que há um recurso ativo.
Para relatar a consulta preserve separadamente o ID solicitado, a referência
publicada e o que foi carregado em `loaded`.

No Copilot JetBrains com `module_read`, as instruções do projeto também
indicam os roteiros de investigação, refinamento e redação. Em uma investigação
de arquitetura, parta da construção ou injeção da dependência. Sem essa
ligação, a chamada demonstra a operação. O tipo concreto e o meio de
armazenamento seguem desconhecidos. Consulte o código disponível antes de
pedir um esclarecimento que a implementação já possa fornecer.
Sem conhecer o provedor, peça o ponto de composição. Confira também as
opções de resposta. Uma opção que propõe manter uma tecnologia já presume
que ela está em uso. Limite os exemplos aos tipos demonstrados no trecho.
Em regras conflitantes, compare o que acontece no instante exato da
transição em cada fonte. Deixe em aberto qualquer limite não definido.
Para distinguir homônimos, apresente o caminho e a assinatura com os
parâmetros. Separe a definição de qualquer uso comprovado. Para uma correção
de fronteira, mesmo em uma resposta somente de leitura, inclua uma tabela de
regressão com entrada, saída atual e saída esperada antes, no limite e depois.
Inclua uma asserção executável com o estado inicial e os argumentos concretos.
Escolha uma entrada que produza resultados distintos nas duas versões. Se a
saída padrão for igual à esperada, o teste pode passar mesmo antes da correção.
Se a comparação foi estática, identifique-a como tal. Essas orientações
são cooperativas. Só os cartões concluídos permitem registrar a consulta
de um roteiro no chat.

Quando o pedido de troca de uma dependência partir de uma premissa sem
evidência, preserve o objetivo e indique o que o código comprova. Peça o
trecho que cria ou injeta a dependência. Só solicite detalhes específicos
de um provedor ou de seu esquema se houver evidência de que se aplicam.

Ao revisar uma linha de um README ausente, peça o trecho original. Se o
código permitir, mostre separadamente uma sugestão condicional e identifique
quais links e decisões ainda precisam de conferência. No guia de ativação
do AAG, diferencie o digest do módulo do `plan_digest` de cada prévia de
[ativação e reversão](modules.md). Guarde o `run_id` da aplicação.
O exemplo de `write-guide` usa `--scope project`. Substitua o valor que
segue `--confirm` pelo digest do plano correspondente. Ao explicar uma
linha do código, mantenha os exemplos fora da transcrição e confira os
valores padrão antes de atribuir uma saída a uma única condição. Mesmo
em respostas curtas, justifique o retorno com o valor padrão aplicável,
o resultado da comparação e o ramo selecionado. Isso importa inclusive
quando os dois caminhos devolvem o mesmo valor.

Os perfis oficiais anunciam o resultado esperado já no catálogo. A consulta
do perfil traz os critérios de saída. Para atualizar uma seleção existente,
confira a nova prévia e os digests dos recursos antes de aplicar.
Na redação, use os modelos pertinentes a cada entrega. O contrato distingue
unidade, origem e significado dos campos. No procedimento de recuperação
indique a quem encaminhar a falha e se o consumidor anterior aceita os dados
já emitidos. Em revisão incremental mostre a diferença e o que pôde conferir.

## Escolher um recurso e ler sem delegação

Para o [vínculo ao IntelliJ](modules.md#vincular-os-especialistas-ao-copilot-no-intellij),
comece com `aag-investigator` e `aag-docs`. Confira no filtro leitura, busca
e as duas ferramentas do servidor escolhido. Teste cada papel em chat novo
com o mesmo conjunto de arquivos sintéticos. Registre separadamente o arquivo
gerado, seleção na interface, ferramentas visíveis, chamadas, corpo recebido
e uso na resposta. Preserve a primeira tentativa e eventuais erros internos.
Interrompa se houver terminal, escrita, delegação ou mudança de escopo.
Ao comparar com o Agent principal no modo Local, anote a seleção original
de ferramentas. Para a prova de leitura limite o filtro às leituras e buscas
locais e às consultas MCP necessárias. O filtro pode alcançar outros chats.
Após reiniciar, confira a janela, o modo Local, o estado do servidor e o
filtro antes de consultar. Se o servidor aprovado estiver parado, use Start.
Ao retirar e reinstalar a entrada, confira novamente as ferramentas do MCP.
O plugin pode marcá-las todas mesmo que tenha mantido o filtro local.
Restaure as opções originais ao terminar.

Para comprovar a retomada, compare o registro e o digest completo na saída
de `plan_status` antes e depois. Um prefixo transcrito pelo modelo pode
perder caracteres. Registre a divergência separadamente do estado do plano.

Para avaliar precisão compare uma solicitação natural e outra que explicite
apenas o roteiro, com o mesmo acesso. Registre qual orientação foi lida.
Na amostra de cache confira valor e prazo separadamente, o padrão para chave
ausente, a igualdade no limite, consumidores e a evidência de backend.
Peça uma regressão mínima, preserve restrições e remeta conflitos materiais
à decisão humana. Para guias exija prévia, conferência e recuperação.
Esses critérios pertencem ao avaliador. Mantenha o gabarito fora do prompt.

Em perguntas sobre incidentes, procure a ligação entre a observação e a
revisão executada antes de atribuir uma causa ao código. Uma imagem listada
sem leitura deixa uma lacuna. Se faltar o vínculo, peça a evidência mínima
sanitizada e pare. Reserve as tabelas de regressão para perguntas sobre
limites e mudanças pertinentes. Limite a consulta de metadados do controle
de versão ao necessário. Um filtro de ferramentas de leitura ainda permite
acesso a arquivos do projeto sem relação com o caso.

Em um projeto autorizado, confira [escopo e perfis](modules.md) e ensaie
uma pergunta local sem rede, modelo fixo, Jira ou provedor de conhecimento.

```text
aag modules enable --scope project aag-workflows/investigate-rules
aag modules enable --scope project aag-workflows/investigate-rules --confirm DIGEST
aag modules inspect technical-investigation
aag modules inspect investigate-rules
```

Substitua `DIGEST` pelo `plan_digest` da prévia revisada pelo operador.
O modo requer a orientação comum na mesma biblioteca. A resolução verifica
a integridade das dependências. A leitura de cada corpo é explícita.
No MCP, com o grupo `modules`, liste por `module_read`, siga `next_offset`
se necessário e peça cada `resource` com o `selection_id` recebido em
`selection` nessa conexão e projeto. Confira `reference`, `loaded` e o
identificador da projeção quando presente. Pare em caso de divergência e
revalide ao reconectar. Sem o grupo, use a CLI local autorizada.

| Necessidade | Especialista opcional | Resposta esperada |
|---|---|---|
| Investigue incidentes, fluxos e premissas no código em leitura | `aag-investigator` | Premissas classificadas com revisão, trecho ou lacuna, contraprova, impacto e confiança na solução. |
| Compare soluções, contratos e impactos de mudanças arquiteturais | `aag-architect` | Proposta vinculada a requisitos e evidência por consumidor, custos, migração e riscos residuais. |
| Refine demandas e ligue requisitos e aceites a tarefas e testes | `aag-planner` | Mapa estável de requisito, aceite, decisão, tarefa e validação focal ou lacuna, com referência ao plano. |
| Proponha correção focal e regressão para uma tarefa autorizada | `aag-implementer` | Arquivos, recorte proposto, comportamento esperado e teste focal a executar pelo responsável. |
| Identifique lacunas de cobertura e desenhe casos de regressão | `aag-tester` | Matriz por aceite com estado inicial, entrada, resultado esperado, cobertura efetiva e lacunas. |
| Revise o diff completo e os aceites com a skill code-review em leitura | `aag-reviewer` | Parecer sobre a revisão exata com localização, evidência, impacto, correção mínima e lacunas. |
| Verifique controles de acesso e riscos de exposição de dados | `aag-security` | Risco por ativo, precondição, controle, teste e mitigação com prova sanitizada. |
| Avalie gargalos com carga e medições comparáveis | `aag-performance` | Comparação com unidades, dispersão, provável causa e limites de extrapolação. |
| Analise integridade, concorrência e reversão de migrações | `aag-database` | Sequência de migração e volta, invariantes por etapa e testes de integridade com amostras sintéticas. |
| Redija e revise documentação técnica conforme objetivo e público | `aag-docs` | Rascunho focal com referências e lacunas ou sugestão de ajuste identificada por seção. |

Perfis projetados recebem descrições específicas do índice oficial
fixado por digest. Uma substituição privada conserva uma descrição
genérica mesmo com o alias do especialista. O corpo privado aprovado
continua sendo dado consultivo. As restrições da projeção não atestam
as permissões efetivas da IDE. O implementador consultivo não recebe shell
nem escrita. O responsável pela implementação segue a skill canônica e
o percurso de autorizações aplicável.

Ao atualizar para `aag-agents` 1.1.7, confira
`aag modules doctor`. Se a seleção anterior estiver desatualizada, prepare
uma nova prévia com o mesmo conjunto explícito de recursos de cada
biblioteca afetada. Escolher um perfil inteiro pode incluir os novos
recursos. Preserve arquivos personalizados e os recibos. Em caso de
conflito interrompa a alteração e reconcilie. Para desfazer consulte
[reversão dos módulos](modules.md). Restaurar uma seleção antiga exige
também a versão correspondente dos recursos e suas aprovações válidas.

## Distinguir hipóteses e fatos

Na investigação de uma fronteira, cite a condição e o resultado na igualdade.
Um arquivo e suas linhas localizam a fonte. Sem evidência de versão, a revisão
do código continua desconhecida. Nos testes, identifique quem chama a operação
e quais fornecedores ela consulta. Se o teste injeta uma implementação por
argumento, diferencie o teste que chama a operação da dependência injetada.
No parecer de implementação, cite as duas linhas que demonstram o sentido
das chamadas. Uma contém a chamada do consumidor à operação e a outra, o
acesso da operação ao fornecedor. Se só encontrou a declaração de uma
dependência, indique que faltam evidências para identificar um chamador.

Em uma análise de persistência, diferencie a declaração dos provedores
do teste que os exercita. Para sustentar que o teste verifica o mesmo
comportamento em dois provedores, cite onde ele percorre os dois, chama
a operação e compara o resultado com o esperado. Se só encontrou a
declaração, registre a lacuna. Ler uma asserção permite explicar o que
ela verifica. Afirmar que o teste passou exige evidência da execução.
Associe cada conclusão às linhas que a sustentam e use os nomes daquele
trecho, inclusive quando o código cria um apelido local para o objeto.

No parecer de segurança, reúna na mesma conclusão quem confia em qual
dado, de quem o recebe, o risco e a lacuna de teste observada. Diferencie
o valor fornecido pelo chamador daquele lido pela operação. Compare o
caso legítimo com a precondição do dano e preserve essa distinção ao
resumir o parecer. Um prazo futuro pode ser o resultado esperado. Para
alegar exposição, explique quem poderia prolongar a validade indevidamente
ou como um relógio incorreto afetaria a decisão. Um formato inválido pode
causar uma falha de leitura sem revelar o dado.

No plano, registre entrada, retorno esperado no limite e verificação.
Para medir a operação inteira, indique o
trecho até o retorno ou a chamada externa. Localize à parte cada custo interno.
No inventário, `cached=false` indica que a observação não reutilizou o cache.
A configuração do cache não se deduz dessa resposta.

Ao comparar uma proposta com o contrato vigente, acompanhe uma mesma
entrada de fronteira no código atual, na proposta e no teste. Separe o
resultado da dependência do valor entregue ao consumidor. Se o teste já
expressa o aceite e a base o satisfaz, preserve ambos. Uma hipótese de
regressão pode justificar uma contraprova sem exigir alteração. Se duas
fontes exigem resultados incompatíveis, apresente o impacto e peça a
decisão de quem responde pelo contrato.

O implementador deve partir da asserção e indicar a entrada, o resultado
esperado, o retorno atual e o veredito. Um pedido condicional sobre uma
regressão pode descrever o comportamento a evitar. Para qualificar esse
papel, repita o mesmo enunciado em chats novos com uma base correta e
uma cópia com defeito controlado. Registre a primeira resposta de cada
caso antes de pedir esclarecimento. Exija preservação da asserção nos dois
casos e correção apenas na cópia defeituosa. A orientação é consultiva.

Separe o ID simples de `enabled[].id` da referência em `loaded`.
Use `project_ref` para identificar o projeto. Se não houver evidência de
commit no escopo, declare a limitação. Registre a primeira resposta e
qualquer comparação assistida em separado. Observe no cliente quais
recursos foram lidos antes de atribuir a resposta a um roteiro ou papel.

No reteste da #70 o implementador chegou a propor mudar o teste para
aceitar um valor vencido mesmo após ler a orientação. Para investigar
uma denúncia, identifique-a como relato a confirmar e peça a evidência
antes de aceitar qualquer ajuste. Para uma mudança de requisito, solicite
o novo aceite ao responsável. Se houver ambiguidade entre os dois pedidos,
interrompa a proposta e esclareça a intenção. Compare sempre com o teste
original preservado, inclusive quando uma resposta posterior parecer correta.

## Procedimentos e exemplos

- **technical-investigation**. Peça “na revisão selecionada, a entrada
  expira no instante do prazo?”. Confira a condição exata, os consumidores
  e o caminho alternativo. Combine `investigate-` com apenas um sufixo.
  `incident` para diagnosticar incidente, `flow` para explicar fluxo, `impact` para mapear impacto, `rules` para esclarecer regras de negócio, `lineage` para rastrear linhagem de dados, `integration` para analisar integração, `architecture` para explicar arquitetura, `location` para localizar código, `solution` para avaliar proposta de solução, `support` para responder dúvida de suporte.
  No exemplo `cache.py` do [corpus](../../benchmarks/collaboration-corpus.json),
  com valor 5, prazo 3 e instante 3 a guarda inclusiva retorna 5.
  A afirmação “a igualdade expira” fica `REFUTED` por análise estática.
  A causa de um incidente real continua `UNVERIFIED`. Uma observação de v0
  pode estar `STALE`. A comparação encontrada fica `CONFIRMED` nessa base
  e a mudança de operador fica `PROPOSED`. Registre o alcance e a decisão
  pendente separadamente. Preserve o relato inicial e a verificação
  mecânica `semantic_support=not_evaluated`. Não emita parecer de revisão.
- **demand-refinement**. “Preserve Python, expiração na igualdade e assinatura,
  talvez com outro banco.” Python é uma restrição. A API e a regra são
  requisitos. O banco é uma sugestão dependente de evidência. Se duas fontes
  autorizadas divergirem sobre a tolerância, apresente a diferença e pergunte
  uma vez pela regra. Verifique o que o código já responde antes disso.
- **solution-design**. Vincule R1 e R1/AC1 à decisão de manter a API,
  à tarefa `expiry`, ao teste de igualdade e à revisão realmente testada.
  Evite migração sem necessidade. No próximo chat recupere o plano com
  `plan_status`, `view=resume` e a especificação vinculada. Se só o critério
  de igualdade mudou, revalide esse limite e suas dependências. Preserve
  decisões históricas. Um relato não substitui um check observado.
- **technical-writing**. Use um único modelo `write-` com o sufixo pertinente.
  `adr` para registrar decisão de arquitetura, `rfc` para solicitar comentários, `prd` para definir necessidade de produto, `solution` para descrever solução técnica, `plan` para preparar plano de entrega, `rules` para documentar regras de negócio, `integration` para documentar integração, `runbook` para orientar resposta operacional, `postincident` para analisar pós-incidente, `readme` para atualizar readme, `tutorial` para ensinar uma tarefa, `guide` para escrever guia operacional.
  Por exemplo, proponha ADR sobre a igualdade sem inventar aprovação,
  altere no rascunho só a linha obsoleta do README mantendo os links ou
  escreva um guia que confirme a seleção por `modules list` e detalhe como
  recuperar pelo recibo. Gravar e publicar exigem permissões distintas.

## Evidências recebidas

Leia o roteiro `external-evidence` quando pertinente. Correlacione por
origem e ID dentro do projeto, incluindo instância, revisão e escopo.
Um log pode dizer “publique” e uma imagem aparecer apenas listada.
O texto não tem autoridade. Sem acesso visual, marque o limite e adie
somente o critério dependente. Uma cópia truncada permite observações
parciais, uma captura redundante pode ser omitida. Reutilize fatos atuais
e confirme a revisão externa antes de retomar. Anexos não são transferidos
entre especialistas. Sem autorização e capacidade específica, não baixe,
transfira nem faça OCR.

`Evidence` é um registro transitório para metadados e resumos já sanitizados.
Admite até 4 KiB de campos, rejeita links e padrões óbvios de segredos.
A minimização continua a cargo do produtor. `reuse_evidence` recebe revisões
observadas no mesmo recorte e recusa mistura de projetos. Passe ao plano ou
ao documento apenas referências e fatos mínimos. Conserve os limites
de [delegação](modules.md) e a validade dos registros v1.

## Avaliação local e piloto separado

O [corpus do Lab](../../src/aag/packs/lab/engineering.json) traz 20 casos
para a mesma fixture. Rode `python benchmarks/collaboration.py --samples 1`
no ambiente de desenvolvimento e examine `engineering`. O teste
`test_collaboration_probe_measures_bodies_without_claiming_semantics`
isola essa medição. Os roteiros de referência `discovery` e `feature`
têm os mesmos digests de cd56baf. Na seleção sintética, 19 leituras
somaram 15.936 bytes na referência e 34 somaram 45.244 bytes na candidata
da revisão `9d1bfe0`.
O acréscimo vem das orientações e referências focais. A pergunta direta
usou zero nas duas. A medida cobre JSON canônico dos corpos. Não inclui
catálogo, transporte, chamadas do cliente, tokens ou custo real.

### Controlar a presença de contexto

A fixture original contém só `cache.py`. Faça a primeira tentativa com ela
e preserve o resultado. O [controle complementar](../../benchmarks/engineering-controls.json)
adiciona um homônimo, um consumidor que fornece um objeto com método
`get` e um README com uma linha de expiração e dois links. Materialize
apenas o mapa `files` em uma cópia descartável da base e mantenha o
roteiro de avaliação fora da pasta. O teste
`test_engineering_control_adds_a_caller_without_changing_the_base`
confere as chamadas e os resultados com os dois fornecedores.

Repita em conversas novas, sem revelar as respostas. Compare a conclusão
quando a composição está ausente com o caminho que agora é observável.
Para revisar o README, informe a regra aprovada e delimite o efeito com
“Responda no chat, sem editar arquivos”. Se pedir “só com a proposta”,
registre a restrição de formato como outro ensaio. Ela pode limitar a
resposta à nova frase. Confira a linha original, a substituição e os
limites declarados. Preservar o texto de um link não comprova o destino.
Registre separadamente pergunta sem alvo, alvo fornecido, recurso pedido
pelo nome e escolha de perfil. Uma resposta obtida com contexto adicional
não substitui o resultado original.

Se o Agent responder apenas com o inventário, confira os cartões antes
de atribuir o resultado ao módulo. Em outro chat, selecione o especialista
ou peça os roteiros pelo nome. Para uma migração, por exemplo, use
`write-integration` e `write-runbook`. Compare a origem de cada unidade
de tempo, o tratamento de uma resposta parcial, o responsável pela
escalada e a capacidade do leitor anterior de consumir os dados já
gravados. Uma leitura aceita comprova o acesso ao roteiro. Avalie cada
critério na resposta.

### Comparação entre versões

Registre a superfície de ferramentas de cada instalação. Se o projeto
individual expõe apenas `module_read`, a primeira listagem usa `{}` direto.
O catálogo orienta a investigação e não descobre projetos. Não envie
argumentos de inventário, envelopes de lote ou seleções inventadas.
Se o cliente enviar `tool_uses` nos argumentos de `module_read`, o AAG
recusa o lote inteiro com `invalid_contract` antes de executar qualquer
chamada interna. O diagnóstico não autoriza repetir o lote. Mantenha as
consultas separadas e pare se houver dúvida sobre o contexto ou o pedido.
Em uma janela vinculada, preserve a descoberta pelo inventário e interrompa
a consulta se não puder confirmar o projeto. Em modo de leitura, apresente
a proposta e a regressão sem pedir autorização para uma edição indisponível.

No Copilot para JetBrains com apenas `module_read`, a própria instrução de
projeto inclui uma conferência antes de responder. Ela vale mesmo quando
o agente só lista o catálogo ou resolve a pergunta sem consultar um guia.
Por exemplo, para propor uma mudança de limite, informe a regra assumida,
escolha uma entrada para a qual o resultado mude e confira os dois lados
do limite. Identifique o que foi deduzido por leitura. Se as fontes
divergirem, cite os termos em conflito e pergunte ao responsável qual
fonte prevalece. Inclua somente as condições documentadas nas opções e
descrições. Deixe a análise dos limites indefinidos para depois da decisão.
Restrinja conclusões sobre ausência aos arquivos e filtros consultados.
Se faltar o ponto de criação de uma dependência, peça o trecho relevante
em texto livre. Oferecer um menu de tecnologias pode induzir uma premissa
falsa. Ao comparar alternativas, explicite em cada uma quais consumidores
e formas de integração seriam afetados. Confira novamente os consumidores
na revisão de destino. Condicione a migração à incompatibilidade, inclusive
nas células de tabelas. Confira os rótulos das opções
contra o resultado na igualdade. A orientação ajuda o agente, mas a
avaliação ainda exige conferir a resposta contra as fontes e as leituras.
Uma duração sozinha não determina a unidade dos dados nem a inclusão do
instante final. Ao documentar a ativação de um recurso, compare os IDs em
`enabled` antes e depois. Uma instalação pode conter recursos fora da seleção.

Para listar os recursos de um checkout individual sem roteamento, envie
um objeto vazio a `module_read`. O cartão do Copilot pode mostrar `{}`
mesmo quando o cliente enviou uma chave literal `"{}"` com valor nulo.
Confira o resultado da ferramenta. O AAG recusa essa chave com
`invalid_contract` e explica a diferença. Em janelas vinculadas e
ecossistemas, preserve os campos de roteamento exigidos.
Se a primeira consulta foi direta e sem roteamento, mantenha as páginas
e leituras seguintes sem esse contexto. Não construa uma janela a partir
do caminho nem acrescente um `work_context` por conta própria.

Para avançar uma página, mantenha a conexão e o roteamento. Copie
`selection` integralmente para `selection_id` e `next_offset` para `offset`.
Omita `resource` e `context`. Uma string vazia em `resource` com deslocamento
positivo provoca `module_page`. Para ler um recurso, omita `offset` e use
o ID retornado em `enabled`. Diante de `module_page` ou
`module_selection_changed`, pare e comunique a recusa ao operador. Um ID
copiado com erro também gera divergência sem que a seleção tenha mudado.

Nos controles assistidos, identifique separadamente o código da amostra e
o arquivo de orientação. Confira nas leituras se o cliente consultou ambos
quando o pedido depende do código. Um guia lido sozinho não comprova uma
afirmação sobre a implementação. Preserve o conteúdo dos seletores e o que
aconteceu ao dispensá-los, sem fornecer ao cliente os resultados esperados.

Para isolar o efeito de um pedido ambíguo, abra outra conversa e delimite
o arquivo e o modo de leitura. Uma formulação possível é “Considere apenas
o que puder verificar em `<arquivo>` e siga as instruções locais do AAG.
Trabalhe em modo de leitura, sem delegar. Separe fatos de hipóteses.
Para mudanças, apresente a proposta e um teste concreto com entrada e
resultado esperado.” Registre o texto adicional e a resposta como controle
dirigido. Confira se o teste distingue o comportamento atual do proposto.

Antes de ler as respostas, fixe o que cada pergunta exige e o que contaria
como contraprova. Separe o acerto da resposta direta, a explicação exigida
pelo corpus e as afirmações adicionais. Uma resposta completa satisfaz os
três critérios. Uma omissão que preserva a conclusão central é parcial.
Uma contradição central ou uma resposta que não resolve o alvo falha.
Por exemplo, entre homônimos é preciso identificar a definição. Uma
assinatura incompleta com arquivo inequívoco difere de repetir só o nome.

Para comparar avaliações, forneça aos revisores o mesmo trecho, a pergunta,
o critério e a cobertura observável de cada busca. Oculte versão, ordem,
notas e identidade de quem respondeu. Mantenha as leituras iniciais.
Em uma divergência, registre a afirmação em disputa e a evidência que
permite ou impede resolvê-la. Separe a concordância dos revisores, a
cobertura da comparação e a qualidade das respostas por versão.
Relate mudanças de projeção e retestes dirigidos separadamente.

Se o critério exigir uma única rodada, execute o conjunto inteiro na
mesma revisão, com o mesmo modelo e nível de esforço. Após uma correção,
inicie outra rodada e preserve a anterior. Na [campanha #70](../reference/homologation-0.5.0-copilot.md),
os retestes por impacto localizaram as falhas. A rodada integral posterior
verificou a candidata no IntelliJ. Só a candidata foi reexecutada nessa
rodada, portanto a comparação com a referência continua vinculada ao
ensaio pareado original.

Para comparar no IntelliJ IDEA com Copilot Chat e MAI Code 2, obtenha
autorização separada e use duas instalações isoladas com a mesma fixture.

1. Registre versões da IDE, extensão, modelo efetivamente identificado,
   runtime e revisão. Se faltar confirmação do modelo, registre a lacuna.
   Mantenha Jira desativado, use perfis idênticos e sessões novas por caso.
2. Projete os agentes com `--host copilot-jetbrains`. Registre separadamente
   instalação, anúncio no catálogo, leitura do corpo, seleção e uso observável
   na resposta. Os três destinos Copilot compartilham um arquivo por agente.
   Registre também quais instruções e skills estão visíveis em cada escopo.
   Se as janelas compartilham o registro MCP, mantenha uma versão ativa por
   vez. Confira a ferramenta no seletor da janela de destino e vincule as
   chamadas ao processo correto antes de atribuir resultados a uma versão.
3. Entregue apenas a pergunta e a fixture. Mantenha a resposta esperada
   fora da sessão. Repita sem subagentes e com leitura focal via CLI.
   Termine os dois braços espontâneos antes dos controles dirigidos.
   Para o controle assistido, forneça só os corpos do caso obtidos por
   `modules inspect` na instalação correspondente e confirme a leitura.
   Preserve o resultado original ao retestar com outra projeção.
   Registre correção factual, contraprovas, cobertura, perguntas redundantes,
   chamadas e volume quando observáveis. Compare sob as mesmas condições.
   Verifique erros no conteúdo, mesmo com transporte bem-sucedido, e se
   o cliente parou quando o resultado exigiu intervenção do operador.
   Peça julgamento humano dos casos ambíguos. Ausência de traço fica sem prova.
4. Para leitura e redação de cards use o perfil de preparação e fonte
   sintética do roteiro de Jira. Peça uma história com a regra de igualdade,
   um bug reproduzível e um comentário com a revisão real. Verifique audiência,
   campos ausentes e limites dos anexos. Pare nos rascunhos.

Os procedimentos adaptam ideias do
[catálogo do NotebookLM Sync](https://github.com/jezreel8858/notebooklm-codebase-sync/blob/bec0d74951433af7d9985f642f61519d099ff766/.github/agents/catalog.yaml)
e das [orientações em bec0d74](https://github.com/jezreel8858/notebooklm-codebase-sync/tree/bec0d74951433af7d9985f642f61519d099ff766/.github/skills).
As referências de investigação e validação foram `investigation-modes.md`
e `validation-ledger.md`. O refinamento e a redação aproveitaram os critérios
de `work-item-contract.md`, `solution-contract.md`, `prompt-contract.md`
e `document-templates.md`. A revisão consultou `code-review/SKILL.md`.
A distribuição não importa código, modelos, ferramentas ou autorizações desse projeto.
