# Corpus de contrato do sincronizador

Os dois arquivos são código sintético público, sem conta, notebook ou fonte real.
O teste escreve os JSON e Markdown em diretórios temporários usando os nomes e
campos reais dos contratos de notebooklm-codebase-sync, para exercitar o leitor
de arquivos do AAG. Hashes de arquivo correspondem aos bytes escritos; commits,
notebook, IDs remotos e confirmação são fixtures, não publicações observadas.

Referência fixada:
[develop@692d8a24](https://github.com/jezreel8858/notebooklm-codebase-sync/tree/692d8a24fdd678468f5d5dd987a501f6febf36ae).
Os formatos de manifesto e estado também existiam no baseline
[075fd385](https://github.com/jezreel8858/notebooklm-codebase-sync/tree/075fd385c523eaeacc08134c2e1230c0900b9192).

- src/domain/artifact.ts: ArtifactManifest, inventário e evidências.
- src/domain/publication.ts: estado v2, active por artifactKey.
- src/application/pipeline/pipeline.ts: catálogo e recibo conjunto.
- src/application/generation/artifacts.ts: hashes de identidades e mapeamento
  de bloco para parte; artifactKey repete entre projetos.
- src/application/integration/render.ts: marcador de evidência entre projetos.
- src/application/evaluation/scorer.ts: linhas, literal e revisão são checks
  mecânicos separados da sustentação semântica.

Esta fixture não reimplementa extração, grafo ou publicação e não qualifica
uma sessão real de NotebookLM, Codex ou Copilot. O avaliador upstream dos
12 casos pode orientar um ensaio separado; ele não é um validador genérico
das relações entre projetos.
