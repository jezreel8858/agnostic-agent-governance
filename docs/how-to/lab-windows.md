# Instalar o candidato do Lab no Windows x64

Este guia usa o wheel `development` do CI para qualificação isolada.
Para uso diário, consulte a [instalação pelo índice ou kit offline](installation.md).
O nome do wheel também é usado no [workflow oficial](releases.md). Confira
a origem e o digest da execução selecionada, mesmo se a versão for a mesma.

Use uma conta comum, Git e **Python externo 3.12 ou 3.13** com `venv` e
`pip`. Não é necessário clonar o repositório nem usar PowerShell. O Python
privado do instalador standalone não é um ambiente para instalar extras.
Sem um Python externo autorizado, deixe o teste do wheel e dos SDKs pendente.
Preserve `D:\AAG-HML` e mantenha o candidato fora do PATH global.

## Escolher a prova

1. Em [Actions](https://github.com/jezreel8858/agnostic-agent-governance/actions/workflows/ci.yml),
   abra a execução correspondente à revisão aprovada. Aguarde o **sucesso global**.
   O job final só disponibiliza o candidato após conferir as provas da mesma
   tentativa e o wheel do Windows com Python 3.13. Os arquivos `ci-wheel-*` e
   `ci-proof-*` são intermediários e não servem para homologação.
2. Em `Artifacts`, baixe `aag-0.4.0-lab-candidate-<run_id>-<run_attempt>`.
   Confira a execução e a tentativa que produziram o arquivo. A candidata
   0.4.0 é um build `development` de qualificação sem assinatura ou publicação
   oficial. Aceite somente o workflow, o código e a origem que você revisou.
3. Use uma pasta nova, privada, fora dos checkouts. Se `D:\AAG-LAB-040`
   já existir, pare e confira seu conteúdo antes de escolher outro caminho.
   Em um terminal novo, execute **um** dos roteiros abaixo, por etapas.
   Extraia pelo Explorador apenas os três arquivos do ZIP diretamente em
   `packages` na pausa indicada.
4. Antes de instalar, confira `candidate.json`. Exija o wheel indicado abaixo,
   versão 0.4.0, `kind=development`, `purpose=qualification`, `run_id` e
   `run_attempt` corretos.
   Em PR, `pr_head_sha` identifica a ponta da branch e `tested_sha` identifica
   o commit de merge sintético testado pelo Actions. Compare cada um com
   a respectiva revisão no GitHub. O SHA-256 calculado precisa coincidir com
   `sha256` e `SHA256SUMS`. Interrompa se houver qualquer divergência.
   O hash acompanha o arquivo e comprova consistência, sem autenticar o autor.

Os exemplos usam o launcher `py -3.13`. Para 3.12 troque por `py -3.12`.
Se não houver launcher, informe o caminho do `python.exe` autorizado.
Instalar os extras pode exigir acesso ao índice de pacotes da organização.
Para provisionar sem rede, obtenha antes todas as dependências compatíveis e
acrescente `--no-index --find-links "D:/AAG-LAB-040/packages"` ao `pip install`.
Depois da instalação, a campanha offline e o simulador dispensam rede e login.

## CMD

```bat
git --version
py -3.13 --version
mkdir D:\AAG-LAB-040
cd /d D:\AAG-LAB-040
mkdir packages runtime
set "AAG_LAB_HOME=D:\AAG-LAB-040\runtime"
set "PY=D:\AAG-LAB-040\venv\Scripts\python.exe"
set "AAG=D:\AAG-LAB-040\venv\Scripts\aag.exe"
set "WHEEL=D:\AAG-LAB-040\packages\agnostic_agent_governance-0.4.0-py3-none-any.whl"
```

Extraia os três arquivos em `packages` e confira os metadados e o hash.

```bat
type packages\candidate.json
type packages\SHA256SUMS
certutil -hashfile "%WHEEL%" SHA256
```

Se `certutil` estiver bloqueado, use `py -3.13 -m pip hash "%WHEEL%"`.
Só prossiga depois de conferir os três valores.

```bat
py -3.13 -m venv venv
"%PY%" -m pip install "%WHEEL%[lab]"
"%PY%" -m pip check
"%PY%" -I -c "import aag,sys; print(sys.executable, aag.__file__)"
echo %AAG%
"%AAG%" --version
"%AAG%" distribution
"%AAG%" lab doctor
"%AAG%" lab skill
"%AAG%" lab run --suite offline --seed 43 --format human
"%AAG%" lab result
"%AAG%" lab insights
```

## Git Bash

```bash
git --version
py -3.13 --version
mkdir /d/AAG-LAB-040
cd /d/AAG-LAB-040
mkdir packages runtime
export AAG_LAB_HOME='D:/AAG-LAB-040/runtime'
PY='D:/AAG-LAB-040/venv/Scripts/python.exe'
AAG='D:/AAG-LAB-040/venv/Scripts/aag.exe'
WHEEL='D:/AAG-LAB-040/packages/agnostic_agent_governance-0.4.0-py3-none-any.whl'
```

Extraia os três arquivos em `packages` e confira os metadados e o hash.

```bash
cat packages/candidate.json packages/SHA256SUMS
sha256sum "$WHEEL"
(cd packages && sha256sum -c SHA256SUMS)
```

Só prossiga se a verificação passar e o valor também coincidir com `sha256`.

```bash
py -3.13 -m venv venv
"$PY" -m pip install "$WHEEL[lab]"
"$PY" -m pip check
"$PY" -I -c "import aag,sys; print(sys.executable, aag.__file__)"
echo "$AAG"
"$AAG" --version
"$AAG" distribution
"$AAG" lab doctor
"$AAG" lab skill
"$AAG" lab run --suite offline --seed 43 --format human
"$AAG" lab result
"$AAG" lab insights
```

## Conferir e prosseguir

Confirme que o interpretador, o módulo e o executável vêm de `venv`. Espere
`0.4.0`, `development`, Git e MCP presentes, a skill `homologate-aag` e,
no corpus desta candidata, 31/31 casos aplicáveis aprovados. Confira o ID,
`context.version` e `metrics` em `result`. A ausência dos SDKs é esperada.
Se a política desabilitar o Lab, respeite-a. O produto pode operar sem o Lab.

Continue no [roteiro de reteste, simulador e pilotos](lab.md#reteste-de-uma-falha-conhecida).
No mesmo terminal substitua o comando inicial `aag` por `"%AAG%"` em CMD ou
`"$AAG"` em Git Bash. Em um novo terminal, redefina as variáveis do roteiro,
inclusive `AAG_LAB_HOME`. Não ative a venv globalmente.

As [campanhas comerciais da 0.4.0](../roadmap.md#evidências-da-040) permanecem
suspensas. Uma prova de provedor exige autorização separada. Quando houver
essa autorização, instale apenas o extra correspondente na venv
de teste. O exemplo usa Copilot. Para outro teste substitua `lab-copilot` por
`lab-codex` ou `lab-claude` em uma instalação isolada e troque `--provider copilot`
por `--provider codex` ou `--provider claude`. Não mude o ambiente de
uma campanha que ainda precisa retomar. O diagnóstico pode consultar o serviço.

```bat
"%PY%" -m pip install "%WHEEL%[lab-copilot]"
"%PY%" -m pip check
"%AAG%" lab doctor --provider copilot
```

```bash
"$PY" -m pip install "$WHEEL[lab-copilot]"
"$PY" -m pip check
"$AAG" lab doctor --provider copilot
```

### Codex no Windows

Para a [prova sem credenciais](../reference/lab-evidence.md#compatibilidade-do-codex-sem-credenciais),
use uma venv de teste separada. O diagnóstico com provedor consulta uma conta
e pertence à etapa posterior. Preserve as evidências e o perfil pessoal.

Para repetir C01-R2-D1 em um Windows pessoal, instale a revisão em teste com
`[lab-codex,dev]` na nova venv. Na raiz dessa revisão, use o Python da venv
sem definir chaves. Execute somente o cenário nativo neste perfil.

```console
python -m pytest -q -s tests/integration/lab_codex_compatibility.py::test_windows_user_profile
```

O teste usa a pasta real que o Windows devolve por `SHGetKnownFolderPath`
com `FOLDERID_Profile`. Mesmo com `HOME` e `USERPROFILE` privados, o SDK
pode descobrir e ler documentos em `.agents\skills`. A prova preserva o
inventário original e não cria fixtures no perfil pessoal. Confira os totais
de descoberta e habilitação. Se houver skills elegíveis, a segunda leitura
deve manter o total descoberto, com zero habilitadas e zero erros. Confira
`close OK` e `discard OK`. As preferências transitórias ficam exclusivamente
na área descartável. Um bloqueio requer investigação sem alterar as skills.

Na modalidade de API, deixe o Lab criar `lab\.codex` e `lab\tmp` a cada
job. Não prepare as pastas à mão, não use junções e não altere as variáveis
globais do Windows. A separação evita o aviso de aliases quando o perfil
está sob a raiz temporária do filho. Uma opção incompatível pode encerrar
o servidor independentemente desse aviso. Consulte os
[códigos de diagnóstico e as modalidades de login](lab.md#isolamento-e-diagnóstico-do-codex).

## Remover só o candidato

Feche os clientes de teste. Para cada ID anotado, confira `result` e guarde
privadamente as evidências necessárias fora da pasta descartável. Execute
uma linha por vez. Substitua `ID_DA_CAMPANHA` pelo ID exato antes de prosseguir.
`clean` preserva o relatório. Execute a última linha só quando puder expurgá-lo.

```bat
set "LAB_ID=ID_DA_CAMPANHA"
"%AAG%" lab result --id "%LAB_ID%"
"%AAG%" lab clean --id "%LAB_ID%"
"%AAG%" lab clean --id "%LAB_ID%" --purge
```

```bash
LAB_ID='ID_DA_CAMPANHA'
"$AAG" lab result --id "$LAB_ID"
"$AAG" lab clean --id "$LAB_ID"
"$AAG" lab clean --id "$LAB_ID" --purge
```

Se o Lab recusar a limpeza, preserve a pasta e [verifique sua integridade](lab.md#privacidade-retenção-e-reversão).
Após a limpeza, remova os perfis descartáveis na IDE e feche o terminal para
descartar as variáveis da sessão. Confira os caminhos e, pelo Explorador,
exclua apenas `venv`, `runtime` e `packages` desta instalação quando não houver
outros arquivos ou campanhas a manter. Retire a pasta vazia `D:\AAG-LAB-040`.
Nenhuma reversão exige modificar Git, credenciais, MCP real, perfis pessoais
ou a instalação corporativa.
