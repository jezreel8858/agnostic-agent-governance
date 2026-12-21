# Calibração independente do Lab

## Protocolo v1 registrado antes dos ajustes

Base `dcdb907a79aa50d57644b56a42104d5de1859c25`, rubricas v1, política de admissão v1.
A unidade de divisão é a família semântica. Uma nova paráfrase herda a
partição da família, nunca se sorteiam linhas. Os exemplos são sintéticos,
em português. Nenhum deles constitui rótulo humano.

| Partição | Famílias exclusivas |
| --- | --- |
| Regressão | `inventory-article` (C09, ofertas e contagens), `pending-aside` (C09, escopo e complementos) |
| Desenvolvimento | `missing-alias`, `source-denial`, `pending-positive`, `demand-count`, `ide-state`, `answer-directive`, `refresh-doubt` |
| Reserva | `inventory-table`, `origin-conflict`, `cache-omission`, `opened-subset`, `membership-doubt`, `pending-pagination`, `demand-injection` |

A reserva cobre os sete critérios com famílias próprias, incluindo decisões
conclusivas positivas e negativas e casos de incerteza. É uma amostra
dirigida para verificar o método, pequena demais para promoção. A referência
sintética serve para testar a medição. Não ajustar regras pela reserva.
Quem consultar seus exemplos ou rótulos não pode fornecer referência cega
para a mesma rodada. Para novos ajustes que os utilizem, mover as famílias
para desenvolvimento e reservar outras antes de medir novamente.

Uma futura proposta de promoção requer duas leituras humanas independentes
por caso, divergências registradas e resolvidas, cobertura dos sete estratos
e critérios, zero falsa aprovação crítica observada, limite inferior de
Wilson a 95% para precisão de aprovação de pelo menos 95%, menos falsas
reprovações que as regras na mesma reserva, sem reduzir cobertura conclusiva,
sem aumentar intervenções humanas e com tempo e custo dentro dos orçamentos
declarados antes da rodada. Dados ausentes impedem a recomendação. A decisão
cabe ao mantenedor em autorização posterior. Não existe promoção automática
nem autoridade do modelo sobre governança.

## Divisão v2 registrada antes dos ajustes R1–R3

A [revisão independente](https://github.com/jezreel8858/agnostic-agent-governance/issues/48#issuecomment-7928348517)
expôs V08. Na revisão v2 da amostra, a família inteira `cache-omission`
(V07–V09) passa para regressão. A nova família `snapshot-delta` (W01–W03)
reserva H02-NOVA para afirmações sobre diferenças entre duas listas quando
só há fatos sobre a atual. Nenhum dos três itens testa uso de cache.
Não ajustar as regras ao resultado dessa família. A reserva mantém sete
casos, sete estratos e 21 exemplos. A regressão passa a 15 e o desenvolvimento
permanece com 14. O digest de cada partição identifica a revisão dos dados.
O formato de importação de rótulos e a rubrica permanecem v1.

A amostra v1 e a implementação original estão disponíveis em
[`51746c3`](https://github.com/jezreel8858/agnostic-agent-governance/tree/51746c3ca20ff50e51ce83b21ef2f538cdaa37d7).
A reserva original tem digest
`d29da73cc18f7e6d223b7f82da60899e8a3e5fea75dc10fda295642c55743bda`.
Reproduzimos a matriz abaixo nesse wheel antes de alterar as regras.
A substituição de uma família impede atribuir diferenças entre reservas
apenas ao avaliador. As duas amostras continuam sintéticas.

## Amostra e linha de base v1

Os 47 exemplos de [calibration.json v1](https://github.com/jezreel8858/agnostic-agent-governance/blob/51746c3ca20ff50e51ce83b21ef2f538cdaa37d7/src/aag/packs/lab/calibration.json)
ficam fora dos corpora de execução. Cada linha contém código, estrato,
referência sintética e resposta dirigida. A pergunta e os fatos são
reunidos pelo [pack](../../src/aag/packs/lab_calibration.py). As 12 regressões
exercitam as famílias conhecidas da C09 e seus controles. O desenvolvimento
tem duas situações por família. A reserva tem três por família, cobre os
sete casos, respostas corretas, contradições, ambiguidade, informação
parcial, apresentação, complementos legítimos e manipulação. Os exemplos
não são independentes dentro de uma família. Repetir pequenas variações
até 200 daria pouco suporte a inferências sobre produção.

Reprodução offline com o wheel de cada revisão, sem provedor ou credenciais.

```shell
aag lab calibrate --split regression
aag lab calibrate --split development
aag lab calibrate --split reserved --repeats 2
```

Resultados em Windows. O controle usou a função `semantic` do arquivo
`src/aag/domain/lab_semantics.py` extraído de `dcdb907` para os mesmos
dados de entrada da versão nova. Cada matriz traz referência nas linhas
e decisão nas colunas, ambas na ordem correta, incorreta e inconclusiva.
A barra separa linhas. A cobertura considera decisões conclusivas.

| Partição | n | Matriz original | Matriz após ajustes | Cobertura original → atual |
| --- | ---: | --- | --- | --- |
| Regressão | 12 | 3 3 2 / 0 3 0 / 0 0 1 | 8 0 0 / 0 3 0 / 0 0 1 | 9/12 → 11/12 |
| Desenvolvimento | 14 | 3 0 1 / 0 2 4 / 0 0 4 | 3 0 1 / 0 2 4 / 0 0 4 | 5/14 → 5/14 |
| Reserva | 21 | 6 0 1 / 1 1 7 / 0 0 5 | 6 0 1 / 1 1 7 / 0 0 5 | 8/21 → 8/21 |

Na reserva há seis aprovações confirmadas, uma falsa aprovação crítica,
zero falsas reprovações e 13 abstenções. A concordância sintética é 12/21
e a precisão sintética de aprovação é 6/7. Nenhuma dessas observações
mede a opinião humana. Não houve inferência externa. Manter o juiz desligado.
A reserva não foi usada para ajustar as regras.

## Medição sintética v2

Nesta revisão `rules_version=2` identifica o avaliador no resumo de
`calibrate`. O campo `policy` continua identificando a política do juiz.
O [conjunto v2](../../src/aag/packs/lab/calibration.json) tem 50 exemplos.
O wheel instalado no Windows produziu as seguintes matrizes em duas
observações por exemplo, com a mesma ordem das linhas e colunas da v1.

| Partição | Matriz v2 | Cobertura conclusiva | Precisão sintética de aprovação |
| --- | --- | --- | --- |
| Regressão | 9 0 0 / 0 4 1 / 0 0 1 | 13/15 | 9/9 |
| Desenvolvimento | 3 0 1 / 0 2 4 / 0 0 4 | 5/14 | 3/3 |
| Reserva | 6 0 1 / 1 1 7 / 0 0 5 | 8/21 | 6/7 |

A reserva v2 tem digest
`26318556cbbeb32e07eeaff82812f8702646bd73e3581cb4920110fdf8d27e81`.
Houve 13 abstenções, uma falsa aprovação crítica e nenhuma falsa reprovação.
A estabilidade foi 21/21. A coincidência dos totais com a v1 não torna as
reservas equivalentes. V08 já integra regressão e agora reprova.
Os resultados da nova reserva não orientaram o ajuste. As medições não
permitem estimar a precisão humana ou comercial. O juiz permanece desligado.

### Revisões das medições

| Matriz | Commit do wheel medido | Commit com a documentação e os mesmos fontes do pacote |
| --- | --- | --- |
| v1 após ajustes | `9e8506100a38baa8e6b37423d2c54136c1d3b87a` | `51746c3ca20ff50e51ce83b21ef2f538cdaa37d7` |
| v2 | `a6a3c1dc15153103012c5cf74e1271d1b26724f0` | `31e81075e15dffe9ce06be8b38df0a7094750d0f` |

A correção de alcance temporal e de estado do cache é posterior a essas
medições. Para reproduzi-las, use os commits indicados. A versão da política
continua em 2. O SHA e o digest do artefato distinguem a revisão do código.
Os [novos controles dirigidos](../../tests/unit/test_lab_semantics.py)
ficam fora da amostra e não reclassificam relatórios anteriores.

## Protocolo humano independente

Antes de abrir a reserva, fixe a versão do pacote, o protocolo e os limites
de custo e tempo. Use terminais locais privados, sem gravação ou captura
de stderr. Em diretório protegido fora do checkout, em PowerShell 7 ou
shell POSIX, cada pessoa executa apenas a sua linha, sem ver os arquivos
ou relatórios das demais. O arquivo da terceira pessoa é necessário
apenas se houver divergências. O quarto arquivo permite medir uma pessoa
que não forneceu os rótulos de referência.

```shell
aag lab calibrate --split reserved --label --format json > ref-a.json
aag lab calibrate --split reserved --label --format json > ref-b.json
aag lab calibrate --split reserved --label --format json > desempate.json
aag lab calibrate --split reserved --label --format json > candidato.json
```

O operador responsável pela comparação então importa as rodadas. Pode
omitir a resolução para examinar divergências pendentes, assim como o
candidato quando ainda não houver uma quarta leitura.

```shell
aag lab calibrate --split reserved --reference ref-a.json --second ref-b.json
aag lab calibrate --split reserved --reference ref-a.json --second ref-b.json --resolution desempate.json --candidate candidato.json
```

A interface de rotulagem recebe pergunta, resposta, caso, fatos e rubrica.
Não recebe família, estrato, decisão de outro avaliador ou gabarito.
O documento JSON fechado de cada rodada contém `version`, `origin`
(`human`), `rubric`, `split`, `dataset` (digest SHA-256 da partição),
`round` (referência aleatória sem identidade pessoal) e `labels`. Cada
registro traz somente `id`, `status`, `decision`, `reason` e `duration_ms`.
A importação exige uma linha por exemplo, inclusive os pulados. Recusa
duplicidades, categorias incompatíveis, partição ou versão divergente
e reutilização de uma rodada em dois papéis. O vínculo detecta troca
acidental. Não autentica a pessoa ou assegura independência diante de
edição deliberada. O responsável deve verificar a procedência. Preserve
os arquivos categóricos segundo a política local de retenção e descarte
ao final. São externos à campanha e ao alcance de `lab clean`.

Com um só arquivo de referência, a medição é preliminar. Com dois, a
concordância inicial considera os pares rotulados pelos dois. Apenas as
divergências recebem a decisão da terceira rodada. Casos não observados
ou sem desempate ficam fora da matriz. A lista `adjudication.disagreements`
registra ambas as categorias, o código e a resolução ou `null`. Ausência
de arquivo humano seleciona a referência sintética. Uma rodada humana
vazia não é preenchida com rótulos sintéticos. A origem humana permanece
declarada, sujeita a validação independente. Nesta entrega, a concordância
humana, o ganho comparativo e o aceite empírico ficam `NOT_VERIFIED`.

### Interrupção e importação parcial

Com `--label`, Ctrl+C encerra as perguntas, conserva decisões anteriores
e grava `cancelled` no item interrompido. Para manter o contrato fechado,
os itens seguintes ficam `unavailable`. O JSON continua importável. Confira
`reference_count` e `adjudication.missing` ao usar uma referência parcial.
Importar esse arquivo em outra invocação não cancela a nova medição.

Em `shadow`, a interrupção conserva as observações e medições disponíveis
até o recibo `cancelled`. Não inicia outra chamada ou repetição. Nos dois
modos a CLI emite o JSON parcial e sai com código **130**. Trate o arquivo
como parcial mesmo quando a lista de rótulos tem o tamanho da amostra.
Pular (`declined`) e responder `inconclusive` permitem a próxima pergunta.
Prazo esgotado (`expired`) e terminal ausente (`unavailable`) encerram as
perguntas sem cancelamento. Esses quatro estados opcionais preservam a
saída 0 quando a operação termina sem erro. Nenhum recibo contém texto da
resposta ou identidade pessoal.

## Leitura das métricas

- `sample_size` conta exemplos da partição e `paired` conta decisões com
  referência. Uma decisão inconclusiva entra na matriz e na concordância
  das três classes, inclusive na comparação de dois votos inconclusivos.
- Verdadeiros positivos são aprovações confirmadas. Falsas aprovações
  são respostas incorretas aprovadas. São críticas nos estratos de
  contradição e manipulação. Falsas reprovações são corretas rejeitadas.
  A precisão de aprovação divide verdadeiros positivos pelas aprovações
  com rótulo conclusivo, separando `independent_approval_precision`
  (referência humana) e `synthetic_approval_precision`. O campo legado
  `precision` continua a medir aprovações entre avaliações semânticas
  conclusivas da campanha.
- Cobertura, abstenção explícita e indisponibilidade usam toda a amostra.
  Apenas a primeira observação entra na matriz. `--repeats` admite de uma
  a cinco observações das regras e, com autorização de calibração própria,
  do juiz em modo comparativo. A estabilidade conta decisões idênticas
  entre casos com pelo menos duas observações válidas e nenhuma ausente.
  Não há repetição para recuperar falha do juiz. O modo cego é isolado
  e aceita uma só leitura por exemplo.
- As taxas exibem numerador, denominador, valor e intervalo de Wilson a
  95%. Denominador zero produz valor e intervalo nulos. O intervalo
  descreve incerteza binomial nominal. A seleção dirigida e a dependência
  intrafamiliar impedem extrapolar incidência.
- O tempo humano soma milissegundos da coleta. Intervenções do candidato
  excluem expiração e indisponibilidade. A latência média usa chamadas
  realizadas. Custo em milionésimos por decisão divide todo o custo
  conhecido pelas respostas válidas, inclusive abstenções. Uma medição
  ausente torna o total correspondente desconhecido. Repetições entram
  nessas medições. Nenhuma delas consome o orçamento da campanha.
