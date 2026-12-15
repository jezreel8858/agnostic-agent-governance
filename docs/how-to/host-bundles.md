# Preparar uma integração de host

As projeções conectam instruções do host às fontes canônicas do AAG. Elas
não comprovam execução nativa, interceptação de ferramentas ou permissão
preventiva na IDE.

## Gerar um bundle revisável

Com um workspace inicializado, escolha um diretório de saída próprio:

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME render --host codex --output BUNDLE
```

Substitua `WORKSPACE`, `RUNTIME` e `BUNDLE` por paths reais. O destino do bundle
é uma área de preparação explícita, distinta da raiz do workspace.
Os hosts reconhecidos são `codex`, `claude`, `copilot-cli` e
`copilot-jetbrains`. `--host-version` registra a versão informada; não transforma
essa declaração em homologação.

Leia `BUNDLE.md`, `compatibility.json` e o manifesto de digests gerados.
Inspecione conflitos antes de instalar os arquivos no host. O gerador não
sobrescreve conteúdo preexistente divergente e não ativa hooks nativos
automaticamente.

O projeto consumidor conserva suas próprias instruções e permissões. Revise
as referências e a configuração MCP junto delas, seguindo a
[matriz de compatibilidade](../reference/host-compatibility.md).

## Iniciar o servidor MCP

Instale o extra `mcp`. O processo que o cliente deve iniciar é:

```console
aag --workspace WORKSPACE --runtime-dir RUNTIME mcp
```

Na configuração do host, use paths absolutos e argumentos separados.
O transporte é stdio: stdout transporta mensagens do protocolo, não texto
de interface. Não adicione wrappers que imprimam banners em stdout.

As ferramentas de operação são `prepare`, `run_status`, `execute` e
`reconcile`. As de tarefa são `task_prepare`, `task_status`, `task_execute` e
`task_reconcile`. Aprovação de operação ou tarefa e resolução por relato do
operador permanecem na CLI.
Compartilhar shell irrestrito e o mesmo usuário com o agente pode contornar
essa separação; configure o host conforme sua necessidade de isolamento.

## Evidência de suporte

Uma normalização de eventos testada com fixtures sustenta o contrato dessas
fixtures. Uma sessão real de host exige teste próprio da versão, superfície
e controles envolvidos. Registre essas dimensões quando acrescentar uma
integração; não substitua uma capacidade ausente por um mock no relatório de
homologação.

Para exercitar a tarefa `bounded-change`, siga o
[roteiro Codex/Copilot JetBrains](bounded-change-host-pilot.md). Use a sessão
principal em modo de agente com MCP habilitado. O perfil `aag-reviewer`
fornecido pelo bundle é somente de revisão e não deve ser usado como executor.
