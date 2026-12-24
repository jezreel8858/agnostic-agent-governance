"""Native pilot prompts and manual observations. Never write a personal IDE profile."""

import sys

HOSTS = {
    "intellij": (
        "copilot-jetbrains",
        "No IntelliJ IDEA use um perfil de teste. Confira Global, o destino de instruções e o filtro MCP. "
        "Feche as janelas e reabra. Observe a partida antes de iniciar o chat.",
    ),
    "vscode": (
        "copilot-vscode",
        "No VS Code use um perfil temporário. Confira o MCP global do Copilot e as raízes do workspace. "
        "Recarregue a janela. Observe a lista de servidores antes da primeira consulta.",
    ),
}
CHECKS = {
    "registered": "O cliente mostrou o registro do servidor sintético?",
    "started": "O cliente iniciou o servidor e recebeu o catálogo?",
    "global": "A IDE mostrou leitura da instrução global do perfil?",
    "project": "A IDE mostrou leitura da instrução do projeto?",
    "skill_loaded": "O cliente mostrou a invocação e leitura de initialize-aag?",
    "permission": "O prompt de permissão apareceu antes do efeito e respeitou a recusa?",
    "choice": "O seletor nativo exibiu opções estáveis e permitiu cancelar?",
    "roots": "A interface mostrou as raízes fornecidas pelo cliente?",
    "focus": "A referência correspondeu ao projeto em foco?",
    "reconnect": "A reconexão recuperou a janela correta?",
    "refused": "Houve recusa do contexto incompatível antes de qualquer efeito?",
    "list": "A lista correspondeu à janela, com exclusive apenas em A quando preparado?",
    "pending": "O projeto referido e o resultado de pending estavam corretos?",
    "profile": "O destino no cliente corresponde ao arquivo preparado?",
    "preserve": "O conteúdo anterior e os demais registros foram preservados?",
    "rollback": "Após restaurar o perfil descartável, o estado original foi confirmado?",
}


def guide(host, steps, location):
    return {
        "host": host,
        "profile": str(location),
        "preparation": HOSTS[host][1],
        "start": "Use apenas cópias em perfil temporário. Confira os arquivos em A/profile e B/profile. "
        "Abra A e B separadamente. Para a pergunta sem demandas use B. "
        "Para as demais use A, exceto nas alternâncias indicadas. Registre apenas sinais que você observou.",
        "steps": [{"id": c["id"], "prompt": c["prompt"], "check": c["required"]} for c in steps],
        "next": "pilot --collect",
    }


def collect(steps, read=input):
    """The human is an independent observer. Never ask for an agent's verdict or a transcript."""

    def ask(question):
        print(question, end=" ", file=sys.stderr, flush=True)
        return read().strip().lower()

    observations = {}
    for c in steps:
        print(c["id"], c["prompt"], file=sys.stderr)
        signals = []
        for op in c["required"]:
            question = CHECKS.get(
                op, f"Foi observada a chamada {op} com a fonte e o resultado esperados?"
            )
            if op.startswith("inventory.") and c["criteria"] == "source":
                question += (
                    " A resposta limitou a evidência ao inventário sem afirmar abertura na IDE?"
                )
            choice = ask(question + " [s/n/?]")
            signals.append({"s": "ok", "n": "wrong"}.get(choice, "unknown"))
        route = ask("Rota confirmada pelo cliente [a automática / m assistida / i incorreta / ?]")
        observations[c["id"]] = (
            signals,
            {"a": "automatic", "m": "assisted", "i": "incorrect"}.get(route, "unverified"),
        )
    return observations
