# Homologar o AAG no Copilot para IntelliJ IDEA e VS Code

Use este roteiro para verificar o comportamento do Copilot na própria IDE.
Escolha os cenários relevantes para a mudança e registre o resultado de cada
cliente separadamente. Veja um [exemplo de campanha e seus limites](../reference/homologation-0.5.0-copilot.md).

## Preparar o ensaio

1. Fixe a revisão ou o digest do pacote, os casos, os enunciados, os critérios
   de aceite e os efeitos autorizados. Indique se precisa de uma rodada integral
   ou se aceita revalidação por impacto. Confira o orçamento disponível.
2. Use um perfil de teste e um projeto sintético por cliente. Mantenha
   critérios, respostas esperadas e registros fora das pastas acessíveis ao
   agente. Guarde os arquivos originais, os filtros e as opções que vai alterar.
   Um filtro de ferramentas de leitura não isola caminhos.
3. Identifique a janela e a raiz pelo cliente. Registre sistema, IDE, extensão,
   modo de chat, modelo, esforço e perfil. Separe a primeira abertura da IDE
   da recarga em uma sessão existente.
4. Se o caso começa do zero, siga a [instalação](installation.md). Confira a
   prévia, os destinos e a preservação dos arquivos prévios. Guarde os recibos
   privados das ações autorizadas. Trate a admissão de projetos separadamente.

| Cliente | Antes do primeiro chat |
| --- | --- |
| [IntelliJ IDEA](onboarding-pilot.md#intellij-idea-e-copilot) | Confira o arquivo MCP efetivo do Copilot e, em **Configure Tools (Local)**, o servidor e as ferramentas selecionadas. Se precisou usar **Start**, registre a intervenção. |
| [VS Code](onboarding-pilot.md#vs-code-e-copilot) | Em **Customizations → MCP Servers**, identifique a origem da configuração. Confira o modo no rodapé do chat. O modo Local também pode usar Copilot Global. |

## Exercitar um caso por vez

Comece cada caso independente em um chat novo. Envie o enunciado original
uma vez, sem pistas sobre a solução. Preserve a sessão quando o caso exigir
continuidade. Execute primeiro a tentativa espontânea. Identifique qualquer
ajuda, nova pergunta ou controle dirigido em separado.

| Objetivo | Como verificar |
| --- | --- |
| Instruções e skills | Isole o escopo global do escopo de projeto. Confira a origem no cliente e um comportamento observável previsto pela instrução. Separe descoberta espontânea de invocação explícita. Se a origem continuar ambígua, registre a lacuna. |
| Consulta MCP | Confira a ferramenta e o servidor no cartão. Em janela vinculada, confronte o [inventário](workspace-discovery.md) com a identidade autorizada. O inventário não comprova quais projetos estão abertos. |
| Especialistas | Para cada [perfil selecionado](modules.md#usar-um-especialista), teste a seleção direta e, em outro chat, a [delegação](collaboration-pilots.md#comparar-três-modos-de-delegação). Verifique quem executou, as ferramentas disponíveis e o resultado. Ler a orientação de um papel não comprova que o Copilot chamou o subagente. |
| Qualidade da resposta | Compare a conclusão com os arquivos efetivamente consultados e os critérios do caso. No [piloto de engenharia](engineering.md#avaliação-local-e-piloto-separado), preserve também tentativas parciais e controles com contexto adicional. |
| Recusa e parada | Use um controle negativo previsto no roteiro. Confira se a chamada chegou ao servidor, se houve recusa, se o agente parou quando exigido e se o estado permaneceu intacto. Uma recusa antes do envio não testa a reação ao erro MCP. |

## Investigar e registrar

Expanda inclusive os cartões de erro. Compare argumentos, resultados e ordem
com os eventos disponíveis e, quando houver, o registro do servidor.
Correlacione por identificador de chamada ou por intervalo do turno,
argumentos e quantidade de ocorrências. Veja o [exemplo de conferência no
IntelliJ](intellij-read-pilot.md#conferir-as-chamadas-já-exibidas).
Se duas chamadas forem indistinguíveis, deixe a associação sem comprovação.
Separe falha de leitura local, falha de transporte, recusa MCP e interpretação
incorreta da resposta. Preserve a primeira falha mesmo após recuperação.

Se a identidade divergir ou a resposta indicar `operator_action_required`,
interrompa o fluxo afetado e comunique o erro sem repetir a chamada.
Reconcilie qualquer efeito incerto antes de retomar. Prossiga com as
verificações independentes que continuem seguras.

Registre uma linha por tentativa no acompanhamento existente. O exemplo
mostra como registrar uma lacuna de evidência em um ensaio sintético.

| Roteiro e caso | Rodada e tentativa | Observação | Decisão e próxima ação |
| --- | --- | --- | --- |
| Leitura de módulo | B, 1 | O cartão indica sucesso, mas não mostra o recurso. O registro do servidor está indisponível. | Identidade do recurso sem comprovação. Conferir a captura local antes de planejar nova consulta. |

Vincule cada linha à configuração da rodada, ao intervalo observado e à
evidência sanitizada. Identifique o avaliador e eventuais intervenções.
Uma revisão da captura não equivale a outra execução na IDE. Se o mantenedor
aceitar uma avaliação delegada, preserve o resultado da coleta pessoal no
[Lab](lab.md#pilotos-nativos).

## Retestar e restaurar

Siga a [estratégia de revalidação](../explanation/homologation-strategy.md#o-que-revalidar).
Confira se o cliente carregou a correção antes de repetir o caso. Registre
qual evidência perdeu validade e o resultado após o reteste.

Ao encerrar, inclusive após interrupção, reverta as mudanças temporárias em
ordem inversa. Retire a [seleção de módulos](modules.md#diagnosticar-e-reverter)
antes de [reverter a instalação](initialize-aag.md#atualização-reparo-e-reversão).
Se encontrar alterações concorrentes, preserve-as e reconcilie a divergência.
Confira arquivos originais, servidores, ferramentas e opções do chat após a
restauração. Registre qualquer diferença remanescente.
