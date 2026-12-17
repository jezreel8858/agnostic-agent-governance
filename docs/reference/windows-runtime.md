# Runtime privado do instalador Windows x64

## Versão e proveniência

Em 16/12/2026, o último binário 3.13 para Windows era o 3.13.17.
A [correção de segurança 3.13.18](https://www.python.org/downloads/release/python-31318/)
saiu apenas em código-fonte. Por isso, o instalador usa o
[CPython 3.14.11 embarcável x64 da PSF](https://www.python.org/downloads/release/python-31411/).
A validação dessa combinação se limita ao instalador Windows. Os kits com
Python do operador continuam com sua própria matriz.

O [preparador](../../scripts/windows_runtime.py) baixa o ZIP exato e
confere SHA-256, inclusive no cache. Antes de iniciar o interpretador,
confere Authenticode no executável, em `python314.dll` e nas duas DLLs
`vcruntime140*`, com publicadores PSF e Microsoft, respectivamente.
O hash do ZIP e as assinaturas internas são verificações complementares.
O [inventário SPDX da PSF](https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip.spdx.json)
descreve o artefato de origem. Seu URL e SHA-256 ficam no manifesto.
A relação dos arquivos efetivamente distribuídos vem do build do AAG.

A [lista fechada](../../packaging/windows/runtime-lock.json) traz URLs do
PyPI, versões, licenças declaradas e SHA-256 de cada wheel do perfil MCP.
O único wheel do AAG vem do estágio de build do candidato. O preparo extrai
os arquivos diretamente, conserva metadados e não gera scripts com caminhos
do agente. No interpretador privado, `packaging` 26.4, também fixado por hash
e usado apenas no build, verifica tags de plataforma, ABI, versões, extras,
marcadores e a árvore transitiva completa. O preparo recusa dependências
ausentes ou excedentes. Não há resolvedor ou download durante a instalação.

## Isolamento e checks

Conforme a [orientação de distribuição embarcada](https://docs.python.org/3.14/using/windows.html#the-embeddable-package),
bibliotecas de terceiros acompanham o produto. O
[arquivo de caminhos](https://docs.python.org/3.14/library/sys_path_init.html#pth-files)
`python/python314._pth` inclui somente a biblioteca padrão compactada, a pasta
do interpretador, `../packages`, `../packages/win32` e `../packages/win32/lib`.
Não há `import site`. O preparo omite a inicialização por `pywin32.pth`, os
executáveis e os scripts de pós-instalação de pywin32. Copia as duas DLLs
necessárias para junto de `python.exe`. O teste confirma a origem privada
dos módulos usados pelo transporte.

`{python}` em checks aponta para o interpretador do AAG. Se um check precisar
de dependências do projeto, use o caminho do interpretador aprovado do próprio
projeto no `argv` configurado. Para um script local que usa somente a biblioteca
padrão, é possível selecionar explicitamente a pasta do projeto no processo
do check. Nunca acrescente o checkout ao `._pth`. O isolamento de imports
não restringe permissões de processos filhos.

## Condições para redistribuição

Antes da promoção, o mantenedor deve conferir o direito de distribuir o
produto, os binários, o compilador e as bibliotecas incluídas. Guardar
`AVISOS.txt`, `python/LICENSE.txt` e as licenças originais nas pastas
`packages/*.dist-info`. O build verifica a presença dos avisos por dependência.
A lista de licenças declaradas orienta a revisão, sem substituir a inspeção
de bibliotecas vinculadas e condições dos fornecedores.

- A [licença da PSF](https://docs.python.org/3.14/license.html) exige preservar
  avisos e indicar alterações. O ajuste local no arquivo de caminhos consta
  de `AVISOS.txt`. O ZIP inclui as condições adicionais do código Microsoft
  para Windows. A instalação interativa apresenta esses termos. Em modo
  silencioso, a organização deve obter o aceite aplicável antes da implantação.
- Conservam-se as DLLs do ZIP oficial. Não se instala o Visual C++ Redistributable
  na máquina. Não importar DLLs de outra instalação sem verificar os
  [direitos de redistribuição da Microsoft](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files?view=msvc-170).
  As condições incluem preservar avisos, respeitar as marcas e os limites de
  distribuição para plataformas Microsoft.
- A PSF inclui OpenSSL 3.5.10, libffi 3.4.4 e
  [SQLite 3.50.4](https://www.sqlite.org/copyright.html). O wheel Windows de
  [cryptography](https://cryptography.io/en/latest/installation/#building-cryptography-on-windows)
  também contém código vinculado estaticamente. Conferir atualizações de ambos
  os canais. Preservar os termos Apache, MIT, BSD e PSF aplicáveis.
- O código do [certifi](https://pypi.org/project/certifi/2026.11.20/) é
  entregue sem alterações, com a licença e os fontes correspondentes em
  `packages/certifi`, conforme a [MPL 2.0](https://www.mozilla.org/en-US/MPL/2.0/FAQ/).
  O instalador não importa raízes no Windows.

## Manutenção

Em cada atualização de segurança, verificar a página da PSF, o inventário
nativo e os avisos das dependências. Resolver em ambiente de build Windows
x64 com o Python de destino, perfil MCP e somente wheels. Conferir os
artefatos do PyPI e hashes antes de alterar a lista fechada em revisão.
Atualizar também nomes das DLLs e do arquivo de caminhos se mudar a série
do Python. Reexecutar os [testes do preparador](../../tests/unit/test_windows_runtime.py)
e a [prova pelo launcher instalado](../../scripts/windows_runtime_check.py).
Um Python de sistema atualizado não corrige o runtime privado. Entregar
um novo instalador pelo processo de [release](../how-to/releases.md).
