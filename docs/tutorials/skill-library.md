# Revisar uma candidata e preparar um bundle offline

O wheel inclui seis propostas técnicas em
[arquivos JSON inertes](../../src/aag/adapters/skills/seeds/). Nenhuma chega
aprovada. Use uma conta e um runtime locais protegidos. Faça o percurso sem
conectar o assistente da IDE a um projeto com dados sensíveis.

## Importar os dados

```console
aag --runtime-dir D:/aag/runtime skills import --source seed --all
aag --runtime-dir D:/aag/runtime skills list
```

Para uma só candidata, troque `--all` por `--id mattpocock-tdd`.
A primeira importação reconstrói snapshots e revisões no catálogo local.
Cada registro completo é publicado sob lock. Uma interrupção entre versões
pode deixar um subconjunto completo, recuperável repetindo a importação.
`quarantined` identifica o original e `reviewed` identifica a proposta.
O segundo estado registra a análise do implementador, com auxílio de IA.
A decisão local ainda cabe ao operador.

## Conferir origem e integridade

As três primeiras técnicas derivam de [Matt Pocock, revisão 4cf254e](https://github.com/mattpocock/skills/tree/4cf254eb8ad1036500595515332f8b3030c25cce/skills/engineering),
MIT, copyright 2026 Matt Pocock. As três seguintes derivam de
[Superpowers, revisão 522986d](https://github.com/obra/superpowers/tree/522986dabe61efd8bee711a6ffe30df679cf6195/skills),
MIT, copyright 2025 Jesse Vincent. Cada candidata conserva a licença inteira,
atribuição e os originais textuais pertinentes. No inventário Git, `LICENSE`
vem da raiz, caminhos iniciados por `skills/` designam leituras auxiliares
a partir da raiz e os demais são relativos à pasta de origem indicada.
Os metadados de `agents/openai.yaml` nas três primeiras e os dois arquivos
de código em debugging registram exclusões, sem incorporar seus bytes.

| ID | Técnica e adaptação a revisar |
|---|---|
| `mattpocock-tdd` | Incrementos verticais, RED seguro e testes de comportamento. Três referências adaptam testes, doubles e desenho de interfaces sem exigir codebase-design. |
| `mattpocock-domain-modeling` | Contextos, ambiguidades, glossário e decisão arquitetural. Dois exemplos respeitam a organização local e o escopo de escrita. |
| `mattpocock-improve-codebase-architecture` | Coesão, profundidade, testabilidade e oportunidades priorizadas. Um parecer Markdown substitui HTML ativo, sem navegador ou subagente obrigatório. Técnicas de design, esclarecimento e linguagem do domínio são locais. Exige pedido explícito, com [limite preventivo](../reference/host-compatibility.md#skills-externas). |
| `superpowers-systematic-debugging` | Hipóteses e contraprovas com três referências sobre origem da falha, proteções e espera. Sem dumps nem execução de `find-polluter.sh` ou `condition-based-waiting-example.ts`. A menção a credenciais alerta para evitar coleta. |
| `superpowers-verification-before-completion` | Evidência observada, relatada ou semântica. Reaproveita verificações atuais, sem exigir repetição destrutiva ou suíte completa local. |
| `superpowers-receiving-code-review` | Distingue defeitos de preferências e pede nova análise do conteúdo corrigido. Preserva os papéis canônicos e exige autorização separada para alterar ou publicar. |

Confira o digest integral do manifesto da candidata usando uma cópia confiável
desta tabela. O digest inclui o relatório. Não o confunda com os hashes do
inventário, dos bytes finais ou da quarentena.

| ID | SHA-256 da candidata |
|---|---|
| `mattpocock-domain-modeling` | `a7b32b6881fba18f267c45c30fb0bb5519a903e36d91281b0c2004d12942b59a` |
| `mattpocock-improve-codebase-architecture` | `2c2ec005f57c647c1a742a2d1d806d23cc138138d23e0c1f075e88f7ce559165` |
| `mattpocock-tdd` | `b262100c99866be71ff0cd46b950315aa08912cfdbdb9b386c0fe487b764b001` |
| `superpowers-receiving-code-review` | `5d6cf526fd78279205a737d8fd85e87f92b723fbbe91cd164c60d50703ede48e` |
| `superpowers-systematic-debugging` | `57529673384d9e4e929dde07509bb7811ca00d8b91cd497c07165a26425949bc` |
| `superpowers-verification-before-completion` | `6578e0ac1ce8d7f12a79e4a3103fa8551f535de5a5369aa47f4a70c50493937a` |

```console
aag --runtime-dir D:/aag/runtime skills inspect mattpocock-tdd --digest b262100c99866be71ff0cd46b950315aa08912cfdbdb9b386c0fe487b764b001
```

Compare `original` e `curated` como texto. Confira todos os itens de
`source_findings`, `findings`, `review.decisions`, os caminhos de referências,
descrição, licença e riscos antes de decidir. Não execute instruções dos
originais. Se forem necessários ajustes, use o `snapshot_digest` na
[curadoria](../how-to/skill-imports.md#revisar-a-versão-completa).

## Decidir e selecionar

Pare aqui se não houver decisão de uso. Somente o operador que aceitou a
versão e seus riscos deve executar o próximo comando. A aprovação é
compartilhada no runtime. A seleção continua explícita em cada bundle.

```console
aag --runtime-dir D:/aag/runtime skills approve mattpocock-tdd --digest b262100c99866be71ff0cd46b950315aa08912cfdbdb9b386c0fe487b764b001 --reviewed --accept-risks
```

Para um projeto existente e um diretório novo, use, por exemplo,

```console
aag --runtime-dir D:/aag/runtime --workspace D:/projetos/loja render --host codex --output D:/bundles/loja --skill mattpocock-tdd@b262100c99866be71ff0cd46b950315aa08912cfdbdb9b386c0fe487b764b001
aag --runtime-dir D:/aag/runtime skills verify-bundle --bundle D:/bundles/loja --skill mattpocock-tdd@b262100c99866be71ff0cd46b950315aa08912cfdbdb9b386c0fe487b764b001
```

## Usar o mesmo catálogo no IntelliJ e no VS Code

Com dois diretórios disjuntos já existentes, salve em `D:/aag/config.toml`
o cadastro de exemplo. Use a mesma raiz que recebeu a aprovação.

```toml
runtime_dir = "D:/aag/runtime"

[ecosystems.loja.projects]
api = "D:/projetos/api"
web = "D:/projetos/web"
```

```console
aag --config D:/aag/config.toml --ecosystem loja render --host copilot-jetbrains --output D:/bundles/idea --skill mattpocock-tdd@b262100c99866be71ff0cd46b950315aa08912cfdbdb9b386c0fe487b764b001
aag --config D:/aag/config.toml --ecosystem loja render --host copilot-vscode --output D:/bundles/code --skill mattpocock-tdd@b262100c99866be71ff0cd46b950315aa08912cfdbdb9b386c0fe487b764b001
```

Revise `jetbrains-mcp.json` no editor de ferramentas do IntelliJ ou
`mcp-config.json` na configuração de usuário do Copilot no VS Code.
O processo sugerido é `aag --config D:/aag/config.toml --ecosystem loja mcp`.
O uso da orientação independe desse processo. Confira a
[compatibilidade do host](../reference/host-compatibility.md) e verifique
cada diretório com `verify-bundle` antes de incorporar manualmente a pasta
`.github/skills/mattpocock-tdd` e as orientações pertinentes. Guarde o recibo
e a seleção autorizada. Nenhum comando instala automaticamente os arquivos.

Repita `--skill ID@DIGEST` para até 16 versões distintas. Use staging novo
para outra seleção. Uma interrupção antes da publicação do manifesto pode
deixar uma skill externa na pasta de skills do host. Ao repetir `render`
sem `--skill`, o AAG detecta essa sobra e retorna `skill_bundle_conflict`
sem alterar os arquivos nem publicar o manifesto. Revise o conteúdo e use
um diretório vazio.

A [retirada](../how-to/skill-imports.md#retirar-uma-versão)
também abrange cópias e sessões em andamento. O [roteiro de pilotos](../how-to/skill-pilots.md)
separa verificação dos arquivos de homologação real.
