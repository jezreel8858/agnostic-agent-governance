# ADR 0020 — Avaliação híbrida do Lab

## Contexto

A [homologação #48](https://github.com/jezreel8858/agnostic-agent-governance/issues/48)
mostrou que respostas distintas podem gerar o mesmo diagnóstico. A C09
reproduziu falsos negativos e abstenções excessivas em controles dirigidos.
A resposta comercial da C04-R4 já foi descartada. Sua causa factual continua
`NOT_VERIFIED`. O [épico #56](https://github.com/jezreel8858/agnostic-agent-governance/issues/56)
complementa o [ADR 0019](0019-lab.md) sem alterar aquelas tentativas.

## Decisão

O domínio adjudica uma vez e projeta seis dimensões. Um bloqueio de execução,
uma falha comprovada e uma lacuna de observação têm tratamentos distintos.
Governança, identidade, cancelamento, conformidade e visibilidade da trajetória
precedem o significado da resposta. O resultado individual sobrevive a um
erro posterior de encerramento. A campanha conserva o sinal de parada.
A revisão factual e o juiz comparativo nunca concedem efeitos, reabrem
sessões, completam recibos ausentes ou substituem o resultado. A homologação
é uma decisão explícita do mantenedor.

1. A composição seleciona processos, terminal e, sob opção explícita, um
   adaptador de texto local. Nenhum cliente de IA é necessário para o Lab
   offline. A conexão usa apenas a biblioteca padrão.
2. Para um turno SDK com coleta solicitada, o supervisor cria um par de
   sockets. Transfere um descritor explícito no POSIX ou duplica para o PID
   do worker no Windows. O worker desativa herança antes de criar descendentes.
   A resposta selecionada e os fatos mínimos são transitórios. O protocolo de
   progresso continua sanitizado.
3. Depois de encerrar a sessão o worker envia até duas respostas da mesma
   sessão em uma mensagem de até 64 KiB. O envio tem prazo de 350 ms.
   O supervisor drena o canal ao aguardar o processo, confere campanha, caso,
   tentativa e fatos, e fecha os descritores. Perda do canal implica perder
   a possibilidade de revisar. Não há spool, repetição ou segunda inferência.
4. O coordenador registra o lote automático antes da espera humana. Em
   memória, entrega a cada avaliador só a pergunta sintética do caso,
   resposta, fatos e rubrica. Cada parecer é validado e salvo separadamente
   com a identidade da tentativa no mesmo relatório atômico. A aplicação
   recusa substituição e remoção silenciosas. A proteção local não autentica
   a pessoa nem resiste à reescrita externa deliberada de toda a evidência.
5. O juiz só recebe ambiguidade material com origem observada, seleção,
   trajetória e governança confirmadas. O modo de calibração tem autorização
   distinta e opera sobre o conjunto sintético. A chamada isolada não recebe
   ferramentas, histórico de sessão, arquivos do agente ou credenciais.
   O operador responde pela política do servidor de loopback. Deve confirmar
   que ele não registra nem encaminha dados, usa ferramentas ou cobra consumo.
   O Lab não verifica internamente o servidor. Destinos remotos ou pagos
   não são suportados nesta política.

## Revisão da regra determinística

A política de avaliação v2 identifica novas tentativas por
`dimensions.version=2`. O domínio confere tentativa, recebimento e resultado
na ordem, operação, sessão e escopo esperados. A [regra compartilhada](../../../src/aag/domain/lab_observation.py)
avalia os fatos obrigatórios do inventário. Uma fonte incompatível ou
`cached=true` em `force` comprova desvio. A falta de prova de origem,
disponibilidade, cobertura ou cache deixa a trajetória inconclusiva.
A observação nativa da IDE continua separada desses recibos MCP.

O texto só participa da avaliação factual. Uma afirmação inequívoca de
reutilização em uma leitura comprovadamente nova gera
`cache_claim_mismatch`. A ausência dessa afirmação não cria uma exigência
de mencionar o cache. Uma atribuição incerta conserva a revisão.
Falha comprovada e evidência insuficiente são resultados representáveis.
O histórico reconstitui os dois e recusa aprovação incompatível, mesmo com
métricas recalculadas. Comparações exigem versões equivalentes e dois
vereditos conclusivos por caso para classificar uma mudança.

A [divisão experimental v2](../../reference/lab-calibration.md) preserva as
medições v1 e retira a família exposta da reserva. A revisão das regras
não muda a rubrica, a política do juiz ou o formato de rótulos. A CLI
publica os recibos parciais antes de sinalizar interrupção com saída 130.

## Consequências

O schema v1 cresce por campos opcionais. O histórico preserva a precedência
anterior para tentativas sem dimensões. A comparação oficial recusa misturar
políticas. O eixo comparativo também verifica modos e configuração do juiz.
O corpus, o catálogo e as perguntas permanecem iguais. A descrição de
`workspace_inventory` já distingue descoberta inicial com `auto` e nova leitura
explícita com `force`. Não há indicação de que mudar a pergunta resolveria a
causa histórica. O conteúdo do pacote muda e seu digest também.

A [linha de base v1](../../reference/lab-calibration.md) mantém a política
de promoção registrada antes dos ajustes. A reserva sintética revelou uma
falsa aprovação crítica. O juiz fica **desligado por padrão**. Faltam rótulos
humanos independentes e evidência de benefício. Não há promoção automática.
Veja [operação e reversão](../../how-to/lab.md#revisão-factual-privada).
