# ADR 0014 — Distribuir wheel e kits com Python aprovado

**Decisão aceita para a distribuição inicial.**

## Contexto

A instalação sem checkout precisa caber em diretórios graváveis, sem
elevação, alteração da máquina ou dependência da internet durante o uso.
O piloto corporativo ainda deve verificar se há um interpretador aprovado
nas máquinas de destino. A ausência de Git afeta operações como worktrees,
sem impedir a instalação.

## Alternativas

| Opção | Python e portabilidade | Tamanho e código nativo | Confiança e operação |
|---|---|---|---|
| Wheel com Python existente | Exige Python autorizado. Um wheel do AAG atende vários sistemas com dependências compatíveis. | Menor artefato próprio. Bibliotecas nativas vêm em wheels adequados ao SO e ABI. | TI mantém o Python. Conferir origem do índice e do wheel. Recriar o ambiente com versão fixa para recuperar. |
| Python obtido pelo uv | Dispensa instalação anterior de Python quando downloads e gerenciador são permitidos. | Acrescenta o interpretador e cache por plataforma. As extensões continuam dependentes de ABI. | Aprovar origem, versão e executável separadamente. Atualizar o Python e recriar ambientes. Mais um canal para auditar e permitir no antivírus. |
| Kit offline com interpretador separado | Funciona sem Python prévio na imagem inicial se a TI entregar e instalar um Python compatível antes do kit. | ZIP maior por perfil, Windows x64 e versão menor, com wheels nativos. O Python fica fora do ZIP. | Verificar hash externo e assinatura do interpretador aprovado. Atualizar dependências por novo kit. Entrada estável e recuperação local. |
| Executável autossuficiente | Pode dispensar Python instalado. Requer builds e provas específicas para cada plataforma. | Inclui runtime, recursos e extensões. Tamanho e tempo de extração precisam de medição. | Assinar binários, validar antivírus e allowlisting, responder a CVEs do Python reconstruindo e redistribuindo a aplicação. Exige testar subprocessos, MCP, atualização e recuperação por plataforma. |

## Decisão e reavaliação

Manter o wheel e os kits com Python aprovado, sem distribuir um segundo
runtime. O operador controla atualizações e versões. A construção dos ZIPs
tem custo de matriz, mas preserva o instalador gerenciado e o mesmo wheel
validado. Os custos relativos acima são qualitativos.

Reabrir a decisão se o piloto demonstrar que obter Python autorizado é um
impedimento material, mesmo com provisionamento separado. Registrar máquinas
afetadas, política impeditiva, alternativas tentadas, tamanho, tempo de
instalação, assinatura, atualização de segurança e recuperação antes de
financiar outra distribuição. Consulte o [roadmap](../../roadmap.md) e o
[guia de instalação](../../how-to/installation.md).
