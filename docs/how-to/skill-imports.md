# Importar, curar e retirar skills externas

Para experimentar as seis propostas incluídas no wheel, siga o
[tutorial offline](../tutorials/skill-library.md). O fluxo abaixo usa o
mesmo catálogo, a [CLI do operador](../reference/cli.md#biblioteca-local)
e o [runtime configurado](../reference/configuration.md#biblioteca-de-skills).

## Ameaças e limites

Os ativos são o código e os dados do consumidor, as permissões do host,
a configuração, os bytes aprovados, a proveniência e as decisões locais.
Considere todo texto externo não confiável, inclusive licença, descrição e
referências. Uma origem conhecida, uma atualização ou uma proposta de IA
pode incluir instruções indiretas. Aplique privilégios mínimos e mantenha
as ações privilegiadas sob controle do operador. Referências usadas na
decisão incluem [OWASP LLM01](https://genai.owasp.org/llmrisk/llm01-prompt-injection/)
e os riscos de cadeia de fornecimento e autonomia excessiva do
[OWASP Top 10 para LLMs](https://genai.owasp.org/llm-top-10/).

| Ameaça | Controle no percurso AAG | Limite e ação do operador |
|---|---|---|
| Origem comprometida, substituição de conteúdo ou atualização maliciosa | Seleção exata, snapshot local, conferência de objetos e SHA-256, revisão por versão | Hash demonstra correspondência. Examine a finalidade, a licença e as diferenças. |
| Permissões em metadados, injeção no corpo ou nas referências, instruções ofuscadas | Campos fechados, regeneração do cabeçalho, rejeição de controles, análise textual integral | Markdown válido pode manipular o modelo. Revise manualmente inclusive passagens sem alertas. |
| Divulgação de segredos, instalação de plugin, download ou execução | Só dados delimitados, sem executar código, abrir URLs de conteúdo ou ativar hooks | Um modelo pode desobedecer. Restrinja shell, credenciais, rede e ferramentas nativas do host. |
| Dependências transitivas ou procedimentos legítimos incompatíveis | Referências locais declaradas, sem dependências externas obrigatórias, incompatibilidades bloqueiam | Confira se a técnica sobrevive sem scripts, serviços ou outras skills. Rejeite se a adaptação for incompleta. |
| Colisões, traversal, links, redirects ou esgotamento de recursos | IDs separados, caminhos portáteis, limites fixos, TLS e recusa de redirects | Diretórios e configuração precisam de proteção local. Um escritor hostil concorrente fica fora da garantia. |
| Alteração após decisão, aprovação ou retirada concorrente | Objetos por hash, índice atômico e lock entre processos durante seleção e staging | O catálogo e a instalação são confiados à conta local. Confira cópias instaladas e encerre sessões afetadas. |

A aprovação de distribuição não atesta inocuidade, autoria ou revisão humana
autenticada. A CLI não separa o operador de um agente com shell irrestrito na
mesma conta. Os controles do AAG alcançam os percursos mediados. O host
determina a hierarquia real dos prompts e as permissões efetivas. A análise
estática não é sandbox nem certificação de segurança.

## Obter o snapshot

Use um diretório local com `SKILL.md`, `LICENSE` e os recursos da skill ou um
repositório público com licença na raiz. O ID deve identificar a origem.
Use a mesma localização para atualizar o ID. Exemplos independentes:

```console
aag skills import --source filesystem --path D:/fontes/guia --id equipe-guia
aag skills import --source github --repository mattpocock/skills --ref 4cf254eb8ad1036500595515332f8b3030c25cce --path skills/engineering/tdd --id mattpocock-tdd
aag skills inspect equipe-guia --digest SNAPSHOT
```

O resultado `quarantined` identifica o registro de aquisição. Guarde o
`digest`. A origem local identifica os bytes observados, sem inferir um commit.
A API Git pública recebe apenas requisições anônimas HTTPS a `api.github.com`
para o commit, árvores não recursivas e blobs. A vinculação de árvore depende
da API sob TLS. O adaptador confere os identificadores recebidos e recalcula
o identificador Git de cada blob adquirido. O mesmo SHA completo de 40 dígitos
deve ser informado a cada nova importação. Branches, tags e redirecionamentos
não são aceitos. Falha de rede, quota ou origem indisponível encerra a
aquisição sem fallback. Nenhum checkout, hook ou instalador é necessário.

- A origem selecionada admite até 64 entradas incluindo diretórios, seis
  componentes por caminho relativo, 96 caracteres por componente, 240 no
  total, ASCII portátil e 2 MiB incluindo tamanhos de excluídos.
- GitHub admite 32 chamadas, 4.096 entradas por árvore consultada, 1 MiB
  por resposta e 8 MiB no total. O prazo é 60 s, conferido entre leituras,
  com até 10 s de timeout de I/O. DNS e chamadas do sistema podem atrasar
  o retorno. O limite não é uma interrupção física do processo.
- Somente Markdown, licença e atribuição textuais são lidos como dados.
  Arquivos não suportados, incluindo executáveis, aparecem no inventário
  como `excluded` sem seus bytes. Links, arquivos especiais e submódulos
  impedem a aquisição. O relatório não certifica recursos que não foram lidos.
- O perfil de [Agent Skills](https://agentskills.io/specification) é restrito.
  A distribuição contém `SKILL.md`, `LICENSE`, `ATTRIBUTION` e até 16
  referências Markdown. Cada recurso tem até 64 KiB e o total até 1 MiB.
  Use UTF-8 sem BOM, sem tabs, controles, caracteres direcionais ou invisíveis.
  No YAML entre delimitadores `---` use apenas `name` e `description`
  em linhas únicas, sem duplicatas, tags ou aliases, até 8 KiB no cabeçalho.
  Prefira uma string JSON para a descrição, até 1.024 caracteres.
- Use um ID com prefixo e nome separados por hífen, começando por letra,
  até 64 caracteres ASCII minúsculos, dígitos e hífens simples. O nome
  original pode ser um sufixo do ID. O AAG emite o ID completo e a descrição
  entre aspas. Exclua permissões e campos de host da proposta e documente
  como preservar restrições relevantes. Recuse a versão se não puder fazê-lo.
- Declare cada referência no corpo principal como
  `[Exemplo](references/exemplo.md)` ou `[Exemplo](exemplo.md)`. Use nomes
  alfanuméricos com hífen ou sublinhado. Não encadeie links nas referências.
  O perfil recusa inclusive certas marcações benignas, imagens, HTML e URLs
  no corpo. Não exige ou instala outras skills.

## Revisar a versão completa

Use `inspect` em um leitor de JSON textual, sem renderização ativa. Verifique
os originais e os registros excluídos, incluindo o papel de cada dependência.
Os níveis `blocking` e `incompatible` requerem adaptação da origem e impedem
a admissão quando persistem na versão final. `risk` exige julgamento.
`info` dá contexto. O scanner limita cada etapa textual a 256 achados e
registra até uma ocorrência por linha e código. A aquisição acrescenta
os recursos excluídos. Um sinal pode corresponder a um exemplo ou a uma
proibição expressa. Um relatório vazio não elimina risco.

Para exercitar o fluxo direto, crie uma pasta própria `D:/fontes/guia` com
uma licença textual `LICENSE` compatível e o seguinte `SKILL.md` antes da
importação local acima.

```markdown
---
name: guia
description: "Consultar exemplos de critérios de aceite."
---
Compare um caso de sucesso com um caso de rejeição. Registre limites observados.
```

Guarde a revisão fora da pasta, por exemplo em `D:/revisao.json`.

```json
{
  "changes": "Aplicar o namespace equipe e preservar a técnica.",
  "dependencies": "Nenhuma dependência externa ou recurso auxiliar.",
  "compatibility": "Exemplo textual para análise consultiva.",
  "risks": "O exemplo não cobre todos os casos. Conferir os critérios locais.",
  "decisions": {}
}
```

```console
aag skills curate equipe-guia --digest SNAPSHOT --license MIT --attribution "Equipe de exemplo" --review D:/revisao.json
aag skills inspect equipe-guia --digest CANDIDATA
```

Ajuste licença, atribuição e revisão ao caso real. Para adaptação acrescente
`--adapted D:/proposta` com apenas o texto final e suas referências.
O AAG preserva `LICENSE` e incorpora a atribuição. Não duplique avisos
divergentes. Declare em `decisions` uma justificativa não vazia por código
material e etapa, por exemplo `"final/credentials": "Advertência para não coletar credenciais."`.
A recusa `skill_findings_unresolved` lista as chaves necessárias. Examine
todas as ocorrências e registre o tratamento. Cada campo narrativo admite
até 2.000 caracteres e cada decisão até 1.000. Uma dependência indispensável
não resolvida exige que o operador retenha a aprovação.

A revisão bem-sucedida produz `reviewed`. Confira os bytes finais, avisos,
diferenças e riscos em `inspect` antes de decidir. O [tutorial](../tutorials/skill-library.md)
mostra a confirmação e a distribuição. O sistema não valida a veracidade
da justificativa nem a completude de uma análise humana.

## Atualizar sem perder o histórico

Adquira a nova revisão, cure a versão e compare
`aag skills inspect ID --digest NOVA --compare ANTERIOR`. O resultado inclui
os dois conjuntos de textos e manifestos, campos modificados e achados novos
ou resolvidos. Confira origem, revisão, descrição, vínculos, dependências,
licença, revisão e digests. Alterações exigem nova decisão e seleção explícita.
A versão precedente permanece disponível até a retirada.

A biblioteca conserva até 384 registros entre snapshots e candidatas, com
objetos deduplicados por hash e até 1 MiB por documento de metadados.
O limite reserva espaço no índice para retirar versões aprovadas. Em caso
de contenção (`workspace_busy`), confira o estado e repita a decisão depois.
Objetos deixados por uma interrupção antes da troca do índice não se tornam
selecionáveis. Repita a importação idêntica. Se ocorrer divergência de hash,
interrompa o uso, investigue a instalação e restaure somente um backup
íntegro com o histórico de revogações atualizado. Não edite o índice.

## Auditar o catálogo e as cópias instaladas

Execute `aag skills audit` com a mesma configuração e o mesmo runtime usados
na importação. A leitura verifica o índice, os objetos por digest, a origem,
a identidade, a política de admissão, os achados do scanner e os vínculos das
aprovações e revogações. Não consulta fontes remotas. Um catálogo ausente
permanece ausente.

Para conferir uma instalação, use o digest do
[inventário registrado pelo operador](host-bundles.md#comparar-três-versões)
na distribuição original. Repita o contexto, o host e o destino da época.
Em PowerShell, use as variáveis desse exemplo.

```powershell
& $aag @contexto skills audit
& $aag @contexto skills audit --host copilot-jetbrains --destination $projeto --base $base
```

Para Codex, use `--host codex` com o respectivo inventário. A verificação
considera apenas as skills registradas, seus recursos e diretórios declarados.
Não procura cópias em outros projetos, perfis pessoais ou pastas de terceiros.
O AAG confere hashes e referências, sinaliza caminhos inseguros e recursos
extras e reaplica o scanner a textos externos alterados, sem executá-los.
Use `--no-catalog` para conferir as cópias sem abrir a biblioteca. Nesse
modo, a aprovação e a revogação atuais permanecem sem verificação.

Leia `findings`, `limitations` e `omitted_findings`. Cada achado informa
identidade quando conhecida, estado, severidade, regra, evidência breve e
ação manual. O relatório prioriza cópias revogadas e apresenta até 1.024
achados. Um resultado `findings` indica que o relatório foi produzido,
inclusive quando há avisos sobre itens em quarentena. `not_verified` não
atesta conformidade. Uma alteração no índice durante a auditoria impede
confiar naquela leitura. Repita após a atualização.

Em `revoked_copy`, desative a descoberta e siga a retirada manual abaixo.
Em `orphaned_copy`, investigue a ausência da versão no catálogo antes de
reutilizá-la. Uma versão revogada continua bloqueada para novas projeções,
mas a origem registrada ainda permite localizar recursos antigos. A auditoria
não aprova, restaura, remove ou instala arquivos.

## Retirar uma versão

1. Execute `aag skills revoke ID --digest DIGEST --reason "Motivo documentado"`.
   A decisão sobre esse digest é persistente, inclusive após reimportação.
2. Localize os recibos `bundle-manifest.json` nos stagings e instalações.
   Compare `external_skills` ao registro das seleções autorizadas. Execute
   `aag skills verify-bundle --bundle DIR --skill ID@DIGEST` repetindo
   `--skill` para toda a seleção esperada. Versão ausente, alterada ou
   revogada impede o resultado `verified`. A verificação cobre as skills
   externas indicadas e seu recibo, sem atestar as configurações nativas
   nem o restante da máquina. Não derive a seleção confiável de um recibo suspeito.
3. Desative a descoberta afetada. Remova manualmente as cópias identificadas
   após conferir alterações locais ou prepare um novo bundle em diretório
   vazio sem a versão retirada. Revise referências, perfis e configurações
   globais e locais. Não sobrescreva personalizações divergentes.
4. Encerre sessões que carregaram o conteúdo, reinicie o host e confira a
   descoberta. Investigue eventuais efeitos e exposição de dados. A retirada
   não apaga arquivos, desfaz efeitos ou limpa o contexto de modelos em uso.
