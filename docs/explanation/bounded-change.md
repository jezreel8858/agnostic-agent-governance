# Como uma tarefa bounded-change pode ser considerada verificada

Uma tarefa agrupa uma alteração delimitada e seus checks. O operador revisa
uma proposta concreta e autoriza uma vez o conjunto finito de operações
preparadas. Essa autorização não é uma permissão geral para trabalhar no
repositório.

## Identidade da proposta e dos runs

`task_id` identifica a tarefa. `proposal_revision` começa em 1 e identifica
uma versão imutável da proposta. Alterar objetivo, arquivos, conteúdos,
inputs ou checks exige a revisão seguinte. A revisão anterior continua
consultável como histórico e deixa de ser a proposta atual.

A `revision` de um registro persistido é controle de concorrência do banco;
não é a revisão do código nem substitui `proposal_revision`. Os runs filhos
preservam seus próprios IDs, digests, resultados e transições. A relação
com a tarefa explicita quais operações foram aprovadas juntas.

## Conteúdo que a autorização abrange

A preparação resolve cada check nomeado para o `argv` e timeout configurados.
Também observa as pré-condições e monta o manifesto com:

- Os arquivos que a proposta pretende alterar, com conteúdo anterior e
  posterior esperado.
- Os arquivos declarados em `checks[].inputs`, incluindo código exercitado,
  testes e configurações relevantes para aquele check.
- A configuração `.aag/project.yaml`, que determina os checks efetivos.

O digest da proposta vincula esse conjunto e os pedidos normalizados. O
serviço deriva as autorizações exatas dos runs; não aceita aprovações enviadas
pelo modelo como parte da tarefa. Se as entradas relevantes mudarem, não
troque apenas o digest para fazer uma aprovação antiga servir à nova situação.

Antes do primeiro efeito, o runtime avalia a política para a escrita e
todos os checks da proposta. Por exemplo, se o host perdeu o controle
`command_allowlist`, o comando obrigatório ficou indisponível e a escrita
não começa. A aprovação registrada continua no histórico. Cada efeito
passa por nova verificação imediatamente antes de ser executado. A perda
de um controle entre efeitos ainda pode deixar uma alteração parcial.

## Conclusão histórica e validade atual

`completion` registra a conclusão sustentada pelos runs previstos. Os checks
precisam ter resultados observados e corresponder ao mesmo conteúdo esperado.
Um readback de escrita não é um teste; um `operator_report` não equivale ao
resultado observado de um check.

`current_verification.valid` responde a outra pergunta: essa conclusão ainda
serve para as entradas observadas no workspace? As razões em
`current_verification.reasons` explicam a ausência ou perda de validade.
Modificar código, teste ou configuração abrangidos pode invalidar a conclusão
atual sem alterar o resultado histórico da operação que já terminou.

Cada check precisa vincular a mesma proposta, os manifestos e a identidade
física do workspace e do banco. Um check de cliente anterior sem
`workspace_binding` permanece histórico. O AAG não preenche esse campo
retroativamente. Sem validade atual, o plano recusa novas atribuições de
implementação e revisão, e os dependentes continuam bloqueados.

```mermaid
flowchart TD
    P["Proposta e inputs congelados"] --> A["Aprovação do digest"]
    A --> P1{"Controles disponíveis para todas as operações?"}
    P1 -->|Sim| E["Escrita e checks com revalidação individual"]
    P1 -->|Não| B["Bloqueio antes do primeiro efeito"]
    E -->|Evidência suficiente| C["Conclusão histórica"]
    E -->|Efeito incerto| R["Reconciliação"]
    C --> V{"Vínculos, controles e inputs continuam válidos?"}
    V -->|Sim| OK["Verificação atual válida"]
    V -->|Não| STALE["Evidência histórica preservada"]
```

## Retomada e concorrência

O estado persiste o progresso de cada operação. Uma nova chamada de execução
não repete runs concluídos. Ela pode continuar os passos não iniciados quando
a proposta ainda está autorizada e seus vínculos permanecem válidos. Falha
ou efeito incerto não se tornam uma nova tentativa silenciosamente.

O runtime serializa efeitos e observações cooperativas entre processos do
AAG no mesmo workspace. Um editor externo ou comando iniciado fora desse
percurso não participa do lock. O estado pode sobreviver a uma interrupção,
mas o lock não elimina a janela entre um efeito externo e sua persistência.
Consulte [recuperação](../how-to/recovery.md) antes de repetir operações.

## Limites da evidência

O manifesto cobre inputs declarados, não o ambiente inteiro. Inclua os módulos
importados e configurações relevantes: citar apenas o arquivo de teste não
identifica todo o código que ele executará. Dependências não declaradas, rede,
serviços, variáveis e alterações externas transitórias ficam fora da garantia
de correspondência de bytes.

O check pode executar código modificado e herda as permissões do processo.
Autorização de `argv` e hashes não constitui sandbox. Conferir hashes antes e
depois detecta divergências observadas, mas não prova que nenhum outro processo
alterou e restaurou bytes durante o intervalo. A aprovação deve considerar os
efeitos do programa e a confiança nas entradas.

O resultado demonstra os critérios exercitados; não demonstra completude
dos testes nem ausência de bugs. Consulte o
[tutorial](../tutorials/local-change.md), os
[contratos](../reference/contracts.md) e as
[fronteiras de confiança](trust-boundaries.md).
