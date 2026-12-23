# Workroom Agent — guia detalhado

A descrição curta, a instalação e a primeira execução estão no [README](../README.md). Este guia explica o aplicativo por seção.

Um aplicativo de desktop local em Python para o motor `agent_sim` existente. Tem temas claro e escuro, uma barra lateral para espaços de trabalho e chats, e uma área de trabalho com abas. Você usa seu próprio motor, modelos e API.

A interface usa o projeto de console diretamente. Ela não duplica a lógica do agente e não modifica `config.ini`, `mcp_servers.json`, `.runtime_project` nem o código-fonte do projeto.

![Tela principal do Workroom Agent](screenshots/home.png)

## Inicialização

Abra uma versão publicada como qualquer outro aplicativo. No Windows, use o menu Iniciar ou `Workroom Agent.exe`. No macOS, abra pela pasta Aplicativos. No Linux, execute o AppImage ou `./workroom-agent`. Consulte o [README](../README.md#download) para saber qual arquivo baixar para cada sistema.

Se você clonou o repositório, execute **`setup.bat`** uma vez (`./setup.sh` no macOS e no Linux) e depois **`start.bat`** (`./start.sh`). O motor está na pasta `agent_sim` deste repositório, então não é preciso baixar mais nada. No Windows, o aplicativo abre em uma única janela sem console por meio de `pythonw.exe`. A janela de `start.bat` aparece por um instante e fecha. A opção **Configurações → Sobre → Criar atalho** cria atalhos na área de trabalho e no menu Iniciar que abrem a janela do aplicativo diretamente. Quando o aplicativo roda sem console, toda a saída é gravada em `agent-sim.log` na pasta de dados. Se a inicialização falhar, o motivo aparece em uma caixa de mensagem e em `agent-sim-start-error.log`, ao lado de `main.py`. Para ver a saída em tempo real, inicie o aplicativo com **`start-console.bat`**.

Você também pode iniciar o aplicativo pelo PowerShell na pasta do repositório.

```powershell
.\.venv\Scripts\python.exe main.py
```

Você pode indicar outro motor ou projeto ao iniciar.

```powershell
.\.venv\Scripts\python.exe main.py --engine-path "D:\projects\agent_sim" --project "D:\work\my-project"
```

`--data-dir "D:\agent-sim-data"` permite escolher uma pasta de dados separada, por exemplo para um perfil de teste independente.

## Primeira sessão

1. Em **Configurações → Conexão**, confira o endpoint e o “ID do modelo”. Na primeira execução, a interface lê esses valores de `agent_sim/config.ini` e `AGENT_SIM_*`.
2. Crie um espaço de trabalho pelo botão de pasta da barra lateral ou selecione uma pasta abaixo do campo de mensagem.
3. Escolha o modelo e o modo de permissões, descreva a tarefa e pressione Enter.
4. Pedidos de permissão e perguntas do agente aparecem logo acima do campo de mensagem.
5. O botão do painel à direita abre alterações da sessão e do Git, arquivos, estatísticas, subagentes e o navegador MCP integrado.

## Espaços de trabalho

Um espaço tem nome, uma ou mais pastas e seus próprios chats. A barra lateral mostra os espaços em árvore. A seta recolhe o espaço, `+` abre um novo chat nele e o clique direito ou `⋯` mostra as opções de edição e exclusão.

A primeira pasta é a principal, onde começam os chats novos. Escolha outra pasta abaixo do campo de mensagem. O agente acessa todas as pastas do espaço. Elas entram como diretórios de trabalho do motor e são listadas no contexto. Excluir o espaço deixa os chats e pastas no disco. Chats sem espaço ficam em “Sessões recentes”. Mova um chat pelo menu dele.

Em um projeto git, novos chats podem trabalhar em uma branch própria (**Configurações → Agente → Onde os novos chats de um projeto git trabalham**). Você pode usar uma branch por chat ou uma branch compartilhada para os chats de um espaço de trabalho. A branch fica em uma pasta separada (um git worktree na pasta de dados do aplicativo). Assim, os chats paralelos ficam separados e a cópia de trabalho do projeto fica como você a deixou. A pasta deixa de fora os arquivos ignorados pelo git, como dependências e `.env`. O cabeçalho do chat mostra a branch. Pelo menu do chat, você pode mesclá-la ao projeto ou excluí-la junto com a pasta. Se houver um conflito de mesclagem, o projeto fica como estava. Esquemas e webhooks têm o mesmo controle para cada execução.

## Importar sessões do console

**Importar sessão** abre uma lista pesquisável de sessões da versão de console. Não é preciso procurar os arquivos à parte. **Escolher arquivo…** aceita `conversation.json`, `history.jsonl`, um dump `/dump` ou uma exportação do Desktop.

A importação lê o registro passo a passo `history.jsonl` porque `conversation.json` contém apenas a memória compactada, com uma mensagem do usuário e uma resposta combinada por turno. São restaurados o raciocínio, o texto entre etapas, as chamadas de ferramentas com argumentos e resultados completos, erros, tokens e tempo de trabalho. Os blocos são agrupados como num chat novo. Para um dump `/dump`, o log é encontrado automaticamente no arquivo do motor.

Os turnos recuperados de uma sessão anterior vêm do instantâneo e do registro `working_memory`. A CLI limita os resultados ali a 8000 caracteres e reúne o raciocínio do turno. Inserções de serviço como `[RESTORED HISTORICAL SESSIONS…]` ficam ocultas nas mensagens do usuário e continuam chegando ao modelo.

Você pode continuar o chat após importar. Para atualizar sessões importadas com uma versão anterior do aplicativo, importe-as novamente.

## Usar o chat

- **Editar e excluir.** Passe o ponteiro sobre uma mensagem para ver os botões. As mesmas ações estão no menu de contexto. Após editar, o contexto do turno seguinte é reconstruído com o histórico visível.
- **Reenviar.** No editor da sua mensagem, o botão remove tudo o que veio depois e executa o turno de novo.
- **Continuar geração.** O botão aparece numa resposta interrompida, por exemplo após perder a conexão. A resposta continua na mesma mensagem e conserva o trecho recebido.
- **Código.** Blocos de código têm um botão para copiar. Blocos `svg` e `html` podem ser visualizados com a renderização.
- **Imagens.** Cole com Ctrl+V ou arraste para a janela até seis imagens PNG, JPEG, GIF ou WebP. Imagens grandes são reduzidas para 2048 px. O arquivo é salvo na pasta da sessão, o agente o vê com `view_image` e uma miniatura aparece no chat. Se “Visão” estiver desativada, ela é ativada automaticamente.
- **Arrastar e soltar arquivos.** Arraste ou cole com Ctrl+V até oito arquivos de 20 MB cada, de qualquer pasta, inclusive num chat em pasta temporária. A página lê o arquivo e o aplicativo coloca uma cópia na pasta do chat (`runtime/<id>/core/attachments`). O original fica no lugar. Um arquivo de texto de até 200 000 caracteres entra inteiro na mensagem. Para arquivos maiores ou binários, a mensagem traz o caminho da cópia para o agente abrir com suas ferramentas. O botão “+” continua anexando arquivos do projeto.
- **Novo chat a partir daqui.** Use o botão de ramificação da mensagem ou o menu de contexto. Partindo de uma resposta, o novo chat inclui o histórico até ela. Partindo da sua mensagem, inclui o histórico anterior e coloca o texto no campo para editar e enviar. Uma ramificação da última resposta recebe a memória do motor como está. A partir de um ponto anterior, a memória é reconstruída com o histórico visível. Os resultados completos das ferramentas são copiados. O chat original fica como estava e o novo se chama “… · ramificação”.
- **Horário das mensagens.** Sua mensagem mostra o horário do envio. A resposta mostra o início e a duração (“14:32 · 2 min 13 s”). Mensagens de outros dias também mostram a data. O horário aparece na exportação Markdown/HTML e na busca. Pode ser ocultado em **Configurações → Aparência**. Mensagens anteriores a esta versão não mostram horário.
- **Nova resposta em outro chat.** Quando um turno termina em um chat fechado, aparece um ponto ao lado dele na lista. Ao abrir o chat, o ponto some. Desative em **Configurações → Aparência**.
- **Tokens ao lado da resposta.** Ao lado do horário aparece quantos tokens o turno leu na última solicitação ao modelo e quantos escreveu, como “45,2K → 830 tokens”, conforme o servidor. “≈” indica uma estimativa quando o servidor não enviou números. Os dados também aparecem na exportação e podem ser desligados no mesmo lugar.
- **Cache ao lado da resposta** (**Configurações → Aparência → Cache do servidor**, ativado). Ao lado dos tokens, “cache 41K · relidos 3,4K” mostra quanto o servidor aproveitou do cache na primeira solicitação do turno e quanto releu no turno inteiro. A dica detalha cada solicitação. Se o servidor descartar mais que o limite de conteúdo guardado da solicitação anterior (8000 tokens por padrão), o ícone fica em destaque e indica a causa provável. Pode ser troca de modelo, ferramentas, prompt do sistema ou slot, compactação ou edição do histórico, cache ocupado por outro chat ou subagente, ou reinício. Conteúdo novo, como sua mensagem e resultados de ferramentas, não conta como perda. Os números vêm do servidor (`timings.cache_n`/`prompt_n` no llama.cpp, `prompt_tokens_details.cached_tokens` nos compatíveis com OpenAI). O ícone só aparece se o servidor fornecer os números.
- **Evitar reler o prompt** (**Configurações → Agente → Cache do servidor**). Um servidor com cache (llama.cpp com um slot) reaproveita o chat enquanto o início da solicitação ficar igual. Quatro opções mantêm esse início estável e podem restaurar o comportamento anterior:
  - **Planejar com o mesmo prompt e ferramentas** (ativado). A solicitação de planejamento repete o prompt do sistema, as ferramentas e o histórico da solicitação de trabalho. A instrução para planejar vai no fim, depois da sua mensagem. Antes, com um prompt e ferramentas separados, o servidor lia a conversa inteira duas vezes por turno. Agora só lê o fim. As regras do motor impedem gravações durante o planejamento antes de hooks ou cartões. É possível ler arquivos se “Ler durante o planejamento” estiver ativado. Outras ações ficam bloqueadas.
  - **Lista fixa de ferramentas** (ativado, vale quando “Esquemas completos das ferramentas” está desativado). O agente chama as ferramentas encontradas com `tool_search` por meio de `use_tool(name, arguments)`. A lista da solicitação e os nomes das ferramentas adiadas no prompt de sistema ficam fixos. O chat mostra a chamada da própria ferramenta. Permissões e hooks usam o nome dela.
  - **Modo de permissão no prompt de sistema** (desativado). Quando o modo “Planejamento” ou a lista de ferramentas que pedem permissão muda, o agente recebe a informação com a sua mensagem (`<permission_state>`). O aviso de planejamento desligado para o turno também acompanha a mensagem. Antes isso ficava no prompt de sistema, então mudar de modo ou alternar “Planejamento” fazia o servidor reler tudo.
  - **Títulos das notas no prompt de sistema** (desativado). Veja “Bloco de notas”.
- **Cache do chat no disco do servidor** (**Configurações → Conexão**, desativado). Só para llama.cpp iniciado com `--slot-save-path FOLDER`. Antes de outro chat ou subagente usar o slot, o cache atual é salvo em um arquivo no servidor (`POST /slots/<id>?action=save`, um `agentsim-<chat>.bin` por chat). Ele é carregado antes da próxima solicitação (`action=restore`), assim o servidor não relê a conversa. O cache dos subagentes não é salvo. O mínimo para salvar é 8000 tokens e pode ser alterado. Uma conversa curta é mais rápida de reler. O aplicativo registra os donos dos slots em `slot-cache.json` na pasta de dados, compartilhado por todos os chats. Tudo ocorre na fila comum de solicitações ao modelo. O slot é conhecido se “Slots do llama.cpp” estiver ativado ou o servidor só tiver um slot. Se o servidor não aceitar, o aplicativo avisa e para de pedir. Os arquivos ficam no servidor e ocupam centenas de MB a vários GB em conversas longas. Apagar o chat não apaga seu arquivo. A linha do tempo mostra “Cache do chat a partir do disco do servidor”, e a dica do ícone mostra quantos tokens foram carregados.
- **Seu próprio modelo com um clique** (a etapa “Modelo” da configuração inicial e **Configurações → Servidores de modelos**). O aplicativo examina a placa de vídeo, a memória e os discos e sugere um motor, um modelo e uma pasta; “Baixar e iniciar” faz o resto. O motor é testado antes de o modelo ser baixado, então uma versão que não roda aqui custa pouco e outra é sugerida. Um download continua depois de uma queda, de uma pausa ou do fechamento do aplicativo, e cada arquivo é comparado com o seu SHA-256. Depois o modelo é iniciado, recebe o pedido de uma resposta e de uma chamada de ferramenta e é escolhido para novos chats. “Alterar” abre o motor (llama.cpp, KoboldCpp, Ollama, um programa que você tem ou um arquivo compactado pelo endereço), a versão e a variante dele, o modelo, as pastas e as fontes (um espelho do Hugging Face, sua própria lista de modelos, uma chave). Além dos modelos sugeridos, ali dá para encontrar qualquer modelo GGUF do Hugging Face pelo nome ou pelo endereço: só os arquivos da variante escolhida são baixados, junto com a tabela de n-gramas dela quando a variante vem sem uma. Se algo falhar, o cartão diz por quê e o que fazer em seguida. O que foi baixado fica mais abaixo na mesma página: atualizar um motor ou voltar à versão anterior, apagar ou mover as pastas. O LM Studio e o Strata são instalados a partir dos próprios sites.
- **Servidores de modelos iniciados pelo aplicativo** (**Configurações → Servidores de modelos**). Um perfil inicia um servidor neste computador: o aplicativo executa o comando, mostra se o servidor responde, guarda o que ele imprime e o encerra ao fechar, a menos que o perfil mande deixá-lo rodando; um perfil também pode iniciar junto com o aplicativo. Para llama.cpp, Strata, Ollama, LM Studio, KoboldCpp e vLLM você escolhe um ajuste pronto (um chat com o contexto inteiro, vários chats e subagentes, pouca memória de vídeo, somente processador), o programa, o modelo e o contexto, e o aplicativo escreve o comando e o mostra como será executado; “Escrever o comando eu mesmo” deixa o comando com você, para outro motor ou outra versão. O programa e os modelos são procurados neste computador: onde o perfil indica, no PATH e onde os instaladores os colocam; depois você escolhe o modelo em uma lista: os modelos do próprio Strata por família e versão, os do Ollama, os arquivos GGUF do LM Studio, do Hugging Face, do cache do llama.cpp e das pastas que os perfis já usam, e os modelos do Hugging Face para o vLLM. A maioria dos modelos que veem imagens guarda essa parte em um arquivo `mmproj` separado: o aplicativo o encontra ao lado do modelo e avisa quando falta. “Usar nos chats” coloca o endereço do perfil em **Configurações → Conexão**. Os perfis ficam neste computador e nunca vão em um arquivo de configurações.
- **Responder novamente.** O botão na última resposta gera outra com a mesma solicitação. A anterior fica como variante (**Configurações → Aparência**, “Manter respostas anteriores”, ativado). Use ‹ 2/3 › para percorrer as variantes. O chat continua pela variante visível e reconstrói a memória do motor para ela. As edições de arquivos das variantes anteriores não são revertidas.
- **Elementos visuais nas respostas** (**Configurações → Agente**, ativado). O agente pode desenhar um mockup, um diagrama ou um gráfico pequeno, ou mostrar opções lado a lado, na própria resposta e com as cores do seu tema. Os botões de um elemento visual inserem uma resposta no campo de mensagem depois do texto que você já digitou. Você mesmo envia a resposta. O elemento visual roda em um ambiente isolado, sem acesso ao aplicativo nem à internet. O botão com o ícone de olho alterna para a visualização do código. Cada solicitação inclui cerca de 130 tokens para esse recurso. As regras de desenho só são enviadas quando o agente desenha.
- **Mídia nas respostas** (**Configurações → Aparência**, ativado). Quando o agente cita na resposta uma imagem, um GIF, um vídeo ou um áudio (`![o que mostra](caminho)`), a conversa o exibe naquele ponto. O caminho é absoluto ou relativo ao projeto. Ao passar o ponteiro sobre uma imagem, aparece uma lupa; um clique a abre no centro da janela, e um clique ali, na imagem ou ao lado dela, ou Esc a fecha. Um botão acima de uma imagem maior que a janela a mostra em tamanho real. Com “Reproduzir GIFs na conversa” desativado, um GIF fica parado no primeiro quadro até você abri-lo. A página não carrega nenhum arquivo da web: quem baixa é o aplicativo, por padrão só depois do seu clique, porque um endereço escrito por um modelo pode levar dados que ele foi enganado a vazar. “Mídia da web” muda isso para sempre ou nunca. Um arquivo é reconhecido pelo conteúdo, não pelo nome, então só mídia de verdade é exibida.
- **Lista de tarefas do agente.** Acima do campo de mensagem, a lista recolhível mostra o último registro de `todo_write`, com anel de progresso, tarefa atual e marcas de conclusão. Fica visível enquanto houver trabalho pendente. Desative no mesmo lugar.
- **Visão geral de chats longos.** A faixa à direita aparece a partir de seis mensagens. Ela reúne suas solicitações, erros, favoritos e metas, com um quadro para a parte visível. Clique para ir à mensagem. Desative no mesmo lugar.
- **Dois chats lado a lado** (no mesmo lugar, largura de 520 px). Clique com o botão direito num chat da lista e escolha “Abrir ao lado”. O chat ativo aparece à direita com seu próprio campo e botão de parada. “Tornar o chat principal” troca os chats de posição. O menu da aba do subagente permite abri-la ao lado.
- **“Perguntar sobre isto”.** Selecione parte da mensagem. Um botão aparece acima e insere o trecho como citação no campo (`> …`). Desative em **Configurações → Aparência → No chat**.
- **Caminhos de arquivos são links.** Um caminho em `código` (`src/app.py`, `src/app.py:42`, `.env`) ou link relativo numa resposta abre o arquivo na linha certa no painel lateral. Se o chat alterou o arquivo, as mudanças abrem na aba “Alterações”. `console.log` e `process.env` não viram links. Desative no mesmo lugar.
- **Atalhos no chat.** `Alt+↑` / `Alt+↓` vão à mensagem anterior ou à próxima, e `Ctrl+Tab` / `Ctrl+Shift+Tab` passam pelas abas acima do chat. Altere em **Configurações → Atalhos de teclado** ou desative em **Aparência → No chat**.
- **Ordem das abas acima do chat.** Arraste uma aba para outra posição no grupo dela (na borda, fixadas ou demais). A ordem é lembrada. Desative no mesmo lugar.
- **Entrada por voz** (**Configurações → Entrada por voz**, desativado). Clique no microfone perto do campo de mensagem e fale. A duração aparece acima do botão. Clique outra vez para inserir o texto reconhecido ou pressione `Esc` para cancelar. A gravação (WAV, 16 kHz, mono) vai só para o servidor de reconhecimento configurado: whisper.cpp (`whisper-server -m ggml-small.bin --port 8178`, endereço `http://127.0.0.1:8178/inference`) ou um compatível com OpenAI (`…/v1/audio/transcriptions`, como faster-whisper-server, speaches ou LocalAI). O aplicativo não usa o reconhecimento do navegador, pois o Edge envia o áudio para a nuvem da Microsoft. Você pode enviar o texto reconhecido de imediato.
- **Leitura das respostas em voz alta** (**Configurações → Entrada por voz**, desativado). Um botão sob uma resposta a lê, e um segundo toque para; código, links e tabelas são pulados. As vozes do sistema falam neste computador sem servidor, e as vozes online do navegador não são usadas. Ou indique um servidor de fala com endereço no estilo OpenAI (`…/v1/audio/speech`, como Kokoro-FastAPI, openedai-speech ou LocalAI): o texto vai só para lá, em partes. Cada nova resposta pode ser lida na hora.
- **Favoritos.** Marque uma mensagem pelo botão de favorito ou pelo menu. Uma faixa aparece à esquerda. O botão no cabeçalho lista os favoritos do chat, e “Favoritos” no pé da barra lateral lista os de todos os chats. Clique para abrir um chat na mensagem.
- **Paleta de comandos** (`Ctrl+Shift+P`). Busque qualquer ação (novo chat, busca, planejamento, modo de permissões, trocar modelo, exportar, arquivar, compactar contexto, lixeira, bloco de notas etc.) ou configuração. Escolha pelas setas e execute com Enter. A configuração fica em destaque na própria aba.
- **Atalhos de teclado** (`F1`). Todos os atalhos em uma página. Altere os atalhos da paleta e da referência em **Configurações → Atalhos de teclado**. F1–F12 podem ser usados sem Ctrl.
- **Seta para cima.** No campo vazio, recupera mensagens antigas do chat, da mais recente à mais antiga. ↓ faz o contrário, como no terminal. O texto digitado não é substituído. Desative em **Configurações → Geral**.
- **Parar raciocínio.** Enquanto o modelo raciocina, o botão aparece abaixo do campo de mensagem. A aba do subagente tem um botão separado, que afeta só aquele subagente. O botão do chat afeta só o agente principal. O fluxo da resposta é interrompido, o turno continua e o raciocínio já produzido fica no chat. Escolha como continuar em **Configurações → Agente → Interrupção do raciocínio**:
  - **Automático** (padrão). Usa “Completar o raciocínio” quando ele vem dentro da resposta em `<think>` (llama.cpp), ou “Enviar uma mensagem ao modelo” nos outros casos.
  - **Completar o raciocínio.** A resposta volta ao modelo com o bloco de raciocínio fechado e uma frase final na voz do modelo (“O usuário interrompeu meu raciocínio…”). O modelo continua a resposta ou chama uma ferramenta. Como o servidor tem tudo em cache, não relê nada. O servidor precisa conseguir continuar a última mensagem do modelo. llama.cpp consegue, salvo se foi iniciado com `--no-prefill-assistant`.
  - **Enviar uma mensagem ao modelo.** Uma mensagem vai no fim da conversa com o raciocínio produzido e o pedido de agir de imediato. Você pode alterar o texto nas configurações. `{reasoning}` é o espaço reservado ao raciocínio. O restante da conversa fica no cache.
  - **Desativar raciocínio.** Como antes, adiciona uma mensagem e desliga o raciocínio. Se o nível fica no começo do prompt (Strata, gpt-oss), isso obriga o servidor a reler o contexto todo. As três primeiras opções preservam as configurações da solicitação.
- **Subsessões.** O agente pode iniciar outra sessão com `start_session`, como quem pede ajuda a um colega. Ele escreve a tarefa em detalhes. A pasta padrão é a do chat ou uma das pastas do espaço de trabalho. A abertura requer permissão como qualquer ação. A nova sessão recebe o ícone ↳ na lista. Use “Abrir sessão” na chamada para abri-la. `session_status` mostra o status e a última resposta.
- **Subagentes em segundo plano** (**Configurações → Subagentes**, “Permitir subagentes em segundo plano”, ativado). Se você desativar, `delegate_task` e `continue_subagent` não terão o parâmetro `background`. O agente principal passa a esperar o resultado, mesmo se a definição do subagente pedir execução em segundo plano. Para um modelo local de um slot, os fluxos já rodam um de cada vez. Chamadas a outros modelos (`call_model`) continuam indo aos próprios servidores.
- **Console do chat** (**Configurações → Console**, ativado). O botão na barra superior (ou ``Ctrl+` ``) abre a aba “Console”. O shell ativo do chat (PowerShell no Windows, senão pwsh ou bash) conserva pasta, variáveis e ambiente ativado entre comandos. `Enter` executa, `Shift+Enter` insere uma linha, `↑`/`↓` recuperam comandos anteriores, `Ctrl+C` interrompe (o shell reinicia na mesma pasta) e `Ctrl+L` limpa a tela. Enquanto um comando roda, a linha vai para a entrada dele, por exemplo, para responder ao programa. O agente:
  - vê, com sua próxima mensagem, os comandos executados desde a mensagem anterior e a saída (`<terminal_activity>`, até 6000 caracteres, os mais recentes primeiro). Você pode desativar.
  - roda comandos por `terminal_run`, cada um com permissão, como `run_command`. Os comandos dele ficam marcados como “agente”, e a aba aparece sem roubar o foco. O limite é de 600 segundos, depois o console reinicia.
  - lê o console inteiro com `terminal_read`.
  O console existe num chat novo antes da primeira mensagem e abre na pasta selecionada. A primeira mensagem o associa ao chat e leva ao agente o que você executou. As ferramentas de console do agente podem ser desativadas separadamente (“O agente pode trabalhar no console”). Parar o turno também para o comando do agente. Excluir o chat fecha seu console.
- **Botão direito.** Nos campos de texto, você pode recortar, copiar, colar e selecionar tudo. O texto selecionado pode ser copiado.
- **Subagentes.** Cada um tem uma aba ao lado de **Code**. Feche-a com a cruz e reabra na linha acima do chat. Durante uma chamada, o cabeçalho mostra “Parar a ferramenta atual: nome”. Só a chamada é interrompida. Você pode indicar um motivo, que o subagente recebe como resultado antes de continuar sem a ferramenta. “Cancelar” para o subagente inteiro. “Responder agora” pede a resposta do subagente de imediato: a ferramenta em execução é interrompida, novas chamadas de ferramentas são recusadas e ele escreve o relatório com o que tem. A tarefa não é cancelada.
- **Escrever a um subagente enquanto ele trabalha** (**Configurações → Subagentes**, ativado). Abaixo da conversa de cada subagente aparece um campo: na aba dele, no painel Subagentes e ao lado do chat. O que você escreve espera a etapa atual desse subagente terminar (uma chamada de ferramenta acaba ou o modelo para de escrever) e então entra no fim da conversa dele, como uma mensagem enviada ao agente principal enquanto ele trabalha; nada do que veio antes é reescrito, então o servidor do modelo mantém o cache. O raciocínio não é interrompido: para aproximar o fim da etapa, use “Parar raciocínio” ou “Parar a ferramenta” na aba do subagente. Um subagente que já está escrevendo o relatório recebe sua mensagem junto com esse rascunho e continua, em vez de terminar. Enquanto o subagente não tiver a mensagem, ela fica abaixo da conversa com “Recuperar”; uma mensagem que ele nunca leu (terminou, foi parado ou ficou sem tempo ou sem chamadas ao modelo) permanece ali marcada como não entregue. Um subagente que terminou não aceita mensagens, e o campo diz isso. Suas mensagens não gastam chamadas ao modelo do subagente. O agente principal lê no resultado do subagente que você escreveu para ele. Funciona com um subagente que o agente espera, com um em segundo plano e com outro modelo chamado como subagente; um modelo sem ferramentas recebe sua mensagem depois da resposta, na mesma conversa. Desative se um modelo lidar mal com uma mensagem no meio do relatório: o campo some.
- **Sessões.** O menu de contexto inclui nome e descrição, fixação, arquivo, exportação, mover para um espaço, exclusão e “Usar”.
- **Vários chats ao mesmo tempo.** Ctrl e clique selecionam um chat. Shift e clique pegam o intervalo até o último selecionado. Quando há seleção, o clique comum também seleciona. A barra acima da lista permite arquivar ou desarquivar, fixar, mover para um espaço ou para a Lixeira (com confirmação), selecionar todos os chats visíveis e limpar a seleção. Esc também limpa. Chats em execução não vão para a Lixeira e o aplicativo avisa.
- **Lixeira.** Uma sessão excluída vai para a Lixeira com a pasta do motor e o rascunho. Abra a Lixeira com o botão acima das sessões e restaure a sessão com um clique. Após 30 dias (**Configurações → Geral**), ela é apagada de vez. O banco de chats é copiado diariamente para `backups` na pasta de dados. Sete cópias ficam guardadas. Para cada uma, a janela mostra os chats ausentes da lista e da Lixeira e permite restaurá-los. A memória do motor é reconstruída a partir das mensagens.
- **Exportação.** Exporte Markdown para ler ou enviar, uma página HTML autônoma que abre offline em qualquer navegador (renderiza Markdown com cópias integradas de marked e DOMPurify), ou JSON para importar de novo. O documento distingue usuário, agente, mensagens enviadas durante o trabalho e mensagens automáticas. Chamadas têm argumentos e resultados (os longos são cortados em 20 000 caracteres). Subagentes aparecem numa seção própria.
- **Busca em todos os chats.** `Ctrl+K` busca nomes e conteúdo: suas mensagens, respostas do agente, chamadas com argumentos e resultados e conversas de subagentes. Todas as palavras devem aparecer no mesmo lugar, sem diferenciar maiúsculas de minúsculas. Clique para abrir a sessão e destacar a mensagem.
- **Filtros de busca.** Abaixo da busca (`Ctrl+K`), “Favoritos” mostra só mensagens marcadas e “Erros de ferramentas” só chamadas com erro. É possível filtrar por período (hoje, 7 dias, 30 dias) e pasta de projeto. Os filtros funcionam sem texto, por exemplo para ver todos os erros da semana.
- **Limite do turno** (**Configurações → Agente**, desativado). Depois do tempo definido (30 minutos) ou do número de chamadas do agente principal (100), o aplicativo pergunta antes da próxima chamada. Escolha “Continuar”, “Parar o turno” ou “Responder agora sem ferramentas” no cartão ou pelos botões do Telegram. Também chega uma notificação. “Continuar” concede mais o mesmo tempo ou número de chamadas. Sua resposta em texto também continua o turno e é encaminhada ao agente. No mesmo lugar, ajuste a espera e o que fazer sem resposta.
- **Detecção de loops** (no mesmo lugar, ativado). Na terceira chamada seguida da mesma ferramenta com os mesmos argumentos, o agente recebe uma sugestão para mudar de abordagem. Na quinta, o turno pausa e pergunta a você. Sem resposta em cinco minutos, o agente é avisado de que talvez esteja em loop. Ele deixa de chamar ferramentas e informa o que tentou e onde travou. Para um subagente, a chamada repetida é bloqueada diretamente. Os limites e o tempo de espera são ajustáveis.
- **Meta: `/goal condition`**. O agente começa a trabalhar na condição de imediato e segue turno após turno. Ao fim de cada turno, uma verificação decide se a meta foi alcançada. Se faltar algo, o agente recebe essa informação e segue sozinho. A mensagem fica marcada como “Rumo à meta”. Ao alcançar a meta ou concluir que ela é inviável, a meta é removida, o chat mostra o motivo e você recebe uma notificação.
  - `/goal` mostra condição, tempo, turnos, verificações e a última conclusão. `/goal clear` (também `stop`, `off`, `reset`, `none` ou `cancel`) limpa a meta. Uma nova `/goal` substitui a anterior. Há uma meta por chat, que persiste após reiniciar.
  - No painel da meta, acima do campo, você vê condição, estado e última verificação. Clique para detalhes, use × para limpar ou “Continuar” para retomar.
  - A meta pausa até sua próxima mensagem se um turno for parado ou falhar, se o agente não chamar ferramentas por vários turnos seguidos (3), se atingir o limite (30, 0 para sem limite) ou se a verificação ficar sem resposta três vezes. Com comandos em segundo plano ou subagentes em andamento, ela espera um turno após o qual nada esteja rodando.
  - **Quem verifica** (**Configurações → Agente → Meta**). Por padrão, o modelo do chat recebe de novo a última solicitação com os mesmos ajustes e ferramentas, seguida da sua resposta e da pergunta se a meta foi alcançada. O JSON informa alcançada, não alcançada ou inviável e o motivo. Com a conversa em cache, o servidor lê só a pergunta, que não vai para a memória. Você pode escolher um modelo de “Outros modelos” para uma nova avaliação. Ele recebe a conversa como texto.
  - A verificação só vê o chat e não roda comandos. Use uma condição que a saída permita avaliar, como “`npm test` passa e os outros testes não foram alterados”.
- **Tarefas agendadas** (**Configurações → Agendamento**). Um prompt roda sozinho uma vez na data e hora escolhidas, diariamente, nos dias indicados ou a cada N minutos (a partir de 5). Cada execução pode abrir um chat novo em pasta selecionada ou temporária, ou usar um chat selecionado. Se o chat estiver ocupado, espera o turno terminar. A mensagem aparece como “Agendado: nome” e a tela não troca de chat. A tarefa tem um interruptor, “Executar agora” e os horários anterior e seguinte. Só funciona enquanto o aplicativo estiver aberto. Execuções perdidas não são recuperadas. O interruptor geral fica ali também.
- **Resultados grandes de ferramentas.** Um resultado grande demais para o modelo é salvo inteiro em um arquivo na pasta da conversa, e o agente recebe o começo dele e o caminho do arquivo, lendo o restante em partes. Com a compactação automática desativada, um resultado chega inteiro até cerca de 20.000 tokens (um quarto da janela, se o contexto for menor), de um maior é mostrado esse tanto do começo, um lote de chamadas ocupa no máximo metade do contexto, e os resultados que não cabem no espaço restante são mostrados mais curtos. Com a compactação ativada, um resultado com mais de 50.000 caracteres deixa uma prévia curta. Na conversa você vê o resultado completo de qualquer forma.
- **O que a compactação mantém.** Fixe uma mensagem pelos botões ou pelo menu dela (“Manter ao compactar”), e todo resumo a levará palavra por palavra; uma conversa comporta até 30 mensagens fixadas, que juntas ocupam no máximo um oitavo do contexto. Em **Configurações → Agente**, “O que a compactação mantém” é a sua orientação permanente sobre o que um resumo mantém por inteiro e o que encurta; `/compact` seguido de texto a define para uma única compactação. O resumo tem uma seção de pistas (o que foi notado e ainda não investigado) e lista os arquivos onde os resultados grandes estão salvos. As mensagens que um resumo substitui são salvas por inteiro na pasta da conversa (ativado por padrão), e o agente é informado de onde procurá-las.
- **Prontidão de comando em segundo plano.** `run_command` recebe `wait_for`, uma expressão regular sem diferenciar maiúsculas para o texto que o servidor imprime ao ficar pronto (como `Listening on|ready in`), e `wait_timeout` (60 segundos por padrão, até 600). O comando roda em segundo plano e a chamada aguarda a linha. Retorna `ready: true` com a linha e o fim da saída, ou `ready: false` com o motivo, se o comando acabar antes ou expirar. Se o comando falhar logo após encontrar a linha, por exemplo por o shell repetir o texto do comando em seu erro, o resultado também é `ready: false`. O agente não precisa adivinhar o tempo nem consultar a saída repetidamente.
- **Comandos em segundo plano.** Enquanto a sessão tiver comandos em segundo plano, aparece “em segundo plano: N” sob o campo. Ele abre a lista com status, tempo, código de saída, saída e “Parar”. O agente fica sabendo da parada na hora ou com sua próxima mensagem. Fechar o aplicativo com comandos em execução pede confirmação, porque eles param com o motor. Quando o agente explica em poucas palavras para que serve um comando (“Servidor de desenvolvimento do site”), esse texto aparece como título do comando no chat, na lista “Comandos em segundo plano” e no cartão de permissão, e o comando em si também é sempre exibido.
- **Pergunta sem resposta.** Se você não responder à pergunta (`ask_user`) no tempo escolhido (**Configurações → Agente**, 10 minutos por padrão, mínimo de um minuto ou “Aguardar resposta”), ela some e o agente segue sozinho. No fim ele informa as suposições. O cartão mostra a contagem regressiva. Pedidos de permissão não entram nessa regra.
- **Notificações do Telegram** (**Configurações → Notificações**, desativado por padrão). Você precisa do token do seu bot de @BotFather e do ID do chat. O agente recebe `send_notification` (texto, Markdown ou HTML do Telegram, com texto simples se o formato falhar) e a instrução de avisar antes de pedir permissão, antes de fazer uma pergunta e ao terminar uma tarefa longa. A dica lista as ferramentas que pedem permissão. Se o agente não avisar, o aplicativo avisa quando aparecer a pergunta ou o pedido. A mensagem é enviada pelo aplicativo. O token é criptografado como chave de API e não chega ao agente, à página ou aos chats. “Enviar teste” verifica a configuração.
- **Perguntas com opções.** `ask_user` aceita `options`: de duas a seis respostas curtas. Aparecem como botões no cartão e são selecionadas pelas teclas de 1 a 9 quando o cursor está fora do campo. Ainda é possível digitar uma resposta própria. No Telegram, os botões ficam sob a mensagem. O agente recebe uma instrução para dar opções quando houver uma escolha.
- **Respostas do Telegram** (no mesmo lugar, “Responder às perguntas do agente pelo Telegram”, ativado). A pergunta (`ask_user`) chega como uma mensagem com campo de resposta ou botões. A resposta segue para o agente. O chat mostra “Recebida resposta do Telegram”, e o telefone recebe “✅ Resposta enviada ao agente”. Se houver só uma pergunta, uma mensagem comum também funciona. `/skip` ou `-` pula a pergunta, `/status` lista as pendentes e `/help` (ou `/start`) abre a ajuda. Comandos não contam como resposta. Somente mensagens do chat indicado e com a pergunta aberta são aceitas. Mensagens antigas e respostas a perguntas fechadas não chegam ao agente. Use o ID numérico do chat privado com seu bot. O bot só é consultado enquanto houver pergunta sem resposta.
- **Permissões pelo Telegram** (no mesmo lugar, “Aprovar ações pelo Telegram”, ativado). O pedido chega com “✅ Aprovar” e “❌ Negar” e o detalhe da ação (comando, caminho ou ferramenta). O botão só vale para seu próprio cartão aberto e se for pressionado por você no chat privado com o bot. Responder no aplicativo remove os botões do telefone. Um botão antigo informa que a pergunta já foi fechada. Texto não concede permissão. Se a janela do aplicativo estiver na frente, a mensagem só sai após 30 segundos e se você ainda não tiver respondido.
- **Notificações do Windows** (**Configurações → Notificações**, ativado). Com a janela minimizada ou em segundo plano, “Concluído: chat” mostra o começo da resposta e a duração. “Seu agente tem uma pergunta” ou “Permissão necessária” não somem sozinhos. Clicar abre o chat. Há interruptores por tipo, “Com som” (desativado) e “Mostrar teste”. Elas vêm do próprio app, com seu nome e logo, não do navegador que desenha a janela.
- **Mensagem enquanto o agente trabalha.** Por padrão, espera o fim da etapa sem interromper o raciocínio. O agente recebe logo após a próxima chamada de ferramenta ou imediatamente durante o planejamento. Se já estiver escrevendo a resposta final, a mensagem inicia o turno seguinte e não se perde. Volte à interrupção imediata em **Configurações → Agente**.
- **Recuperar mensagem.** Enquanto a mensagem enviada durante o trabalho espera o fim da etapa, ela mostra “aguardando o fim da etapa do agente” e “Recuperar mensagem”. O botão tira a mensagem do chat e devolve ao campo antes que o agente a receba. Se ele já a pegou, ela permanece e o aplicativo avisa que é tarde demais. Os dois botões, “Recuperar” e “Enviar agora”, ficam na própria mensagem, e uma mensagem recuperada volta com as suas imagens e arquivos.
- **Rascunhos na lista de chats.** Se um chat tem texto não enviado, um lápis aparece na lista, exceto quando ele está aberto. Desative em **Configurações → Aparência**.
- **Arquivos do turno e reversão.** A resposta de um turno que alterou arquivos com ferramentas de gravação e edição, inclusive por subagentes, tem “Arquivos deste turno”. O cartão de alterações tem um link para os arquivos do último turno. A janela lista arquivos e diferenças com o estado anterior. Clique em “Reverter este turno” duas vezes para restaurar as cópias feitas antes da gravação e remover arquivos criados no turno. Turnos posteriores com edições são revertidos também. A janela informa quantos. Primeiro todo o plano é verificado. Se um comando, editor ou você mudou o arquivo depois do agente, a reversão não começa e nada é sobrescrito. Esse mecanismo não copia nem reverte mudanças por comandos de console. O agente fica sabendo da restauração.
- **Reverter mudanças de comandos** (**Configurações → Agente → Alterações de arquivos**, “Copiar arquivos antes de comandos do console”, ativado). Antes de `run_command`, o aplicativo registra os arquivos do projeto no Git oculto do chat em sua pasta do motor (`runtime/<id>/core/shadow.git`). O `.git` do projeto fica intacto e o projeto não precisa de Git próprio. Depois do comando, são guardados os conteúdos anteriores dos arquivos alterados. Assim, “Reverter este turno” também desfaz mudanças de formatadores, geradores e comandos como `git checkout`, remove arquivos criados e restaura os apagados. O Git precisa estar instalado. Comandos em segundo plano não são acompanhados. Pastas com mais de 20 000 arquivos não são copiadas, sem contar `node_modules`, `.venv`, `build` e semelhantes.
- **Revisar edições por trecho** (no mesmo lugar, desativado). Antes de `write_file`, `edit_file` ou `multi_edit` em um arquivo de projeto, um cartão mostra as diferenças por trecho. Marque ou desmarque cada trecho e deixe comentários para o agente. Só os aceitos são gravados. O agente sabe quais foram rejeitados. “Aceitar tudo” aplica a edição inteira, “Rejeitar tudo” nega a mudança. Só vale para o agente principal. Por padrão, aparece também no modo de acesso total.
- **Conexão com o servidor do modelo perdida** (**Configurações → Conexão**, ativado). Se a rede ou o servidor interromper o turno (sem conexão, conexão reiniciada, tempo esgotado ou erro 5xx), o turno retoma após dez segundos, até três tentativas. Você pode alterar o número e a pausa. A resposta interrompida mostra cada tentativa. Não chega notificação de conclusão nesse intervalo.
- **Modelo de contingência** (no mesmo lugar, “Nenhum” por padrão). Quando as tentativas acabam, o chat continua no perfil escolhido de “Outros modelos”, com endereço, modelo, provedor e chave próprios. A chave continua fora da página. O aplicativo consulta o servidor principal a cada minuto. Quando responde, o próximo turno usa esse servidor e o chat mostra um aviso.
- **Composição do contexto** (o painel Estatísticas) é a extensão integrada `context-breakdown` na pasta `sim_gui/builtin_extensions`. Ela usa o mesmo isolamento das extensões próprias e vê só contexto, status e estatísticas do chat. Desative em **Configurações → Extensões** (“Integradas”). Uma barra e linhas mostram mensagens e quantas são resultados de ferramentas, esquemas de ferramentas integradas e MCP, prompt de sistema, catálogo de habilidades, arquivos de memória (instruções e notas do projeto e bloco de notas), reserva para compactação automática e espaço livre. Você pode expandir as listas de ferramentas e arquivos de memória. Ferramentas adiadas aguardando `tool_search` ficam separadas, pois não usam contexto. A cada turno, o motor estima a composição e ajusta com as respostas do servidor. “Contar com precisão” usa o tokenizador do servidor (`/tokenize` no llama.cpp e no Strata). “Compactar agora” fica no mesmo lugar.
- **Extensões** (**Configurações → Extensões**). As integradas (“Composição do contexto” e “Linha do tempo do turno”) começam ativadas. Você pode desmarcá-las para desativar, mas não pode excluí-las. Um bloco próprio é uma pasta `extensions/<id>` na pasta de dados com `extension.json` e `block.js`. No manifesto, indique um ou mais locais: `activity` — o painel Estatísticas, `panel` — a aba Extensões do painel lateral (pode ser fixada), `tab` — aba própria ao lado de **Code**, `composer` — uma linha abaixo do campo de mensagem. O bloco pode pedir para abrir sua aba (`AgentSim.openTab()`), mas desenha só na moldura dele com título. Roda em janela isolada (`extension.html`), sem rede ou acesso ao aplicativo, token ou arquivos. Recebe apenas os dados declarados no manifesto (`session`, `stats`, `context`, `tools`, `changes`, `messages`, `server`, `timeline`). As configurações mostram quais, com destaque para o acesso à conversa. Ative extensões novas na caixa de seleção. Para botões do bloco, o aplicativo pode recontar o contexto, contar com precisão ou compactá-lo. Só são permitidas ações declaradas (`actions`), mostradas em “Pode: …”. Há três exemplos (`context-bars`, `tool-usage` e `context-line`, uma linha abaixo do campo de mensagem que abre sua aba ao clicar) e “Copiar documentação para uma IA”. O formato está em [docs/EXTENSIONS.en.md](EXTENSIONS.en.md) para outra IA escrever um bloco.
- **Não reduzir o contexto entre mensagens** (**Configurações → Agente**, ativado). No modo `agent`, um turno concluído fica inteiro no histórico: as chamadas de ferramentas, seus resultados e a resposta, sem raciocínio. Isso sobrevive a reiniciar o motor. O agente vê o que realmente fez e o que as ferramentas retornaram, e o servidor do modelo encontra a conversa em seu cache; o contexto cresce mais rápido, então compactar é útil em chats longos. Com a opção desativada, só o texto final fica e o contexto seguinte fica menor, mas depois de alguns turnos do tipo “pedido, feito” um modelo pode começar a relatar trabalho que nunca fez. Uma resposta que veio sem nenhuma chamada de ferramenta traz a marca **sem ferramentas**.
- **Janela de configurações.** Redimensione pelo canto inferior direito ou maximize com o botão na barra de título ou clicando duas vezes nela. O tamanho é lembrado. As abas são agrupadas em Aplicativo, Modelo, Agente e Ferramentas.
- **Busca nas configurações.** O campo acima das abas (`Ctrl+F` na janela de configurações) busca nomes, descrições e abas. Escolher um resultado abre a aba e destaca o ajuste. Um ajuste diferente do padrão traz “alterado” e “redefinir”. A dica mostra o padrão do aplicativo ou do `config.ini` do motor.
- **Abas acima do chat.** As abas de navegador e alterações ficam em lados fixos ao rolar: à esquerda, após **Code**, ou à direita, na borda. Escolha em **Configurações → Aparência → Abas acima do chat** ou pelo menu da aba. Para uma aba de subagente ou extensão, use “Fixar à esquerda” ou “Fixar à direita”. Ela para de rolar e perde o botão de fechar. “Desafixar” devolve ao lugar. Subagentes são fixados por nome em todos os chats. A lista e os botões para desafixar ficam nas mesmas configurações.
- **Alterações em uma aba.** O botão com moldura no painel “Alterações” ou numa diferença de arquivo aberta abre uma aba acima do chat. À esquerda, arquivos da sessão ou do Git com contagem de linhas. À direita, diferenças do arquivo escolhido em toda a largura. A lista acompanha novas alterações e as diferenças abertas se atualizam quando o arquivo muda. Com “Abrir alterações em uma aba” (**Configurações → Aparência**), “Ver alterações” abre a mesma aba. Ela permanece aberta ao trocar de chat e mostra os arquivos alterados no novo chat.
- **Cache KV separado por chat** (**Configurações → Conexão**, “Slots do llama.cpp”, desativado). Cada chat mantém seu slot no servidor (`id_slot` na solicitação). Subagentes usam os livres e depois os de chats há mais tempo fechados. Quando acabam os slots, o chat aberto há mais tempo cede o seu. Use `llama-server -np 4` para habilitar vários slots. O contexto se divide (`ctx-size / np` em cada slot), salvo se o servidor foi iniciado com `--kv-unified`. O aplicativo consulta o número de slots (`/props` → `total_slots` ou `/slots`) no próprio servidor, sem concluir pelo nome do provedor. Um servidor que não informa slots, como Strata, recebe solicitações como antes. O número do slot aparece em “Composição do contexto”.
- **Tamanho da janela.** A janela volta à posição e ao tamanho anteriores. Se estava maximizada, volta maximizada. A posição salva é conferida com os monitores conectados. A janela tem pelo menos 640×420 e cabe inteira na tela. Se o monitor foi desconectado, ela vai para o centro do principal.

## Estatísticas e painéis

**Estatísticas de todos os chats** (**Configurações → Estatísticas**. Desative a página em **Aparência → No chat**). Em 7, 30 ou 90 dias, você vê turnos, tokens lidos e escritos, tempo, parte dos prompts recebida do cache e volume perdido do cache. O gráfico por dia mostra tokens lidos e escritos, tempo, turnos ou cache, com dicas nas barras. A tabela por modelo mostra turnos, tokens, tempo, tok/s no turno inteiro e cache. A página lista os turnos mais longos e os chats com mais tokens. Clique para abrir o chat naquela resposta. O cálculo inclui o agente principal e os dados já guardados com cada resposta. Respostas anteriores à contagem de tokens só contribuem com tempo. A partir desta versão, o modelo é salvo com a resposta. As anteriores usam o modelo do chat.

**Linha do tempo do turno** é uma extensão integrada com sua aba acima do chat. Desative em **Configurações → Extensões**. Há faixas para “Modelo” (espera, leitura do prompt, raciocínio e geração), “Ferramentas”, “Você” (espera por permissão ou resposta) e cada subagente. As barras seguem o tempo e as chamadas paralelas têm linhas separadas. No topo ficam os últimos turnos com barras menores, totais e participação por atividade, “Outros” (motor e aplicativo) e a proporção dos prompts lida do cache. A dica de cada barra indica início e duração. Para a leitura do prompt, inclui quanto veio do cache e a causa da perda. Use “−”, “Ajustar à largura”, “+” ou Ctrl e a roda para ajustar o zoom. O turno em execução se atualiza sozinho.

Abaixo do campo de mensagem você vê o anel de uso do contexto, tokens e velocidade. Clique para abrir as estatísticas: contexto, tempo de trabalho, velocidade, tokens de entrada e saída, chamadas e alterações em arquivos. O tempo também corre enquanto o modelo espera ferramenta ou permissão. A velocidade usa só o tempo de geração, sem espera de ferramenta e leitura do prompt.

Para Strata, o bloco “Servidor do modelo” usa `/metrics`. Mostra o que o modelo faz (leitura com barra e porcentagem, raciocínio ou escrita da resposta), velocidade de geração e leitura, proporção de rascunhos aceitos e acertos no cache, carga da GPU, memória de vídeo, processador, RAM e gráfico de velocidade. A fase aparece na linha de status abaixo do campo. Quando há trabalho, os dados se atualizam a cada 1,5 segundo. Servidores sem `/metrics` são consultados raramente e não têm esse painel.

O provedor “Auto” consulta `/health`. Se a resposta tiver `"service": "strata"`, o motor funciona como com Strata e envia `reasoning_effort` (low/medium/high, ou `none` para sem raciocínio). Caso contrário, um endereço com `/v1` é tratado como llama.cpp. Provedor e nível de raciocínio aparecem no painel de atividade.

**Parâmetros de geração** ficam em **Configurações → Geração**. Em cima, os ajustes prontos (“Padrão do servidor”, “Preciso”, “Equilibrado” e “Criativo”, que só mudam temperatura, top-p, top-k e min-p) e um resumo do que vai em cada solicitação. Embaixo, “Aleatoriedade”, “Repetição” e “Tamanho e reprodutibilidade”. Cada parâmetro tem controle deslizante com valor exato e “valor próprio”. Desativado, o parâmetro não é enviado e a linha mostra em cinza o valor do servidor (de `/props` no llama.cpp e Strata). Em “Avançado” você pode informar outros campos JSON, validados ao digitar. Não é possível mudar `messages`, `model`, `tools` e `stream`. Os valores entram em todas as solicitações (turno principal, planejamento, subagentes e continuação depois de “Parar raciocínio”) no lugar dos definidos pelo motor. A penalidade de repetição vai como `repetition_penalty` e `repeat_penalty` (nome do llama.cpp). As mudanças valem a partir da próxima mensagem, sem reiniciar o motor.

“Uma solicitação ao modelo por vez” (**Configurações → Conexão**, ativado por padrão) põe as gerações de todos os chats, subagentes e fases na mesma fila por um arquivo de bloqueio na pasta de dados. “Aguardando a liberação do modelo” aparece abaixo do campo durante a espera. Listas de modelos e consultas de status não esperam.

O tamanho do contexto vem do servidor no início da sessão. Para llama.cpp e Strata, vem de `/props` ou `/slots` (o tamanho alocado, sem usar `n_ctx_train` da lista). Nos demais, vem de `/v1/models`, e no Ollama, de `/api/show`.

O chat segue o fim até você rolar para cima. Volta a seguir ao retornar para baixo. Expandir chamadas, imagens e o crescimento do campo não interrompem o acompanhamento.

Você pode ver a renderização dos blocos `svg` e `html`. O botão ao lado de “Copiar” mostra o resultado no lugar do código, com animações e scripts. O quadro isolado (`sandbox="allow-scripts"` sem origem compartilhada) não pode acessar a janela, o token nem serviços HTTP locais. Só carrega recursos HTTPS.

O menu **Opções** abaixo do campo de mensagem reúne os controles “Planejamento” e “Pesquisa” (no modo `agent`) e a configuração “Prompt de sistema” do chat, e o número no botão mostra quanto disso está ativado: a pesquisa e um prompt de sistema escolhido. “Planejamento” liga ou desliga uma etapa separada de planejamento a partir da próxima mensagem, sem reiniciar o motor. O plano aparece como `planning` entre as chamadas. O número em **Configurações → Agente** fica como reserva. Você pode desativar a detecção automática ali.

Ao terminar, tudo antes do texto final (texto intermediário, raciocínio e chamadas) é recolhido em “Trabalho · tempo · N chamadas”. Clique para expandir. Feche o cartão de arquivos alterados pela cruz e recupere pelo botão no cabeçalho.

O alfinete coloca a aba atual do painel ao lado do chat. Você pode fixar várias. A seta do cabeçalho coloca cada uma à esquerda ou à direita do chat.

## Ferramentas, MCP e permissões

**Configurações → Ferramentas** mostra todas as ferramentas com descrições, busca e interruptores. O aplicativo pede e guarda a lista em cache em segundo plano sem criar um chat. O motor responde mesmo com o servidor desligado.

**Configurações → Cadeados:**

- **Arquivos.** Arquivos e pastas fechados para a IA. Um modelo na nuvem nunca vê o conteúdo; um seu, só se você permitir. Cada solicitação é verificada antes do envio, não só as ferramentas do agente. [docs/LOCKS.en.md](LOCKS.en.md)
- **Segredos.** Anote um login, uma senha ou um token uma única vez, com um nome próprio. O modelo vê só o nome, mas pode usar o valor: o aplicativo o coloca no lugar e pergunta a você antes. Não importa de onde vem o texto: um arquivo, um comando, um servidor por SSH, uma página. Um valor que não está anotado aqui não é ocultado. Ver um arquivo como o modelo vê: mostra o que será ocultado em um arquivo e o que ficará, e deixa você corrigir.

**Configurações → Dispositivos** (desativado até você ativar):

- **Adicionar.** Um servidor por SSH, com as suas próprias chaves e sem instalar nada nele; um computador próximo, pelos mesmos seis dígitos nas duas telas; um celular, por um código QR (Termux no Android, iSH no iPhone); um computador em outra rede, por um comando com linha de pareamento ou pelo código que ele mostra. O agente também pode pedir para adicionar um, por exemplo a partir de uma captura de tela, e você decide.
- **O que o agente faz lá.** Executa um comando em um dispositivo ou em um rótulo inteiro (“verifique todos os web”), acompanha os longos, lê, grava e copia arquivos. Cada chamada mostra um cartão com os dispositivos exatos, também com acesso total; na página do dispositivo isso pode ser desligado para chats com acesso total. Esses cartões só são respondidos no computador, não pela página do celular nem por um canal.
- **O que fica aqui.** Arquivos fechados nunca são copiados para um dispositivo, um projeto fechado pergunta a cada chamada, e um segredo oculto vai apenas para os dispositivos do seu cartão.
- **Registro e Conexão.** O que foi feito, onde e por qual programa; a porta, as redes em que ela escuta, Bluetooth e uma verificação de tudo. A porta só fica aberta enquanto você adiciona um computador ou celular e enquanto houver algum na lista.

**Configurações → Servidores MCP:**

- O aplicativo vem com três servidores. O **network** dá ao agente acesso à internet por meio de `http_request` (páginas em texto sem elementos desnecessários, JSON, redirecionamentos, proxies e sessões com cookies), `dns_lookup` e `check_internet`. Ele fica ativado após a configuração da primeira execução, a menos que você o desmarque durante a configuração. O **browser** controla seu Chrome ou Edge, e você pode acompanhar a atividade no painel à direita. O **desktop-pilot** vê e usa a área de trabalho no Windows e no Linux. Esses dois servidores ficam desativados até você selecioná-los.
- **Endereços locais.** As ferramentas de rede só abrem um serviço deste computador ou da sua rede local (um roteador, um NAS, um servidor de modelos local) com a sua permissão. Na primeira vez que o agente quer um endereço assim, um cartão mostra o endereço e a solicitação: escolha “Permitir uma vez”, “Permitir nesta sessão” ou “Sempre permitir este endereço”. Os endereços sempre permitidos e os que você adicionar (`nas.local`, `192.168.1.20:8080` ou uma rede inteira como `192.168.1.0/24`) ficam listados em **Configurações → Permissões → Endereços locais**, onde você também pode removê-los. No Acesso total, o agente não pergunta. Endereços de metadados da nuvem continuam bloqueados em qualquer modo.
- Adicione servidores pelo formulário ou cole JSON com `mcpServers`. Você pode alterar, remover e restaurar.
- Veja status, erro e ferramentas de cada servidor. A reinicialização vale para a sessão atual. Sem sessão, o servidor é verificado em segundo plano.
- Marque “Sem confirmação” para uma ferramenta ou permita o servidor inteiro. Se permitir o servidor, desmarque uma ferramenta para ela continuar perguntando.
- Defina regras para chamadas específicas com correspondência exata de argumentos.

No cartão, crie uma regra com **Sempre permitir esta ferramenta** ou **Sempre permitir esta chamada**. A regra vale imediatamente para sessões em execução. As configurações ficam no Desktop e o arquivo do motor fica intacto.

**Sempre negar**, no cartão, bloqueia a ferramenta, comandos com o mesmo prefixo (`run_command(git push*)`) ou esse caminho. A regra entra em `deny` (**Configurações → Permissões**), vale nas sessões em execução e nega a chamada atual.

**Hooks** (**Configurações → Hooks**, desativado) são comandos executados antes ou depois de uma chamada cujo nome corresponda a uma expressão regular, por exemplo `write_file|edit_file`, `run_command` ou `mcp__.*`. O comando roda na pasta do projeto e recebe JSON na entrada padrão (`event`, `tool`, `args` e, depois, `result`). Antes da chamada, o código 0 continua, e JSON `{"decision": "allow" | "deny" | "ask", "reason", "updated_input"}` pode decidir ou alterar os argumentos. O código 2 nega com o motivo de stderr. Depois da chamada, o código 2 manda stderr ao agente para correção, como no caso de falha de linter. Com código 0, `{"message": "..."}` também é enviado. Com outro código ou tempo esgotado, o aplicativo avisa e continua. “allow” não cancela uma regra de negação. A descrição completa está na aba.

**Perfis de configurações** (**Configurações → Perfis**). Salve conexão e configurações do agente com um nome, como “Local, um slot” ou “Nuvem, rápido”. Aplique com um clique nas configurações ou no seletor abaixo do campo de mensagem. Um asterisco aponta mudanças feitas depois. O perfil guarda servidor, modelo, geração, modos, subagentes, MCP, limites e uma cópia criptografada da chave de API que não chega à página. Aplicar equivale a alterar configurações. Os chats adotam a mudança na próxima mensagem.

**Ferramentas MCP em segundo plano** (**Configurações → Servidores MCP**, desativado). Cada ferramenta MCP recebe `run_in_background` como os comandos em segundo plano, e o agente é avisado. A chamada é verificada e aprovada como sempre. Regras, “Sem confirmação” e o cartão veem só os argumentos da ferramenta. A chamada segue sozinha. O agente recebe o número da tarefa e continua. Quando termina, o resultado chega como o de um comando em segundo plano. A chamada aparece abaixo do campo entre as tarefas (“MCP servidor/ferramenta …”) com “Parar”. `task_output`, `task_wait` e `task_stop` funcionam para ela. Depois de uma hora, chamadas inacabadas são canceladas. Imagens não são guardadas no resultado em segundo plano. Para obtê-las, faça a chamada normal. `ask_user` não funciona em segundo plano. A opção passa a valer na próxima mensagem, quando o motor reinicia.

**Configurações → Permissões** define o modo e as regras `allow`, `ask` e `deny` no formato `run_command(git status*)`. Negar tem prioridade. Uma regra sobre um arquivo vale também para um comando que cita esse arquivo ou sua pasta: o aplicativo pergunta sobre esse comando mesmo quando os comandos estão permitidos, e o recusa se a regra proíbe a leitura.

Ferramentas do agente:

| Ferramenta | Ação |
| --- | --- |
| `agent_pause` | Espera até 300 segundos por chamada e até 900 por turno. O chat mostra a contagem regressiva e “Continuar agora”. “Parar” interrompe. |
| `mcp_restart`, `mcp_status` | Reiniciam os servidores MCP selecionados e mostram seu status sem reiniciar o agente. |
| `session_mcp` | Conecta um MCP próprio à sessão por um script Python das pastas do projeto ou por endereço HTTP de `localhost`, loopback ou rede privada. add, restart, disable e remove só se aplicam aos servidores criados por essa sessão. |
| `notebook_search`, `notebook_read`, `notebook_save`, `notebook_edit`, `notebook_delete` | Bloco de notas compartilhado: busca por palavras, leitura completa por páginas, edição de trechos, acréscimo de texto e mudança de nome. |
| `research_brief`, `web_search`, `read_pages`, `research_note`, `research_notes` | Somente em “Pesquisa”: fazer várias consultas ao mesmo tempo, ler páginas como texto limpo e guardar descobertas com citações fora do contexto. Consulte “Pesquisa”. |
| `send_notification` | Avisa no telefone pelo seu bot do Telegram, antes de uma ação com permissão, antes de uma pergunta ou depois de uma tarefa longa. Só disponível com notificações ativadas. |

## Programas de segurança

**Configurações → Bug bounty** (desativado) define os limites de um teste de segurança autorizado, seja um programa de bug bounty ou uma auditoria por contrato: o que pode ser tocado, de onde, em que ritmo, e um registro do que foi feito. O aplicativo não acrescenta ferramentas de ataque: os limites valem para as que você já tem. Um programa pertence a pastas de projetos. Chats, subagentes, esquemas, agendamentos e webhooks dessas pastas o seguem; os chats de outras pastas não percebem nada.

- **Alvos e exclusões**, um por linha: `example.com` (só ele), `*.example.com` (seus subdomínios, não ele mesmo), endereços e redes, uma porta, as páginas sob um endereço. A exclusão é sempre mais forte. Os **endereços auxiliares** (documentação, registros de pacotes, CDNs) só podem ser lidos. “Trazer de um arquivo ou lista” preenche as listas a partir de texto colado, da tabela CSV do HackerOne, de um arquivo de projeto do Burp ou de uma lista aberta de programas, e primeiro mostra o que encontrou. “Testar um endereço” diz o que as regras decidem e por qual linha.
- **De onde e como.** Marque este computador ou seus outros dispositivos, defina as requisições por segundo e por host, os cabeçalhos e o User-Agent, indique se scanners são permitidos e escreva em palavras o que não pode. Após cinco erros seguidos, um alvo descansa um minuto; se a tentativa seguinte também falhar, o aplicativo pergunta a você.
- **O que vale onde.** O servidor de rede, o navegador, os comandos e seus servidores MCP saem por portas próprias do aplicativo, então um endereço fora do programa não abre ali. Um comando que passa por fora do proxy (`nmap`, `ssh`) ou roda em outro dispositivo pergunta a você, com os alvos no cartão, mesmo em “Acesso total”. Um programa que ignora o proxy e que o aplicativo não conhece não pode ser contido com certeza: a aba “O que vale onde” diz isso claramente.
- **No chat**, um selo mostra o programa e o dispositivo. Um endereço recusado gera, abaixo da resposta, um aviso com um botão que o adiciona aos auxiliares. Só você pode clicar nele.
- **Registro.** Cada ação de rede e cada recusa: quem, de onde e qual linha decidiu. Filtre por chat, execução ou rodada e salve em CSV ou JSON Lines.
- **Achados** é uma aba do painel lateral nos chats de um programa. O agente anota ali o que encontra, com passos e provas (cookies e chaves ocultos). Você dá a nota em CVSS 4.0 ou 3.1, confirma e copia um relatório no formato do HackerOne, Bugcrowd ou Intigriti, ou salva JSON, SARIF ou um arquivo compactado. Nada é enviado a lugar algum.
- **Ocultar os alvos de um modelo na nuvem**: um modelo em um servidor de terceiros vê marcadores no lugar dos endereços dos alvos, enquanto as ferramentas recebem os reais.

Em detalhes, em inglês: [docs/SECURITY_PROGRAMS.en.md](SECURITY_PROGRAMS.en.md).

## Pesquisa

**Pesquisa** é um modo para perguntas que precisam de fontes. O agente faz várias consultas ao mesmo tempo, lê as páginas encontradas, anota trechos e responde com links para o que leu. Ative ou desative a pesquisa no menu **Opções** abaixo do campo de mensagem (no modo `agent`) ou em **Configurações → Pesquisa**, onde também ficam os perfis e os serviços de busca. A mudança vale a partir da próxima mensagem.

- **Perfis.** Cada perfil define a finalidade da pesquisa. O aplicativo inclui seis: Geral, Técnico, Científico, Comparação, Notícias e OSINT. No perfil, você descreve o objetivo com suas palavras e escolhe a profundidade (Rápida, Normal ou Profunda), que define a quantidade de fontes e rodadas de busca. Também define o formato da resposta (Resposta curta, Relatório detalhado, Tabela comparativa ou Seu modelo), as fontes integradas, os sites prioritários e excluídos, o idioma da busca, se os arquivos do projeto têm prioridade sobre a web e se a resposta também será salva em um arquivo na pasta `research` do projeto. Você pode modificar um perfil integrado e restaurá-lo com um botão, ou criar seu próprio perfil. Com a pesquisa ativada, o menu “Opções” mostra o perfil em uso e permite trocá-lo sem abrir as configurações.
- **Plano de pesquisa.** Antes da primeira busca em uma conversa, o agente mostra um cartão: como entendeu a sua pergunta, o que vai apurar, as primeiras consultas, do que está partindo e onde vai pesquisar. Clique em **Começar**, escolha outra profundidade para esta pesquisa ou escreva o que mudar. A busca não funciona até você responder. As perguntas seguintes da mesma conversa seguem sem cartão, a menos que o agente veja um assunto novo. O mesmo plano vai para o Telegram e para os seus canais, onde uma resposta inicia a pesquisa ou a altera. Se houver um tempo de espera para as perguntas do agente e ele se esgotar, o agente continua conforme o plano. Execuções sem usuário (agendamento, webhook, esquema) não têm plano. A chave “Mostrar o plano antes da pesquisa” do perfil o desativa.
- **Serviços de busca.** Determinam onde o agente pesquisa. DuckDuckGo, Wikipedia, arXiv, OpenAlex, GitHub e Stack Overflow são integrados e dispensam chave. Um serviço usado “em todas as consultas” responde por padrão. Um serviço usado “quando o agente o indica” só responde nessa situação. Em cada perfil, marque os serviços integrados que deseja usar.
- **Serviço próprio.** Use um endereço com `{query}` no lugar dos termos de busca: pode ser sua instância do SearXNG (`http://127.0.0.1:8080/search?q={query}&format=json`), uma API paga ou o buscador de um site. Modelos prontos preenchem os campos para SearXNG, Brave Search, Tavily, Google, Kagi e Exa. Os outros marcadores são `{count}`, `{freshness}`, `{lang}` e `{key}`. Se um marcador ficar vazio, o parâmetro correspondente é omitido da solicitação. A resposta pode vir em JSON, em um feed Atom ou RSS ou em uma página de resultados. Em JSON, o aplicativo localiza a lista automaticamente, mas você também pode indicar os campos em “Detalhes da solicitação e da resposta”. O botão “Testar” executa uma consulta e mostra o retorno. Seus serviços usados em todas as consultas respondem primeiro. Os integrados ficam de reserva.
- **Chaves.** A chave do serviço fica protegida no armazenamento, assim como a chave de API. Ela só é enviada ao host do próprio serviço, mesmo quando ele redireciona a solicitação para outro destino. Nem a página nem o agente têm acesso à chave.
- **Ferramentas.** Nesse modo, o agente recebe `web_search` (até seis consultas por chamada ao serviço padrão ou aos serviços que indicar, com período e idioma, se necessário), `read_pages` (até oito páginas de uma vez como texto limpo ou apenas os trechos relacionados a uma pergunta), `research_note` e `research_notes`. Como essas ferramentas são de leitura, não pedem aprovação. Arquivos PDF podem ser lidos quando o pacote `pypdf` está instalado no ambiente Python do aplicativo. Seus servidores MCP continuam disponíveis.
- **Somente endereços já vistos pelo agente.** `read_pages` só abre um endereço se ele apareceu nos resultados da busca, em uma página lida pelo agente, no resultado de outra ferramenta ou na sua mensagem. Endereços inventados pelo modelo são recusados. Uma página não pode direcionar o agente para sua rede local. Endereços dessa rede só são abertos quando você os fornece. Sites excluídos não são listados nem abertos.
- **Notas com citações.** `research_note` registra uma descoberta, o endereço e as palavras exatas da página. O aplicativo compara a citação com o texto da página e avisa o agente se não a encontrar. As notas ficam fora do contexto, na pasta da conversa (`research-notes.json`), e são preservadas quando o contexto é compactado. Depois da compactação, o agente recebe um lembrete para reler as notas.
- **Fontes.** Uma conversa que fez pesquisa ganha a aba **Fontes** no painel lateral. Ela lista cada página que o agente leu, com marcas: lida, usada na resposta, quantas notas a citam e quantas das citações foram encontradas na página (✓) ou não (✗). Uma página que uma nota menciona e que nunca foi lida também é marcada. Abaixo ficam as notas com as citações e as consultas feitas. Um clique em uma fonte abre a página no navegador; “Copiar como Markdown” e “Salvar em um arquivo” entregam a lista inteira como documento com links.
- **Links que ninguém viu.** Se a resposta contiver um link que não apareceu durante a pesquisa, um aviso na conversa o destaca para que você possa verificá-lo.
- **Destino das solicitações.** As consultas são enviadas aos serviços escolhidos e as páginas são carregadas a partir deste computador. Se nenhum serviço estiver marcado, o agente pesquisa nos arquivos do projeto e nos seus servidores MCP.

## Experimental

Em **Configurações → Experimental** ficam os recursos em teste. Cada um fica desativado até você ativá-lo e pode mudar ou deixar de existir.

- **Escritas estranhas nas respostas.** Modelos locais às vezes inserem uma palavra chinesa, uma em cirílico ou uma vírgula de largura total em uma resposta escrita em outro idioma. O aplicativo reconhece essas palavras pelo que você escreve na conversa: a escrita em que você escreve é a sua, então quem lê chinês mantém seus caracteres. Uma citação da conversa, uma tradução depois de dois-pontos, código e uma linha separada não são alterados. “Apenas avisar” lista abaixo da resposta o que foi encontrado. “Remover” corta a resposta logo antes dessa palavra e deixa o modelo continuar dali: a palavra não chega à conversa nem ao histórico, e a pontuação de largura total é trocada pela comum no próprio lugar. Uma palavra que o modelo escreve de novo no mesmo ponto permanece, e o aviso abaixo da resposta informa isso.
- **Letras parecidas nas chamadas.** Com “Remover”, uma chamada cujo nome de arquivo ou comando tem letras de outro alfabeto parecidas com as vizinhas (`соnfig.py` com um “о” cirílico) é retida uma vez, com o nome como provavelmente se pretendia. A mesma chamada repetida é executada, assim como uma chamada para um arquivo que realmente tem esse nome.
- **Como continua uma resposta cortada.** “Pela própria resposta” exige um servidor que continue uma resposta iniciada, como o llama.cpp: nada é lido de novo. “Por uma nota ao modelo” funciona em qualquer servidor. As estatísticas contam essas palavras por modelo.
- **Resumo da compactação pelo cache da conversa** (desativado). Quando o contexto é compactado, o modelo escreve um resumo da parte mais antiga. Normalmente ele recebe essa parte como uma conversa separada, que o servidor do modelo lê desde o início. Com isto ativado, a pergunta é feita no fim da última solicitação da própria conversa: um servidor que mantém a conversa no cache lê apenas a pergunta, e o cache da conversa permanece. Se não houver mais espaço no contexto, ou se o modelo chamar uma ferramenta em vez de escrever, o resumo é escrito da forma habitual. A etapa de compactação na conversa informa qual forma foi usada e quantos tokens foram lidos de novo. Funciona com a compactação automática ativada (Configurações → Agente) e com /compact.
- **Ocultar segredos do modelo** (desativado). Chaves, tokens e senhas no que é enviado ao modelo são trocados por marcadores. O modelo trabalha com eles sem ver os valores; antes de colocar um valor em um comando, uma página ou um arquivo novo, o aplicativo pergunta a você. São ocultados formatos de chave conhecidos, valores de configurações com nomes como PASSWORD ou api_key e a sua própria lista. Por padrão, isso vale só para modelos fora deste computador e da rede local dele; você pode pedir também para os locais. Uma nota sob a resposta diz quantos valores foram ocultados.
- **Fila de tarefas** (desativado). “Tarefas”, na barra lateral, guarda uma lista de tarefas que o agente faz uma após a outra, cada uma em seu próprio chat: um texto (pode começar com um comando seu), uma pasta de projeto, um modelo e um modo de permissão. Inicie agora ou em um horário definido e saia: uma tarefa que falha fica registrada e a próxima começa, e uma tarefa cujo agente pede aprovação fica separada para você enquanto a fila segue; as duas regras podem ser trocadas por “parar e esperar”. O resumo mostra o que aconteceu com cada tarefa (feita, esperando você, com falha), com “Responder” e “Repetir”. A fila roda enquanto o aplicativo está aberto e é mantida entre reinícios; uma tarefa que estava em andamento quando o aplicativo fechou fica marcada como interrompida.
- **Quadro de tarefas** (desativado). A outra aba de “Tarefas” mostra os chats em colunas pelo que estão fazendo agora: na fila, trabalhando (com a ferramenta em uso e a lista de tarefas do agente como barra de progresso), esperando você, concluídos (com os arquivos alterados e o resultado da verificação do projeto). Uma aprovação é respondida no próprio cartão quando ele mostra por inteiro o que será executado; um comando longo ou uma chamada MCP com argumentos é aprovado no chat. Qualquer cartão abre o seu chat.
- **Verificação antes da resposta** (desativado). Um projeto tem comandos que dizem se o trabalho está certo, como `ruff check .` e `pytest -q`; defina-os pelo menu do chat (“Verificação do projeto…”) ou aqui. Quando o agente termina um turno nesse projeto (por padrão, só se alterou arquivos), o aplicativo os executa em ordem antes de o turno contar como concluído. Se um falhar, a saída vai para o agente, que corrige e é verificado de novo, quantas vezes você permitir; a resposta então mostra o resultado, e as notificações, a fila e os webhooks esperam por ele. Uma linha que é um endereço `http(s)` é uma verificação sua: o aplicativo envia a ele o projeto e os arquivos alterados em JSON e trata `{"ok": false, "output": "…"}` como falha. Os comandos são seus e rodam com os seus direitos; um modelo nunca os escreve, e eles não vão em um arquivo de configurações.
- **Resumo honesto** (desativado). Uma linha abaixo de cada resposta diz o que o próprio aplicativo registrou do turno, seja lá o que a resposta afirme: verificado depois da última edição (e quantos testes passaram), a verificação não passou, a verificação foi antes da última edição, as edições não foram verificadas, resultado desconhecido ou resposta cortada. Contam como verificação os programas de teste, linters, verificadores de tipos e builds conhecidos, a verificação do projeto e os comandos que você listar aqui; edições só de documentos não precisam dela. Quando não dá para saber como uma verificação terminou, a linha diz isso em vez de adivinhar. Clique na linha para ver todas as edições e verificações em ordem, cada uma levando à sua chamada no chat; abaixo da última resposta, um botão pede ao agente que verifique ou corrija. Nenhum modelo é consultado, então não custa nada. “Avisar o agente quando as edições não foram verificadas” (desativado) faz isso sozinho, uma vez por mensagem sua. A mesma linha vai para os seus canais de notificação, para o status de uma execução por webhook (campo `facts`) e para os blocos de um esquema.
- **Ajuda de um modelo mais forte** (desativado). O trabalho roda no seu próprio modelo; quando ele trava, o aplicativo oferece perguntar a um mais forte. Ele se guia pelo que registrou, não pelas palavras da resposta: a mesma verificação falhou três vezes embora algo tenha mudado a cada vez (cada vez menos falhas conta como avanço), cinco chamadas seguidas falharam, a proteção contra repetições perguntou, a verificação do projeto ficou sem tentativas ou um objetivo foi julgado não atingido três vezes sem nada mudar. O próprio modelo também pode pedir, e você também, pelo menu do chat. Um cartão diz a quem, por quê, o preço aproximado e quanto do limite do mês já foi gasto, e abre o texto exato que sairia: um resumo de no máximo cerca de 12 mil tokens com a tarefa, o que foi tentado, o último erro, as mudanças e trechos dos arquivos, sempre sem segredos, digam o que disserem as outras configurações. O modelo mais forte não executa nem edita nada; o conselho entra no fim do chat como uma linha recolhida, então o seu servidor mantém o cache e o seu modelo continua. Depois de dois conselhos para uma tarefa, o agente é orientado a parar de tentar e dizer claramente onde travou. Escolha o modelo (qualquer um de “Outros modelos”; um servidor seu não custa nada), quando perguntar (a você toda vez, por conta própria dentro dos limites ou só quando você pedir no chat; sem ninguém no computador, só “por conta própria” pergunta) e os limites por chat, dia e mês em dólares, ou em consultas por dia para um modelo de preço desconhecido. Enquanto estiver ativado, os limites valem também para os modelos pagos que o agente chama sozinho. O gasto aparece no custo do chat e em uma linha própria nas estatísticas.
- **Biblioteca do projeto** (desativado). “Biblioteca”, na barra lateral, guarda os documentos dos quais o agente responde: PDF, Word (`.docx`), texto, Markdown e páginas da web (buscadas de novo todo dia ou toda semana, se você pedir). Adicione arquivos ou uma pasta, solte arquivos na janela ou cole um endereço; cada documento é dividido em trechos que mantêm sua página e seu título. O agente recebe `library_search`, `library_read` e `library_list`; ele cita o que usa como `[1]`, e os trechos citados aparecem abaixo da resposta com o documento e a página. A pesquisa é por palavras (sem modelo), por significado (vetores de um endereço de embeddings no estilo OpenAI indicado por você, como llama.cpp com `--embedding` ou Ollama) ou ambos; a janela tem um campo para testá-la. A biblioteca fica com os dados do aplicativo, uma por pasta de projeto; um PDF digitalizado sem texto não é lido.
- **Página para o celular** (desativado). O aplicativo serve uma pequena página na sua rede local (porta 8765, se você não mudar): os chats e o que cada um está fazendo, uma aprovação para responder, uma mensagem ao agente, a parada de um turno, os arquivos alterados e a reversão dos arquivos de um turno. Abra no celular o endereço mostrado aqui, ou o código QR, e digite o código de pareamento: seis dígitos, válido por cinco minutos e para um celular. Um celular pareado continua admitido até você retirar o acesso aqui; “Celulares só podem ver” recusa qualquer alteração vinda do celular. A página usa HTTP simples e é para a sua própria rede, não para a internet: não redirecione a porta.
- **Ler sites por um Chrome oculto** (desativado). O `http_request` do servidor **network** ganha o parâmetro `render`: a página é aberta em um Chrome oculto (ou Edge, Chromium) que executa os scripts dela, para uma página que chega vazia ou pede JavaScript. O modelo é orientado a tentar primeiro sem ele. Cada requisição da página, incluindo scripts, frames e redirecionamentos, passa pela mesma verificação de endereços que as do próprio agente: metadados de nuvem ficam sempre bloqueados, e este computador e a rede local só com a sua permissão; um nome é resolvido pela própria verificação, de novo a cada conexão. O Chrome inicia com a primeira página assim, sem a placa de vídeo, e fecha após dois minutos sem nenhuma. Com `session_id`, os cookies são mantidos entre essas chamadas, separados dos habituais. Em vez do Chrome embutido, você pode informar o endereço do seu próprio servidor com a API do Firecrawl (`leanpage serve`, Firecrawl) e a chave dele: então o aplicativo verifica o endereço da página e o seu servidor verifica o que a página carrega.
- **Modelos para este computador, pelo agente** (desativado). O agente recebe duas ferramentas: uma diz quais modelos servem para este computador e o que já está aqui, a outra baixa um modelo e o inicia. Um download espera a sua aprovação, e o cartão mostra o tamanho e a pasta. As ferramentas aparecem nos chats iniciados depois que você ativar; as ferramentas de um chat não mudam durante ele.

## Bloco de notas e instruções

O **Bloco de notas** é a memória pessoal de longo prazo do agente em todas as sessões. Guarda informações sobre você e seus projetos, fatos verificados sobre ferramentas, erros e conclusões. Só as regras de manutenção entram no prompt de sistema. O agente recebe a lista de títulos junto com a primeira mensagem e quando ela muda. Antes os títulos iam no prompt de sistema, o que obrigava o servidor a reler o contexto ao criar uma nota. Para voltar a esse comportamento, use **Configurações → Agente** (“Títulos das notas no prompt de sistema”). O agente solicita o texto da nota. Com “Anexar notas às mensagens”, notas com palavras parecidas são anexadas automaticamente. O painel lateral mostra as notas e permite editar ou excluir. Por padrão, o agente mantém o bloco sem pedir permissão. Ative a solicitação em **Configurações → Agente**.

**Habilidades** (**Configurações → Habilidades**). Uma habilidade é uma pasta com `SKILL.md` e campos de cabeçalho `name`, `description` e `disable-model-invocation` opcional. Instale por “De uma pasta…”, “De um ZIP…” ou por link do GitHub para repositório (`https://github.com/owner/repo`), pasta (`…/tree/main/skills/name`) ou para `SKILL.md`. Só as pastas das habilidades são baixadas. Com Git instalado, o aplicativo clona com `--depth 1 --filter=blob:none --sparse` e usa `sparse-checkout` para as pastas necessárias. A lista vem da árvore do repositório sem baixar os arquivos. Sem Git, o aplicativo lê a árvore pela API do GitHub e baixa só os arquivos das habilidades. Se houver várias no mesmo lugar, todas as adequadas são instaladas e as demais aparecem como ignoradas. Um nome existente só é sobrescrito com “Substituir”. Os arquivos são copiados sem executar nada da habilidade. Entradas de pacote fora da pasta são rejeitadas, e tamanho e quantidade de arquivos são limitados.

Em “Onde instalar”, selecione a **pasta de teste** (`skills-test` na pasta de dados, padrão), a principal `~/.agent_sim/skills`, a pasta do motor `agent_sim/skills` ou **uma pasta própria** com “Escolher pasta”. O motor usa a pasta de teste ou própria como diretório adicional. Você pode testar a habilidade no chat antes de instalar na principal. A lista mostra a origem de cada habilidade. Uma habilidade do mesmo nome e maior prioridade (principal > teste > motor) deixa a outra marcada como “oculto”. É possível ver `SKILL.md`, abrir a pasta ou excluir com dois cliques. As habilidades da pasta do motor não podem ser excluídas pela interface. O motor lê as habilidades ao iniciar, então alterações valem na próxima mensagem.

**Dois tipos de memória do agente.** O bloco de notas guarda o que vale para todos os projetos: quem você é, preferências e ambiente, comportamento de ferramentas, onde buscar e o que se aprendeu e por quê. Resultados de chamadas, logs, versões e erros pontuais ficam de fora porque envelhecem e um erro isolado pode não se repetir. Para um projeto, o agente usa `AGENTS.md` (ou `Agent.md` ou `CLAUDE.md` existente) para anotar estrutura, compilação e verificação, contexto da tarefa, métodos e armadilhas. Se o arquivo existe, o agente deve lê-lo antes de trabalhar. Se não existe, deve criá-lo quando houver algo para salvar. Desative com “O agente mantém notas do projeto” em **Configurações → Agente**. O prompt só indica se o arquivo existe, então editá-lo não invalida o cache.

**Um bloco de notas para cada projeto** (ative “Bloco de notas do projeto” em **Configurações → Agente**). Além do bloco compartilhado, o agente mantém um bloco para o projeto em que está trabalhando. Nele, registra o que descobriu sobre o código e a tarefa, as decisões e seus motivos, a localização dos recursos, o que foi concluído e o que falta fazer. As notas são preservadas quando o contexto é compactado e nas conversas seguintes do mesmo projeto. Uma conversa em uma árvore de trabalho usa o bloco do projeto ao qual ela pertence. `AGENTS.md` continua sendo o guia breve que fica no projeto. O bloco fica na pasta de dados do aplicativo e não acrescenta arquivos ao projeto. Com os dois blocos ativados, as ferramentas de notas aceitam `scope` (`project` ou `global`), a busca consulta os dois e os títulos de ambos acompanham sua mensagem. Na janela do bloco de notas, você pode alternar entre “Todos os projetos” e “Este projeto”.

**Instruções do projeto** são as regras em `AGENTS.md` (também `Agent.md` ou `CLAUDE.md`): como compilar, qual estilo usar e o que preservar. Na janela você pode ler, criar ou escrever o arquivo, ou pedir ao agente que escreva. Inclua o arquivo no contexto com a opção da janela ou de **Configurações → Agente**. O texto entra no prompt do sistema como estava no início da conversa. Se o arquivo mudar depois, o agente recebe as mudanças com a sua próxima mensagem, e o servidor mantém o cache da conversa.

## Idiomas, atalhos e taxa de quadros

A interface está disponível em 15 idiomas: inglês, russo, ucraniano, polonês, alemão, francês, espanhol, português, chinês, coreano, vietnamita, hindi, bengali, árabe e urdu. Em árabe e urdu, a janela inteira fica da direita para a esquerda; o código, o console, as diferenças, os caminhos e os blocos de um esquema continuam da esquerda para a direita, e cada mensagem segue o próprio idioma. As traduções ficam em [sim_gui/frontend/locales](../sim_gui/frontend/locales), com `en.json` como fonte. Para adicionar um idioma, copie `en.json`, nomeie o arquivo com o código, como `pt-BR.json`, traduza os valores e informe seu nome em `languageName`. Ao iniciar, o idioma aparece nas configurações. Chaves ausentes vêm do dicionário em inglês. Plurais são objetos com chaves para cada forma (`one`, `few`, `many`, `other`, além de `zero` e `two` em árabe). `errors` traduz as mensagens de Python.

Ferramenta de traduções [scripts/locales.py](../scripts/locales.py):

- `python scripts/locales.py check` verifica todos os textos de `en.json`, os mesmos marcadores `{...}` e as formas de plural necessárias para cada idioma. Um teste verifica o mesmo.
- `python scripts/locales.py missing <folder>` cria um arquivo por idioma com textos faltantes em inglês, para tradução separada.
- `python scripts/locales.py merge <folder>` reintegra os arquivos traduzidos e ordena as chaves como em `en.json`.

Os cartões de permissão e os demais textos do motor (perguntas, avisos e texto do console) aparecem na língua da interface. O cartão mostra os detalhes da chamada, incluindo a ferramenta, seus argumentos e as diferenças no arquivo. As indicações de teclas do motor aparecem como dicas nos botões. Textos da direita para a esquerda, como árabe e urdu, aparecem corretamente nas mensagens e no campo em qualquer idioma. O layout da interface ainda não é espelhado em árabe e urdu.

Altere os atalhos em **Configurações → Atalhos de teclado**. Por padrão:

- `Enter` envia a mensagem ou um esclarecimento para a tarefa atual.
- `Shift+Enter` insere uma linha.
- `Ctrl+N` abre uma sessão no espaço atual.
- `Ctrl+K` busca nas sessões e no conteúdo.
- `Ctrl+B` oculta ou mostra a barra lateral.
- `Ctrl+,` abre configurações.
- `Ctrl+Shift+E` abre o painel do projeto.
- `Ctrl+P` para o turno atual.
- `Escape` fecha menu ou caixa de diálogo, ou limpa a seleção de chats.
- `Ctrl+Shift+P` abre a paleta de comandos.
- `F1` mostra a referência de atalhos.
- `Ctrl+F` na janela de configurações busca ajustes.
- `Alt+↑` / `Alt+↓` vão à mensagem anterior ou seguinte.
- `Ctrl+Tab` / `Ctrl+Shift+Tab` vão à próxima aba ou à anterior sobre o chat.
- ``Ctrl+` `` alterna entre chat e console, inclusive no chat novo.
- `↑` / `↓` num campo vazio recuperam mensagens anteriores do chat.
- `1`–`9` selecionam a resposta à pergunta do agente se o cursor estiver fora do campo.
- `Ctrl+click` e `Shift+click` selecionam vários chats.

A taxa de atualização da transmissão (5–60 quadros/s) fica em **Configurações → Aparência**.

Digite `/` para ver `/goal` (veja “Meta”) e os comandos do motor original: `/compact`, `/stats`, `/cost`, `/plan`, `/rewind`, `/vision`, `/mcp`, `/permissions`, `/recall-session` e `/subagents`. Pare o turno ativo antes de usar um comando. Texto comum é enviado como esclarecimento da tarefa.

**Seus próprios comandos** (**Configurações → Comandos**). Um comando é um nome e um texto com lugares para o que você digita depois: `{{args}}` é tudo, `{{1}}` e `{{2}}` são palavras isoladas (aspas mantêm várias juntas), `{{2|main}}` dá um valor padrão, e `{{project}}`, `{{file}}`, `{{date}}` são a pasta da conversa, o arquivo aberto e a data de hoje. Um comando envia seu texto para a conversa, coloca-o na caixa de entrada para você terminar, inicia uma nova conversa com ele ou faz o agente passá-lo a um subagente. A conversa mostra a linha como você a digitou. O seu comando prevalece sobre uma habilidade de mesmo nome e pode ser enviado enquanto o agente trabalha.

## Acessibilidade

**Configurações → Acessibilidade** funciona sobre qualquer tema, claro ou escuro. Uma mudança aparece na hora e **Salvar** a mantém.

- **Tamanho e letras.** Escala da interface, tamanho do texto, espaço entre linhas e três fontes que vêm com o app: Atkinson Hyperlegible para baixa visão, Andika com letras simples para quem está aprendendo a ler e OpenDyslexic para dislexia. Se faltarem a uma fonte as letras do seu idioma, a página avisa.
- **Alto contraste.** Preto no branco ou branco no preto, texto a 7:1 no mínimo. Liga sozinho quando o sistema pede.
- **Cores para daltonismo.** Azul em vez de verde e laranja em vez de vermelho, sempre com um sinal ao lado.
- **Sem animações.** Nada gira nem pisca, e um GIF mostra o primeiro quadro. Liga sozinho quando o sistema pede.
- **Sons.** Um quando sua resposta é necessária e outro quando o agente terminou, também com a janela aberta.
- **Modo para canhotos.** Um interruptor põe a barra lateral à direita e o painel do projeto, os botões de fechar das abas e o segundo chat à esquerda. Cada parte pode ser escolhida separadamente.
- **Teclas para uma mão só.** Segundas teclas para as ações principais sob a mão esquerda ou direita; as normais continuam funcionando. `F1` mostra a lista.
- **Teclado e leitor de tela.** As setas percorrem menus, abas e listas, `Esc` devolve o foco, `Delete` fecha uma aba acima do chat, e uma linha oculta diz quando o agente trabalha, precisa de uma resposta, terminou ou falhou.

O que foi verificado e o que ainda não funciona, em inglês: [docs/ACCESSIBILITY.en.md](ACCESSIBILITY.en.md).

## Janela e renderização

A interface abre numa janela de aplicativo do Chrome, sem abas nem barra de endereços. Se o Chrome não estiver disponível, usa o Edge incluído no Windows. Escolha manualmente com `--browser chrome` ou `--browser edge`. O Chrome vem primeiro porque o Edge acrescenta elementos às páginas: botão do Copilot quando você escreve, menu ao selecionar e sugestões de tradução. O perfil separado do aplicativo os desativa, mas atualizações do Edge podem reativá-los. O navegador habitual e seus ajustes ficam intactos. Python continua como backend para processos do agente, arquivos, ajustes e chaves. A página se conecta por WebSocket local em `127.0.0.1`. Um token de uso único e a verificação de origem protegem o acesso. Fechar a janela encerra o aplicativo, exceto com “Continuar após fechar a janela” (**Configurações → Ícone na área de notificação**) ativado. Se houver agentes ativos, a janela pede confirmação.

Essa escolha evita ter de optar entre velocidade e renderização segura no Qt WebEngine:

| Janela 2546×1318 (tela 4K, 150%) | Do clique à tela: configurações | Painel | Rolagem | Memória de vídeo |
| --- | --- | --- | --- | --- |
| Qt, renderização por software | 709 ms | 230 ms | aos trancos | 0 MB |
| Qt, GPU (D3D11 ou Vulkan) | 70 ms | 58 ms | fluida | **vazamento de 12,7–25 MB por quadro** |
| Edge | menos de 16 ms | menos de 16 ms | 144 quadros/s, p95 de 7,3 ms | 290 MB, estável |

O vazamento ocorre com `QWebEngineView` vazio no Qt 6.10.3 e 6.12.0 e com QML `WebEngineView`. Portanto, ocorre no próprio Qt WebEngine. Em 24 segundos de animação ocupou 15 GB. No Edge, 30 segundos de transmissão e rolagem contínuas aumentaram a memória de vídeo em 5 MB.

**Configurações → Aparência → Aceleração de hardware** desliga a GPU se o modelo local precisar da memória. A interface fica mais lenta.

A janela integrada de Qt com renderização por software é a alternativa. Abre automaticamente se não houver Edge e Chrome ou com `--qt-window`. `tests/qt_vram_runner.py --backend auto` verifica se uma versão nova do Qt corrige o vazamento. `AGENT_SIM_GPU=1` ativa a GPU nessa janela só para essa verificação.

Outras mudanças de desempenho: o indicador anima em passos, a transmissão só envia mudanças, Markdown só reconstrói o fim inacabado da resposta, SQLite grava fora da thread do Qt e linhas de grupos recolhidos são criadas quando se expandem pela primeira vez.

## Ícone na área de notificação e ícones próprios

**Configurações → Ícone na área de notificação.** O ícone do Workroom Agent fica ao lado do relógio por padrão. Clique para mostrar a janela. O menu inclui “Mostrar Workroom Agent”, chat novo, configurações, estado dos agentes (trabalhando ou aguardando resposta ou comandos em segundo plano), itens próprios e “Sair do Workroom Agent”. Se houver agentes trabalhando, sair pede confirmação.

- **Continuar após fechar a janela** (desativado). Agentes e tarefas agendadas seguem após o fechamento. Abra de novo pelo ícone. Respostas e perguntas chegam como notificações.
- **Seus itens de menu** têm nome e ação, como abrir um chat com texto no campo, rodar tarefa agendada, abrir link (http/https) ou pasta, abrir aba de configurações ou chat. A ação para janela fechada executa quando ela abre.
- **Outra execução** mostra a janela atual sem abrir uma segunda cópia.

**Configurações → Ícones.** Substitua ícones da interface por SVGs seus, na barra lateral, sob o campo, em menus, mensagens e configurações. O **Logo do aplicativo** se torna o ícone da janela, barra de tarefas, área de notificação e aba, e substitui a faísca no aplicativo. Só as formas são importadas (até 64 KB). Scripts, estilos, links externos e manipuladores de eventos são ignorados. As cores do arquivo são preservadas. Um ícone sem cor usa a do texto. “Restaurar ícone padrão” e “Restaurar todos os ícones padrão” desfazem as trocas.

## Configurações e dados

A interface guarda configurações separadas da CLI. No Windows, abra os dados em **Configurações → Sobre → Abrir pasta de dados**. O padrão do Qt é `AppLocalDataLocation`, geralmente `%LOCALAPPDATA%\AgentSim\Agent Sim`.

```text
<data folder>/
├── settings.json           # configurações e chave protegida da interface
├── agent-sim.log           # saída sem console (log anterior: agent-sim.old.log)
├── agent-sim.ico           # ícone do atalho criado em “Sobre”
├── sessions.sqlite3        # histórico, blocos de resposta, rascunhos e metadados
├── interface-profile-*/    # perfil separado da janela: tamanho e posição
├── notebook.sqlite3        # bloco de notas compartilhado do agente
├── projects/               # bloco de notas do agente para cada projeto (<id>/notebook.sqlite3)
├── tool_catalog.json       # cache da lista de ferramentas
├── programs/               # programas de segurança: programs.json e, para cada um, registro, achados e provas
└── runtime/
    └── <session-id>/
        ├── project.txt     # caminho de execução separado do projeto
        ├── memory.json     # instantâneo da memória do motor original
        ├── owned-mcp.json  # servidores MCP criados pelo agente nesta sessão
        ├── research-notes.json # descobertas da pesquisa com as respectivas citações
        ├── outputs/        # resultados completos das ferramentas e imagens
        └── core/           # registro de ferramentas, planos e cópias
```

Uma nova chave de API na interface do Windows é criptografada para o usuário atual pelo Windows DPAPI. Ela não volta para JavaScript nem entra na exportação de sessão. Deixe o campo em branco para manter a chave anterior ou permitir que o motor use `config.ini` ou variáveis de ambiente. O histórico e os resultados de ferramentas são salvos localmente como texto simples.

Os ajustes do agente valem no turno seguinte. Se a conexão, o modelo ou os ajustes do agente mudarem, o processo reinicia com a memória salva. O Python definido nas configurações tem prioridade. Caso contrário, usa a `.venv` da interface, depois o Python do aplicativo.

## Estrutura do projeto

```text
agent_sim_gui/
├── main.py                 # ponto de entrada do aplicativo
├── start.bat               # execução no Windows sem console (pythonw)
├── start-console.bat       # execução com console para ver a saída
├── setup.bat               # instalação em ambiente separado
├── requirements*.txt
├── pyproject.toml
├── sim_gui/
│   ├── app.py              # inicialização, janela alternativa do Qt e ícone
│   ├── web_host.py         # janela Chrome/Edge, WebSocket local e páginas
│   ├── bridge.py           # operações RPC permitidas, sessões, diferenças no fluxo e importação
│   ├── terminal_host.py    # consoles de chat no aplicativo: página e ferramentas do agente
│   ├── tray.py             # ícone da área de notificação, menu e notificações com a janela fechada
│   ├── engine/
│   │   ├── process.py      # QProcess, JSONL, parada e diagnóstico
│   │   ├── worker.py       # adaptador para o agent_sim existente
│   │   ├── desktop_tools.py # pausa, bloco de notas, MCP da sessão e regras MCP
│   │   ├── research_tools.py # ferramentas de pesquisa: busca, páginas como texto e notas
│   │   ├── script_guard.py # escritas estranhas em uma resposta e letras parecidas nas chamadas
│   │   ├── mcp_background.py # chamadas MCP como tarefas em segundo plano do motor
│   │   ├── turn_timeline.py # linha do tempo: modelo, ferramentas, espera e subagentes
│   │   ├── hunk_review.py  # revisão de edições por trecho antes de gravar
│   │   ├── user_hooks.py   # comandos de hooks antes e depois de chamadas de ferramentas
│   │   ├── command_snapshots.py # cópias antes de comandos do console (Git oculto do chat)
│   │   ├── slot_keeper.py  # cache do chat no disco do llama.cpp enquanto o slot está em uso
│   │   ├── subagents.py    # acompanhamento do executor original dos subagentes
│   │   └── browser_server.py # inicialização do navegador MCP original com intermediário local
│   ├── services/
│   │   ├── settings.py     # ajustes da interface e leitura da configuração CLI
│   │   ├── secrets.py      # Windows DPAPI
│   │   ├── store.py        # SQLite, lixeira, cópias diárias e conversão de eventos em histórico
│   │   ├── search.py       # busca no conteúdo de todos os chats e filtros
│   │   ├── terminal.py     # console do chat: shell, fila, entrada e parada
│   │   ├── stats.py        # estatísticas de todos os chats: dias, modelos e turnos longos
│   │   ├── voice.py        # gravação de voz para servidor de reconhecimento local
│   │   ├── turns.py        # arquivos do turno e reversão
│   │   ├── goals.py        # /goal: comando, verificação da meta e continuação
│   │   ├── icons.py        # limpeza dos ícones SVG e logo próprios
│   │   ├── shortcut.py     # atalho do Windows sem console
│   │   ├── export.py       # exportação de chat para Markdown e HTML
│   │   ├── notifications.py # envio de notificações do Telegram
│   │   ├── extensions.py   # extensões: manifestos, exemplos e documentação
│   │   ├── cli_import.py   # chats completos dos arquivos do console
│   │   ├── transfers.py    # exportação e importação de Desktop, dumps sem registro
│   │   ├── instructions.py # arquivo de instruções do projeto
│   │   ├── notebook.py     # bloco de notas compartilhado
│   │   ├── research.py     # serviços de busca, páginas como texto e perfis de pesquisa
│   │   ├── scripts.py      # quais escritas são as do leitor e onde outra é um deslize
│   │   ├── media.py        # mídia nas respostas: tipo do arquivo pelo conteúdo, tíquetes, arquivos da web
│   │   ├── mcp.py          # configuração MCP e regras de permissões
│   │   ├── workspace.py    # leitura de arquivos, Git e lista de modelos
│   │   ├── changes.py      # instantâneos e diferenças em relação ao início da sessão
│   │   ├── outputs.py      # resultados completos, páginas de contexto e imagens
│   │   └── browser.py      # acesso em Python ao intermediário MCP local
│   └── frontend/
│       ├── index.html      # estrutura da interface
│       ├── styles.css      # aparência, temas e tamanhos
│       ├── app.js          # estrutura, ações, painéis e aplicação das mudanças
│       ├── sidebar.js      # árvore dos espaços de trabalho e chats
│       ├── controls.js     # caixas de diálogo e páginas de configurações
│       ├── research.js     # Configurações → Pesquisa e lista de perfis do menu “Opções”
│       ├── experimental.js # Configurações → Experimental
│       ├── media.js        # mídia nas respostas e o visualizador
│       ├── transcript.js   # nós de mensagem estáveis e Markdown em fluxo
│       ├── select.js       # listas suspensas dentro da página
│       ├── browser.js      # visualização e controle integrados do navegador MCP
│       ├── icons.js        # ícones SVG integrados e substituições próprias
│       ├── personal.js     # páginas “Ícone na área de notificação” e “Ícones”
│       ├── workbench.js    # lista de tarefas, visão geral do chat e perfis
│       ├── split.js        # segundo chat ou subagente ao lado
│       ├── terminal.js     # aba “Console”
│       ├── chataids.js     # “Perguntar sobre isto”, caminhos como links, atalhos e ordem de abas
│       ├── stats.js        # página “Estatísticas”
│       ├── voice.js        # entrada por voz: gravação WAV de 16 kHz
│       ├── locales/        # traduções
│       └── vendor/         # Marked e DOMPurify locais e suas licenças
├── scripts/
│   ├── locales.py          # verificação de traduções, exportação do que falta e mesclagem
│   └── recover_chats.py    # busca e restauração de chats excluídos por uma cópia do banco
├── docs/
│   ├── architecture.md
│   └── backlog.md
└── tests/                  # serviços, motor real e interface Qt e do navegador
```

HTML/CSS/JavaScript desenham a interface. Python implementa inicialização, processos, permissões, arquivos, configurações, chaves e armazenamento. Node.js, npm e build do frontend não são necessários. Rust também não, pois o atraso vinha da renderização.

## Recursos

- Resposta do `AgentModel` real em fluxo. Sequências de chamadas e raciocínio recolhem em blocos sucessivos separados pelo texto comum. As ferramentas têm ícones, resultados completos sob demanda e imagens.
- Modos de `agent_sim/models`: `agent`, `chat`, `debug`, `orchestrator` e outras pastas detectadas com `run.py`.
- Várias sessões simultâneas com processos, permissões, memória, arquivos de execução e conexões MCP separados.
- Retomar conversas depois de fechar e liberar automaticamente processos inativos em excesso.
- Anexos de texto do projeto escolhido: até 8 arquivos, 500 KB por arquivo e 700 000 caracteres por mensagem com anexos.
- Selecionar modelo de `/v1/models` ou informar outro ID.
- O motor original aplica `default`, `acceptEdits`, `plan` e `bypassPermissions`. Você pode mudar o modo durante o trabalho. Em “Acesso total” (`bypassPermissions`), também não há pedido de permissão para caminhos fora do ambiente isolado. O motor verifica esse acesso à parte, então Desktop responde a esses pedidos. Se houver um cartão aberto ao mudar de modo, ele fecha e concede permissão. Suas regras explícitas de perguntar continuam pedindo.
- Parar um turno ou ferramenta e esclarecer a tarefa durante a execução.
- Resumo das alterações da sessão: arquivos, linhas, caracteres e diferenças detalhadas. A referência é um instantâneo de antes do primeiro turno. Git / HEAD está disponível separadamente.
- Subagentes: ativação, ferramentas, MCP, pedidos de permissão, restrições e paralelismo.
- Navegador integrado com as mesmas páginas, abas e cookies usados pelo agente. Ative MCP, selecione **browser** e clique em “Iniciar navegador” na aba “Navegador”.
- Catálogo de habilidades, ajustes de RAG, thinking, memória, contexto, vision e paralelismo de ferramentas.

## Verificação

```powershell
.\.venv\Scripts\python.exe -m pip install pytest playwright psutil numpy
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe main.py --data-dir .test-artifacts\smoke-data --smoke-test .test-artifacts\smoke
```

Os testes de interface precisam do Google Chrome ou, se não houver Chrome (como na CI), do Chromium do Playwright. Instale por `python -m playwright install chromium`. As páginas de teste retiram a política de segurança para as esperas do Playwright funcionarem. Um teste à parte verifica a política na página real. Testes de integração usam o `agent_sim` real ao lado e um servidor de testes local determinístico compatível com OpenAI. Não chamam a API real nem gastam tokens do modelo.

Verificações da janela Qt real:

| Comando | O que verifica |
| --- | --- |
| `tests/qt_stress_runner.py --output <folder>` | Estabilidade dos nós em 200 atualizações, lista suspensa e menu do botão direito. |
| `tests/qt_repaint_runner.py --output <folder>` | Redesenho dos interruptores sem uma segunda entrada. |
| `tests/qt_artifact_runner.py --output <folder>` | Artefatos de cliques rápidos: flashes brancos na tela e pixels antigos após redesenho completo. |
| `tests/qt_perf_runner.py --output <folder>` | Taxa de quadros, atraso na thread Qt, troca de chat e memória. |
| `tests/qt_latency_runner.py --output <folder> --size max` | Atraso do clique ou rolagem real até a exibição dos novos pixels na janela Qt. |
| `tests/qt_vram_runner.py --backend auto` | Vazamento de memória de vídeo por quadro no Qt. |
| `tests/browser_latency_runner.py --output <folder>` | Latência de clique, fluidez de rolagem e memória no Edge. |
| `tests/browser_vram_runner.py --output <folder>` | Estabilidade da memória de vídeo no Edge durante uma transmissão longa. |

## Limites da versão atual

Visualizações de arquivo e diferenças são de leitura. O agente edita. Execução na nuvem e criação de PR não foram implementadas.

O suporte a um modelo, base RAG ou servidor MCP depende da configuração do motor e da disponibilidade dos serviços.

Se uma ferramenta de terceiros não atender ao cancelamento, depois de seis segundos o aplicativo encerra o processo da sessão e os processos filhos no Windows. O histórico da interface é preservado e a memória do agente é restaurada do último turno concluído.

A plataforma principal testada é Windows com Python 3.13. No Linux, a chave de API é guardada com keyring (KWallet, GNOME Keyring). O macOS não foi testado.
