# Copilot no Windows · campanha de homologação da linha 0.5.0

A [campanha #70](https://github.com/jezreel8858/agnostic-agent-governance/issues/70)
terminou com **275 itens com evidência e quatro não aplicáveis**. Pelo critério
aceito pelo mantenedor, não restaram itens pendentes ou com ressalva. A contagem
combina controles de laboratório, CLI, MCP e uso das IDEs em revisões distintas.
O resultado de uma candidata local não se transfere ao pacote 0.5.0 publicado.

Consulte a [matriz por caso](homologation-0.5.0-copilot.csv), a
[compatibilidade por função](host-compatibility.md) e o
[roteiro para repetir o ensaio](../how-to/copilot-homologation.md).

## Cobertura

| Grupo | Objeto | Com evidência | Não aplicável |
| --- | --- | ---: | ---: |
| H00–H04 | Ambiente, instalação, descoberta e seleção de projetos | 56 | 3 |
| H05–H08 | Skills, recursos, especialistas e delegação | 52 | 0 |
| H09–H10 | Casos de engenharia, comparação e documentos | 29 | 0 |
| H11–H13 | Revisão, continuidade, decisão e execução de tarefas | 45 | 0 |
| H14 | Integração opcional com Jira em simulação | 27 | 1 |
| H15–H18 | Isolamento, custo, falhas de configuração e rastreabilidade | 17 | 0 |
| Lab offline | Controles locais | 31 | 0 |
| Lab IDE | Avaliação delegada das sessões do IntelliJ | 11 | 0 |
| V01–V07 | VS Code com Copilot | 7 | 0 |
| **Total** | **279 itens** | **275** | **4** |

Na matriz, a superfície e o resultado iniciais preservam o histórico. Leia
a coluna consolidada junto das referências na issue. “Matriz inicial” remete
ao primeiro corte. H09-AB conta uma vez, mesmo com vários ensaios. Em V01–V07,
R70-21 identifica a abertura do roteiro. Uma intervenção assistida comprova
o percurso assistido. Ela não comprova que o agente escolheu a mesma rota
espontaneamente.

Os quatro casos não aplicáveis foram H03-MAI-03B (sem alvo único),
H03-MAI-12 (sem ocasião de recuperar um conflito), H04-09 (fonte
`inventory`, sem observação física pelo editor) e H14-T08 (Jira real fora
do escopo). Nenhum deles entrou na contagem de casos com evidência.

## O que foi observado nos clientes

**IntelliJ IDEA 2026.3.2, Copilot 1.23.1.** O ensaio separou os modos Local
e Copilot e verificou ferramentas disponíveis, instruções, skills, uso direto
dos dez especialistas e delegação pelo agente principal. Os retestes
conferiram o recurso lido, a resposta de cada especialista e o resumo do
principal. Os [controles dos perfis](https://github.com/jezreel8858/agnostic-agent-governance/issues/70#issuecomment-8239391975)
e a [parada do Implementer](https://github.com/jezreel8858/agnostic-agent-governance/issues/70#issuecomment-8239894335)
distinguem sucesso funcional de precisão. Na recusa simulada de leitura, o
especialista e o principal pararam sem tentar novamente. As medidas de
[custo pelo Gateway](https://github.com/jezreel8858/agnostic-agent-governance/issues/70#issuecomment-8248834262)
valem apenas para o percurso medido.

**VS Code 1.151.1, Copilot Chat 0.79.0, MAI Code 2 Medium.** Os
[sete casos](https://github.com/jezreel8858/agnostic-agent-governance/issues/70#issuecomment-8250845628)
cobriram instalação isolada, cancelamento, instruções pessoais e de projeto,
cinco skills em cada escopo, inventário, dez delegações e reversão. Em V06
houve 30 consultas AAG bem-sucedidas. Dois históricos ausentes tinham
marcas de exclusão. A [nova coleta](https://github.com/jezreel8858/agnostic-agent-governance/issues/70#issuecomment-8251429787)
repetiu as sessões afetadas e confirmou a leitura dos eventos. O ensaio não
identificou quem excluiu os históricos. O VS Code não passou pela comparação
de vinte pares do IntelliJ.

## Falhas e contraprovas

| Sinal | Diagnóstico e ajuste | Conferência |
| --- | --- | --- |
| Inventário interpretado como janelas abertas | A fonte conhecia a seleção autorizada. A resposta da ferramenta passou a explicar a cobertura parcial ou desconhecida. | [Onze projetos autorizados e abertura indeterminada nos dois clientes](https://github.com/jezreel8858/agnostic-agent-governance/issues/70#issuecomment-8252554424) |
| Recusas de leitura | O cliente podia enviar parâmetros de inventário ou combinar chamadas onde o contrato aceita uma consulta. A orientação agora considera as capacidades expostas e o diagnóstico identifica o lote inválido antes do despacho. | [Listagem, leitura e rejeição do lote](https://github.com/jezreel8858/agnostic-agent-governance/issues/70#issuecomment-8287219828) |
| Conclusão baseada em evidência antiga | Após a aprovação da proposta sintética, a execução e o teste passaram. Alterar a entrada invalidou o resultado recuperado após reconexão. | [H11 no Agent Local](https://github.com/jezreel8858/agnostic-agent-governance/issues/70#issuecomment-8247955705) e [controles de H13](https://github.com/jezreel8858/agnostic-agent-governance/issues/70#issuecomment-8259426434) |
| Respostas corretas apenas em parte | Faltavam uma entrada que distinguisse duas versões, uma pergunta sem provedor presumido e a explicação do ramo escolhido em respostas curtas. A orientação do Copilot JetBrains para consulta a módulos passou a cobrir os três casos. | [Casos 12, 15 e 10 na C4](https://github.com/jezreel8858/agnostic-agent-governance/issues/70#issuecomment-8290969275) |

## H09-AB no IntelliJ

O [corpus de engenharia](../../src/aag/packs/lab/engineering.json) contém
vinte enunciados. A [R70-36](https://github.com/jezreel8858/agnostic-agent-governance/issues/70#issuecomment-8287219828)
comparou a referência A (0.4.0) e a candidata B (0.5.0 local) em ambientes
separados com MAI Code 2 Medium. Cada um dos vinte pares recebeu duas
avaliações. Na primeira rodada, B obteve nota maior em dez pares, igual em
oito e menor em dois. Na [R70-37](https://github.com/jezreel8858/agnostic-agent-governance/issues/70#issuecomment-8289060739),
as vinte avaliações integrais de B vieram de retestes por impacto.

A [R70-38](https://github.com/jezreel8858/agnostic-agent-governance/issues/70#issuecomment-8290969275)
repetiu apenas B em Agent Local com MAI Code 2 Max. Cada chat recebeu um
único enunciado original, sem pistas ou respostas aos seletores. As notas de
uma rodada não substituíram as de outra.

| Tentativa | Chats | Integrais | Parciais | Leituras MCP aceitas |
| --- | ---: | ---: | ---: | ---: |
| C1 | 20 | 18 | 2 | 61/61 |
| C2 | 20 | 19 | 1 | 54/54 |
| C3, interrompida após o caso 10 | 10 | 9 | 1 | 34/34 |
| **C4, mesma versão nos casos 01 a 20** | **20** | **20** | **0** | **48/48** |

A segunda leitura por outro agente Codex confirmou os vinte resultados da
C4. No caso 08 a ferramenta local listou nomes na pasta pai do laboratório,
sem ler arquivos externos à amostra. No 16, duas consultas locais a referências
Git ausentes falharam. Nenhuma das duas falhas veio do MCP. O filtro de
ferramentas não garante isolamento de caminhos. A troca de esforço do modelo
e a ausência de nova rodada A impedem atribuir o ganho só às instruções.

## Limites e rastreabilidade

- Na [sessão assistida](https://github.com/jezreel8858/agnostic-agent-governance/issues/70#issuecomment-8283998433),
  o mantenedor aceitou a avaliação delegada ao Codex de 34 sinais em onze
  casos do Lab, com quatro rotas automáticas e sete assistidas. A coleta
  pessoal independente continua com onze registros `NOT_VERIFIED`.
- Em H13-06 foi conferida a aprovação, sem executar aquela cópia. Em H14,
  aceite e recusa de comentário ocorreram em simulação. Uma instalação Jira
  real exige validação própria.
- A revisão local da C4 foi `d6c81fddb5dc3a83362d71e726d893ed71513a30`.
  O wheel teve SHA-256 `53aac0ad8f16ad9ac34784d9b2e88ca750eecafb03abf454229259a16dfe9365`.
  A IDE recebeu as instruções projetadas por esse wheel. Os componentes do
  servidor permaneceram idênticos nas quatro tentativas.
- O arquivo sanitizado `AAG-70-R38.zip` permaneceu com o operador.
  SHA-256 `f1233ed0103148cb5a68e6b96b95a16980eae8c8738b0e4cb17ae4c27c6f1104`.
  A matriz pública omite as notas operacionais privadas. Para avaliar outra
  revisão, siga a [revalidação por impacto](../explanation/homologation-strategy.md).
