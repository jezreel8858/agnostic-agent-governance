# Revisar a integridade dos testes

Compare duas seleções explícitas em JSON. Execute a partir da raiz desta
distribuição com o comando instalado. O exemplo usa dados em memória.

~~~console
aag validate --kind test_snapshot --file examples/evolution/base.json
aag review-tests --base examples/evolution/base.json --candidate examples/evolution/candidate.json
~~~

A [base](../../examples/evolution/base.json) verifica a igualdade com 42.
O [candidato](../../examples/evolution/candidate.json) verifica apenas se o
resultado é verdadeiro e deixa de observar `cache.py`. Procure `less_specific`
e `inputs_reduced`. O valor 41 é um contraexemplo para o qual as duas
asserções discordam. A ferramenta não executa esse exemplo.

## Preparar uma comparação

Exporte no máximo 32 arquivos por lado, com caminhos relativos portáveis,
conteúdo UTF-8 de até 131.072 caracteres por arquivo e até 32 checks com
nome, inputs e `argv` opcional. Cada JSON admite até 4 MiB. Se usar controle
de versão, anote as duas revisões exatas e mantenha o mesmo escopo.
Inclua arquivos movidos dos dois lados. A CLI lê os JSON indicados, sem
invocar Git, filtros, processadores de testes ou imports dos alvos.

O analisador Python compara definições `test*` pela árvore sintática sem
localização e sem o nome da função. Usa o caminho e o nome qualificado para
distinguir corpos iguais e tenta o nome qualificado quando o corpo muda.
Examina testes de módulo e métodos de classe, asserções, casos literais
parametrizados, marcadores de skip e xfail e supressão de falhas.
Verifica também mudanças de comando, checks ausentes e inputs reduzidos.
Para outras linguagens utiliza apenas padrões textuais e marca o resultado
como parcial. A estrutura dinâmica de fixtures, plugins e geradores de casos
pode escapar à análise. Código inválido, complexo ou truncado exige revisão.
O relatório limita os achados a 128, com indicação de truncamento.

### Conferir a descoberta de métodos

- `collection_disabled` identifica uma nova atribuição literal
  `__test__ = False` no módulo ou na classe. Confira a linha indicada, mesmo
  quando as asserções continuam intactas. O marcador pode desativar a coleta
  pelo pytest. O executor do unittest pode se comportar de outra forma.
- `discovery_changed` indica suspeita de perda de descoberta. Por exemplo,
  trocar `TestPrice` por `Price` pode retirar `test_total` da coleta padrão do
  pytest. Trocar por `TestAmount` preserva a convenção. A análise reconhece
  `__test__ = True` explícito e bases visíveis de `unittest.TestCase` ou
  `IsolatedAsyncioTestCase`, inclusive aliases de importação simples.
- A lacuna `uncertain_collection` pede revisão da configuração. Pode ocorrer
  com `__test__` calculado, uma classe sem prefixo `Test` cuja base não é
  reconhecida ou um construtor próprio em uma classe comum do pytest.

Confira os padrões locais, como `python_classes`, e os plugins do projeto.
A análise não carrega a configuração do executor, não resolve herança externa
e não importa o código. Renomear uma classe e alterar o corpo do método ao
mesmo tempo pode impedir a correspondência estrutural.

### Interpretar o resultado

`structure` identifica uma diferença observada. `suspicion` pede investigação.
Reformatação e renomeação podem preservar o comportamento. Confirme o
impacto com uma falha que o teste anterior detectava, dentro do escopo
autorizado. `no_signals` não comprova equivalência e `inconclusive` devolve
código 1. Quando não for possível validar os dois snapshots, os digests
ficam nulos e `gaps` indica o motivo. Achados por si só não bloqueiam a
execução pela política.

## Conferir uma proposta delimitada

`aag task inspect ID --revision N` usa os arquivos de teste reconhecidos pelos
nomes de caminho, a imagem anterior conferida por hash e os checks da proposta
anterior, se existir. O orçamento por par é de 128 KiB nessa visão. Se o
conteúdo original já mudou, use snapshots explícitos e consulte as lacunas
em `test_integrity.gaps`. Dados de código ficam na inspeção local. A
orientação de plano inclui a classificação e os motivos.

Para uma requisição de operação já delimitada, use `aag risk --file PEDIDO.json`.
Confira separadamente `decision.status` e `risk.recommendations`.

| Perfil | Orientação |
| --- | --- |
| `low` | Responder à leitura delimitada diretamente com a fonte ou verificação pertinente. |
| `standard` | Confirmar escopo e aceite, conferir testes focais e suas evidências. |
| `high` | Investigar falhas e incertezas, pedir revisão reforçada e verificar compatibilidade e recuperação. |

Efeito externo, controles indisponíveis, migração declarada, evidência incerta
e sinais nos testes elevam o perfil. Nomes de arquivos de política, configuração,
persistência, contratos e integração são indícios adicionais, com possíveis
falsos positivos e negativos. Nenhum perfil autoriza uma operação, transfere
aprovação ou dispensa um controle. Um plano ou relato pode indicar risco
adicional. A política e o contexto observado continuam decidindo cada efeito.
