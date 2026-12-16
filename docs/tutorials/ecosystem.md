# Trabalhar em dois serviços e um frontend

Este percurso usa uma instalação do AAG e um cadastro do operador. Você vai
conectar uma IDE, escolher o destino de cada chamada e retomar um plano em
outro processo. O exemplo executável cria projetos sintéticos separados
dos seus repositórios.

## Instale uma vez

No PowerShell, a partir do checkout do AAG, escolha pastas autorizadas fora
dos projetos consumidores.

```powershell
py -3.12 -m venv D:\tools\aag-venv
$python = 'D:\tools\aag-venv\Scripts\python.exe'
$aag = 'D:\tools\aag-venv\Scripts\aag.exe'
& $python -m pip install ".[mcp]"
```

O [guia de instalação](../how-to/installation.md) também cobre ambientes
com restrições na unidade do sistema. A CLI funciona sem o extra MCP.

## Cadastre somente as raízes desejadas

Para um ecossistema real, adapte o exemplo em `D:\aag\config.toml`.
Se o arquivo já existir, preserve as demais opções e conexões.

```toml
runtime_dir = "D:/aag/runtime"

[ecosystems.seguros.projects]
orcamento = "D:/workspace/orcamento-service"
sinistro = "D:/workspace/sinistro-service"
frontend = "D:/workspace/frontend-angular"
```

Confira o cadastro e inicialize cada projeto autorizado. `init` conserva
manifestos existentes. Personalize os checks em cada `.aag/project.yaml`
de acordo com a stack do repositório.

```powershell
$cfg = 'D:\aag\config.toml'
$eco = @('--config', $cfg, '--ecosystem', 'seguros')
& $aag @eco projects
& $aag --config $cfg --workspace D:\workspace\orcamento-service init
& $aag --config $cfg --workspace D:\workspace\sinistro-service init
& $aag --config $cfg --workspace D:\workspace\frontend-angular init
$cadastro = & $aag @eco projects | ConvertFrom-Json
$cadastro.projects | Format-Table alias, project_id, available, initialized
$ref = ($cadastro.projects | Where-Object alias -eq 'orcamento').project_ref
```

O resultado em `$ref` identifica exatamente o projeto de orçamento nesse
runtime. Use-o como argumento `--project $ref`. Resolva entradas indisponíveis
antes de incluí-las no trabalho. Consulte a [referência do cadastro](../reference/configuration.md#ecossistemas)
para interpretar o motivo ou trocar a raiz.

## Conecte um servidor à IDE

Gere o bundle correspondente à IDE e revise o arquivo antes de instalar.

```powershell
& $aag @eco render --host copilot-jetbrains --output D:\aag\bundles\idea
& $aag @eco render --host copilot-vscode --output D:\aag\bundles\vscode
```

No IntelliJ, a entrada revisada em **Add MCP Tools** pode ficar assim
quando a IDE precisa do caminho absoluto do executável.

```json
{
  "servers": {
    "aag": {
      "command": "D:/tools/aag-venv/Scripts/aag.exe",
      "args": ["--config", "D:/aag/config.toml", "--ecosystem", "seguros", "mcp"]
    }
  }
}
```

No VS Code com o ambiente Copilot, mescle `mcpServers.aag` do
`mcp-config.json` gerado na configuração de usuário do Copilot. Preserve
`type` igual a `stdio` e a lista de ferramentas projetada. Os argumentos
são os mesmos. Siga o [guia de instalação dos bundles](../how-to/host-bundles.md#usar-um-servidor-para-vários-projetos-no-windows)
para instalar as skills em cada raiz que precisar delas. Habilitar o MCP
não carrega as instruções dos repositórios na conversa.

## Planeje e retome pelo artefato

Em uma sessão com acesso autorizado aos dois serviços, experimente este pedido.

> Analise o impacto da migração para Redis em orçamento e sinistro. Consulte
> somente os dois repositórios. Registre um plano por serviço e salve o plano
> comum em D:/aag/planos/migracao.json. A tarefa consumidora deve depender
> da revisão do contrato de orçamento. Não execute mudanças.

1. O host consulta `ecosystem_projects()` e seleciona as duas referências.
   Antes de operar em cada raiz, lê o respectivo `AGENTS.md` e as instruções
   pertinentes. O frontend permanece fora da análise.
2. Para cada serviço, envia `plan_register(project_ref, plan)` com o
   [plano local](collaboration.md). Na tarefa produtora indica
   `review_required: true`. Junta o recibo em `result` à respectiva
   `project_ref` em `projects` do [plano comum](../reference/contracts.md#plano-de-ecossistema).
3. O host liga a tarefa de sinistro em `task` à de orçamento em
   `depends_on`. Cada ponta identifica `project_ref`, `plan_id` e `task_id`.
   Salva o JSON e consulta `ecosystem_plan_status(plan)` com seu conteúdo.
   Guarda o digest devolvido junto da revisão. Só o host manipula o arquivo.
4. Na próxima sessão, peça para conferir o digest e retomar um item de
   `ready_tasks`. Use `plan_status` no projeto escolhido para recuperar
   a revisão e a versão dos fatos. Registre progresso e implementação com
   `plan_record`. Para revisar, confira o conteúdo e vincule o parecer ao
   `implementation_id` e ao `binding_digest` atuais. O modelo e a delegação
   ficam a cargo do host.
5. Consulte novamente o plano comum. Se houver `blocked_by`, confira o
   pré-requisito indicado. Se a revisão local tiver sido substituída, escolha
   conscientemente os novos recibos e avance a revisão do documento comum.

```powershell
& $aag @eco ecosystem-plan status --file D:\aag\planos\migracao.json
```

A prontidão orienta a retomada. Para uma tarefa governada, o operador
confere o destino e autoriza a proposta exata pela [CLI](../reference/cli.md#seleção-em-ecossistemas).
Uma operação incerta continua exigindo recuperação no projeto de origem.
O cadastro local também não autoriza transmitir dados a uma fonte externa.

## Reproduza a sequência com arquivos descartáveis

Na raiz do AAG, indique uma pasta **nova** fora dos repositórios.

```powershell
& $python examples\ecosystem\demo.py --directory D:\aag\demo-contrato
& $aag --config D:\aag\demo-contrato\operator.toml --ecosystem demo ecosystem-plan status --file D:\aag\demo-contrato\shared.json
```

O [exemplo](../../examples/ecosystem/demo.py) cria três workspaces, registra
planos com os mesmos IDs em bancos distintos e grava `shared.json`. Cada
chamada à CLI inicia outro processo. Para exercitar o papel do host, o
script edita somente seus arquivos sintéticos e executa `python check.py`.
Os checks são declarados e a autorrevisão tem independência não comprovada.

| Após a etapa | Próxima sugestão | Motivo |
|---|---|---|
| Planejamento | Serviço A | O serviço B depende da revisão de A. |
| Implementação de A | Serviço A | Falta o parecer exigido. |
| Parecer favorável de A | Serviço B | O vínculo ainda corresponde ao conteúdo. |
| Implementação de B | Frontend | Os dois pré-requisitos estão atuais. |
| Nova edição em A | Serviço A | A evidência ficou `stale` e bloqueia B e frontend. |

A última consulta retorna JSON com `partial: true` e saída 1. B conserva
seu relato histórico. Nenhuma tarefa foi executada pela consulta. O exemplo
não depende de Redis, de conta externa ou de uma IDE.
