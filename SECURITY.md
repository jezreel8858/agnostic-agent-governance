# Segurança

## Modelo de confiança

O AAG é um mecanismo local de decisão, autorização e registro de operações.
Seu controle se aplica às operações que passam pelas interfaces e executores
integrados. Não controla automaticamente toda ferramenta disponível na IDE,
no terminal ou na conta do usuário.

A aprovação pela CLI pressupõe um contexto local operado por uma pessoa
confiável. O comando vincula uma decisão ao digest da requisição; ele não
autentica a identidade humana. O transporte MCP não oferece a operação de
aprovação. Um agente que tenha shell irrestrito com as mesmas permissões do
operador pode chamar a CLI ou modificar arquivos diretamente.

Por isso, a separação efetiva entre operador e agente depende das permissões
reais do host. Uma configuração de instruções, um receipt, um hash ou uma
checagem de caminho não constitui, isoladamente, um sandbox de sistema
operacional. Veja [fronteiras de confiança](docs/explanation/trust-boundaries.md)
e [compatibilidade dos hosts](docs/reference/host-compatibility.md).

## Dados e arquivos locais

- Mantenha estado, cache e temporários de runtime fora do checkout consumidor.
  Staging de uma atualização autorizada pode usar o diretório do próprio alvo.
- Use armazenamento local e controlado pelo usuário. O banco SQLite não é
  projetado para coordenação entre máquinas por uma pasta de rede.
- Trate o estado local e os arquivos de configuração como dados confiáveis
  do operador. Um usuário com permissão para alterá-los está dentro da
  fronteira de confiança desta entrega.
- Não coloque credenciais em políticas, pedidos de exemplo, projeções ou
  fixtures. A base não precisa de chaves de API de modelos.
- Comandos de verificação precisam de uma definição explícita e autorização
  compatível com seu efeito. Executar um teste pode escrever arquivos ou
  iniciar processos.
- Timeout do subprocesso não garante o encerramento de todos os seus filhos.
  Interrompa e inspecione processos remanescentes antes de resolver um efeito
  incerto.

## Reportar uma vulnerabilidade

Envie uma descrição mínima que permita identificar o contrato afetado, a
versão, os pré-requisitos e uma reprodução com dados sintéticos. Use o canal
privado de segurança do GitHub se ele estiver habilitado no repositório.
Se esse canal não estiver disponível, contate o mantenedor para combinar um
canal privado antes de publicar detalhes exploráveis.

Não envie credenciais, projetos privados ou uma prova que dependa de causar
dano em um ambiente real. Não há promessa de prazo de correção ou de cobertura
de versões anteriores nesta fase inicial; o mantenedor avaliará os relatos
e registrará as versões afetadas e a correção aplicável.
