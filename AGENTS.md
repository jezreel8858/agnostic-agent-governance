# Colaboração no Agnostic Agent Governance

## Mandato e escopo

Siga a solicitação autorizada pelo mantenedor. Evite planos, aprovações e workflows redundantes. Preserve permissões, integridade e controles efetivos.

## Branches

Crie novas branches de trabalho sempre a partir de `origin/develop`, após atualizar as refs remotas. Antes de publicar ou atualizar um PR, confira se `develop` avançou e resolva os conflitos na branch do PR, preservando as alterações das duas entregas.

## Arquitetura

- Preserve o monólito modular. Mantenha mudanças locais e prefira a solução mais simples que preserve os controles.
- Domínio puro. Integrações dependem do núcleo. Componha adaptadores em `application/service.py`.
- Coordenadores usam operações compartilhadas. Evite dependências entre coordenadores, acesso a membros privados alheios e abstrações sem consumidor.
- Uma implementação das decisões e do lifecycle para CLI, MCP e hosts.
- Configuração canônica e projeções identificadas.
- Cada alegação de controle precisa de evidência e limite documentados.
- SDKs de fornecedores são opcionais.
- Estado, cache e temporários de runtime ficam fora do checkout e são configuráveis.
  Staging de uma atualização autorizada pode usar o diretório do alvo para sua substituição atômica por arquivo.

## Qualidade

Implemente testes focais para riscos materiais. Não execute a suíte completa localmente; a matriz ampla pertence ao GitHub Actions. Atualize a documentação junto do comportamento. Nunca declare homologação de um host com base apenas em fixtures.

## Organização

Consulte [o mapa do repositório](docs/architecture/repository-map.md) e a documentação do contexto modificado.
