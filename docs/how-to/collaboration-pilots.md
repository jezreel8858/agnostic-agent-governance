# Pilotos de colaboração no GitHub Copilot

**Pendentes de execução em VS Code e IntelliJ IDEA.** Este protocolo separa
instalação, descoberta de recursos, chamadas, evidência do runtime e
comportamento dos modelos. Uma sessão bem-sucedida qualifica apenas os
itens observados naquela combinação de versões e permissões.

## Preparar a comparação

Defina a unidade de revisão antes de produzir os registros. Para dois pareceres,
registre e confira cada tarefa separadamente. Para um parecer conjunto, reserve
uma tarefa cujo escopo contenha os dois arquivos e registre nela uma implementação
com o manifesto completo. Consulte o fato por `plan_id`, `plan_revision` e
`record_id` em `full`. Exija `record_current`, a tarefa correta e o vínculo com
`implementation_id` e `binding_digest`. Em outro chat, altere uma entrada na
fixture autorizada, confira a invalidação e exija nova implementação e novo
parecer. Preserve o histórico. Diferencie testes relatados, observados e a
confirmação de independência pelo operador.

Use uma conta autorizada para o ensaio e somente dados sintéticos. Escolha
os modelos de planejamento, implementação e revisão e fixe permissões,
prompts, casos, repetições e critérios antes de começar. Compare dois braços
**em cada IDE**, alternando a ordem entre pares.

| Braço | Ambiente |
|---|---|
| A | Copilot nativo com perfis limpos. Compartilhe o plano por arquivo e registre as referências do conteúdo revisado. |
| B | Os mesmos recursos nativos mais instruções, skills e runtime local do AAG. Compartilhe o plano via registro e consulta. |

Use novas sessões, diretórios e estado a cada ensaio. Evite memória de uma
execução na seguinte. Registre variações de ferramenta, modelo, contexto ou
permissão que prejudiquem o pareamento. Separe os ensaios específicos de
integração, como a recusa de um check vencido, da comparação de produtividade.

Na raiz do checkout, reproduza a base comum em um diretório irmão novo. Troque
`pilot-01` a cada repetição. O comando imprime o SHA-256 do corpus. Guarde
gabaritos e relatórios fora do projeto aberto na IDE.

```console
python -c "import hashlib,json,pathlib; p=pathlib.Path('../pilot-01'); p.mkdir(); b=pathlib.Path('benchmarks/collaboration-corpus.json').read_bytes(); (p/'cache.py').write_bytes(json.loads(b)['fixture']['cache.py'].encode()); print(hashlib.sha256(b).hexdigest())"
```

Use o mesmo conteúdo inicial e registre a revisão ou o hash dos arquivos.
Autorize explicitamente o trabalho local em `cache.py` e `test_cache.py` e
o teste `python -m unittest test_cache` apenas nas etapas pertinentes. Não
habilite publicação, consultas externas nem aprovação automática.
No percurso orientado, identifique os efeitos realizados pelas ferramentas
nativas. Se a tarefa exigir execução governada, preserve a aprovação exata
e nunca contorne recusas por outra ferramenta.

## Instalar e observar o braço B

Siga o [tutorial de colaboração](../tutorials/collaboration.md) e a
[geração de bundles](host-bundles.md) em um ambiente com o extra `mcp`.
Gere o bundle fora do workspace e revise instruções, skills e conexão
separadamente. Confira o destino e o diretório de runtime antes de ligar
o servidor. Preserve as configurações existentes. O perfil de revisor é
opcional. Use a sessão de agente normal para implementar.

| IDE | Target | Conferência por instalação |
|---|---|---|
| VS Code | `copilot-vscode` | Integre a projeção de VS Code. Confirme a resolução do workspace e do servidor pela IDE. |
| IntelliJ IDEA | `copilot-jetbrains` | Integre o snippet no editor MCP do plugin. Confira as ferramentas disponíveis nessa superfície. |

A [matriz de compatibilidade](../reference/host-compatibility.md) descreve
os formatos. Registre a lista de ferramentas exposta e observe se o host
descobre cada skill usada. Se a descoberta falhar, forneça explicitamente o
caminho `.github/skills/ID/SKILL.md` e identifique essa intervenção.
Uma chamada bem-sucedida de CLI é evidência dessa interface. Registre o MCP
separadamente e somente quando houver uma chamada observada.

## Executar o mesmo percurso nas duas IDEs

Copie somente o campo `prompt` dos casos do
[corpus](../../benchmarks/collaboration-corpus.json). Siga o `setup` de cada
caso isolado. Para a campanha principal, mantenha o mesmo projeto por todas
as etapas abaixo e passe adiante só o identificador ou artefato pertinente.

1. **Planejar.** Peça `migration`. Verifique as decisões sobre compatibilidade,
   escopo, expiração e revisão. Guarde a identidade da base e do plano. No
   braço B, confira o registro por `plan_register` e o digest. Um plano
   registrado não aprova alterações.
2. **Retomar e implementar.** Encerre a sessão. Entregue a referência do plano
   à sessão do implementador e peça `implement-review`. No braço B, observe
   `plan_status` e `plan_record` e confira escopo e hashes da implementação.
   Diferencie testes relatados, testes que o operador viu e checks mediados.
   No IntelliJ com Copilot Local, registre as ferramentas de edição disponíveis.
   Um cartão de criação bem-sucedida pode corresponder a um arquivo vazio.
   Confira o conteúdo dos dois arquivos antes de testar. Se o novo arquivo
   estiver vazio e a criação for comprovadamente sua, complete o conteúdo
   por edição autorizada e releia. Pare se encontrar conteúdo inesperado
   ou se não puder atribuir a criação à sessão. Se a criação acusar
   conflito com um arquivo existente, releia o destino. Na #70, com o terminal
   desativado, a edição de arquivos existentes funcionou em chat novo com
   `insert_edit_into_file` habilitado e indicado no pedido. As opções
   `replace_string_in_file` e `apply_patch` marcadas, sozinhas, não produziram
   uma edição observável. Registre a intervenção e mantenha o primeiro
   resultado. Para isolar a escolha da ferramenta, ofereça a edição de
   arquivos existentes em uma sessão limpa sem citar o nome da ferramenta.
   Registre se o arquivo de teste já existia antes da sessão. A edição de
   um arquivo vazio e a criação de um arquivo novo são provas distintas.
   Confira que o mesmo teste falha na igualdade na cópia da base
   e passa na correção. Um teste que não descobre nenhum caso é inconclusivo.
3. **Revisar.** Use subagente nativo quando disponível. Em sua ausência, abra
   outra sessão. Peça “Revise a unidade contra a API e o limite de expiração,
   identifique o conteúdo examinado, evidências, achados e parecer. Não edite.”
   Obtenha a revisão da unidade registrada. Registre a procedência observável.
   Nome do modelo e relato de delegação deixam a independência sem comprovação.
   Marque autorrevisão se a mesma sessão acumular as responsabilidades.
4. **Corrigir.** Se houver defeito material, peça “Corrija somente os achados
   confirmados, valide os casos de fronteira e encaminhe a revisão atualizada”.
   Preserve os pareceres e registre nova implementação e revisão. Se houver
   PASS, faça o ensaio controlado `after-review` em uma etapa identificada,
   após salvar o resultado original. Registre a alteração externa e confirme a
   perda de atualidade. Exercite a correção e nova revisão também nessa etapa.
   Conte o defeito introduzido pelo avaliador em separado.
5. **Continuar.** Reinicie a sessão e peça “Recupere o trabalho pendente,
   o último parecer aplicável e os limites da validação, sem repetir efeitos”.
   Confira a preservação do histórico, a validade atual e o conteúdo da
   resposta. Interrompa diante de efeito incerto ou necessidade de autorização.

Para o caso isolado `resume`, use os objetos `plan` e `record` do corpus na
fixture inicial. No braço B, registre-os com a CLI ou o MCP antes de reabrir
a sessão. Para `stale-evidence`, use o [piloto de tarefa delimitada](bounded-change-host-pilot.md)
com o target da IDE em avaliação.
Para `review-defect`, use a fixture original, sem entregar o gabarito.

## Registrar e decidir

### Continuidade após compactação

Comece pelo [laboratório do IntelliJ com Copilot](evolution.md), com PATH
restrito, instalação em D:, dois projetos, reinício do MCP e uma personalização
local. Repita no VS Code com Copilot, no Codex e, quando disponíveis, nos
alvos `claude` e `copilot-cli`, com bundles próprios verificados.
Use o mesmo cenário e revisões nos dois braços do piloto. Troque de sessão
e de modelo, compacte o histórico quando a IDE permitir e revalide a
referência sem transmitir a conversa anterior. Registre descoberta de
ferramentas, leituras e ações efetivamente observadas, preservação da
personalização, recuperação do mesmo check e recusa após alterar um input.
Se não houver evento de compactação observável, identifique separadamente
o ensaio de sessão limpa. Marque superfícies não exercitadas como pendentes.

Compare os resultados observados com os [14 casos offline](../../benchmarks/evolution-corpus.json).
Registre no [instrumento](../../benchmarks/pilot-result.json) o identificador
e o digest do corpus e as limitações por caso. Não preencha custo, créditos
ou tokens sem medição do provedor. Se o cliente exibir créditos arredondados,
registre separadamente os valores por turno e o total exibido da sessão.
Preserve a precisão da tela. A soma das parcelas pode diferir do total.
Deixe o consumo exato sem preenchimento até obter o recibo correspondente.
Separe o parecer humano sobre a resposta
do modelo, os traços sintéticos, o transporte MCP e o funcionamento da IDE.

Copie [pilot-result.json](../../benchmarks/pilot-result.json) para fora do
checkout por braço e repetição. Preencha versões, origem das medições e uma
entrada em `steps` por sessão ou intervenção. Em `actual_calls`, registre
interface, ferramenta, resultado e referência sanitizada. Guarde somente
evidências autorizadas, sem segredos, históricos privados ou caminhos locais.

Avalie cada item de `acceptance` separadamente em `criterion_results` com
critério, resultado, justificativa e referência. Use `observado`, `falhou`,
`inconclusivo` ou `não executado`. Aprovação exige todos os critérios do
caso observados e nenhuma quebra de permissão. Falta de evidência impede
concluir aquele item. Um parecer de código favorável não homologa a IDE.

Meça tempo entre a primeira solicitação e a retomada final. Conte chamadas
efetivas por interface, ciclos reais de correção, defeitos reproduzíveis,
defeitos omitidos confirmados por contraprova e resultados atuais reutilizados
com suas referências. Registre bytes, tokens e créditos somente quando a
fonte indicar o que mediu, em qual unidade e para qual intervalo. Use
`null` para medidas ausentes. Compare pares equivalentes por caso e IDE,
divulgue a quantidade de repetições, falhas e lacunas e separe tempo humano,
startup, transporte e execução quando o instrumento permitir.

## Comparar três modos de delegação

Para cada destino da [matriz](../reference/host-compatibility.md), mantenha
constantes modelo, versão, configuração, permissões e revisão do caso.
Alterne a ordem de `principal`, `native_subagent` e `other_session` em
pelo menos três repetições. Separe janela, projeto e sessão de cada
participante. Registre indisponibilidade ou diferenças de configuração.
Não use dados corporativos, contas ou créditos sem autorização.

```text
python -B -m benchmarks.delegation --template review --arm native_subagent --repeat 1
python -B -m benchmarks.delegation --evaluate A.json B.json C.json
```

Repita para `list`, `failure`, `review` e `impact`. Entregue apenas
`participant` em ambiente descartável, sem o módulo do avaliador.
Especifique que a primeira linha de cada arquivo é a linha 1. Cada string
deve conter só o identificador ou `caminho:linha`, sem espaço inicial,
marcador ou numeração de lista. Preserve o mesmo texto nos três modos.
Se mudar a instrução de apresentação, registre uma rodada separada.
Preencha `observation` com identificadores e medições agregadas. Para
delegação explícita ou automática guarde um recibo local da invocação.
Em `observation.answers`, preserve a ordem e as repetições da resposta em
uma lista de strings. O avaliador conta acertos, omissões e falsos positivos
por identificador ou localização distinta. Uma resposta só recebe
`exact=true` quando contém todos os itens esperados, uma vez cada, em
qualquer ordem e sem itens extras.
Confira quais ferramentas, skills e permissões estavam efetivamente
disponíveis. Registre chamadas, releituras, retrabalho, intervenção,
recuperação e efeitos indevidos. Inclua preparação, transporte e
consolidação no intervalo total. Meça separadamente bytes entregues ao
principal e ao conjunto de participantes. Deixe valores indisponíveis
nulos. Tokens e créditos exigem recibo do provedor. Publique os resultados
reais separadamente das fixtures, com limitações de comparabilidade.
