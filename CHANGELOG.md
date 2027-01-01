# Changelog

O histórico registra alterações observáveis e limites relevantes. Uma seção
de versão não implica publicação automática em um registry.

## Alterações ainda não publicadas

- **Copilot no IntelliJ IDEA e no VS Code.** Os perfis de engenharia
  passam a declarar as ferramentas de leitura do host e as consultas
  ao servidor MCP vinculado. O [roteiro de homologação](docs/how-to/copilot-homologation.md)
  mostra como conferir a seleção e a delegação no cliente.
  A instalação compartilha as instruções de projeto dos dois clientes e
  permite [renovar o recibo](docs/how-to/modules.md) sem reescrever o
  arquivo MCP. A publicação de agentes revalida as fontes concorrentes.
- **MCP.** O inventário explicita os limites da observação parcial.
  A consulta de módulos sinaliza páginas incompletas e orienta a
  recuperação de erros de referência, seleção e argumentos. Revogar uma
  aprovação herdada invalida a paginação quando muda o catálogo efetivo.
- **Retomada.** A visão `resume` preserva a referência ao último parecer
  de cada tarefa, inclusive quando o parecer não tem achados nem ressalvas.
- **Jira.** Ao ler comentários, o adaptador distingue audiência pública,
  interna e desconhecida. O piloto de publicação usou um simulador.
- **Engenharia.** Os roteiros orientam a verificar consumidores e
  dependências, justificar retornos e propor testes que distingam o
  comportamento atual do esperado. Consulte os
  [resultados por ambiente e revisão da #70](docs/reference/homologation-0.5.0-copilot.md).

## 0.5.0 — Engenharia e integração opcional com Jira

- **[Skills e agentes](docs/how-to/engineering.md) (#64).** Os cinco pontos
  de entrada essenciais foram mantidos. Agora é possível escolher por projeto
  os procedimentos de investigação, refinamento, desenho e escrita técnica.
  Os dez perfis de engenharia são consultivos. Os procedimentos também
  funcionam sem delegação.
- **Evidências e retomada.** A origem, a revisão e os campos observados
  permitem identificar quais critérios precisam de nova verificação.
  O Lab inclui 20 casos sintéticos de engenharia.
- **[Jira](docs/how-to/work-items.md) (#65).** A integração começa desligada.
  O operador pode habilitar leitura, preparação de rascunhos ou publicação.
  Criar ou editar um item e enviar um comentário exigem aprovação local
  da prévia exata, separada da autorização para alterar código. Um resultado
  incerto fica pendente de verificação, sem reenvio automático.
- **Atualização.** Execute `aag modules doctor` e confira a prévia antes de
  renovar seleções desatualizadas. Preserve personalizações. Para usar o
  [adaptador Jira por MCP stdio](docs/how-to/jira-stdio.md), configure
  separadamente o servidor e as permissões de cada conexão.

## 0.4.0 — Seleção de projetos e AAG Lab

### Trabalhar na janela certa

- **Seleção e retomada (#44, épico #42).** O inventário distingue os projetos
  autorizados, a fonte da observação e a disponibilidade dos dados. Mesmo uma
  leitura nova não comprova o foco da IDE. A confirmação do projeto e a
  [retomada entre janelas](docs/how-to/workspace-discovery.md) respeitam o
  escopo da conexão, inclusive quando as janelas compartilham um filtro MCP.
- O onboarding informa a preparação das skills por cliente. No JetBrains,
  aceita e verifica o destino Global confirmado. O [roteiro de leitura](docs/how-to/intellij-read-pilot.md)
  permite conferir a cobertura local antes do piloto no cliente.

### Ensaiar e recuperar uma campanha

- **[AAG Lab](docs/how-to/lab.md) opcional (#45 e #46, épico #43).** Use
  projetos descartáveis para verificar o produto offline, simular chamadas
  MCP ou preparar pilotos nativos. O relatório separa cobertura, tentativas,
  falhas e lacunas. Após perda do processo, o Lab preserva a posição observada
  e o consumo conhecido. O expurgo confere a raiz antes de remover arquivos.
  Veja as [provas P3-01 e P3-02](docs/reference/lab-evidence.md#estabilização-da-candidata-040).
- **Sessões por SDK (#50–#52).** Copilot, Codex e Claude usam extras
  independentes e controles de consumo. No Codex 0.179.0 com API, o Lab
  verifica o perfil descartável, o armazenamento em memória e o isolamento
  das skills pessoais. O SDK ainda pode lê-las na descoberta. A recusa de
  isolamento encerra a campanha. Um bloqueio terminal sem `FAIL` retorna 3.
- O Lab correlaciona thread, turno e chamadas com seus resultados, preserva
  eventos MCP e respostas concluídas durante a parada e distingue falhas de
  encerramento do veredito. Sem base confiável, o consumo fica desconhecido.
- **[Contratos da Bridge](docs/reference/lab-evidence.md#contratos-da-bridge)
  (#58 e #59).** Antes de abrir a sessão SDK, o Lab recusa contratos
  incompatíveis. Para os casos previstos, `workspace_inventory` expõe só
  `observe`, `pending` exige o contexto retornado pelo inventário sem `limit`
  e `work_context` oferece apenas `list`. O MCP público mantém seus contratos.
  O diagnóstico diferencia uma recusa local de uma resposta do servidor.

### Conferir a qualidade das respostas

- **Avaliação híbrida (#55 e #57, épico #56).** O Lab isola a resposta final
  do Codex e confronta afirmações, ressalvas e contradições com fatos do MCP.
  A avaliação v2 distingue uso de cache e ausência de prova. Seis dimensões
  separam o resultado das operações realizadas, inclusive repetições e
  substituições. O histórico rejeita aprovações incompatíveis com a evidência.
- A [revisão factual privada](docs/how-to/lab.md#revisão-factual-privada)
  permite conferir respostas antes do descarte. O juiz local opcional serve
  para comparação. Ambos vêm desativados. A [calibração offline](docs/reference/lab-calibration.md)
  separa referências sintéticas e humanas, usa a reserva v2 e preserva recibos
  parciais em caso de interrupção (saída 130).

### Instalação e compatibilidade

- **Instalação offline.** Os kits Windows e o bootstrap com wheel e
  wheelhouse voltam a funcionar em um Python com venv e pip, sem exigir
  a instalação prévia das bibliotecas do AAG.
- **Launcher Windows ([#60, F01](https://github.com/jezreel8858/agnostic-agent-governance/issues/60)).**
  `distribution`, `doctor` e o onboarding reconhecem a entrada da instalação
  mesmo quando o script de console remove `.exe`. O plano omite a proposta
  MCP se o executável selecionado estiver ausente ou tiver identidade divergente.
  A prévia usa a arquitetura nativa do Windows mesmo sem as variáveis
  `PROCESSOR_*`. Se não conseguir identificá-la, o onboarding retorna
  `architecture_unavailable` antes de aplicar mudanças ou iniciar o probe.

- Use Python 3.12 ou 3.13. O pack `software-engineering` mantém a versão
  1.8.0. Preserve o perfil e os dados ao [atualizar ou reverter](docs/how-to/installation.md).
  Relatórios v1 coerentes continuam legíveis. A comparação com a 0.3.0 exige
  importar uma referência compatível.
- O CI (#46 e #54) confere a cobertura da matriz e identifica o
  [wheel de desenvolvimento](docs/how-to/lab-windows.md) pelo hash e pela
  revisão testada. A [distribuição `standard`](docs/how-to/releases.md) exclui o EXE.
- A [estratégia de homologação](docs/explanation/homologation-strategy.md)
  orienta a revalidação por impacto. O [estado das provas](docs/roadmap.md)
  distingue o resultado offline e do simulador, o aceite parcial do SDK e
  o uso assistido no Codex Desktop com ressalvas. Campanhas comerciais
  permanecem suspensas. A publicação depende de autorização separada.

## 0.3.0 — Inicialização guiada, trabalho governado e módulos opcionais

### Mudanças para quem usa a IDE

- O onboarding (#24) identifica a instalação e o terminal, apresenta a
  seleção de projetos e exige autorização antes de alterar a configuração.
  A verificação separa a prontidão para consultar da prontidão para editar.
- Os contratos MCP (#25) explicitam os campos de cada ação. Uma consulta
  pode devolver uma lista vazia. O cliente usa o identificador retornado
  para consultar a situação de uma demanda. A recuperação de leitura é
  limitada e preserva efeitos incertos para reconciliação.
- A instrumentação de partida e os [ensaios de contexto](benchmarks/README.md)
  (#26 e #30) distinguem descoberta, primeira consulta e custo das leituras.
  O servidor mantém o catálogo do perfil autorizado. A seleção sob demanda
  de contratos permanece no cliente experimental.
- A [jornada em worktree](docs/how-to/parallel-work.md) (#27) verifica a
  referência de `origin/develop`, o destino e a reserva para editar.
  Uma interrupção permite retomar a demanda sem repetir efeitos incertos.
- Para atualizar de 0.2.0, confira a [instalação](docs/how-to/installation.md)
  e o executável usado pelo MCP. Revise a prévia das skills e do vínculo
  da janela. Os [pilotos nativos](docs/how-to/onboarding-pilot.md) em
  IntelliJ IDEA e VS Code permanecem pendentes.

### Bibliotecas, janelas e distribuição

- AAG-32 adiciona [bibliotecas declarativas e delegação](docs/how-to/modules.md),
  perfis reversíveis, leitura MCP optativa e revisão independente por tarefa.
  Configurações existentes continuam no Essencial. O SQLite conserva o layout
  e as visões v1 mantêm a indicação conservadora de independência.

- A F11 acrescenta observação sob demanda a `workspace_inventory`, com
  cache curto por conexão, módulos opcionais e indicação de alvo. A
  observação preserva admissões e reservas. `workspace sync --confirm`
  permite confirmar a composição revisada sem novas admissões. A descoberta
  JetBrains conserva vínculos ausentes da consulta à âncora.
- Projetos retirados permanecem fora da seleção ativa até a readmissão
  explícita. A reaparição por MCP conserva o histórico sem conceder acesso.
- Reordenar `--root` no onboarding reutiliza o inventário privado. Atualizar
  apenas os módulos do mesmo checkout preserva a geração e os contextos,
  com autorização para publicar os metadados.

- AAG-Onboarding acrescenta a skill autônoma `initialize-aag`, o pacote de
  skills e os comandos `onboard inspect`, `plan`, `apply`, `verify` e `rollback`.
  A instalação pessoal usa nomes próprios do AAG. Bundles de projeto conservam os IDs.
- A janela opcional do MCP permite recuperar o inventário sem repetir
  parâmetros. O roteamento vinculado valida a seleção do projeto.
- O perfil `standard` da [release](docs/how-to/releases.md) verifica o
  wheel, os quatro kits Windows e os dois ZIPs de skills. A publicação do
  instalador Windows exige o perfil de assinatura separado.
- O [instalador Windows x64](docs/how-to/windows-installer.md) inclui o
  wheel candidato, MCP e CPython privado. A instalação por usuário prepara
  as skills dos clientes selecionados. A primeira janela continua responsável
  pelos projetos e pelo vínculo MCP. A manutenção preserva `bin/aag.exe` como
  entrada estável. A assinatura e a promoção oficial do EXE estão pendentes.
- O MCP vinculado limita descoberta, resolução e planos agregados ao
  inventário atual do ecossistema na janela. O onboarding impede destinos
  privados em outros checkouts e distingue consulta de edição em `readiness`.
- O instalador recusa migração de estado vinculado à identidade local,
  registra o progresso da remoção e confere os recursos compartilhados das
  skills antes de voltar à versão anterior.

## 0.2.0 — Primeira versão distribuível

Esta versão reúne as entregas integradas desde a fundação 0.1.0. A presença
deste changelog e do código não comprova publicação no registry.

### AAG-Distribution — instalação e publicação

- `aag distribution` relata versão, origem local e proveniência declarada
  sem consulta remota. O JSON de `--version` permanece compatível.
- [Instalação pelo nome e kits Windows x64](docs/how-to/installation.md)
  com Python 3.12 e 3.13, perfis mínimo e MCP. A
  [release manual](docs/how-to/releases.md) vincula wheel, ZIPs, testes e digests.
- O modo gerenciado confere compatibilidade de documentos e coordenação,
  preserva a seleção recuperável e permite inspecionar e remover ambientes
  com comprovante de propriedade. O estado v4 e o índice v1 não são migrados.
  Clientes sem o contrato atualizado não podem ser reativados pelo instalador.

### AAG-Parallel — demandas, janelas e worktrees

- Demandas, participantes, reservas com geração e recuperação explícita.
- Worktrees Git autorizadas e cadastro dinâmico por janela. Configuração
  por âncora, descoberta opcional e admissão em lote.
- Continuidade de plano e análise consultiva de integração. Pack 1.7.0,
  grupo MCP `parallel` optativo e índice local v1 separado do SQLite v4.
  [Guia e limites](docs/how-to/parallel-work.md).

### AAG-DX — experiência do desenvolvedor e prontidão operacional

- Instalação local mínima ou com MCP, suporte a wheelhouse offline, setup
  e troca recuperável de ambientes por versão. A revisão ou o hash do
  wheel identifica os builds anteriores à proveniência de release.
- Doctor por contexto, self-test offline, verificação e comparação de
  bundles com executável absoluto e inventário configurável.
- Descoberta por raiz, lista de planos, retomada, pendências, inspeção
  de propostas e diagnósticos locais opcionais. SQLite permanece na v4.
- O pack passa a `1.6.0` para identificar a orientação nova de descoberta
  e retomada seletiva. Gere projeções em staging externo e compare-as antes
  da atualização manual. A política de aprovação permanece a mesma.
- O MCP individual devolve erros de governança estruturados como no modo
  de ecossistema. A [validação operacional](docs/how-to/operational-readiness.md)
  documenta os limites de cada prova e os pilotos ainda necessários.

### AAG-Evolution — continuidade de engenharia

- Orientação de risco, elegibilidade e retomada seletiva de planos, com
  referências compactas para a troca de sessão ou modelo.
- Memória e especificações revisadas, com referências, origem e validade
  explícitas; documentos consultivos não autorizam efeitos.
- Inspeção de integridade dos testes, identidade das evidências e
  reaproveitamento de verificações somente quando seus vínculos permanecem
  válidos. [Percurso de engenharia](docs/how-to/evolution.md) e
  [continuidade](docs/how-to/session-continuity.md).

### Colaboração e ecossistemas

- Planos JSON portáteis, fatos por revisão e tarefas, dependências e
  continuidade entre sessões, sem coordenador obrigatório de modelos.
- Seleção explícita de projetos em um ecossistema e um servidor MCP
  compartilhado; autorizações e evidências permanecem locais a cada projeto.
- [Tutorial de colaboração](docs/tutorials/collaboration.md) e
  [tutorial multiprojeto](docs/tutorials/ecosystem.md).

### Importação governada de skills externas

- Importação a partir de diretório local, GitHub ou candidatas empacotadas,
  com quarentena, curadoria, comparação, aprovação por digest e revogação.
- Seis candidatas offline de Matt Pocock e Superpowers. A seleção aprovada
  pode ser distribuída por projeções revisáveis; importação não equivale a
  aprovação, ativação ou execução. [Guia](docs/how-to/skill-imports.md).

### Consulta governada de conhecimento externo

#### Adicionado

- Capability `knowledge.query` com efeito remoto explícito, fontes resolvidas
  por configuração confiável e autorização vinculada ao pedido completo.
- Portas independentes `KnowledgeProvider` e `SourceCatalog`. O operador
  seleciona implementações compatíveis fora do workspace consumidor.
- Leitor dos manifestos, estado ativo, artefatos e recibo conjunto do
  `notebooklm-codebase-sync`, sem um segundo extrator ou exportador.
- Adaptador opcional NotebookLM por MCP stdio ou streamable HTTP, com
  chamadas delimitadas, checkpoints e recuperação sem reenvio da pergunta.
- CLI e ferramentas MCP de preparação, execução, status, reconciliação e
  conferência focal de citações.
- Relatório histórico separado da validade atual de fontes e arquivos
  citados; coordenadas propostas produzem observação suplementar.
- Contratos públicos de consulta e citações, tutorial, referência de fontes
  e roteiro de piloto com medição observável.
- Durante a evolução da versão 0.1.0, o pack `software-engineering` passou
  por 1.2.0 para incluir essa capacidade. A versão do pack evolui de forma
  independente da versão da distribuição.

#### Compatibilidade

O [contrato de consulta](docs/reference/contracts.md) substitui os formatos
experimentais do PR #7 em `d153dcf`. Revise a configuração antes de habilitar
a integração. A autorização anterior não se transfere para outro vínculo.
As operações e tarefas locais continuam disponíveis sem essas integrações.

#### Limites declarados

- Conteúdo externo é consultivo e não aprova alterações ou satisfaz checks.
- Provedor, catálogo, autenticação e configuração externa ao checkout cabem ao operador.
- Correspondência de fonte, hash e literal não prova correção semântica.
- Orçamento de saída não limita memória do SDK, tráfego ou cobrança.
- Fixtures não representam homologação de contas ou hosts. Ganhos de custo
  e qualidade ainda dependem de piloto real.

### Tarefas bounded-change

#### Adicionado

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

#### Limites

- Inputs têm cobertura declarada e subprocessos continuam sem sandbox AAG.
- Falha de check não concede tentativas ilimitadas; efeitos incertos exigem
  reconciliação e relato do operador não equivale a teste observado.
- Pilotos reais de hosts permanecem pendentes. A versão do pack não altera
  implicitamente a versão do pacote Python nem publica uma release.

### Compatibilidade e limites da versão

- O pack atual é `software-engineering` 1.7.0. Contratos públicos mantêm
  suas versões próprias; os bancos de workspace permanecem SQLite v4,
  documentos v1 e índice de coordenação v1.
- O perfil mínimo opera sem MCP ou serviços externos. O kit corporativo
  exige CPython aprovado, compatível com o perfil e a plataforma.
- Os controles se aplicam às operações integradas. Coordenação é local
  e cooperante; aprovação não autentica pessoas nem cria sandbox.
- Verifique a publicação oficial e a proveniência nos
  [GitHub Releases](https://github.com/jezreel8858/agnostic-agent-governance/releases).
  A disponibilidade no índice não comprova homologação corporativa ou nativa.
  Não há alegação de economia de créditos ou de ganhos de desempenho sem
  medições reais.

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
