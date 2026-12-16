# Publicar uma versão do AAG

O [workflow de release](../../.github/workflows/release.yml) exige disparo
manual em `main` protegida. Um PR permite revisar e testar o mecanismo.
A criação de tag e a publicação dependem de autorização própria. O operador
deve conferir as proteções reais abaixo antes do primeiro disparo.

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
gh workflow run release.yml --ref main -f tag="$tag"
~~~

## Conferir o candidato

- O build confere repositório, evento, branch protegida, workflow,
  commit e tag. Exporta os fontes desse commit, gera `aag/contracts/build.json`
  e constrói um único wheel. A proveniência interna é uma declaração.
  Verifique o SHA-256 externo antes de confiar no arquivo recebido.
- Os seis jobs de prova instalam pelo nome via índice local com uv, pipx e
  pip e exercitam os perfis mínimo e MCP. Os jobs Windows x64 constroem e
  executam quatro kits. `seal` verifica os relatórios, hashes e wheel de
  cada kit.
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
