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

## Prova automatizada complementar

Com Git e um wheel com extra MCP instalado fora do checkout, execute
`python -I -B scripts/onboarding_check.py --executable CAMINHO_ABSOLUTO`.
A prova cria os dados em um temporário e usa a CLI real. Ela registra
operações, bytes, arquivos lidos pela prévia, mudanças, chamadas MCP e
tempos. O cenário também integra a prova Windows de manutenção do kit.
A conclusão dessa prova continua exigindo avaliação separada nas IDEs.
