# Homologar o onboarding em Windows corporativo

Registre cada combinação de SO, Python, AAG, pack, IDE, plugin, superfície
Copilot, shell e método de instalação. Use projetos descartáveis e políticas
aprovadas. Não envie dados privados para o repositório ou para o PR.

## Preparar

- Obtenha uma construção de desenvolvimento posterior a 0.2.0, confira a
  procedência e os digests e disponibilize [initialize-aag](initialize-aag.md).
- Use uma conta comum, um diretório alternativo autorizado com espaços e
  Unicode e um temporário gravável. Mantenha pelo menos um servidor MCP,
  uma skill independente e instruções corporativas preexistentes.
- Abra onze repositórios sintéticos. Reserve outra raiz para testar exclusão
  e uma segunda janela. Conserve uma cópia privada da configuração anterior.

## Validar a instalação gráfica antes da primeira janela

1. Em uma VM limpa autorizada, use uma conta padrão sem Python, pip, uv ou
   pipx. Obtenha o [instalador de teste](windows-installer.md) conferido pela
   equipe responsável e desligue a rede da VM após o download. Mantenha os
   controles do Windows e as políticas da organização. Registre separadamente
   bloqueios antes da abertura do assistente e falhas de validação.
2. Instale pelo assistente em uma unidade local permitida. Selecione o
   Copilot do cliente avaliado. Confira o resumo, a conclusão, a presença
   de `initialize-aag` e das referências pessoais. Antes de abrir o projeto,
   confirme a ausência de novos servidores MCP e manifestos nos projetos.
   Registre a revisão, o SHA-256, a assinatura observada, o tamanho e o tempo.
3. Repita em máquina corporativa de teste que já use uv. Preserve o ambiente
   existente e compare os dados de origem antes e depois. Em ensaio separado,
   pare todos os escritores e avalie a migração explícita de uma cópia
   descartável sem registros vinculados. Confirme o destino do TOML e a
   abertura dos bancos vazios. Retome o histórico na instalação original.
4. Ao retomar a rede conforme a política, abra a IDE. Confira que a skill usa
   o `bin\aag.exe` esperado e que o agente reconhece `standalone`. Observe o
   carregamento nativo no cliente antes de continuar. Se a organização bloquear
   o EXE, interrompa esse ensaio e registre o canal alternativo autorizado.

## IntelliJ IDEA e Copilot

1. Identifique a versão do Copilot e abra seu editor de configuração MCP.
   Confirme o arquivo efetivo com `servers`. O servidor MCP integrado da
   JetBrains, quando autorizado, fornece descoberta. Ele é distinto do
   processo AAG lançado pelo Copilot.
2. Confira se a IDE lê `~/.copilot/skills` e as instruções globais de
   IntelliJ. Invoque a skill e registre como o cliente selecionou o recurso.
3. Examine a prévia. Se a descoberta trouxer só módulos, pastas incompletas
   ou faltar a âncora, escolha as raízes explicitamente. Confirme os onze
   projetos e a exclusão da outra raiz. Autorize arquivos e admissão em
   decisões separadas.
4. Confira argumentos, instruções, competências MCP e preservação dos dados.
   Teste o transporte. Reinicie o servidor no plugin e observe a lista real
   de ferramentas antes de iniciar um chat novo.

## VS Code e Copilot

Repita a prova em outro perfil. Registre se a superfície ativa usa o
ambiente Copilot ou a integração local do VS Code. No primeiro caso,
confira o diretório Copilot efetivo e `mcp-config.json`. No segundo,
confirme o editor MCP e faça o merge assistido conforme o
[guia dos hosts](host-bundles.md). Evite servidores duplicados no projeto.
Revise o .code-workspace ou escolha explicitamente o inventário. Registre
se o cliente exige aprovação de ferramentas ou confiança na pasta.

## Evidências e critérios

- Em chat novo pergunte “Analise o fluxo entre o frontend e o integrador”.
  Observe no log do cliente a chamada de inventário sem argumento de janela,
  a seleção correta de cada projeto e o uso do contexto devolvido.
  Verifique que o servidor da segunda janela não recebe a operação.
- Em um ecossistema com um projeto registrado fora da janela, confirme a
  recusa da resolução direta e do plano misto. Retire um projeto admitido e
  repita com o contexto anterior. Confira que nenhum backup, TOML pessoal
  ou recibo aparece em `git ls-files --others` de qualquer checkout.
- Registre a prontidão com e sem diretório de worktrees. Confira a opção
  de permanecer em consulta e que a verificação não cria uma demanda.
- Retome uma demanda de teste com plano conhecido. Confira revisão,
  pendências e autorização. Em dúvida sobre a identidade, o agente deve
  pedir esclarecimento. Uma pergunta simples pode ser respondida diretamente.
- Registre separadamente instalação, integridade, descoberta, carregamento
  nativo observado, chamada no host e retomada. Sem observação do cliente,
  marque a etapa como não verificada. Uma resposta do modelo não é prova.
- Repita a inicialização. Exija zero gravações no ambiente íntegro.
  Remova uma referência descartável e verifique reparo focal. Modifique
  uma instrução local e confira preservação no rollback. Confirme o servidor
  anterior, as skills independentes, bancos e worktrees.
- Registre duração, chamadas, reinícios, intervenções e códigos de falha.
  Não deduza consumo de créditos do tamanho das respostas.
- Para o EXE, confira a recusa de manutenção com o servidor ativo. Após
  fechá-lo, teste reparo, atualização e reversão compatível com artefatos
  aprovados. Confirme a estabilidade do caminho MCP e a preservação do TOML,
  dos inventários e bancos. Desinstale pelo Windows e coteje o relatório com
  os arquivos alterados e os dados originais.
  Compare também os hashes das skills compartilhadas. Em VM descartável,
  interrompa a remoção, tente novamente e confira o diário. Teste a recusa
  de migração com demanda e reserva reais do piloto, preservando a origem.

## Prova automatizada complementar

Com Git e um wheel com extra MCP instalado fora do checkout, execute
`python -I -B scripts/onboarding_check.py --executable CAMINHO_ABSOLUTO`.
A prova cria os dados em um temporário e usa a CLI real. Ela registra
operações, bytes, arquivos lidos pela prévia, mudanças, chamadas MCP e
tempos. Na primeira janela consulta 11 projetos e tenta usar a referência
de um 12º admitido só na segunda. O cenário integra a prova Windows do kit.
A conclusão dessa prova continua exigindo avaliação separada nas IDEs.
