# application

Casos de uso que coordenam política, autorização, execução, persistência e recuperação.

`GovernanceService` é a entrada compartilhada por CLI e MCP. `BoundedChange`, em
`tasks.py`, prepara propostas imutáveis e coordena as operações existentes;
o progresso agregado é derivado dos runs, sem outro lifecycle para seus efeitos.
A conclusão combina regras puras do domínio com observações atuais do manifesto,
sob o mesmo lock entre processos usado pelos efeitos avulsos.
