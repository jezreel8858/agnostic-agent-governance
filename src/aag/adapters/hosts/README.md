# Hosts

`project_bundle` e `ecosystem_bundle` projetam o pack canônico com uma única
entrada MCP para o modo escolhido. Ambos usam o mesmo staging determinístico,
preservam arquivos existentes e não ativam hooks.

`normalize_event` e `map_verdict` traduzem formatos documentados para o domínio e
de volta, sem executar ferramentas ou fornecer autorização. `compatibility_report`
registra host, superfície, versão, SO, operação e qualidade da evidência. A ausência
de observação nativa permanece `unknown`.

Veja [compatibilidade e limites](../../../../docs/reference/host-compatibility.md)
e os testes focais em `tests/conformance`. A implementação não duplica regras de
política ou lifecycle do serviço de aplicação.
