# Instalar e escolher os caminhos locais

## Instalação a partir do repositório

A base requer Python 3.12 ou posterior; a matriz inicial verifica 3.12 e 3.13.
Use um ambiente virtual destinado à ferramenta. A partir da raiz do checkout:

```console
python -m pip install .
aag --help
```

Para incluir o transporte MCP:

```console
python -m pip install ".[mcp]"
```

Para contribuir, use `python -m pip install -e ".[dev,mcp]"` no ambiente de
desenvolvimento. O runtime não depende desse modo editável.

O [uv](https://docs.astral.sh/uv/guides/tools/) é uma alternativa de instalação
isolada. O pacote também pode ser instalado por ferramentas Python
convencionais; o AAG não exige que `uv` esteja disponível ao executar a CLI.
Não há publicação automática em PyPI nesta entrega.

## Verificar o artefato distribuível

O build gera um wheel com os contratos e o pack incluídos:

```console
python -m pip install build
python -m build --wheel
```

Instale o wheel de `dist/` em um ambiente separado. Execute `aag --help` e
inicialize um workspace fora do checkout. O CI realiza essa verificação nas
plataformas suportadas, usando o pacote instalado e não apenas os imports
do código-fonte.

## Máquina corporativa ou unidade do sistema indisponível

Escolha uma raiz de runtime gravável e autorizada, fora do projeto consumidor.
Exemplos de sintaxe; substitua os caminhos pelos diretórios disponíveis:

```console
aag --workspace D:/projects/demo --runtime-dir D:/aag-runtime doctor --probe
```

```console
aag --workspace /data/projects/demo --runtime-dir /data/aag-runtime doctor --probe
```

Não é necessário instalar um shell Unix no Windows nem manter um `.sh` como
parte da execução. A resolução de paths e os efeitos de referência usam as
APIs da plataforma.

`--runtime-dir` redireciona os arquivos operacionais do AAG. A instalação do
Python, do ambiente virtual e do gerenciador de pacotes tem caminhos próprios.
Se também estiverem bloqueados, configure-os antes da instalação. O `uv`
documenta `UV_TOOL_DIR`, `UV_TOOL_BIN_DIR`, `UV_PYTHON_INSTALL_DIR` e
`UV_INSTALL_DIR`; consulte sua
[referência de armazenamento](https://docs.astral.sh/uv/reference/storage/).

Não altere permissões corporativas para satisfazer um default da ferramenta.
Um destino explícito inacessível produz erro e não causa uma tentativa
silenciosa em outra unidade.

## Persistir a configuração

Use `AAG_RUNTIME_DIR` com caminho absoluto ou o campo `runtime_dir` de uma
configuração local TOML. A [referência de configuração](../reference/configuration.md)
explica precedência, caminhos relativos e a separação entre configuração
da máquina e manifesto versionado do projeto.
