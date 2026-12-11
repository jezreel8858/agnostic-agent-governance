# ADR 0006 — Tarefa delimitada e conclusão vinculada ao conteúdo

**Status:** adotada para a entrega da issue #2.

## Contexto

Uma escrita com readback correto e um check com exit code zero comprovam
operações diferentes. Sem vínculo com os mesmos arquivos e configurações,
um resultado antigo pode ser interpretado como validação de código alterado
posteriormente. Aprovar cada comando isoladamente também repete uma decisão
que o operador poderia tomar sobre um conjunto finito já conhecido.

## Decisão

Executar o workflow `bounded-change` como uma tarefa identificada por
`task_id` e `proposal_revision`. A proposta preparada é imutável e reúne
as mudanças, os checks nomeados, os pedidos exatos de cada operação e um
manifesto das entradas relevantes. A autorização do operador vincula seu
digest e somente essas operações; não aprova comandos futuros ou novas
tentativas indefinidamente.

O manifesto inclui todos os arquivos alterados, os inputs declarados dos
checks e `.aag/project.yaml`. A aplicação associa os checks ao conteúdo
posterior esperado e confere as entradas antes e depois de executá-los.
A conclusão requer evidência válida dos runs previstos para esse conteúdo.
Uma revisão posterior substitui a proposta atual sem reescrever sua história.

CLI e MCP usam os mesmos casos de uso. As operações continuam usando os
contratos, a política e o lifecycle existentes; a tarefa não introduz um
orquestrador genérico. Aprovação é uma operação do contexto local do operador
e não é exposta pelo MCP.

Um lock entre processos no runtime serializa efeitos e observações do AAG
para o mesmo workspace. Revisões do banco continuam protegendo atualizações
de estado. O lock não torna atômicos filesystem e SQLite, nem coordena
editores ou processos que não participam do serviço.

## Consequências

`completion` preserva a conclusão histórica. `current_verification` informa
se essa evidência continua válida para as entradas observadas agora. Mudanças
posteriores não apagam o histórico nem recebem um resultado de teste por
herança. Um check incerto ou apenas resolvido por relato do operador não
constitui verificação observada.

Retomar significa continuar apenas operações ainda não iniciadas, quando
seus vínculos continuam válidos. Efeitos incertos precisam de reconciliação;
falhas não autorizam replay automático. Novas mudanças exigem a próxima
revisão da proposta e sua autorização correspondente.

O manifesto tem cobertura declarada. Ele não descobre todas as dependências,
não impede efeitos de subprocessos e não detecta toda alteração externa
transitória. Um teste aprovado não demonstra qualidade semântica completa.
Os pilotos Codex e Copilot JetBrains exigem evidência real por versão e
superfície; fixtures e protocolo MCP não substituem esses ensaios.

## Escopo

Esta decisão atende à [issue #2](https://github.com/jezreel8858/agnostic-agent-governance/issues/2).
Consulta NotebookLM e outros provedores da
[issue #4](https://github.com/jezreel8858/agnostic-agent-governance/issues/4)
permanecem separados. O número 0005 está reservado à documentação de consulta
externa no [PR #5](https://github.com/jezreel8858/agnostic-agent-governance/pull/5).
