# ADR 0016 — Instalador por usuário com runtime privado para Windows x64

**Decisão para a próxima distribuição.** Complementa o
[ADR 0014](0014-python-distribution.md) e reutiliza o
[ADR 0015](0015-onboarding.md). O wheel e os dois perfis de kit continuam disponíveis.

## Evidência e motivação

O piloto com Copilot no IntelliJ relatou uma instalação via uv e a necessidade
de preparar diretórios locais, ferramentas, skills e várias raízes. O mantenedor
solicitou eliminar o pré-requisito de Python e o bootstrap manual da primeira
skill. Não há aqui contagem validada de máquinas bloqueadas, autorização da TI
para executar um EXE ou medição de produtividade em IDE. O novo canal é opcional.
A instalação por terminal e a preparação de Python pela TI continuam úteis em
ambientes que restringem executáveis locais.

## Decisão

O [Inno Setup](https://jrsoftware.org/inno-setup/downloads) 7.1.1 x64 cria um
assistente nativo por usuário e registra o desinstalador no Windows.
A [licença](https://jrsoftware.org/files/is/license.txt) permite redistribuição
sob condições de preservação de créditos, endereços e identificação de mudanças.
Mantemos os créditos do Inno e seu compilador fora do produto instalado.
O launcher de console usa o .NET Framework 4.8 da máquina. O build fixa
[o compilador Microsoft Roslyn](https://www.nuget.org/packages/Microsoft.Net.Compilers.Toolset/4.14.0)
e o Inno por versão, assinatura e SHA-256. O launcher inicia o Python real
com argumentos e fluxos do cliente, mantém o processo em um Job Object
do Windows e reserva a leitura da instalação até a saída do filho.

O wheel candidato é único. O [preparador](../../../scripts/windows_runtime.py)
verifica a distribuição embarcável da PSF e a árvore fechada de wheels Windows
do perfil MCP, conservando metadados e recursos. O CPython 3.14.11 foi escolhido
porque a correção 3.13.18 saiu só em fonte. A [referência do runtime](../../reference/windows-runtime.md)
detalha isolamento, redistribuição nativa, licenças e manutenção. O interpretador
privado preserva `sys.executable`, os recursos e os subprocessos já usados pelo
produto. Congelar o programa acrescentaria tratamento específico para esses
casos. A distribuição privada aumenta tamanho, custo de prova e responsabilidade
por atualizações de segurança. A manutenção do AAG precisa acompanhar os avisos
da PSF, componentes nativos e dependências e reconstruir o instalador quando necessário.

## Fronteiras e recuperação

O assistente apresenta escolhas. O adaptador do wheel inspeciona o destino,
confere digests, usa setup, o contrato de estado e os mecanismos de lock e de
onboarding. A primeira máquina pode receber skills antes da seleção de projetos.
A seleção do workspace, o registro do servidor e as aprovações continuam no
fluxo da IDE. A configuração e o estado ficam separados dos demais gerenciadores.
Migração explícita copia dados compatíveis a frio para um destino separado.

Uma candidata fica em diretório próprio. Antes da ativação são conferidos o
inventário, o contrato de estado, o SQLite e um teste offline com transporte real.
O seletor local é substituído de forma atômica. O journal ajuda a recuperar uma
troca interrompida. O conjunto completo de arquivos do Windows e do host não
constitui uma transação única. A reversão seleciona a última versão compatível
e preserva o banco. Manter versões e backups custa espaço adicional.
O modelo pressupõe uma pasta pessoal protegida pelo sistema operacional.
Um atacante com escrita na conta pode substituir os próprios programas e recibos.

## Promoção e responsabilidade

O mantenedor e os responsáveis pelo ambiente protegido controlam a identidade
de assinatura e a aprovação de release. O perfil comum segue disponível enquanto
o ambiente de assinatura estiver pendente. O perfil assinado requer Authenticode
com timestamp para launcher, desinstalador e instalador, prova do EXE final
em outro worker e selagem com o mesmo wheel. Os checks de PR usam um artefato
identificado de desenvolvimento. Consulte [releases](../../how-to/releases.md)
e o [roteiro de homologação](../../how-to/windows-installer.md).
