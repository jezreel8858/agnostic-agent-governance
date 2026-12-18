# Recuperar uma tarefa ou operação interrompida

## Trabalho paralelo

1. Interrompa edições nativas. Confira `aag workspace status --window JANELA`,
   `aag work sessions WORK --window JANELA` no terminal do operador e
   `aag work status WORK --window JANELA --project-ref REF --session-ref SESSION`.
   Confirme identidade, caminho, HEAD, geração e escopo. Se uma
   pasta deixou a janela, restaure a mesma raiz e sincronize o inventário.
2. Siga [`targets[].next`](parallel-work.md#decidir-sobre-a-reserva).
   Em `continue`, reutilize o `context` do status sem outro `claim`. Confira
   a proposta e seus efeitos antes de retomar. Adquira somente em `claim`.
   Uma repetição idempotente preserva o pedido original inteiro, inclusive
   a geração anterior à aquisição. Em `read_only`, limite-se às consultas.
   Em `inspect`, pare e investigue sem reconstruir o contexto ou trocar IDs.
3. Salve o objeto `context` selecionado como JSON fora do projeto. Consulte
   `aag --work-context FILE pending`. Para um run em curso ou incerto, use
   `reconcile`, `task reconcile` ou a resolução explícita documentada abaixo
   no mesmo contexto. O titular pode reconciliar após o prazo. O operador
   precisa conferir a evidência original antes de resolver. A passagem do
   tempo não libera o efeito. Não repita um envio ou um comando incerto.
4. Em `reconcile_or_recover`, após reconciliação e expiração, o operador pode
   usar `aag work recover WORK --window
   JANELA --project-ref REF --worktree-ref WT --session-ref NOVA --generation N`.
   Em transferência normal use `transfer`. Atualize o contexto. Em caso de
   conflito de revisão, releia o plano e confira fatos e inputs antes de
   registrar progresso. Não repita a implementação automaticamente.
5. Para mudar o HEAD deliberadamente, libere antes a reserva, faça o commit e
   use [revalidate](worktrees.md). A troca de branch exige restaurar o vínculo
   original. Uma intenção incompleta deve ser inspecionada e retomada com o
   mesmo destino. Preserve modificações e bancos em caso de divergência.

### Publicação parcial de agentes

Uma interrupção pode deixar um arquivo publicado mesmo quando a seleção
ainda indica Essencial. Se a reserva expirar, preserve o `run_id` e o erro
da operação original. O AAG não desfaz arquivos com uma reserva vencida.

1. No projeto e runtime originais, execute `aag modules doctor --scope project`.
   Cada entrada de `pending` identifica um recibo e a ação de recuperação.
   A consulta funciona após reiniciar o processo. Use `--scope user` para
   uma seleção pessoal. Inspecione o checkout e preserve edições externas.
2. Em worktree gerenciada, recupere a reserva expirada com `work recover`.
   Obtenha o contexto atualizado de implementação com reserva geral.
   Uma sessão revisora, uma reserva específica ou a antiga geração não
   permitem reverter agentes.
3. Para `modules rollback`, confira a prévia e confirme o digest devolvido.

   ```text
   aag --work-context CONTEXTO.json modules rollback --scope project --run-id ID
   aag --work-context CONTEXTO.json modules rollback --scope project --run-id ID --confirm DIGEST
   ```

   Para `onboard rollback`, use o mesmo host, escopo, perfil, janela e
   configuração do recibo com `--run-id ID --authorize`. Se a worktree foi
   adotada depois da interrupção, passe `--work-context CONTEXTO.json`
   antes de `onboard`. Use `--anchor` somente se o onboarding original
   selecionou o ecossistema. Fora de uma worktree gerenciada, use o
   `--workspace` original.
4. Repita o diagnóstico. A retomada preserva arquivos de outras operações
   e ignora etapas já desfeitas. Uma prévia conflitante permanece bloqueada
   até a reconciliação. Consultas e publicações em destinos independentes
   continuam disponíveis. Em caso de conflito, examine o arquivo e o
   proprietário com o operador antes de outra tentativa.

Se o onboarding alterar arquivos e falhar ao gravar o recibo final,
a CLI retorna `incomplete` com saída 1. Guarde o `run_id` e confira
`error` e `recovery`. O diagnóstico pode mostrar o último estado
confirmado, `partial`. Recupere esse recibo antes de repetir a aplicação.

Desfaça operações sobre a mesma seleção em ordem inversa. Se o onboarding
aplicou A e a CLI aplicou B, tentar desfazer A primeiro retorna
`rollback_conflict` sem alterar arquivos ou criar uma pendência. Desfaça
B com `modules rollback` e depois A com `onboard rollback`.

Uma versão anterior podia deixar A como `incomplete` nessa tentativa.
Ainda é possível desfazer B se ele alterou apenas a seleção, o recibo
comprova a sucessão direta e os agentes já restaurados por A conservam
conteúdo, identidade física e proprietário. A continua em `pending` até
sua reversão. Se faltar essa evidência, preserve os recibos e reconcilie
os arquivos com o operador.

A substituição é atômica por arquivo. Uma interrupção durante a própria
reversão pode exigir retomar o mesmo recibo. O AAG não garante a
recuperação de um diário privado perdido.

### Reserva anterior sem identidade completa

Em `reconcile_or_release`, `reservation_scope_unknown` indica que o índice não comprova
o alcance do pedido original. Preserve o banco e identifique o titular com
`work sessions`. Use a sessão e a geração atuais para reconciliar qualquer
efeito pendente, mesmo após expirar. Sem pendências, o titular pode usar
`work release`. Se a sessão foi abandonada, o operador deve recuperar a
reserva expirada com `work recover` antes de liberá-la. A recuperação
conserva a restrição. Após liberar, releia o status. Somente em `next=claim`
adquira uma nova reserva. Aprovações e fatos anteriores continuam no destino.

### Adoção interrompida com operação direta pendente

Se a [adoção](worktrees.md) retornar `needs_reconciliation`, mantenha o
checkout, o manifesto e o runtime originais. Uma tentativa nova deixa a
operação acessível diretamente por `--workspace CAMINHO --runtime-dir RUNTIME`.

Se uma versão anterior deixou `registration_pending` e o acesso direto
retorna `work_context_required`, verifique a procedência do banco e repita
`worktree adopt` com a mesma janela, demanda, projeto e caminho. Confira
as alterações antes de usar `--allow-dirty`. A intenção antiga identificava
apenas a worktree. A retomada exige o banco v4 já
vinculado à pasta e o projeto esperado. Se houver operação ativa, fixa a
identidade física observada do banco e retorna `needs_reconciliation`.
Uma cópia feita antes dessa conferência pode ser indistinguível do original.
Se faltar o banco ou houver dúvida sobre a origem, interrompa a retomada
e confira o backup com o runtime parado.

Consulte `pending` no destino original. Use `reconcile`, `task reconcile`
ou, depois de verificar o efeito e interromper o executor, `resolve` com o
digest exato. A exceção para essa intenção permite apenas a recuperação.
Até finalizar a adoção, continuam bloqueadas novas escritas, inclusive
as já aprovadas. Verifique o resultado e repita a adoção para obter o vínculo.

### Reverter a instalação

Para reverter a instalação, primeiro suspenda os clientes, resolva as
incertezas e libere as reservas. Preserve um backup consistente de todo o
runtime parado, incluindo `state/coordination.sqlite3`, e das worktrees com
seus vínculos Git. Remova o grupo MCP e a tabela opcional do TOML antes de
usar uma versão anterior. Restaure o wheel anterior pelo procedimento de
[instalação](installation.md). Essa versão ignora o índice e não oferece
exclusão de escritores. Não remova locks, bancos, branches ou diretórios
para contornar uma disputa.

## Diagnóstico

Antes de repetir uma operação, confira `aag pending --format table` no projeto
selecionado e consulte a referência atual. O código da aplicação aparece
em `error.code` na CLI e em `structuredContent.error.code` no MCP. O envelope
também fornece mensagem, categoria, orientação, possibilidade de nova tentativa,
necessidade de intervenção e correlação. Uma indicação de tentativa possível
nunca concede aprovação. Erros do parser e do transporte podem anteceder a
aplicação e usam o formato do respectivo host.

| Código ou situação | Procedimento |
|---|---|
| `workspace_busy` | Aguarde o proprietário e inspecione o estado. Preserve os locks. |
| `workspace_identity_required` | Verifique a origem e siga a [adoção explícita](../reference/configuration.md#adoção-de-estado-v1-a-v3) apenas no diretório original. |
| `workspace_identity_mismatch` | Restaure a raiz física original. Mantenha separado o novo checkout. |
| `runtime_inside_workspace`, `workspace_unavailable` | Confirme raiz e runtime originais antes de executar o probe. |
| `invalid_local_config` | Confira caminho, leitura, TOML e codificação UTF-8. Preserve o arquivo anterior. |
| `plan_not_found`, `plan_superseded` | Confira o projeto e consulte `plan list` e `plan status ID --view resume`. |
| `task_approval_required` | Inspecione a revisão e solicite ao operador a decisão exata pela CLI. |
| `needs_reconciliation` | Observe e reconcilie o efeito existente sem o repetir. |
| `stale` | Reveja entradas, configuração e revisão. Uma proposta nova exige decisão própria. |
| `optional_dependency_missing` | Confira o executável absoluto e o perfil instalado. |
| `runtime_probe_failed`, `mcp_probe_failed`, `mcp_probe_timeout` | Confira diretórios, espaço, processos e stdio e refaça apenas o [ensaio sintético](operational-readiness.md). |

## Tarefa bounded-change

Em worktree coordenada, recupere `work status WORK --window JANELA
--project-ref REF --session-ref SESSION`. Confira destino, revisão e geração.
Use o [contexto exportado](parallel-work.md#operador-no-cmd-ou-git-bash)
com `aag --work-context FILE task status TASK --revision N` em vez de
selecionar o checkout principal. Mantenha o mesmo contexto nas demais
operações. Preserve `task_id`, revisão e digest após perder a resposta MCP.

| Última observação | Próximo passo |
|---|---|
| Pendente ou aprovada sem início | Inspecione a proposta e a aprovação. Só prossiga com a revisão exata autorizada e entradas intactas. |
| Escrita incerta | Use `task_reconcile` no destino original. Compare os hashes. Não reenvie a escrita. |
| Check em `running` | O operador investiga, confirma que o executor parou e usa `resolve` com o digest do run. Um relato manual não comprova sucesso observado. |
| Checks observados sem conclusão | Confira os runs, o manifesto e o vínculo. Retome a tarefa autorizada para registrar a conclusão sem repetir filhos bem-sucedidos. |
| Conclusão registrada | Confira a validade atual e os checks. Alterações posteriores exigem nova avaliação. |

Para reverter um ensaio, compare os hashes atuais com as pós-imagens,
restaure apenas os bytes sintéticos conhecidos e preserve qualquer divergência.
Uma mudança governada de reversão requer proposta e autorização próprias.
Não limpe o repositório nem apague worktrees ou bancos para retomar.

Após perder contexto, use `aag plan status ID --view handoff --handoff ARQUIVO`
ou localize o plano com `plan list`. Confira `changes`, `workspace_blocker`
e `reuse.invalidations` na orientação. Em projeto ou banco diferente, volte
à origem e confirme a identidade. Não edite o vínculo para aceitar uma cópia.
Se o armazenamento original não estiver mais disponível, use apenas artefatos
portáteis como referência e obtenha evidência nova com os controles vigentes.
Confira os [documentos revisados](reviewed-documents.md) e preserve o
banco completo ao [reverter o executável](installation.md).

Execute `aag task inspect TASK_ID --revision 1 --format human` no projeto.
Confira objetivo, arquivos, entradas observadas, comandos e digest completo.
Diferenças exigem a preimagem original disponível e idêntica. A prévia limita
cada comparação a 131.072 caracteres e 4.000 quebras de linha somando os lados.
Se a comparação não for possível, consulte `task status` e revise a proposta
completa localmente. A inspeção não aprova, executa ou reconcilia efeitos.
Proteja a saída local, que pode conter código e argumentos dos checks.


Preserve a identidade da tarefa e consulte a proposta original:

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME task status TASK_ID --revision N
```

Leia `proposal_digest`, `approval`, `runs`, `completion` e
`current_verification`. O estado pertence à proposta indicada; `N` é a
`proposal_revision`, não a revisão CAS de um run. Não reconstrua o progresso
pela memória do agente ou por uma mensagem de chat.

Se a consulta retornar `workspace_busy`, outro processo pode estar mantendo
o lock durante a execução ou observação. Não crie uma segunda raiz de runtime
para contornar a coordenação. Após um crash, o lock do SO pode ser liberado
enquanto o run continua `running`; esse registro ainda impede novos efeitos
até a resolução apropriada.

| Situação observada | Como continuar |
|---|---|
| Proposta ainda não aprovada | Revise o pedido efetivo e aprove seu digest no contexto do operador. |
| Operações concluídas e próximas operações ainda não iniciadas | `task execute` pode continuar as elegíveis, após revalidar proposta e inputs; não repete as concluídas. |
| Um run falhou | Preserve o resultado. Uma nova tentativa exige nova proposta/revisão e autorização; repetir a execução não apaga a falha. |
| Um efeito ficou incerto | Inspecione os runs e use reconciliação; não crie uma repetição sob outro ID para contornar a incerteza. |
| `completion` presente, validade atual falsa | O histórico permanece. Revise as mudanças observadas e prepare uma nova proposta quando necessário. |
| Proposta substituída por uma revisão posterior | Consulte a revisão atual para agir; a anterior continua sendo histórico. |

Para observar os efeitos incertos da tarefa:

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME task reconcile TASK_ID --revision N
```

A reconciliação não repete escrita ou check e não promove uma observação de
bytes a resultado de teste. Se um run continuar `running`, ele pode ainda
pertencer a um processo vivo. A liberação de um lock local também não comprova
que todos os processos filhos terminaram. Investigue antes de usar a resolução
do operador descrita abaixo.

Um run resolvido manualmente pode registrar o desfecho conhecido, mas seu
`operator_report` não substitui evidência observada de check. Não use esse
relato para transformar a tarefa em verificada. A próxima proposta deve
partir dos arquivos efetivamente observados e definir os checks necessários.

## Consultar um run

Comece consultando a tentativa original:

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME status RUN_ID
```

Os termos em maiúsculas são valores a substituir. Preserve `run_id`,
`request_digest`, estado, resultado e eventos. Não prepare outra operação
para repetir um efeito antes de entender o que ocorreu.

### Estado terminal

`succeeded` e `failed` são estados finais. Uma nova chamada de `execute`
retorna o resultado persistido e não repete a ação. Se for necessário realizar
uma nova operação, crie um novo pedido com identidade própria.

### Estado `needs_reconciliation`

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME reconcile RUN_ID
```

Para escrita de arquivo, a reconciliação compara o conteúdo observado com
os hashes anterior e posterior esperados. Conteúdo posterior completo pode
sustentar conclusão; conteúdo anterior completo pode sustentar que a mudança
não ocorreu. Efeito parcial ou divergente permanece incerto.

A reconciliação não reexecuta a escrita. Para um comando, observar apenas
arquivos não comprova todos os efeitos; pode ser necessária uma resolução
do operador.

### Estado `running` e resolução do operador

Uma tentativa `running` pode pertencer a um executor ainda ativo. Verifique
o processo e interrompa-o, se necessário, antes de declarar uma resolução.
Não há detecção universal de morte do executor nesta base.

Depois de inspecionar os efeitos e a evidência disponível, o operador pode
registrar sua conclusão:

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME resolve RUN_ID --digest DIGEST --outcome failed --note "Executor interrompido; efeitos inspecionados e motivo registrado."
```

Use `succeeded` somente quando sua investigação sustentar esse resultado.
O registro identifica a origem `local_operator`; sua verificação é um
`operator_report`, sem alegar confirmação independente. Esse comando não é
exposto pelo MCP.

## Limites

O banco protege transições locais. Ele não torna atômicos uma operação externa
e seu registro final. O lock entre processos serializa efeitos e observações
do AAG no workspace, mas não isola editores nem programas fora do serviço.
Atualizar um arquivo existente usa staging e `replace`
por arquivo. Criar um arquivo novo usa criação exclusiva (`O_EXCL`), que impede
sobrescrever um criador concorrente, mas pode deixar bytes parciais se houver
interrupção durante a escrita.

O readback e a reconciliação verificam esse conteúdo. Uma operação com vários
arquivos também pode terminar parcialmente aplicada: não existe uma transação
abrangendo todo o workspace. Veja
[fronteiras de confiança](../explanation/trust-boundaries.md).

## Consulta externa

Use `consultation status RUN_ID` com a mesma configuração para obter histórico
e observação atual. Em `needs_reconciliation`, `consultation reconcile RUN_ID`
só pode observar ou recuperar a mesma operação identificada, quando o provedor
suportar essa capacidade e os vínculos, prazo e orçamento ainda permitirem.
Os checkpoints preservam o progresso. Não reenvie a pergunta ao perder uma
resposta. Sem evidência suficiente, o efeito permanece incerto.

Qualquer `running` ou efeito local incerto continua bloqueando o workspace.
Apenas uma consulta exclusivamente remota e íntegra em `needs_reconciliation`
permite operações e tarefas locais independentes. Ela permanece no histórico e
bloqueia novos envios até resolução.

No adaptador NotebookLM, o transporte HTTP admite retomar a observação de
um identificador válido. Identificadores de uma sessão stdio encerrada
não são retomáveis.

Se o run continuar `running` após uma interrupção, confirme que o executor
parou antes da resolução pelo operador. O relato `operator_report` não
substitui uma resposta observada para continuar uma conversa ou conferir
citações. O [guia de consulta](governed-knowledge.md) detalha esses casos.
