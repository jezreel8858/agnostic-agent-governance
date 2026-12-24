# Publicar uma versão do AAG

O [workflow de release](../../.github/workflows/release.yml) exige disparo
manual em `main` protegida. Um PR permite revisar e testar o mecanismo.
A criação de tag e a publicação dependem de autorização própria. O operador
deve conferir as proteções reais abaixo antes do primeiro disparo.

## Distribuição prevista para a 0.4.0

O perfil escolhido é `standard`. Confira os 11 arquivos esperados pelo
[verificador da release](../../scripts/release.py) antes da promoção.

| Conteúdo | Arquivos |
| --- | --- |
| Wheel para o PyPI e GitHub Releases | `agnostic_agent_governance-0.4.0-py3-none-any.whl` |
| Kits Windows x64 para CPython 3.12 | `aag-0.4.0-windows-x64-py312-minimal.zip` e `aag-0.4.0-windows-x64-py312-mcp.zip` |
| Kits Windows x64 para CPython 3.13 | `aag-0.4.0-windows-x64-py313-minimal.zip` e `aag-0.4.0-windows-x64-py313-mcp.zip` |
| Inicialização e pack completo de cinco skills | `aag-initialize-skill-0.4.0.zip` e `aag-skills-0.4.0.zip` |
| Evidência, identificação, notas e integridade | `compatibility.json`, `release.json`, `release-notes.md` e `SHA256SUMS` |

Somente o workflow protegido produz o wheel oficial com proveniência
`release` e sela o conjunto. O [artefato do CI](lab-windows.md) serve à
qualificação. Seu `candidate.json` externo identifica o SHA testado e o
HEAD do PR separadamente. Mesmo com nome e versão iguais, o wheel
`development` tem origem própria. Confira os hashes de cada build.
O resultado de um piloto não autoriza publicação.

## Preparar o canal

1. Restrinja alterações de `main`, workflows e scripts de distribuição a
   mudanças revisadas, com checks obrigatórios, sem force push ou exclusão.
   Proteja criação, alteração e exclusão das tags `v*`. Restrinja os atores
   que podem disparar workflows e mantenha as permissões padrão em leitura.
2. Configure os environments `github-release` e `pypi` para implantações
   **somente da branch protegida main**, com revisores autorizados, sem
   bypass administrativo. Por padrão, habilite `Prevent self-review` para
   exigir aprovação por outra pessoa autorizada. Habilite a imutabilidade
   de releases se disponível.
   Confira se o plano e a visibilidade do projeto permitem aplicar as
   [proteções de ambiente](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments).
   A presença do nome no YAML não prova a configuração. Sem controle efetivo,
   mantenha o disparo desabilitado até obter proteção equivalente.
3. No PyPI, confirme disponibilidade e titularidade do nome
   `agnostic-agent-governance`. Para o primeiro envio, registre um
   [publicador pendente](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/).
   Em projeto existente, configure um Trusted Publisher. Em ambos, informe
   owner `jezreel8858`, repositório `agnostic-agent-governance`, workflow
   `release.yml` e environment `pypi`. Restrinja outras origens de publicação.
   O job `pypi` usa [OIDC](https://docs.pypi.org/trusted-publishers/using-a-publisher/)
   de curta duração. Apenas ele recebe `id-token: write`. Somente `stage` e
   `announce` escrevem em Releases via token do próprio job.
4. Verifique os SHAs das actions ao atualizá-las. Revise mudanças de
   dependências de build e do índice público usado na preparação. O CI
   usa os mesmos ensaios de instalação, com builds de desenvolvimento,
   sem acesso aos passos de publicação.

## Exceção para mantenedor único

Enquanto houver apenas um mantenedor autorizado, ele pode iniciar e aprovar
manualmente a mesma execução de release. Para esse caso, mantenha
`Required reviewers` com o mantenedor nos dois environments e desabilite
`Prevent self-review`. Isso não é aprovação independente nem autoriza
aprovação automática por agente. Registre a exceção e confira a revisão,
os checks, o run e os digests antes de cada aprovação manual.

Mantenha todas as demais proteções: somente `main` protegida, sem bypass
administrativo, tags protegidas contra alteração e exclusão, permissões
mínimas e Trusted Publishing. Restrinja a criação de tags aos responsáveis
com acesso de escrita autorizado. Quando houver outro responsável apto,
restabeleça `Prevent self-review` e a aprovação por pessoa distinta.

## Escolher a versão e criar a tag autorizada

`project.version` em [pyproject.toml](../../pyproject.toml) é a única fonte
mantida à mão. Use SemVer estável compatível com PEP 440. Eleve major para
ruptura, minor para funcionalidades e patch para correções compatíveis.
Em 0.x, documente também rupturas em versões minor. Atualize o
[changelog](../../CHANGELOG.md), confira tags e destinos e nunca reutilize
um número publicado. Pack, contratos, SQLite, protocolo MCP e commit têm
identidades independentes.

Com as mudanças revisadas em `main`, confira os resultados da matriz de CI
da revisão exata. Em Bash, em checkout limpo, execute o trecho seguinte
**só com autorização para criar a tag e disparar a release**. Publique a
tag assinada conforme a política do mantenedor. Se já existir, confira
assinatura e commit e omita criação e push.

~~~bash
set -eu
git fetch origin --tags
git switch main
git merge --ff-only origin/main
test "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)"
test -z "$(git status --porcelain)"
tag=v$(python -c 'import tomllib; print(tomllib.load(open("pyproject.toml","rb"))["project"]["version"])')
git tag -s "$tag" -m "AAG $tag" HEAD
git verify-tag "$tag"
test "$(git rev-parse "$tag^{commit}")" = "$(git rev-parse HEAD)"
git push origin "refs/tags/$tag"
gh workflow run release.yml --ref main -f tag="$tag" -f profile=standard
~~~

## Escolher o perfil e proteger a assinatura Windows

O perfil padrão `standard` mantém wheel, quatro kits, dois ZIPs de skills,
relatórios e checksums. Ele rejeita qualquer EXE e dispensa a infraestrutura
de assinatura. No CI, a [validação Windows](../../.github/workflows/ci.yml)
gera um instalador de desenvolvimento sem assinatura. O
[artefato temporário do Actions](https://docs.github.com/en/actions/tutorials/store-and-share-data)
`aag-windows-x64-unsigned-development-RUN-TENTATIVA` contém esse executável
e `checks.json`. Confira o hash do EXE e o commit testado do run. Em
[`pull_request`](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request),
`GITHUB_SHA` identifica a revisão que combina o PR com a base. O artefato
de teste não é promovido. A release v0.2.0 continua sem instalador.

Use `-f profile=windows-signed` no lugar de `-f profile=standard` apenas
quando a publicação do [instalador](windows-installer.md) tiver autorização
própria. A configuração de assinatura ainda depende do mantenedor.

1. Proteja o environment `windows-signing` para a mesma `main` e workflow,
   com aprovação humana e sem bypass. Aplique as regras acima de revisão,
   inclusive o registro explícito de eventual exceção de mantenedor único.
   Configure uma variável pública de **repositório** `WINDOWS_SIGN_THUMBPRINT`
   com os 40 dígitos hexadecimais maiúsculos da impressão digital do
   certificado de assinatura de código aprovado. Configure a variável do
   **ambiente** `WINDOWS_TIMESTAMP_URL` com a URL HTTPS do serviço RFC 3161.
   Mantenha ambas estáveis durante todo o run e suas retomadas.
2. Provisione um runner Windows x64 efêmero e isolado, label `windows`,
   [grupo restrito](https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/manage-access)
   `aag-windows-signing`, exclusivo deste workflow em `main`. Aplique
   [isolamento do runner](https://docs.github.com/en/actions/reference/security/secure-use)
   também fora do YAML. Bloqueie acesso de PRs e outros workflows. Se o
   plano ou a conta não oferecerem esse controle, mantenha `standard`.
   Disponibilize no PATH o SignTool do SDK Windows aprovado, o certificado
   em `CurrentUser\My` e a chave não exportável em provedor protegido.
   Restrinja seu uso ao job aprovado. Não coloque chaves nos artefatos,
   no repositório, em variáveis ou em argumentos.
3. Antes de autorizar `sign`, confira o commit, a tag, o digest do wheel e
   as seis provas. O [job Windows](../../.github/actions/windows-installer/action.yml)
   usa esse mesmo wheel, assina o launcher antes do inventário e solicita
   ao Inno Setup assinatura com SHA-256 e carimbo de tempo antes de calcular
   o digest do EXE. Um novo worker hospedado, sem acesso à chave, compara
   esse hash e verifica [Authenticode](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.security/get-authenticodesignature),
   identidade e [carimbo de tempo](https://learn.microsoft.com/en-us/dotnet/api/system.management.automation.signature)
   antes de rodar o instalador.
4. Confira em `proof-windows-installer` os checks, digest do launcher e
   manifesto, signer, Python privado, tamanhos e tempos. Exija todas as
   provas do perfil, inclusive outra unidade local (W04). O job de
   desenvolvimento pode omitir W04 sem uma segunda unidade. A ausência
   de assinatura ou prova obrigatória interrompe o perfil assinado e não
   autoriza uma troca de perfil durante uma recuperação.

## Conferir o candidato

- O build confere repositório, evento, branch protegida, workflow,
  commit e tag. Exporta os fontes desse commit, gera `aag/contracts/build.json`
  e constrói um único wheel com as [ferramentas fixadas](../../.github/wheel-build.txt).
  A proveniência interna é uma declaração.
  Verifique o SHA-256 externo antes de confiar no arquivo recebido.
- Os seis jobs de prova instalam pelo nome via índice local com uv, pipx e
  pip e exercitam os perfis mínimo e MCP. Os jobs Windows x64 constroem e
  executam quatro kits. Para cada prova offline por kit ou wheelhouse,
  o CI e a release usam um Python descartável separado das ferramentas
  de build. Antes e depois do consumo, conferem a versão, a plataforma,
  o isolamento da venv e a presença exclusiva do pip. `seal` verifica os
  relatórios, hashes e wheel de cada kit.
- Em cada job, o Python do wheel mínimo instalado pelo pip gera
  `aag-initialize-skill-<versão>.zip` e `aag-skills-<versão>.zip`.
  A primeira distribuição contém a [skill autônoma](initialize-aag.md).
  A segunda inclui todas as skills e referências do manifesto do pack.
  Os caminhos começam no diretório canônico de cada skill e os textos são
  UTF-8 com LF. `seal` compara os hashes das seis execuções com os bytes
  esperados a partir do wheel. Divergências bloqueiam o selo. Apenas uma
  cópia verificada de cada arquivo integra os assets do GitHub. A versão
  nos nomes é a do pacote Python. A release original v0.2.0 não contém esses ZIPs.
- Compare `compatibility.json`, `release.json`, `release-notes.md`
  e `SHA256SUMS` no artefato `sealed-RUN` com a revisão, o run e o digest
  de `SHA256SUMS` no log de `seal`. Em Linux use `sha256sum -c SHA256SUMS`
  na pasta baixada. A matriz descreve runners, sem homologar a rede,
  permissões ou IDEs corporativas.
  No perfil assinado, confira também a linha `standalone`, o certificado
  e o digest do `aag-<versão>-windows-x64-setup.exe` após assinatura.
  Somente o GitHub Releases recebe esse executável.
- Antes de aprovar cada job confira o mesmo run, revisão e digests. O
  primeiro prepara e verifica um rascunho no GitHub. O segundo envia
  somente o wheel ao PyPI. O último confere o índice, os
  [digests dos assets](https://docs.github.com/en/rest/releases/assets)
  e anuncia o rascunho. Preserve o conjunto testado em armazenamento
  controlado antes que os artefatos do Actions expirem. Distribua o
  digest de cada ZIP também por canal corporativo independente.

Na aprovação de `pypi`, inclusive em uma retomada, confira novamente o
rascunho e seus hashes. O GitHub [limita a listagem dos rascunhos](https://docs.github.com/en/rest/releases/releases#list-releases)
a quem tem acesso de escrita. O job OIDC não tem esse acesso. O controle
automático verifica o rascunho em `stage` e novamente em `announce`.
Impeça alterações manuais no intervalo. Uma divergência descoberta após
o envio ao índice exige recuperação parcial.

## Recuperar uma publicação parcial

GitHub e PyPI podem divergir. Suspenda novos disparos para a versão.
Confira a tag, o commit, o ID do run original, o artefato selado e os
dois destinos. No **mesmo run**, use **Re-run failed jobs** após corrigir
a causa externa (por exemplo, indisponibilidade do índice ou autorização
OIDC). Preserve os jobs bem-sucedidos. Não use **Re-run all jobs**. O
build recusa nova tentativa. Com o mesmo conteúdo, o fluxo reconhece
arquivos existentes e envia apenas os ausentes no rascunho. Uma resposta
inconclusiva, digest diferente, arquivo extra, versão retirada ou origem
divergente interrompe a operação. Confira eventual atraso de propagação
antes de tentar de novo.

Não substitua assets nem exclua versões para desbloquear a operação.
Se faltarem evidências, os artefatos expirarem, a revisão deixar de ser
autorizada ou o conflito persistir, interrompa a publicação e avalie uma
nova versão. Um rascunho incompleto deve permanecer sem anúncio. Para uma
versão problemática já pública, avise os consumidores, registre o impacto
e o caminho de recuperação, faça [yank no PyPI](https://docs.pypi.org/project-management/yanking/)
com motivo após autorização e publique correção com número novo. Um pin
exato pode continuar instalando uma versão retirada. Bloqueie-a também no
espelho corporativo quando cabível.

## Validar a primeira publicação

Em conta limpa com Python aprovado, sem cache, checkout ou índices extras,
use o nome e a versão publicada. Em Bash, com `tag` já conferida, execute

~~~bash
uv --no-config --no-python-downloads --no-cache tool install --default-index https://pypi.org/simple "agnostic-agent-governance[mcp]==${tag#v}"
aag="$(uv tool dir --bin)/aag"
"$aag" --version
"$aag" distribution
"$aag" setup --home "$HOME/aag"
"$aag" --config "$HOME/aag/config/config.toml" doctor --mcp --probe
"$aag" self-test --offline
~~~

Compare o commit e a versão com a release e o digest do download com
`SHA256SUMS`. Registre os resultados antes de anunciar disponibilidade
pública. Para consumo e reversão consulte o [guia de instalação](installation.md).
