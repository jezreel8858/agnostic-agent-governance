# Estratégia de homologação, continuidade e revalidação por impacto

**Que decisão o mantenedor precisa tomar a seguir?** Antes de propor uma
correção, um PR ou uma nova rodada, identifique a próxima operação autorizada
e explique qual falha a impediria ou invalidaria sua evidência. Se a operação
for independente e segura, prossiga. Registre a pendência no fluxo existente.

## O que cada prova responde

Defina o objetivo, o candidato, o ambiente, os efeitos permitidos e o sinal
de sucesso. Use o pedido ou a issue existente. Avalie cada pergunta por
seus próprios pré-requisitos.

| Pergunta | Condição para começar | Evidência para concluir |
| --- | --- | --- |
| O produto instalado cumpre o contrato? | Origem e integridade do artefato conferidas, ambiente de teste isolado | Operação e controle negativo observados na CLI ou no MCP instalado |
| O Lab detecta a falha e registra a recuperação? | Caso sintético conhecido e área descartável | Falha detectada, reteste e histórico coerente, com as tentativas originais |
| Como o agente decide pelo SDK? | Perfil isolado, provedor e combinação identificados, autorização e limites aplicáveis | Escolhas, chamadas, respostas e resultados observados naquela combinação |
| O cliente nativo carregou a integração? | Host, versão, perfil e escopo definidos | Descoberta, permissões e operações observadas no próprio cliente |
| O fluxo funciona no projeto real? | Raiz e origem confirmadas antes de ler o conteúdo, efeito autorizado | Resultado da tarefa delimitada e preservação do trabalho alheio |

O [Lab](../how-to/lab.md) usa projetos sintéticos, inclusive nos pilotos de IDE.
Conduza o [piloto em projeto real](../how-to/initialize-aag.md) separadamente,
com o cliente e o MCP. Uma sondagem de transporte não comprova descoberta de
skills. Uma campanha SDK bem-sucedida não comprova o que o cliente carregou.
O mantenedor pode exigir uma sequência específica ou encerrar o escopo em leitura.

## Quando interromper

| Achado | Decisão | Exemplo |
| --- | --- | --- |
| Risco de acesso ou efeito indevido | Pare as operações expostas, preserve as evidências e delimite o impacto compartilhado antes de retomar. | A raiz é ambígua. Suspenda a leitura do projeto e qualquer escrita até confirmar o alvo. |
| Falha que invalida a prova | Bloqueie a conclusão afetada. Corrija a causa antes de depender desse resultado. | Falta o índice do coletor. Um JSON isolado com `PASS` não confirma a coleta. |
| Defeito localizado | Registre o cenário e a condição de reteste. Continue as atividades independentes autorizadas. | Uma projeção da Bridge falha no SDK. A inspeção local do Git pode prosseguir sem passar pela Bridge. |
| Melhoria opcional | Registre o benefício e o custo para priorização posterior. | Automatizar a consolidação de um relatório já verificável. |

Se a causa puder atingir um componente comum, como a autorização do servidor
MCP, confira os consumidores antes de declarar independência. Em caso de
efeito incerto, reconcilie o estado e preserve a reserva. Nunca repita uma
ação paga ou uma escrita para descobrir se a primeira tentativa ocorreu.

## O que revalidar

Mantenha o candidato escolhido até uma decisão de troca. A evolução de
`develop` por si só não muda o ambiente do piloto. Para cada mudança, siga
o caminho entre o componente alterado, seus consumidores e o resultado que
se pretende afirmar. Inclua os pré-requisitos do caso afetado. Por exemplo,
um reteste de `H02-NOVA` pelo SDK precisa de `H02-FONTE` na mesma sessão.
Considere os dois turnos ao conferir a autorização e o orçamento.

| Mudança | Verificação focal |
| --- | --- |
| Guia fora do pacote | Confira instruções, exemplos e links. Repita um procedimento se a orientação anterior comprometeu sua execução. |
| Coletor ou avaliador | Reproduza a falha com dados sintéticos e confira o leitor. Reavalie evidências preservadas quando suficientes. Registre o que ficou inconclusivo. |
| Adaptador ou projeção SDK | Confira o contrato exposto e os casos dependentes. Se mudou o catálogo, estabeleça nova referência para esses casos. |
| Cliente, extensão ou perfil | Reconfirme descoberta, configuração carregada e comportamento afetado naquele cliente. |
| Contrato MCP público, isolamento ou autorização | Exercite os consumidores atingidos, incluindo recusas, limites de escopo e preservação de estado. Amplie os testes se o impacto ainda for incerto. |
| Novo artefato adotado | Confira origem, integridade, instalação e compatibilidade. Aplique também as linhas pertinentes ao conteúdo alterado. |

**Uma nova campanha não reinicia a homologação inteira.** O Lab confere o
contexto antes de aceitar uma [retomada](../how-to/lab.md#reteste-de-uma-falha-conhecida).
Por exemplo, alterar o texto de uma skill distribuída muda o digest do pacote
instalado. Para ensaiar a versão alterada no Lab, abra uma campanha nova.
O piloto que continua com o candidato anterior preserva sua referência.

Mantenha os relatórios originais vinculados à revisão e ao ambiente observados.
Reutilize somente conclusões cujas condições continuem válidas. Não transfira
um `PASS` para outro artefato. Ao comparar versões, uma mudança simultânea de
catálogo impede atribuir a diferença somente à versão.

Se o aceite exigir **uma única rodada**, repita todos os casos do recorte
após cada correção, com a mesma candidata e configuração durante a rodada.
Preserve as tentativas anteriores separadamente. A soma de retestes por
impacto não comprova esse critério. Veja o [roteiro do Copilot nas duas IDEs](../how-to/copilot-homologation.md).

## Como sair de um ciclo de correções

Reavalie a estratégia após **dois ciclos de correção sem avanço do objetivo**.
Faça isso antes se a preparação já custar mais que o ensaio, se cada rodada
exigir outro instrumento ou se os critérios crescerem sem mudança da necessidade.
Compare o custo de interromper com o risco de continuar. Indique qual evidência
perdeu validade, o que pode avançar e a menor correção necessária. Faça isso
na própria revisão, sem criar uma etapa de aprovação.

Por exemplo, para reconhecer um projeto antes do onboarding, basta confirmar
raiz, estado local e pré-requisitos em leitura. A ausência de configuração
orienta a próxima prévia. A inspeção pode terminar com sucesso enquanto a
integração continua sem verificação. Pare antes de configurar ou admitir o
projeto se esses efeitos não foram autorizados.

## Como encerrar e retomar em outra sessão

Registre no acompanhamento existente o objetivo, a revisão, o resultado por
camada, a evidência, as pendências e a próxima ação autorizada. Diferencie
falha observada, execução bloqueada e ausência de prova. Conte intervenções
manuais e registre tempo e consumo conhecidos. Compare o esforço do operador
apenas entre percursos de cobertura e condições equivalentes.

O mantenedor pode aceitar o escopo comprovado e manter o restante pendente.
Uma aprovação parcial preserva as falhas e os limites de autorização. A
[publicação](../how-to/releases.md) tem decisão própria. Compartilhe somente
resultados sanitizados, sem identificar projetos privados ou contas.

Consulte a [matriz de evidências](../reference/lab-evidence.md),
o [ADR 0004 sobre proporcionalidade](../architecture/decisions/0004-evidence-and-proportionality.md)
e o [ADR 0019 sobre as superfícies de avaliação](../architecture/decisions/0019-lab.md).
