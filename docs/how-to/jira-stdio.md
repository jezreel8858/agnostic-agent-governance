# Conexões privadas do Jira por MCP stdio

Use o [guia de itens de trabalho](work-items.md) para selecionar o módulo, inspecionar a
prévia e desativá-lo. O perfil sem Jira funciona sem o extra `mcp`. Para usar o
adaptador, instale o extra na distribuição local e prepare separadamente o executável
do servidor. O AAG não instala nem inicia o servidor ao importar ou ler a configuração.

## Configurar a coleta

O operador mantém `work-items.toml` ao lado da configuração privada do AAG, em um
diretório fora do checkout. Restrinja o acesso a esse diretório, ao executável e ao
ambiente do processo. Para leitura, comece com o exemplo abaixo. Troque valores
ilustrativos por identidades e capacidades que você já verificou. O nome e a versão
vêm de `initialize.serverInfo`, que podem diferir da distribuição instalada.
O adaptador usa autenticação do Jira Cloud por usuário e token de API. Não coloque
segredos no TOML, nos argumentos, no repositório nem no comando da IDE.

```toml
[jira]
enabled = true
url = "https://equipe.invalid"
instance = "treino"
projects = ["DEMO"]
item_types = ["Epic", "Story", "Bug", "Task", "Subtask"]
operations = ["read", "search"]
fields = ["summary", "description", "status", "item_type", "criteria",
          "requirements", "parent", "dependencies", "children", "attachments", "comments"]

[jira.custom_fields]
criteria = "customfield_10001"
requirements = "customfield_10002"

[jira.limits]
calls = 4
pages = 1
items = 10
comments = 3
bytes = 65536
seconds = 30

[jira.reader]
id = "consulta"
command = "/opt/atlassian/bin/mcp-atlassian"
args = []
server_name = "exemplo-local"
server_version = "versao-observada"
username = "consulta@equipe.invalid"
token_env = "AAG_READER_TOKEN"
```

No Windows, use um caminho absoluto para o executável em uma string literal TOML.
Se o projeto não possui campos próprios para critérios ou requisitos, remova esses
nomes de `fields` e a tabela `custom_fields`. O cliente consulta os IDs selecionados
em `jira_get_project_fields` antes de pedi-los. Ausência no esquema bloqueia a coleta
daquele recorte. Campos padrão ausentes na resposta recebem `absent`, valores
explicitamente vazios recebem `empty`. O servidor pode omitir valores vazios.

Para consultar somente o tipo de DEMO-1, peça `item_type`. A leitura por chave e
a busca pedem `issuetype,updated` ao Jira. O adaptador usa `issue_type.name` da
resposta MCP tanto para conferir o tipo permitido quanto para devolver `item_type`.
Tipo ausente, malformado ou fora da lista autorizada impede a coleta.

## Interpretar a cobertura

A coleção retorna `partial` se houver uma página ou item explicitamente incompleto.
Consulte também `coverage` em cada item. Campos lidos integralmente recebem `read`.
Os estados `partial`, `truncated`, `omitted`, `absent` e `unavailable` indicam limites
distintos da evidência. Uma página incompleta não prova que todos os itens foram
listados. Em um item, sinais como `truncated=true` e `complete=false` restringem a
cobertura dos campos sem informação mais específica. A indicação de leitura completa
do servidor nunca elimina um corte ou uma omissão feita localmente.

O limite local de projeção de texto permanece em 2.048 caracteres. Se a revisão
mudar e apenas o prefixo de uma descrição truncada continuar igual, revalide os
critérios ligados a ela. A igualdade desse trecho deixa o restante desconhecido.
Use a cobertura individual para distinguir um resumo observado integralmente de
uma descrição incompleta na mesma resposta.

A pergunta “Quais os critérios de DEMO-1?” precisa somente de `criteria`. O
adaptador acrescenta tipo para verificar autorização e atualização para continuidade.
Sem seleção explícita, pede o resumo. Na busca, informe palavras. O adaptador monta
JQL com projeto e tipos permitidos, fixa `projects_filter` e limita itens e páginas.
Ele recusa expressões JQL livres. Comentários requerem chave específica. As
relações são chaves do mesmo projeto, sem seguir links. `children` cobre subtarefas
e sinaliza cobertura parcial. Um link por si só não comprova bloqueio ou dependência.

O inventário de anexos informa ID, tamanho e tipo quando disponíveis. Sem identidade
segura, informa lacuna. A projeção simplificada pode omitir o ID, que também pode
ser identificado em uma rota de conteúdo da mesma origem. O cliente nunca segue a
URL. Não há ferramenta de download, OCR ou upload. Use a orientação de evidências
para material fornecido pelo host. Texto, comentários e metadados continuam sendo
dados sem autoridade. Filtros de padrões conhecidos e limites de texto reduzem
exposição, mas não garantem que todo dado corporativo tenha sido identificado.
Consulte somente conteúdo autorizado para armazenamento local.

Os limites do exemplo são os padrões por operação de coleta. Os máximos aceitos
são 12 chamadas de ferramenta, 5 páginas, 25 itens, 20 comentários, 1 MiB de texto
recebido e 120 segundos por sessão. O AAG restringe campos antes do pedido e mede
os bytes da resposta MCP já recebida. Operações internas do servidor, tráfego
HTTP e memória do transporte não são medidos por esses limites. Escolha limites
também no servidor. Uma criação com pai requer três consultas na prévia.
Cada fase de publicação usa uma sessão privada própria.

Um servidor pode ignorar a projeção e devolver histórico, pessoas, anexos ou
campos adicionais. O adaptador monta um novo resultado com os campos solicitados
e os identificadores da evidência, sem repassar a resposta inteira à aplicação.
Chave, projeto ou tipo fora do território interrompem a consulta. Uma carga extra
já atravessou o canal local quando esse controle atua. Se nem essa transferência
for permitida, mantenha a integração desativada até restringir o servidor e os
privilégios da conta. Nunca use uma permissão ampla para compensar um campo ausente.

## Habilitar efeitos específicos

Confirme primeiro os privilégios mínimos em contas distintas. Para permitir uma
criação, acrescente `"create"` em `jira.operations` e inclua os blocos abaixo.
Só inclua `"update"` ou `"comment"` se o servidor também atender às garantias
descritas adiante. Para comentário, acrescente `"body"` a `jira.fields`. Para
publicação sem consulta, remova `read`, `search` e a seção `reader`.

```toml
[jira.parents]
Subtask = ["Task", "Story"]
Story = ["Epic"]

[jira.publisher]
id = "entrega"
command = "/opt/atlassian/bin/mcp-atlassian"
args = []
server_name = "exemplo-local"
server_version = "versao-observada"
username = "entrega@equipe.invalid"
token_env = "AAG_PUBLISHER_TOKEN"
```

Forneça o nome da variável de ambiente em cada `token_env`. O subprocesso recebe
apenas as credenciais Jira da conexão correspondente, o endereço e os filtros
calculados, além do ambiente básico do SDK. Não disponibilize o segredo de
publicação ao host. Use processos e contas do sistema separados se o cliente tiver
shell ou puder ler o ambiente do runtime. Evite `.env`, scripts de inicialização
ou perfis que injetem credenciais extras. Fixe executável, dependências, conta e
permissões fora do projeto. Ao trocar de identidade altere também o ID da conexão.
A identidade MCP é declarada pelo servidor. O AAG não autentica o binário ou o
titular do token e não impede ações externas ao runtime.

O leitor usa `READ_ONLY_MODE=true`. A lista `ENABLED_TOOLS` é calculada conforme o
perfil e comparada integralmente com o catálogo observado. A conexão de publicação
permanece no adaptador. Ela contém apenas leitura de destino, metadados de criação
se necessários e as mutações escolhidas. Não registre esse processo como servidor
livre do cliente. Para coleta nativa, configure somente uma conta de leitura com
projetos restritos no próprio Jira. O AAG não governa parâmetros escolhidos por
ferramentas nativas fora de seu serviço.

## Alcance da interoperabilidade

A referência estática é [mcp-atlassian em fdcec2e](https://github.com/sooperset/mcp-atlassian/blob/fdcec2e0ef46613ab7a4116a59278321592746a1/src/mcp_atlassian/servers/jira.py).
O [filtro dessa revisão](https://github.com/sooperset/mcp-atlassian/blob/fdcec2e0ef46613ab7a4116a59278321592746a1/src/mcp_atlassian/servers/main.py#L345-L365)
depende da classificação das ferramentas e do contexto do servidor. Há conferência
também na chamada. Restrição de privilégios no destino continua essencial.
`jira_get_issue` admite dez comentários e atualização de histórico por padrão.
O adaptador desliga ambos e pede um número limitado de comentários somente quando
necessários. A descrição de `projects_filter` permite substituir a configuração,
embora a [implementação consultada](https://github.com/sooperset/mcp-atlassian/blob/fdcec2e0ef46613ab7a4116a59278321592746a1/src/mcp_atlassian/jira/search.py#L30-L45)
restrinja a busca também pelo filtro configurado. O cliente não expõe esse argumento.

| Operação | O que o adaptador exige |
| --- | --- |
| Criação individual | Tipo único de `jira_get_project_issue_types`, campos obrigatórios de `jira_get_create_fields`, pai existente e permitido, resposta com chave e releitura dos campos. Metadados de criação não provam que uma conta conservará as permissões remotas. |
| Atualização | Leitura com `text_format="plain"`, `complete=true`, sem mídia nem truncamento, permissão `update` e argumento condicional `expected_revision` aplicado atomicamente pelo servidor. |
| Novo comentário | Permissão `comment`, lista explícita de `comment_audiences` do destino, parâmetro booleano `public` e releitura com ID, corpo e visibilidade idênticos. |

O servidor de referência não oferece essa precondição de edição. Sua projeção
simplificada de [comentários](https://github.com/sooperset/mcp-atlassian/blob/fdcec2e0ef46613ab7a4116a59278321592746a1/src/mcp_atlassian/models/jira/comment.py#L81-L98)
também omite a visibilidade. Em solicitações do Jira Service Management, o parâmetro
`public` é específico ao público do comentário. Em itens comuns o mesmo argumento
pode seguir o fluxo normal de comentários. A presença desse parâmetro no esquema
é insuficiente para provar quem verá o texto. Nesses casos conserve
o rascunho. Os campos adicionais de garantia são demonstrados apenas pelo servidor
controlado do teste. Verifique separadamente que o servidor contratado realmente
cumpre essas garantias. Uma sessão não prova estabilidade de permissões, ausência
de concorrência ou execução única no destino.

A coleta focal e a comparação antes de publicar foram inspiradas pelos contratos de
[descoberta](https://github.com/jezreel8858/notebooklm-codebase-sync/blob/bec0d74951433af7d9985f642f61519d099ff766/.github/agents/source-discovery.agent.md)
e [publicação](https://github.com/jezreel8858/notebooklm-codebase-sync/blob/bec0d74951433af7d9985f642f61519d099ff766/.github/skills/jira-mcp-usage/references/publication-contract.md).
Os testes `test_jira_adapter.py` e `test_jira_stdio.py` usam respostas sintéticas
e processos locais. A homologação em uma instância descartável depende de autorização
própria e de registro do contrato, versões, identidade e privilégios desse ambiente.
