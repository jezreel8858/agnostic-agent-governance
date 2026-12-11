# Referência de configuração

Existem duas configurações com responsabilidades distintas: o manifesto do
projeto, que pode ser versionado, e a configuração local de paths da máquina.

## Manifesto do projeto

Arquivo: `.aag/project.yaml`, criado por `aag --workspace PATH init`.

```yaml
schema_version: "1"
project_id: example-project
pack: software-engineering
checks:
  focused-tests:
    argv: ["{python}", "-m", "unittest", "test_calculator.py"]
    timeout_seconds: 30
```

| Campo | Contrato |
|---|---|
| `schema_version` | String `"1"`. |
| `project_id` | Identificador não vazio, de até 128 caracteres. |
| `pack` | `software-engineering` nesta entrega. |
| `checks` | Mapa opcional de até 64 verificações nomeadas; default vazio. |
| `checks.<name>.argv` | Lista de 1 a 128 argumentos; execução sem shell implícito. |
| `checks.<name>.timeout_seconds` | Inteiro de 1 a 300; default 30. |

O argumento exatamente igual a `{python}` é substituído pelo interpretador
do processo AAG. A aplicação resolve `argv`, timeout e digest da configuração
antes da aprovação de `process.execute`. Mudar o manifesto depois de preparar
uma tentativa invalida a configuração vinculada; prepare e revise um novo
pedido.

Em uma tarefa bounded-change, a proposta referencia esses mesmos checks e
declara `inputs` para evidência. O serviço inclui `.aag/project.yaml` no
manifesto unido e vincula as entradas antes do aceite. Alterar configuração,
código ou testes abrangidos exige avaliar uma nova proposta; um comando com
o mesmo nome não herda autorização sobre outro conteúdo.

Um comando configurado é confiável pelo operador e herda suas permissões do
SO. A lista de argumentos evita a interpretação de uma string por um shell;
ela não oferece sandbox para o programa iniciado.

O manifesto não contém os diretórios absolutos de estado ou cache da máquina.
O AAG não sobrescreve um manifesto existente ao repetir `init`.

## Configuração local

O arquivo local é TOML e aceita `runtime_dir`:

```toml
runtime_dir = "D:/aag-runtime"
```

A localização desse arquivo segue a ordem:

1. `--config PATH`.
2. `AAG_CONFIG_FILE`, com caminho absoluto.
3. `config.toml` no diretório de configuração de usuário fornecido por
   `platformdirs` para `agnostic-agent-governance`.

Uma configuração explícita ausente ou inválida produz erro. Campos não
reconhecidos também são rejeitados. A precedência de valores não torna válido
um arquivo de configuração malformado.

## Precedência da raiz de runtime

1. `--runtime-dir PATH`.
2. `AAG_RUNTIME_DIR`, com caminho absoluto.
3. `runtime_dir` na configuração local TOML.
4. Defaults da plataforma.

Um path relativo recebido pela CLI é resolvido contra o diretório de invocação.
Um path relativo no TOML é resolvido contra o diretório do próprio TOML.
Variáveis de ambiente exigem caminhos absolutos.

| Origem | Estado | Cache | Temporários de runtime | Logs |
|---|---|---|---|---|
| Raiz explícita `R` | `R/state` | `R/cache` | `R/tmp` | `R/logs` |
| Plataforma | `user_state_path` | `user_cache_path` | cache + `tmp` | estado + `logs` |

O namespace da aplicação é `agnostic-agent-governance`, sem um subdiretório
extra de autor. A consulta de paths informa a origem como `argument`,
`environment`, `local_config` ou `platform`. Esses defaults seguem a
[biblioteca platformdirs](https://platformdirs.readthedocs.io/en/stable/platforms.html).

## Estado de workspace

Cada raiz física de workspace recebe um namespace próprio em
`state/workspaces/<digest>/runs.sqlite3`. Clones e worktrees em raízes distintas
não compartilham automaticamente tentativas. Mover o diretório produz outra
identidade local; não há migração automática de estado nesta entrega.

Tarefas e seus runs compartilham esse estado. Um lock local entre processos
serializa operações e observações governadas no workspace. Todos os clientes
precisam usar a mesma configuração de runtime para compartilhar essa
coordenação; apontar outra raiz de estado não cria coordenação entre bancos.

O schema do banco é migrado automaticamente de v1 para v2 ao abrir o
`RunStore`, de forma aditiva e preservando runs e eventos. Isso é diferente
de mover o estado entre identidades de workspace. O runtime antigo da
fundação aceita somente v1 e recusará um banco já migrado para v2; não há
downgrade automático. Preserve uma cópia anterior antes de testar retorno
à versão antiga, sem substituir estado em uso por outro processo.

O serviço de execução rejeita runtime dentro do workspace consumidor.
Staging de uma atualização autorizada pode usar um arquivo temporário no diretório
do alvo para realizar sua substituição. Esse staging não é o banco, cache nem
um temporário geral da aplicação.

Não use o SQLite como armazenamento compartilhado entre máquinas por uma
pasta de rede. A base coordena processos locais; não oferece locking
distribuído.
