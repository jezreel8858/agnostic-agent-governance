# ADR 0017 — Observar mudanças na janela sem alterar a admissão

**Status** adotada. O comportamento das IDEs corporativas aguarda piloto.

## Contexto

Depois do [onboarding](0015-onboarding.md), o cliente pode trocar de janela,
abrir repositórios ou omitir módulos. Um arquivo salvo, uma lista de raízes
e uma consulta à âncora têm coberturas diferentes. Usar a sincronização
como consulta poderia inicializar projetos e substituir a seleção vigente.

## Decisão

O servidor mantém o vínculo autorizado com a janela lógica, configuração
e âncora. Um novo perfil exige seleção comprovada pelo host ou pelo operador.
A observação consulta só a fonte permitida. Agrupa pastas pela mesma raiz
usada na prévia local e compara os resultados com os vínculos do
[índice de coordenação](0013-parallel-work.md). O domínio classifica
diferenças e a aplicação revalida inventário, identidades e geração.
O arquivo indicado pelo cliente pode identificar o alvo entre os vínculos
válidos. A reserva e a autorização da operação continuam separadas.

Uma ausência parcial indica falta de evidência. Mesmo com cobertura completa,
a observação só sinaliza diferenças. A CLI permite revisar e confirmar a
composição exata, inclusive remoções. Na sincronização, módulos são metadados
do projeto. Uma mudança apenas nesses nomes preserva as referências e a geração.

Cada conexão pode reutilizar por cinco segundos as pastas normalizadas.
Mudança de escopo, geração ou conteúdo da fonte, falha de identidade,
atualização explícita ou alvo desconhecido exige nova verificação. O AAG
opera sob demanda, sem monitor permanente. A API pública do FastMCP usada
aqui permite pedir raízes e carece de um receptor por conexão para mudanças.

## Consequências

Uma chamada recupera contextos e diferenças. Ainda há custo de verificar
cada checkout devolvido. Clientes sem raízes podem usar a fonte configurada.
Uma lista explícita impede buscar candidatos adicionais. O
[roteiro de piloto](../../how-to/onboarding-pilot.md) distingue evidência
de protocolo, comportamento do cliente e destino das edições nativas.
