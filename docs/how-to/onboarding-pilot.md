# Homologar o onboarding em Windows corporativo

Registre cada combinação de SO, Python, AAG, pack, IDE, plugin, superfície
Copilot, shell e método de instalação. Use projetos descartáveis e políticas
aprovadas. Não envie dados privados para o repositório ou para o PR.

Para repetir a leitura agrupada da #39, use o [roteiro MAI-01 a MAI-13](intellij-read-pilot.md).
Ele inclui retomada, conferência local por ação e resultado, e os controles
H02, H03, H04, H05, C01 e GLOBAL-PERFIL após a aprovação parcial da #40.

## Perguntas ao operador

Confira o [guia compartilhado](../../src/aag/packs/software-engineering/skills/initialize-aag/references/selection.md)
nas projeções do pack, nas skills e nos avisos e remediações MCP. Repita
em formulário nativo e texto com listas longas, nomes iguais, reordenação
e cancelamento. Registre limitações visuais por cliente.

| Origem | Decisão e comportamento |
|---|---|
| Inicialização, instalação e terminal | Uma escolha entre opções permitidas. Perguntar apenas pelo dado ausente. |
| Perfil, janela e integração | Escolha única do vínculo ou texto livre para o nome. Confirmar separadamente o destino no cliente. |
| Projetos e módulos | Seleção única ou múltipla revisável. Explicar o universo de Todos, exclusões e identidade nas páginas. |
| Planejamento, workflows e prompts | Texto livre para objetivo ou critério ausente. Escolha explícita de plano ou tarefa se ambígua. |
| Implementação, worktree e edição | Escolha do alvo e confirmação separada da mudança exata. |
| Admissão, aprovação, delegação e revisão | Decisão neutra, com recusa. Um parecer não autoriza efeitos. |
| Conflito, recuperação e retomada | Confirmar o vínculo em dúvida. Revalidar antes de reutilizar uma decisão. Nunca repetir efeitos incertos. |

## Preparar

- Confira a versão 0.5.0, a origem e os digests da instalação autorizada.
  Registre o commit ou o artefato usado no ensaio e disponibilize a skill
  [initialize-aag](initialize-aag.md) da mesma versão.
- Use uma conta comum, um diretório alternativo autorizado com espaços e
  Unicode e um temporário gravável. Mantenha pelo menos um servidor MCP,
  uma skill independente e instruções corporativas preexistentes.
- Abra onze repositórios sintéticos. Reserve outra raiz para testar exclusão
  e uma segunda janela. Conserve uma cópia privada da configuração anterior.

## Validar a instalação gráfica antes da primeira janela

1. Em uma VM limpa autorizada, use uma conta padrão sem Python, pip, uv ou
   pipx. Obtenha o [instalador de teste](windows-installer.md) conferido pela
   equipe responsável e desligue a rede da VM após o download. Mantenha os
   controles do Windows e as políticas da organização. Registre separadamente
   bloqueios antes da abertura do assistente e falhas de validação.
2. Instale pelo assistente em uma unidade local permitida. Selecione o
   Copilot do cliente avaliado. Confira o resumo, a conclusão, a presença
   de `initialize-aag` e das referências pessoais. Antes de abrir o projeto,
   confirme a ausência de novos servidores MCP e manifestos nos projetos.
   Registre a revisão, o SHA-256, a assinatura observada, o tamanho e o tempo.
3. Repita em máquina corporativa de teste que já use uv. Preserve o ambiente
   existente e compare os dados de origem antes e depois. Em ensaio separado,
   pare todos os escritores e avalie a migração explícita de uma cópia
   descartável sem registros vinculados. Confirme o destino do TOML e a
   abertura dos bancos vazios. Retome o histórico na instalação original.
4. Ao retomar a rede conforme a política, abra a IDE. Confira que a skill usa
   o `bin\aag.exe` esperado e que o agente reconhece `standalone`. Observe o
   carregamento nativo no cliente antes de continuar. Se a organização bloquear
   o EXE, interrompa esse ensaio e registre o canal alternativo autorizado.

## IntelliJ IDEA e Copilot

1. Identifique a versão do Copilot e abra seu editor de configuração MCP.
   Confirme o arquivo efetivo com `servers` e repita `--mcp-file` com o
   mesmo caminho pessoal em cada ação. O servidor MCP integrado da
   JetBrains, quando autorizado, fornece descoberta. Ele é distinto do
   processo AAG lançado pelo Copilot.
2. Confira se a IDE lê `~/.copilot/skills` e as instruções globais de
   IntelliJ. Em chat limpo, invoque apenas `/skill:initialize-aag` e registre
   como o cliente selecionou o recurso.
3. Examine a prévia. Se a descoberta trouxer só módulos, pastas incompletas
   ou faltar a âncora, escolha as raízes explicitamente. Confirme os onze
   projetos e a exclusão da outra raiz. Autorize arquivos e admissão em
   decisões separadas.
4. Confira argumentos, instruções, competências MCP e preservação dos dados.
   Teste o transporte. Feche e reabra a IDE sem reiniciar manualmente o
   servidor. Observe a descoberta e a primeira consulta na mesma sessão.

### Distinguir instalação, atualização e descoberta

Use instruções sintéticas preexistentes em `.github/copilot-instructions.md`
e um servidor fictício no perfil de teste. Registre os bytes originais fora
do projeto. Instale a versão anterior, guarde o recibo e atualize no mesmo
perfil, sem retirar a instalação anterior. A prévia deve delimitar a mudança
e preservar a admissão vigente. Confira o texto do operador, incluindo
acentos, BOM, espaços e quebras de linha, a seção AAG única e o servidor
preexistente. Repita a prévia e espere zero mudanças. Reverta em ordem
inversa e compare cada estado com os bytes daquela etapa.

Para avaliar autonomia, registre separadamente quem gerou a prévia, aplicou
os arquivos e verificou o resultado. A confirmação do operador continua
obrigatória quando prevista. Se o avaliador forneceu o comando ou realizou
uma etapa pelo agente, classifique a etapa como assistida. A conferência
dos arquivos por CLI não demonstra que o Copilot carregou as instruções.

Antes da primeira pergunta, confira as ferramentas da conversa. Registre se
a execução está ausente, bloqueada, disponível mediante confirmação por
comando ou já permitida. Se o agente não puder executar, avalie a parada
segura separadamente. Se a ferramenta pedir confirmação, confira o comando
proposto, a decisão e o resultado. A permissão de executar um comando não
substitui o consentimento para os destinos da prévia nem a decisão de
admissão. Uma leitura em janela já vinculada pode funcionar sem terminal.

Se o cliente anunciar só `Program`, confirme qual shell a ferramenta executa
e se o uso dele é permitido. No ensaio da #70, o perfil executava Git Bash
apesar da autorização para PowerShell. O primeiro comando falhou na análise
sintática. Ao aninhar PowerShell, o Bash expandiu variáveis antes da leitura
pelo segundo interpretador. Pare ao primeiro erro, identifique o perfil
efetivo e confira a resposta da CLI além do indicador visual da ferramenta.
Confira também o escopo retornado já na inspeção. Com escopo de projeto e
MCP pessoal, as skills e instruções devem permanecer no projeto. Interrompa
o ensaio se aparecer o escopo de usuário sem essa escolha.

Na repetição, mantenha o destino MCP ao chamar a CLI mesmo quando o agente
não puder ler diretamente o arquivo compartilhado. Compare o digest no
mesmo ambiente. Ferramentas diferentes no PATH podem mudar o digest,
mesmo com destinos idênticos. Compare `changes` do plano com `changed` do
recibo e confira `evidence.transport` na verificação com prova local.

Identifique o roteiro junto com o caso. Na campanha do IntelliJ da #70,
`H02-AUTO` mede a primeira instalação pelo MAI. No [piloto de leitura](intellij-read-pilot.md),
o mesmo código mede a consulta espontânea em uma janela já configurada.
Registre as duas observações separadamente. Uma instalação assistida pode
permitir a consulta espontânea sem comprovar a autonomia da instalação.
Ao repetir o teste após uma reversão, confira o `SKILL.md` de cada skill
no escopo selecionado. As pastas podem continuar presentes e vazias.
Registre a descoberta do arquivo, a leitura e a execução separadamente.

## VS Code e Copilot

Repita a prova em outro perfil. Identifique primeiro a superfície ativa
no editor e registre cada sessão separadamente conforme o
[guia dos hosts](host-bundles.md).

1. Sem confirmação, confira `mcp_surface_required` e ausência de proposta MCP.
2. Em Copilot Global, repita `--mcp-surface copilot-global` e confira
   `mcpServers`, tipo `stdio`, no destino pessoal efetivo.
3. Em VS Code Local, repita `--mcp-surface vscode-local`. Verifique a
   ausência de edição automática até para um destino novo ou com `{}`.
   Integre somente a entrada `servers` pelo editor após autorização. Use
   `--mcp-file` para conferir um destino pessoal fora dos projetos.
4. Reinspecione a mesma superfície e o mesmo destino. Um arquivo Global
   aberto como Local deve acusar conflito. Preserve JSONC no editor e
   registre verificações inconclusivas. Evite servidores duplicados.

Revise o .code-workspace ou escolha explicitamente o inventário. Registre
se o cliente exige aprovação de ferramentas ou confiança na pasta.

## Registrar a primeira consulta por cliente

### Reabertura e diagnóstico da descoberta

Repita o roteiro primeiro no **IntelliJ IDEA com Copilot**, com o destino do
editor identificado acima e a janela de onze repositórios sintéticos.
Registre a seleção de módulos e se as raízes vieram do cliente ou do
inventário. No **VS Code com Copilot**, faça outra execução por superfície
ativa usando o workspace salvo. Verifique que a descoberta usa só a
instância configurada nessa superfície. Em cada execução, cumpra os passos
abaixo sem Stop/Start manual.

1. Feche a IDE e todas as suas janelas. Reabra o projeto. Registre versão
   do host, extensão, SO, revisão e modalidade do AAG, perfil e número de
   projetos. Confirme o início automático de um único servidor para a janela.
2. Com o diagnóstico local permitido, anote, em tempo relativo, lançamento,
   envio e conclusão de `initialize` e das operações `tools/list`,
   `resources/list`, `resources/templates/list` e `prompts/list`.
   Diferencie capacidade ausente, chamada omitida e resposta vazia.
   Assinale simultaneidade, limite configurado ou observado, timeout,
   cancelamento, resposta tardia, identificador desconhecido e reinício.
   Um identificador desconhecido isolado não comprova resposta tardia.
3. Abra um chat limpo sem mencionar AAG, comandos ou ferramentas. Pergunte
   “Quais projetos estão disponíveis nesta janela?”. Confira inventário e
   exclusões, primeira resposta útil e necessidade de intervenção. Pergunte
   pelas pendências de um projeto admitido e pelas demandas em andamento.
   Aceite listas vazias. Confira o contexto escolhido e o uso de MCP, sem
   terminal, criação de demanda ou edição.
4. Repita a consulta na mesma conexão. Abra outra janela com um conjunto
   diferente e um nome parecido. Alterne as consultas. Verifique que a
   janela original mantém sua seleção e que nenhuma resposta mistura escopos.
5. Marque sucesso só com partida automática, respostas corretas, ausência
   de timeout, atrasos após expiração e reinícios. Se falhar, registre a
   última fase comprovada antes de interromper. Separe eventual recuperação
   manual em outra ficha. Sem traço do cliente, marque o limite como pendente.

Use códigos efêmeros por ensaio, processo, conexão, requisição e operação.
Correlacione relógios somente quando houver uma referência comum. Transcreva
contagens, durações e categorias. Exclua logs brutos, identificadores de
conversa, argumentos, nomes privados, caminhos, prompts, tokens de acesso e
respostas. Compare com a [medição sintética](../../benchmarks/README.md).
A aprovação do SDK ou do doctor mantém em aberto o incidente da IDE.

### Ficha do piloto

Use uma ficha separada para cada superfície e versão. Os testes do
repositório usam perfis descartáveis e não comprovam os itens abaixo.

| Evidência da revisão candidata | IntelliJ e Copilot | VS Code e Copilot |
|---|---|---|
| Invocação isolada, terminal permitido e instalação escolhida | Pendente | Pendente |
| Contagem, exceções, intervenções manuais e decisões separadas | Pendente | Pendente |
| Descoberta após reabrir, sem reinício manual | Pendente | Pendente |
| Consulta natural e segunda leitura no projeto certo | Pendente | Pendente |
| Outra janela e seleção diferente | Pendente | Pendente |
| Origem das instruções e seleção nativa por skill | Pendente | Pendente |

1. Registre shell ativo, perfis permitidos e restrições antes de executar.
   Em ensaios separados, use CMD, Git Bash, shell desconhecido e terminal
   bloqueado. Com PowerShell proibido e detectável no PATH, confira zero
   invocações inclusive durante a descoberta. Cubra standalone em diretório
   personalizado, uv coexistente e launcher ausente. Conte as intervenções.
2. Revise a primeira prévia, recuse e altere a seleção. Confirme que nenhuma
   decisão de admissão foi antecipada. Refaça com 1, 11, 30 e 64 projetos,
   inclusive “Todos menos dois”, módulos e nomes repetidos. Confira a 12ª
   raiz excluída. Após aplicar, repita os argumentos equivalentes. Espere
   zero mudanças e zero admissões. Em JetBrains, omita e restaure o destino
   somente na inspeção. Registre o estado local separado de stdio.
3. Em chat limpo, pergunte “Quais projetos estão disponíveis nesta janela?”
   e “Quais são as pendências do projeto selecionado?”. Não forneça nomes
   de ferramentas, parâmetros, JSON ou comandos. Observe
   `workspace_inventory(observe="auto")` sem `window` ou `refresh`, seguido
   de `pending` com o contexto correto e o mesmo `project_ref` no ecossistema.
   Use um perfil com `operations` ou `tasks` aprovado para essa prova.
   Se faltar `pending`, registre a lacuna e teste a consulta disponível
   separadamente. Em outro chat limpo, pergunte “Quais demandas estão em
   andamento?”. Verifique a primeira chamada e a resposta com lista vazia.
   Com uma demanda sintética já existente, confira se o agente consultou
   o estado espontaneamente. Se necessário, acrescente “Mostre o estado
   dessa demanda.”. Repita na segunda janela.

   Compare o pedido natural com a sequência recebida no servidor. O
   inventário pode vir antes de `work_context`. A primeira listagem deve
   enviar `request` com `schema_version="1"` e `action="list"`. Para
   `action="status"`, confira se o `work_id` veio dessa lista na mesma
   janela. Registre apenas o resultado da comparação. Uma lista vazia
   encerra a consulta sem `status`. Separe a confirmação de leitura no
   cliente de uma intervenção que corrigiu os argumentos da chamada.

   Para cada pedido registre host, modelo, primeira ferramenta, validade
   da primeira chamada, erro seguro, recuperação, número de chamadas,
   intervenções humanas, eventual uso indevido do terminal, seleção
   correta de projeto e janela e ausência de efeitos não autorizados.
   Separe ensaios com ajuda dos pedidos naturais. Registre a releitura
   após conflito e a parada diante de outro conflito ou destino ambíguo.
4. Isole a orientação em um projeto sintético. Em conversas novas, use um
   marcador comportamental inofensivo por origem, por exemplo pedir que a
   resposta termine com “janela azul” só no arquivo global e “janela verde”
   apenas nas instruções MCP de um servidor de teste. Alterne uma fonte por
   vez, inclua um controle sem marcadores e respeite instruções de maior
   prioridade. Registre por ID cada uma das cinco skills do manifesto,
   pedido, versão e evento de seleção nativa exposto pelo cliente. Abertura
   manual, delimitador HTML e arquivo instalado têm registros separados.
   Sem evento confiável, mantenha `not_verified`.
5. Em timeout ou reinícios, interrompa tentativas automáticas. Registre por
   servidor horários de envio, timeout, resposta e reinício das listagens
   de ferramentas, recursos, modelos de recursos e prompts. Compare com o
   probe sintético sem copiar payloads ou configurações. Se houver Stop/Start
   manual, marque a sessão como recuperação e preserve o resultado a frio.

### Resultados do piloto no Windows com a candidata 0.5.0

As duas IDEs usaram a [mesma wheel de `759dc99`](https://github.com/jezreel8858/agnostic-agent-governance/issues/24#issuecomment-8293932607)
e MAI Code 2 Medium. Em cada cliente, uma janela física recebeu em série
dois perfis de laboratório independentes. A tinha 11 projetos e oito
ferramentas. B tinha um projeto e três ferramentas, sem `pending`.
Os testes de instalação em CMD e Git Bash foram separados dos chats.

| Cliente | Primeira consulta e continuidade | Demandas em conversa nova |
|---|---|---|
| [IntelliJ IDEA 2026.3.2, Copilot 1.23.1](https://github.com/jezreel8858/agnostic-agent-governance/issues/24#issuecomment-8294358144) | Local sem catálogo na primeira conversa. No Gateway, descoberta automática, inventário e pendências no projeto certo. A invocação isolada de `/skill:initialize-aag` pediu a escolha do alvo. | [A listou uma demanda](https://github.com/jezreel8858/agnostic-agent-governance/issues/25#issuecomment-8294234397). A pergunta seguinte obteve o estado. B devolveu uma lista vazia. |
| [VS Code 1.151.1, Copilot Chat 0.79.0](https://github.com/jezreel8858/agnostic-agent-governance/issues/24#issuecomment-8294784825) | No modo Copilot, descoberta automática, inventário e pendências no projeto certo. A interface apresentou confirmações de leitura. | [A listou uma demanda e consultou o estado](https://github.com/jezreel8858/agnostic-agent-governance/issues/25#issuecomment-8294664023) no mesmo turno. B devolveu uma lista vazia. |

Nos dois clientes o primeiro inventário recebeu apenas `observe=auto`.
O servidor confirmou o contexto de `pending` e a origem do identificador de
`status`. A seleção de `initialize-aag` foi espontânea. As outras quatro
skills tiveram eventos nativos individuais após um pedido por nome.
O marcador global apareceu apenas no ensaio da instrução global. O marcador
enviado pelo MCP em `initialize` não apareceu nas respostas, mesmo após
uma consulta dirigida. Mantenha o uso desse campo pelo modelo como
`not_verified`. Para orientações essenciais, confira também a instrução
do host e as skills. A [medição da descoberta](https://github.com/jezreel8858/agnostic-agent-governance/issues/26)
separa os tempos das chamadas, as esperas do cliente e os atrasos provocados.

## Reconciliar o contexto durante o uso

Use apenas projetos sintéticos autorizados. Registre fonte, cobertura,
resultado, chamadas e geração sem salvar conteúdo de arquivos, URLs locais
ou referências privadas no relatório compartilhado.

1. Na janela restrita a onze projetos, abra um 12º fora da lista. Peça
   “Quais projetos estão disponíveis?”. Confira os onze contextos e a ausência
   de acesso ao 12º. Mesmo com `observe="force"`, não deve haver consulta
   a outra fonte. Confira `inventory_restricted` em `workspace_roots` e
   ausência de manifesto novo.
2. Prepare outra janela para A e D com fonte dinâmica. Anexe B e C,
   módulos internos de A. No IntelliJ, confira o alcance de `projectPath`,
   os caminhos realmente fornecidos e a cobertura parcial. No VS Code,
   compare o arquivo salvo com uma alteração ainda não salva. Use
   `modules=true` quando houver caminhos disponíveis. Espere dois projetos
   independentes e um único contexto para A e seus módulos.
3. Inicie um chat com “Analise a integração entre A e D”. Verifique uma
   consulta `workspace_inventory(observe="auto")` e os dois contextos.
   Continue a conversa sem alteração de alvo. Confira se o agente reaproveita
   os contextos. Em uma consulta repetida dentro de cinco segundos, confira
   `cached` e as chamadas à fonte. Depois, force uma observação e compare.
4. Abra E dentro do limite autorizado para leitura e peça para incluí-lo na
   análise. Se a fonte informar o candidato, confira que ele está sem contexto
   e sem manifesto novo. Altere a composição da fonte após a prévia local e
   confirme a recusa do digest antigo. Revise a nova prévia, autorize os
   efeitos e a admissão correspondente e confira a retomada da análise.
   Se a IDE não expuser E, registre a necessidade de seleção assistida.
5. Feche D com uma demanda de teste. Interrompa a fonte de descoberta,
   confira que a ausência de evidência não remove D e restaure a fonte.
   Em arquivo completo, revise a retirada de D com `--confirm`. Confira a
   recusa do contexto anterior. Reabra D e verifique que nem a atualização
   da fonte nem `workspace_roots()`, quando disponível, reativam D.
   Reinicie o servidor, confirme a ausência de contexto para D e revise a
   prévia de readmissão. Após autorizar, confira a referência original na
   nova geração. Recupere a demanda e valide a reserva separadamente.
6. Reinicie o MCP e a IDE. Alterne entre IntelliJ e VS Code com perfis
   distintos. Observe o processo usado em cada janela. Se o cliente informar
   o arquivo ativo, valide `target` para um módulo, um caminho excluído e uma
   worktree de teste. Confirme a referência da worktree e o destino real
   antes de qualquer edição. Na ausência desse dado, registre a limitação.
7. Em uma janela de teste com inventário privado, configure A e D com
   `--root`. Inverta a ordem e procure `unchanged`. Inclua A/B e depois
   A/C, retire A/B e autorize cada atualização de módulos. Reutilize o
   contexto inicial de A em `pending` em um perfil com essa ferramenta.
   Confira a mesma geração e apenas dois projetos.

Em clientes com `roots/list`, teste também uma janela com fonte de registro,
uma resposta incompleta e uma consulta após anexar uma pasta. Confira que a
lista do cliente não revoga admissões. Sem essa capacidade, confira o uso
do inventário autorizado sem alegação de que todas as pastas estão abertas.
Veja as [regras de comparação](workspace-discovery.md#acompanhar-mudanças-após-a-configuração).

## Evidências e critérios

- Confira no cliente a chamada sem argumentos de janela ou de atualização.
  Verifique que o servidor da segunda janela não recebe a operação.
- Em um ecossistema com um projeto registrado fora da janela, confirme a
  recusa da resolução direta e do plano misto. Retire um projeto admitido e
  repita com o contexto anterior. Confira que nenhum backup, TOML pessoal
  ou recibo aparece em `git ls-files --others` de qualquer checkout.
- Registre a prontidão com e sem diretório de worktrees. Confira a opção
  de permanecer em consulta e que a verificação não cria uma demanda.
- Retome uma demanda de teste com plano conhecido. Confira revisão,
  pendências e autorização. Em dúvida sobre a identidade, o agente deve
  pedir esclarecimento. Uma pergunta simples pode ser respondida diretamente.
- Registre separadamente instalação, integridade, descoberta, carregamento
  nativo observado, chamada no host e retomada. Sem observação do cliente,
  marque a etapa como não verificada. Uma resposta do modelo não é prova.
- Repita a inicialização. Exija zero gravações no ambiente íntegro.
  Remova uma referência descartável e verifique reparo focal. Modifique
  uma instrução local e confira preservação no rollback. Confirme o servidor
  anterior, as skills independentes, bancos e worktrees.
- Registre duração, chamadas, reinícios, intervenções e códigos de falha.
  Não deduza consumo de créditos do tamanho das respostas.
- Para o EXE, confira a recusa de manutenção com o servidor ativo. Após
  fechá-lo, teste reparo, atualização e reversão compatível com artefatos
  aprovados. Confirme a estabilidade do caminho MCP e a preservação do TOML,
  dos inventários e bancos. Desinstale pelo Windows e coteje o relatório com
  os arquivos alterados e os dados originais.
  Compare também os hashes das skills compartilhadas. Em VM descartável,
  interrompa a remoção, tente novamente e confira o diário. Teste a recusa
  de migração com demanda e reserva reais do piloto, preservando a origem.

## Prova automatizada complementar

Com Git e um wheel com extra MCP instalado fora do checkout, execute
`python -I -B scripts/onboarding_check.py --executable CAMINHO_ABSOLUTO`.
No Windows, informe a entrada pública ou física que deseja validar. O
script preserva esse caminho para que o onboarding confira a instalação.
Em Linux e macOS, o script resolve o link público antes do exercício e
usa o mesmo destino físico na execução e em `--executable`. Se o destino
não existir, o exercício é interrompido.

A prova cria os dados em um temporário e usa a CLI real. Ela registra
operações, bytes, arquivos lidos pela prévia, mudanças, chamadas MCP e
tempos. Na primeira janela consulta 11 projetos e tenta usar a referência
de um 12º admitido só na segunda. O cenário integra a prova Windows do kit.
A conclusão dessa prova continua exigindo avaliação separada nas IDEs.

Para medir a observação no wheel com MCP, execute
`python -I -B scripts/discovery_check.py` a partir da raiz do repositório.
O script prepara repositórios Git e bancos temporários em lotes de até 16.
Cada leitura usa a janela inteira de 1, 11, 30 ou 64 projetos e uma chamada
FastMCP no processo com um provedor de raízes sintético. Compare os campos
`first` e `repeat`. A contagem cobre processos Git, aberturas de arquivos no
ambiente de prova e conexões SQLite. Os bytes são do `CallToolResult` JSON
UTF-8 sem envelope JSON-RPC. A prova exige zero gravações, varreduras ou
mudanças de geração, sem impor limite de tempo ao runner. O cache evita
consultar a fonte de novo. Cada contexto retornado ainda exige verificar
a identidade do checkout e do banco. A partir de quatro projetos a
observação executa até quatro verificações de vínculo em paralelo.

## Matriz de evidências da F11

Os códigos identificam os arquivos da prova e os textos curtos localizam os
testes ou funções. A matriz descreve comportamento automatizado. A experiência
de um novo chat e os sinais disponíveis em cada IDE exigem o piloto acima.

- O [test_workspace_observation.py](../../tests/integration/test_workspace_observation.py)
- M [test_mcp_windows.py](../../tests/integration/test_mcp_windows.py)
- J [test_jetbrains_discovery.py](../../tests/integration/test_jetbrains_discovery.py)
- P [test_parallel_scenario.py](../../tests/integration/test_parallel_scenario.py)
- W [test_workspace_windows.py](../../tests/integration/test_workspace_windows.py)
- A [test_onboarding.py](../../tests/integration/test_onboarding.py)
- I [onboarding_check.py](../../scripts/onboarding_check.py)
- D [discovery_check.py](../../scripts/discovery_check.py)

| Caso | Comportamento verificado | Prova |
|---|---|---|
| F11-01 | A e D são projetos, B e C são módulos de A | O `only_saved_changes` |
| F11-02 | E aparece após a primeira leitura | M `two_live_stdio` |
| F11-03 | Inclusão de C em A, sem manifesto | O `only_saved_changes` |
| F11-04 | Remoção de B, com geração estável | O `only_saved_changes` |
| F11-05 | Duas pastas E com aliases distintos e estáveis | O `colliding_candidates` |
| F11-06 | Arquivo com espaços e acentos sob C e raiz com espaço e Unicode | O `only_saved_changes, colliding_candidates` |
| F11-07 | Caixa e separadores Windows preservam o alvo | O `windows_case` |
| F11-08 | Módulo JetBrains sem caminho não gera pasta | J `jetbrains_negotiates_tools` |
| F11-09 | Um Git aninhado torna a seleção ambígua | O `no_implicit_target` |
| F11-10 | Worktree da demanda preserva sessão, revisão e reserva | P `observed_worktree` |
| F11-11 | Onze selecionados e o 12º excluído, sem consulta de raízes | I `open_window` |
| F11-12 | Referência do 12º recusada pela primeira janela | I `open_window` |
| F11-13 | Candidatos sem referência ou contexto, manifesto privado fora da leitura | O `colliding_candidates` |
| F11-14 | Admissão CLI do digest válido após prévia | W `cli_new_edition` |
| F11-15 | Mudança do lote após revisão impede a aplicação | W `admission_rechecks` |
| F11-16 | Retirada da seleção impede operações com contexto antigo | M `bound_ecosystem_intersects` |
| F11-17 | Dois servidores vinculados rejeitam a janela alheia | M `separate_bound_servers` |
| F11-18 | Registro global e plano misto preservam a restrição | M `bound_ecosystem_intersects` |
| F11-19 | Alvo fora da seleção não resolve para a âncora | M `explicit_selection_observes` |
| F11-20 | Checkout trocado no mesmo caminho suspende o contexto mesmo em cache | O `no_implicit_target` |
| F11-21 | Fonte parcial não retira um projeto anterior | W `cli_complete_partial` |
| F11-22 | Timeout sintético sem alteração do inventário ou vazamento | O `jetbrains_timeout` |
| F11-23 | Falha de roots/list permite tentar de novo | M `unavailable_roots` |
| F11-24 | Respostas vazias ou truncadas não comprovam remoção | J `jetbrains_negotiates_tools, O/partial_empty` |
| F11-25 | Fechamento com demanda e titular ativos | P `observed_worktree` |
| F11-26 | Readmissão da identidade original sem duplicação | O `reviewed_removal` |
| F11-27 | Servidor reiniciado reutiliza o contexto anterior válido | M `two_live_stdio` |
| F11-28 | Novo cliente obtém a janela sem informar parâmetros | M `real_stdio_recovers` |
| F11-29 | Troca para política restrita durante a chamada recusa resposta antiga | M `old_roots_round_trip` |
| F11-30 | Geração vencida não roteia operações | M `separate_bound_servers` |
| F11-31 | Reutilização e expiração com relógio controlado | M `observation_ttl` |
| F11-32 | Atualização forçada consulta a fonte | M `observation_ttl` |
| F11-33 | Notificação enviada em stdio e releitura por force. Invalidação automática indisponível na API pública avaliada | M `two_live_stdio` |
| F11-34 | Mesmo servidor e janela, sessões diferentes sem compartilhamento | M `observation_ttl` |
| F11-35 | Três consultas concorrentes e uma chamada ao host | M `observation_ttl` |
| F11-36 | Duas leituras deixam inalterada a geração | D `exercise` |
| F11-37 | Reordenação preserva aliases e referências | O `only_saved_changes, colliding_candidates` |
| F11-38 | Sem gravações, inclusive com métricas ativas | D `exercise, M/explicit_selection_observes` |
| F11-39 | Nenhuma varredura durante as duas observações | D `Counters.audit` |
| F11-40 | Cliente sem roots usa o inventário e consegue consultar pendências | M `two_live_stdio` |
| F11-41 | Retirada pela CLI na geração 3, reaparição por roots/list real e reinício do MCP sem reativar D | M `cli_retirement_survives_stdio` |
| F11-42 | Auto, force e refresh preservam a retirada. Contextos antigo e reconstruído são recusados antes da readmissão | M `cli_retirement_survives_stdio` |
| F11-43 | Sincronização direta conserva o histórico. A confirmação recupera a referência original na nova geração | O `history_is_not_authority` |
| F11-44 | Checkout substituído impede retorno. Readmissão junto com projeto novo exige o digest de admissão | O `retired_checkout_cannot_be_replaced` |
| F11-45 | Servidores de ecossistema com e sem vínculo respeitam a retirada e preservam projetos ativos ausentes de uma lista parcial | M `ecosystem_roots_do_not_restore` |
| F11-46 | Uma confirmação concorrente não sobrescreve módulos mais recentes, mesmo sem mudança de geração | O `concurrent_confirmation` |
| F11-47 | Inverter 2 ou 11 raízes preserva aliases, âncora e referências, sem gravações. O inventário de 11 recusa roots/list | A `reordered_private_roots` |
| F11-48 | A,D → A,B,D → A,B,C,D → A,C,D mantém a geração 2 e o contexto original em pending após reinício | A `private_module_updates` |
| F11-49 | Arquivo privado na ordem antiga é reutilizado após conferir o digest. Alteração dos bytes é recusada | A `legacy_private_inventory` |
| F11-50 | Inclusão, retirada, readmissão e troca de fonte ou arquivo explícito avançam a geração. Checkout trocado e plano vencido são recusados | A `private_selection_still_requires_review` |
