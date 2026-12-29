# 0021 — Operações governadas sobre itens de trabalho

**Status** Proposta implementada para avaliação independente em [#65](https://github.com/jezreel8858/agnostic-agent-governance/issues/65).
A colaboração segue [0009](0009-lightweight-collaboration.md) e a seleção segue [0018](0018-modular-capabilities.md).

## Contexto

Uma consulta externa pode orientar uma implementação. Publicar o resultado muda um sistema
compartilhado, com destinatários e regras de concorrência próprios. O escopo de uma coleção
de fontes em [0008](0008-governed-knowledge-runtime.md) não identifica um item, um pai ou
a audiência de um comentário. Uma aprovação do plano ou da alteração local também não identifica
o conteúdo a publicar.

## Decisão

O contrato v1 de operação admite as capacidades fechadas `work_item.read` e
`work_item.search` com efeito `read`, e `work_item.create`, `work_item.update`
e `work_item.comment` com efeito `external_write`. O escopo tipado fica em
`parameters`, com `targets` vazio e sem `remote`. Os registros de consulta continuam
usando `remote`. O formato canônico e o digest dos pedidos antigos permanecem iguais.
Política, validação e transporte recusam combinações que extrapolam seu contrato.

A composição em `application/service.py` seleciona o adaptador sob demanda. O operador
controla a configuração externa e a seleção explícita do projeto. A interseção limita
operações, instância, conexões, tipos e campos. O manifesto consumidor e os argumentos
da ferramenta não escolhem processo, credencial ou servidor. O perfil Essencial não carrega
o adaptador. A porta `WorkItemProvider` admite uma implementação substituta. A tradução
de campos, a pesquisa, o protocolo MCP e as garantias específicas ficam no adaptador.

A CLI e os grupos MCP opcionais chegam a `GovernanceService.work_items`. Somente esse
percurso compõe `Operations` com o efeito de itens. As chamadas genéricas de preparo,
execução e reconciliação não recebem a porta. O operador usa a CLI local em uma sessão
confiável para aprovar ou recusar. As ferramentas do host e um shell com a mesma conta
do operador permanecem fora da barreira de isolamento do processo. Isole a conta e o
ambiente do publicador se o agente puder executar comandos locais.

## Leitura, interrupção e retomada

Falhas conhecidas na revalidação da conexão ou na coleta encerram a leitura com
`failed` e um motivo sanitizado. Uma interrupção do processo pode deixar
`work_item.read` ou `work_item.search` em `running`. O operador usa o `run_id` de
`pending` em `aag work-item recover-read RUN_ID`. O comando também aceita leituras
antigas em `needs_reconciliation`. Exige o lock exclusivo fora de outra execução,
confere a operação, os digests e o vínculo físico com workspace e banco. Grava
`failed` com `READ_INTERRUPTED` no mesmo diário. Preserva os eventos e dispensa
conexão, inclusive com o módulo desativado. Não repete a coleta, não resolve escritas
e não acrescenta ferramenta MCP. Uma leitura posterior é uma nova operação.

Na retomada, uma coleta pode reunir vários campos. A referência é a observação
mais recente de cada par critério e campo dentro do escopo válido. Os grupos em
`result.verification.criterion_groups` conservam os vínculos da coleta agregada.
Sem grupos, valem os campos e critérios do pedido v1 original. Um registro antigo
que perdeu um vínculo exige nova leitura focal para restabelecê-lo. A janela
consulta até 20 leituras por item, conserva até 20 grupos de até 32 critérios e
limita a projeção e os grupos juntos a 262.144 bytes.

O adaptador traduz `issue_type.name` em `item_type` após validar o território.
Sinais de resposta incompleta limitam a cobertura da coleção e dos campos
pertinentes. Só valores integralmente observados ou explicitamente vazios
permitem afirmar igualdade ou mudança. Um prefixo igual entre revisões,
a perda de cobertura e a primeira observação completa após uma lacuna
exigem revalidação. `changed_fields` informa mudanças observadas,
`revalidation_criteria` indica os critérios com comparação insuficiente e
`affected_criteria` reúne os dois motivos por critério.

## Prévia e envio

1. Validar o pedido e consultar apenas o necessário ao destino. Para atualização,
   mostrar os valores anteriores completos, as diferenças e os textos finais.
   Congelar operação, identificador, instância, conexão, política efetiva, workspace,
   configuração, validade de 15 minutos, audiência e estado pertinente. Guardar a
   impressão dos metadados sem persistir respostas brutas.
2. A aprovação local vincula o digest completo. A recusa encerra a proposta.
   Um novo conteúdo ou uma proposta vencida exige outro identificador e outra aprovação.
   O mesmo identificador recupera a proposta existente, inclusive após reinício.
   Aprovar, recusar ou executar uma proposta vencida antes do envio encerra
   `pending_approval` ou `ready` como `failed` com motivo `EXPIRED`. O diário
   preserva a aprovação anterior, quando houver. A transição verifica o pedido
   selado, a capacidade de publicação e o instante observado. Consultar
   `status` e `pending` mantém o histórico intacto.
3. Revalidar escopo, configuração, aprovação, permissões e estado. Se os textos já
   corresponderem à prévia, retornar `NO_CHANGE`. Uma mudança material interrompe o envio.
   Uma atualização exige versão condicional atômica demonstrável no provedor.
4. Usar o lock do workspace e a transação de `RunStore`. A transição para `running`
   e a reserva durável precedem a única chamada de mutação. Registrar o identificador
   retornado antes da releitura e exigir correspondência do conteúdo, projeto e alvo.
   Para um comentário, conferir também identificador e visibilidade.
   O executor confere a validade novamente após gravar a reserva, antes da chamada.
   Somente a execução em curso pode afirmar que ainda não iniciou o envio.
   Uma queda nessa fronteira preserva a pendência mesmo depois do vencimento.
5. Em perda de resposta, identidade incompleta ou divergência, preservar a pendência.
   A reconciliação lê o alvo conhecido. Sem identidade suficiente, obter evidência
   operacional independente e registrar a resolução local. A declaração do operador
   continua distinta de verificação pelo conector.

## Consequências e limites

- A garantia é uma tentativa por operação nesse diário local. A criação e a inclusão
  de comentário ainda dependem das permissões vigentes no servidor no instante do envio.
  A verificação posterior observa um instante. Outra conta, outro banco ou um novo
  identificador podem representar outra operação. Não há garantia de efeito remoto único.
- Para uma sequência, verificar o resultado de cada etapa antes de preparar a próxima.
  Uma pendência impede o próximo envio remoto. Não desfazer etapas confirmadas nem
  recriar um item por semelhança de título. Reabilitar a configuração original para
  reconciliar ou resolver explicitamente com evidência externa.
- Leituras registram projeções sanitizadas no mesmo banco privado. A retomada usa
  instância, projeto, chave, configuração e vínculo local. Uma coleta recente pode ser
  reaproveitada explicitamente por até 60 segundos como histórica. A retomada consulta
  de novo. A associação e a suficiência semântica continuam sujeitas à revisão humana.
- A reversão operacional desliga a seleção, remove os grupos do host e conserva o estado
  privado. Antes de retornar a um binário antigo, reconciliar pendências e guardar uma
  cópia do estado com o processo parado. O binário antigo não entende as novas capacidades.
  Não há nova tabela nem conversão de aprovações de consultas ou de alterações locais.

## Evidências

Os testes de [operações](../../../tests/integration/test_work_items.py) distinguem
ausência do adaptador, mudança de configuração, adulteração, concorrência, queda e
reconciliação. As provas de [recuperação](../../../tests/integration/test_work_item_recovery.py)
e [continuidade](../../../tests/integration/test_work_item_evidence.py) reabrem o SQLite
em outro processo. A [jornada sintética](../../../tests/integration/test_work_item_journey.py)
usa um servidor MCP stdio descartável. Os [comandos](../../how-to/work-items.md)
e o [contrato do conector](../../how-to/jira-stdio.md) descrevem como repetir a prova
e quando interromper um piloto. A compatibilidade de um cliente e de uma instância
reais requer verificação autorizada separada.
