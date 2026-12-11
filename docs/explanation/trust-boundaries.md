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
| Tarefa | Proposta imutável, conjunto finito de runs e evidências vinculadas aos inputs. | A cobertura dos inputs é declarada; não determina a qualidade semântica dos checks. |
| Executor local | Verificações de território e pré-condições da operação integrada. | Não intercepta comandos executados fora dele. |
| Host | Projeção de instruções e integração explicitamente declaradas. | Markdown não impõe permissões ao processo do host. |

## Aprovação do operador

`approve` e `task approve` são operações da CLI, destinadas ao contexto local do operador. O
digest esperado evita aprovar inadvertidamente um pedido diferente. O MCP
não expõe esses comandos. O aceite de tarefa autoriza apenas as operações
concretas da proposta preparada e seus inputs vinculados; não é uma permissão
geral para futuras mudanças ou novas tentativas.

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

O manifesto da tarefa inclui todos os arquivos alterados, os inputs declarados
dos checks e a configuração do projeto. Os hashes antes e depois da execução
vinculam a evidência a esse conjunto. Não identificam dependências omitidas
nem garantem detectar uma alteração externa que seja revertida durante o
intervalo. Código de teste também pode ter efeitos: aprovar sua execução
exige revisar o conteúdo vinculado, não apenas seu nome.

O lock local serializa operações e observações cooperativas entre processos
do AAG que usam o mesmo estado. Ele não impede editores externos ou ferramentas
nativas do host. `completion` preserva a conclusão histórica;
`current_verification` informa se ela permanece aplicável aos inputs atuais.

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
políticas, permissões ou critérios de conclusão. Consultas realizadas diretamente
por outro MCP no host ficam fora do serviço AAG. A base atual não tem cliente
NotebookLM nem valida automaticamente suas fontes.

O [guia consultivo](../how-to/notebooklm-consultation.md) descreve o uso atual.
O [ADR 0005](../architecture/decisions/0005-external-knowledge-consultation.md)
registra as decisões para a integração futura.
