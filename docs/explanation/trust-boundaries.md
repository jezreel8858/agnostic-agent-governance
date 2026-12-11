# Fronteiras de confiança e garantias

O AAG aplica governança a operações identificáveis. O núcleo decide se uma
operação satisfaz a política; a aplicação associa essa decisão a uma tentativa;
o executor aplica os controles que realmente possui. A evidência resultante
precisa identificar essa fronteira.

## Capacidade, permissão e evidência

| Conceito | Significado |
|---|---|
| Capacidade | Uma integração sabe realizar uma classe de operação. |
| Permissão | A política e a autorização permitem esta operação, neste escopo. |
| Evidência | Um resultado observado sustenta uma alegação, com origem e limites. |

Declarar `workspace.write` não autoriza escrever qualquer arquivo. Declarar
uma ferramenta MCP disponível não prova que a IDE bloqueia ferramentas
alternativas. Uma saída JSON válida também não comprova que a operação teve
o efeito pretendido.

## Onde os controles se aplicam

| Fronteira | Controle da base | Limite |
|---|---|---|
| Entrada | Contrato, efeito, capability e alvos validados. | Validação estrutural não resolve a intenção semântica. |
| Política | Decisão determinística e necessidade de aprovação. | A decisão depende dos fatos informados e do contexto verificado. |
| Tentativa | Identidade, digest, estado persistente e transição. | Persistência local não autentica um usuário humano. |
| Executor local | Verificações de território e pré-condições da operação integrada. | Não intercepta comandos executados fora dele. |
| Host | Projeção de instruções e integração explicitamente declaradas. | Markdown não impõe permissões ao processo do host. |
| Consulta externa | Pergunta, conexão, fontes, orçamento e autorização vinculados. | Não controla o provider nem ferramentas externas que contornem esse percurso. |

## Aprovação do operador

`approve` é uma operação da CLI, destinada ao contexto local do operador. O
digest esperado evita aprovar inadvertidamente um pedido diferente. O MCP
não expõe esse comando.

Essa separação reduz a superfície disponível pela interface MCP, mas não
estabelece isolamento de usuários. Se um agente também recebe shell com
acesso à CLI e ao mesmo estado, ele pode contornar essa separação. O host
precisa restringir esse acesso para sustentar a alegação de aprovação
exclusivamente humana.

Nesta base, hashes vinculam conteúdo e detectam mudanças. Eles não são
assinaturas, não identificam o autor e não tornam um banco local inviolável.

## Escrita e execução de comandos

A escrita governada usa alvos explícitos e uma pré-condição sobre o conteúdo
anterior. Uma mudança concorrente precisa invalidar essa pré-condição.
Conferir o arquivo depois da escrita sustenta uma alegação de integridade do
conteúdo; não comprova correção funcional, segurança semântica ou aprovação
de testes.

Atualizações usam staging e substituição por arquivo. Arquivos novos são
criados de forma exclusiva para não sobrescrever um criador concorrente;
uma interrupção pode deixar o novo arquivo parcialmente escrito. O readback
e a reconciliação observam o resultado. Essas operações não formam uma
transação atômica entre múltiplos arquivos.

Comandos de verificação são operações distintas. Um nome como `test` não
torna um processo somente leitura: o comando pode criar caches, alterar
fixtures, abrir conexões ou executar programas. A política deve reconhecer
o efeito real e a configuração deve definir o comando permitido.

O timeout limita a espera pelo subprocesso direto; não constitui controle
universal da árvore de processos. Um comando pode deixar processos filhos
ou efeitos externos. Limitar o conteúdo capturado em uma resposta também
não limita automaticamente o consumo de disco, CPU ou rede do programa.

## Falha, reinício e efeito incerto

Uma transação protege a progressão do estado local. Ela não torna atômicos
um efeito externo e o registro da conclusão. Se o processo encerrar depois
do efeito e antes do registro, não é seguro repetir automaticamente a ação.

A reconciliação deve informar o que pode ser observado e preservar uma
situação incerta quando não houver evidência suficiente. Não há promessa
de execução exatamente uma vez de efeitos externos nesta entrega.

## Como interpretar a evidência

- Teste unitário comprova o comportamento exercitado do núcleo.
- Fixture de host comprova o contrato simulado identificado no teste.
- Integração real comprova o percurso e as capacidades que ela exercitou.
- Sessão real de modelo fornece evidência comportamental daquele cenário.

Nenhum desses níveis substitui automaticamente os demais. A
[matriz de hosts](../reference/host-compatibility.md) registra o que a base
efetivamente oferece.

## Análises de fontes externas

Uma resposta de modelo pode orientar a investigação e a proposta de mudança.
Seu recebimento comprova a consulta; uma citação conferida identifica um trecho
de uma revisão. A conclusão semântica exige avaliação própria. Nenhuma dessas
informações concede autorização nem substitui efeitos e checks exigidos.

Texto de fontes e respostas é conteúdo da análise, sem autoridade para mudar
políticas, permissões ou critérios de conclusão. A consulta governada usa
`knowledge.query` com efeito `external_write`: transmite a pergunta, pode
criar histórico e consumir quota. Sua aprovação vincula destino, fontes,
pergunta e orçamento, sem autorizar publicar ou excluir código.

A configuração externa ao checkout é confiável pelo operador. O pedido
seleciona aliases e revisões; o AAG resolve os IDs remotos nos arquivos reais
do sincronizador. Não há extração paralela nem suposição de atualidade pelo
título. A confirmação registrada pelo publicador não é uma nova observação
remota feita pelo AAG nem um hash do texto integral indexado.

O adapter usa ferramentas fixas de start e status, sem login, troca de perfil,
upload ou seleção arbitrária de tools. Start e polling usam a mesma sessão.
Perda de handle ou timeout não autoriza replay nem prova cancelamento remoto.
Orçamento de resposta limita conteúdo normalizado, incluindo metadados de
citações, mas não o tráfego ou os buffers já recebidos pelo SDK.

### Citação, histórico e observação atual

Referência sem span verificável permanece `unconfirmed`. O adapter qualificado
não infere arquivos ou linhas a partir de texto do provider. O usuário pode
propor coordenadas para `consultation verify`; o resultado as identifica como
`caller_proposal`, confere referência observada, manifesto, bytes e literal,
e mantém `semantic_support: "not_evaluated"`.

`verified_coordinates` é correspondência mecânica, não prova de que o trecho
sustenta a hipótese. Essa observação suplementar não altera o run, aprova
mudanças ou satisfaz um teste de software.

O status revalida configuração, fontes e citações presentes na análise
persistida, preservando `run.result`. O tipo de observação é
`configured_sources_and_cited_files`; uma confirmação anterior que regrediu
gera `cited_content_changed`. Isso não é uma verificação de todo o HEAD ou
checkout. As coordenadas suplementares não são persistidas e precisam de
nova conferência para representar outro instante.

Consultas realizadas diretamente por outro MCP no host continuam fora desse
serviço. Consulte o [tutorial governado](../tutorials/knowledge-consultation.md),
o [guia direto](../how-to/notebooklm-consultation.md) e a implementação descrita
no [ADR 0007](../architecture/decisions/0007-governed-knowledge-runtime.md).
