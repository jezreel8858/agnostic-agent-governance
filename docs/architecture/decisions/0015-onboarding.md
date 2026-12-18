# ADR 0015 — Inicialização pelo agente e contexto persistente

Status aceito para desenvolvimento após 0.2.0.

## Contexto

O piloto com várias raízes exigiu reconstruir o ambiente no terminal,
copiar digests e ensinar a janela em cada conversa. O cliente controla
descoberta de skills, diretórios, permissões e seleção de ferramentas.
Essas capacidades variam mesmo entre superfícies de um fornecedor.

## Decisão

O pack fornece uma skill autônoma com referências progressivas. Uma
distribuição futura extrai esse recurso e o conjunto completo do mesmo
wheel verificado. Antes de haver MCP o agente pode identificar uma instalação
compatível e recorrer ao [percurso de distribuição](0014-python-distribution.md).

A CLI do operador compõe um serviço local. A prévia vincula os arquivos
observados, os bytes propostos, o ambiente e a composição da janela. O
operador decide sobre alterações e admissão. O [ciclo de trabalho](0013-parallel-work.md)
continua responsável pela identidade e autorização de cada destino.
Os adaptadores produzem bytes ou oferecem integração assistida. O diário
privado permite conferir cada gravação e recuperar uma execução parcial.

O perfil pessoal usa nomes distintos dos IDs de projeto. Os clientes
descobrem os metadados e consultam a skill pertinente. O manifesto deriva
a orientação curta enviada pelo MCP e pelas instruções persistentes.
O operador pode vincular uma janela a um servidor específico. Uma operação
de projeto exige seleção inequívoca nesse modo.

## Consequências

O contexto persistente reduz ações manuais sem criar um orquestrador ou
conceder autorização pelo conteúdo de uma skill. Decisões da
[biblioteca externa](0011-governed-skill-imports.md) continuam locais.
O runtime e os backups pressupõem um diretório privado do operador.
Os locks coordenam participantes cooperativos. A última comparação antes
da substituição reduz a janela de corrida com outros editores, sem oferecer
isolamento contra outro processo malicioso da mesma conta. Cada arquivo tem
seu próprio ponto de publicação. Git, SQLite e a IDE têm ciclos separados.
O [piloto](../../how-to/onboarding-pilot.md) registra o que depende do cliente.
