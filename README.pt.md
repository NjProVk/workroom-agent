<div align="center">

<img src="sim_gui/frontend/brand/logo-animated.svg" width="96" alt="Workroom Agent logo">

# Workroom Agent

**Um aplicativo de desktop para agentes de IA que rodam na sua própria GPU.**

Um agente de programação para modelos locais e APIs na nuvem, de um único chat a esquemas com vários agentes.<br>
Lê seu código, edita com sua permissão e executa comandos.<br>
Mantém o cache de prompts aquecido, para que um chat longo continue rápido na sua GPU e barato na nuvem.

**Predefinições prontas para usar:** llama.cpp · Strata · Ollama · LM Studio · vLLM · Jan · OpenRouter · Claude · OpenAI · DeepSeek · Groq ·
Mistral · Together AI · Fireworks · xAI — ou qualquer endereço OpenAI-compatible.

[![Tests](https://github.com/NjProVk/workroom-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/NjProVk/workroom-agent/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/NjProVk/workroom-agent?include_prereleases&sort=semver)](https://github.com/NjProVk/workroom-agent/releases)
[![License](https://img.shields.io/badge/license-Apache%202.0-0b7f74)](LICENSE)
![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-2b6cb0)
![macOS](https://img.shields.io/badge/macOS-13%2B-2b6cb0)
![Linux](https://img.shields.io/badge/Linux-supported-2b6cb0)
![Download](https://img.shields.io/badge/download-ready%20to%20run-2f855a)
![Models](https://img.shields.io/badge/models-llama.cpp%20%C2%B7%20any%20OpenAI--compatible-0b7f74)
![Languages](https://img.shields.io/badge/interface-15%20languages-6b46c1)

[English](README.md) · [العربية](README.ar.md) · [বাংলা](README.bn.md) · [Deutsch](README.de.md) · [Español](README.es.md) · [Français](README.fr.md) · [हिन्दी](README.hi.md) · [한국어](README.ko.md) · [Polski](README.pl.md) · **Português** · [Русский](README.ru.md) · [Українська](README.uk.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [中文](README.zh.md)

[Baixar](#download) · [O que faz](#what-it-does) · [Veja em ação](#see-it-work) · [Todos os recursos](#all-features) · [FAQ](#faq)

</div>

<br>

![Uma mensagem: o agente planeja, edita com permissão, roda os testes e informa o resultado](docs/media/hero.webp)

<sub>Uma mensagem: um plano baseado no código real, uma lista de tarefas, uma edição autorizada para a sessão, cada comando exibido antes de rodar, testes aprovados e cada alteração em sua própria aba. A gravação foi feita no aplicativo. Só as respostas do modelo foram preparadas para manter o vídeo curto ([scripts/demo](scripts/demo)).</sub>

<a name="what-it-does"></a>
## O que faz

- **Local.** Chats, configurações e chaves de API ficam no seu disco. O app só se conecta ao servidor de modelo que você escolher (llama.cpp, Ollama, Strata ou qualquer API compatível com OpenAI) e aos serviços que você mesmo ativar, como as notificações. Se você pedir um modelo seu, o aplicativo também baixa um motor do GitHub e um modelo do Hugging Face, e só depois que você clicar no botão que mostra o tamanho deles.
- **Rápido em uma única GPU.** Agentes costumam fazer o servidor de modelos ler a conversa inteira de novo. O Workroom Agent mantém o início do prompt igual de uma requisição para outra: a etapa de planejamento usa o mesmo início, a lista de ferramentas não muda e o histórico guarda cada mensagem como o servidor a leu. O llama.cpp e o Strata reaproveitam o cache, e cada resposta mostra quantos tokens vieram dele.
- **99% vindos do cache, medido no OpenRouter.** Verificado em 16 de dezembro de 2026: dos 617 milhões de tokens de entrada enviados em um dia, 611 milhões vieram do cache e só 6,13 milhões foram lidos de novo. O motivo é o mesmo dos modelos locais: o histórico guarda cada mensagem como o provedor a leu, e o prompt do sistema não muda. Além disso, cada chat envia ao OpenRouter seu próprio `session_id`, que mantém o chat no provedor que guarda o cache dele. Claude, e Qwen servido pela Alibaba, só usam cache quando a requisição pede; o aplicativo pede isso sozinho.
- **99,4% vindos do cache, também na API própria da Anthropic.** Medido com o Claude Fable 5.2 em uma hora de trabalho em 15 de dezembro de 2026: dos 32,6 milhões de tokens de entrada, 32,4 milhões (99,4%) foram lidos do cache, 0,2 milhão (0,6%) eram novos e foram gravados nele para a próxima solicitação, e só 118 tokens (0,0004%) foram lidos sem cache. O aplicativo coloca a marca de cache do Claude no fim de cada solicitação, então a seguinte encontra ali tudo o que veio antes.
- **Aprovações e desfazer.** Edições e comandos podem esperar sua aprovação. Você pode revisar as mudanças trecho por trecho, desfazer um turno inteiro (inclusive o que os comandos dele mudaram) ou desligar um único pedido e manter tudo o que pediu depois dele. As regras por ferramenta dizem o que é permitido, o que é perguntado e o que é negado.
- **Em uma janela ou em um terminal.** `workroom` abre os mesmos chats no seu terminal, também por SSH, e `workroom run` faz uma única tarefa para um script. Um chat começado em um continua no outro.
- **Fechado é fechado.** Você pode fechar arquivos, pastas e projetos inteiros para os modelos de IA. Uma senha ou um token tem um nome, e o modelo vê o nome, nunca o valor ([docs/LOCKS.en.md](docs/LOCKS.en.md)).
- **Nos seus outros computadores também, com a tela.** Um servidor por SSH, um notebook depois de comparar seis dígitos, um celular: o agente executa comandos em um deles ou em um grupo inteiro de uma vez e move arquivos. Abra para ele a tela de um computador, e ele a vê e usa lá o mouse e o teclado, enquanto um aviso com um botão de parar fica naquela tela.
- **Personalizável.** Temas, ícones, extensões com abas e painéis próprios e hooks antes e depois das chamadas de ferramentas. A interface está traduzida para 15 idiomas.
- **Notificações.** Telegram, ntfy, Matrix, Zulip, Slack, Discord, Gotify, Pushover, e-mail, Lark, Feishu, Mattermost ou um webhook. Aprovações e perguntas podem ser respondidas pelo ntfy, Matrix, Zulip, Telegram ou pelo seu próprio servidor. Um novo serviço é um arquivo Python.
- **Automação.** Webhooks iniciam o agente a partir de CI, cron ou qualquer script. Esquemas ligam vários agentes num só fluxo, por exemplo um desenvolvedor e um revisor em outro modelo. Um webhook pode rodar um esquema inteiro que transforma o relatório de erro de um servidor em uma correção revisada, testada, enviada e implantada enquanto você dorme. Os vigias avisam quando uma página, uma pasta ou um servidor muda, e o que você mostrou uma vez no navegador é refeito sem modelo. `--server` roda tudo sem janela.

<a name="see-it-work"></a>
## Veja em ação

### Pronto em meio minuto

Na primeira execução, escolha idioma e aparência, modelo e pasta de trabalho. Para o modelo, o aplicativo sugere um adequado ao seu computador, baixa e inicia com um botão. Ou encontra llama.cpp, Strata, Ollama, LM Studio, vLLM ou Jan já rodando nele. Ou usa um serviço na nuvem (OpenRouter, Claude, OpenAI, DeepSeek, Groq, Mistral e outros) com a sua chave, que é validada antes de ser salva.

![Primeira execução: o idioma, o tamanho, um modelo escolhido para este computador, o servidor encontrado nele e a primeira tarefa](docs/media/setup.webp)

### Seu servidor de modelos, iniciado pelo app

Escolha o motor e um ajuste pronto: um chat com o contexto inteiro, vários chats e subagentes, pouca memória de vídeo ou somente o processador. O app encontra o programa, lista os modelos que já estão no seu computador (os do próprio Strata, os do Ollama, arquivos GGUF do LM Studio, do Hugging Face e das suas pastas, cada um com seu arquivo de visão) e escreve o comando que vai executar. Ele inicia o servidor, espera até que responda e o encerra quando o app fecha.

![Um servidor de modelos: um ajuste pronto, um modelo deste computador, o nome dele no Strata, iniciado](docs/media/servers.webp)

### Seu próprio modelo e a nuvem, a um clique

Salve cada conexão com um nome: o modelo no seu computador, OpenRouter, Claude. Um clique troca o aplicativo para outra. Ou use um modelo de outra conexão em um único chat: o menu diz quanto desse chat ele terá de ler primeiro, e os outros chats ficam com o seu. Cada conexão guarda o próprio modelo, o tamanho do contexto e os parâmetros de geração, e uma chave só vai para o servidor dela.

![Três conexões salvas, trocadas com um clique; depois, um modelo da nuvem para um único chat enquanto os outros continuam iguais](docs/media/connections.webp)

### Um console compartilhado com o agente

Cada chat tem seu próprio shell (PowerShell no Windows, bash no Linux), até um chat novo antes da primeira mensagem. Execute um comando e o agente vai vê-lo junto com sua próxima mensagem. Ele roda os comandos no mesmo shell e você acompanha na hora.

![Você executa um comando e o agente continua no mesmo console](docs/media/console.webp)

### Os mesmos chats no seu terminal

Digite `workroom` na pasta de um projeto, ou `workroom "o que você quer"`. É o mesmo aplicativo sem a janela: os mesmos chats, modelos, ferramentas, permissões e memória. Um chat começado em um terminal está também na janela, e o que você escreve em um aparece na hora no outro. O agente pergunta antes de mudar qualquer coisa, e só um dígito responde: as palavras que você está digitando naquele momento não permitem um comando por acidente.

`/` abre os comandos. Algumas palavras encontram um pelo que ele faz, ou uma configuração: todas estão ali, e a que você muda no terminal muda também na janela.

Por SSH não é diferente. Se a linha cai no meio de uma tarefa, o agente continua, e `workroom continue` leva você de volta a ele. `workroom serve` mostra a janela completa de um servidor no seu navegador, e `workroom run "..."` faz uma tarefa para um script: a resposta vai para stdout, e o código de saída diz como terminou.

![Um pedido digitado depois do comando workroom; o agente lê, edita, pergunta antes de rodar os testes e responde. Depois o mesmo chat na janela e uma mensagem escrita ali que aparece no terminal](docs/media/terminal.webp)

### Pergunte sobre qualquer coisa na tela

Pressione `Ctrl+Alt+S` em qualquer programa. A tela escurece um pouco: clique em uma janela ou contorne uma parte da tela, pergunte, e a resposta aparece em um pequeno cartão ao lado. **Continuar no chat** transforma isso em um chat. A tela só é vista nesse momento, e antes que uma imagem vá a um servidor pela primeira vez, o cartão pergunta.

![Uma mensagem de erro escolhida com um clique na tela escurecida, uma pergunta no cartão ao lado, a resposta ali mesmo e a mesma conversa aberta como chat](docs/media/screen.webp)

### Trabalha também nos seus outros computadores, com a tela

Adicione um servidor por SSH ou o notebook do cômodo ao lado: um comando nele e seis dígitos para comparar. O agente executa comandos lá, em um computador ou em um grupo inteiro de uma vez, e move arquivos nos dois sentidos. Abra para ele a tela de um dispositivo, e ele a vê e usa lá o mouse e o teclado, como sabe fazer neste computador: lê o que um programa diz e aperta o botão que nenhum comando consegue apertar. Funciona também por SSH: naquele computador basta ter o Python. Funciona por completo no Windows e no Linux com X11. Para o Wayland (só ver, com o `grim` instalado) e para o Mac está escrito, mas ainda não foi testado em um computador de verdade.

- **Fechada até você abrir**, em cada dispositivo separadamente: só ver ou também controlar. O cartão que pergunta mostra na imagem onde o mouse vai clicar, até você permitir mais.
- **Quem está lá vem primeiro.** Enquanto o agente olha, há um aviso naquela tela com um botão que para tudo na hora; enquanto alguém usa o mouse ou o teclado, o agente espera.
- **Você vê o que ele vê.** A imagem fica na resposta. Ela vai para o modelo do chat e fica no chat, no seu computador, não no outro.

![Um programa de notas fiscais não abre em um notebook: o agente olha a tela dele, inicia com um comando o banco de dados parado e aperta Retry lá](docs/media/devices.webp)

### O agente desenha o que as palavras não conseguem dizer

Peça opções e o agente as desenha na própria resposta, com as cores do seu tema. Ele pode desenhar um mockup, um diagrama ou um gráfico pequeno, ou mostrar variantes lado a lado. Um botão no desenho coloca sua escolha no campo de mensagem para você enviar. O desenho roda em um ambiente isolado, sem acesso ao aplicativo nem à internet. Você pode ver o código com um clique.

![Duas disposições de uma tabela desenhadas na resposta. Um clique em uma delas coloca a escolha no campo de mensagem](docs/media/visuals.webp)

### Aponte o que deve mudar

Abra o seu site no navegador do agente, clique em **Apontar** e depois no que você quer diferente: um botão, um título, um espaço. Diga o que mudar em cada lugar, em uma página ou em várias, e envie tudo em uma só mensagem. O agente sabe qual é cada elemento e onde o estilo dele está escrito. Abaixo da resposta você vê cada lugar antes e depois, e um botão deixa tudo como estava.

![Dois lugares apontados em uma página, com poucas palavras em cada um; o agente edita o código, e cada lugar aparece antes e depois](docs/media/point.webp)

### Mostre uma vez, e ele repete

Clique em **Gravar** no navegador do agente e faça algo do jeito de sempre: entre, escolha o mês, baixe a fatura. O aplicativo anota tudo em etapas, com palavras simples, deixa de fora os cliques errados e pega a senha em “Segredos” em vez de gravá-la. Daí em diante ele faz sozinho, sem modelo: por um botão, por agendamento ou quando um vigia avisar. Antes de uma etapa que paga, envia ou exclui, e quando o site mudou, ele pergunta.

![Um download gravado uma vez em um site, as etapas em palavras e depois repetido pelo aplicativo, com a fatura no projeto](docs/media/actions.webp)

### Pesquisa que mostra o plano antes

Ative a pesquisa e faça uma pergunta que precise de fontes. Antes de buscar, o agente mostra um plano: como entendeu a pergunta, o que vai apurar e onde vai pesquisar. Você pode começar, escolher outra profundidade ou escrever o que mudar. Depois ele faz várias consultas de uma vez, nos serviços integrados, no seu próprio SearXNG ou em uma API paga, lê as páginas como texto, anota as descobertas com citações que o aplicativo confere na página e responde citando o que leu.

![Uma pergunta, o plano de pesquisa, várias consultas de uma vez, páginas lidas e uma resposta com as fontes](docs/media/research.webp)

### Uma memória que você pode abrir

As notas do agente são uma página que você pode ler e mudar. Cada uma diz de onde veio, quanto tempo vale e quantas vezes ajudou. O que ficou velho vai para “Anteriores”, e duas notas que se contradizem ficam lado a lado para você escolher. Abaixo de uma resposta, uma linha recolhida mostra as notas em que ela realmente se apoiou.

![Uma resposta com uma linha que mostra as duas notas usadas; depois, a página “Memória”: duas notas que se contradizem, uma delas escolhida, e as desatualizadas em “Anteriores”](docs/media/memory.webp)

### Cada subagente em sua própria aba

Delegue partes da tarefa a subagentes. Cada um tem uma conversa em sua própria aba. Você pode acompanhar a leitura e o raciocínio enquanto o agente principal espera ou deixá-lo trabalhar em segundo plano. O agente principal reúne os resultados. Com os slots do llama.cpp ativados, o subagente usa um slot livre ou o cache do chat fica salvo no disco do servidor enquanto isso. Assim o chat não precisa ser lido de novo depois.

Se um subagente ficar bloqueado, primeiro pergunta ao agente principal, que responde com base no chat. Só chegam até você as perguntas que ele não consegue resolver. Um subagente também pode usar um modelo de **Configurações → Outros modelos**, em outro servidor ou provedor, na própria aba.

![Dois revisores: um recebe uma resposta do agente principal e o outro usa o modelo de outro provedor](docs/media/agents.webp)

### Os chats escrevem uns para os outros

Dois projetos dividem um computador, e um chat está prestes a atrapalhar o outro. Diga a ele: “peça ao chat do jogo para não iniciar novas compilações, estou atualizando o driver de vídeo”. Ele escreve ao agente daquele chat e mostra a resposta. O pedido fica nos dois chats até você apertar **Tudo pronto**, mesmo depois de reiniciar o computador. Se mesmo assim você pedir uma compilação ao chat que espera, ele primeiro lembra você do pedido; com o driver pronto, ele continua sozinho. Para o outro chat é o pedido de um agente, nunca a sua permissão, e o aplicativo pergunta a você antes da primeira mensagem.

![Um chat pede a outro que não inicie compilações enquanto o driver de vídeo é atualizado: a resposta, um lembrete e a compilação que começa sozinha depois de “Tudo pronto”](docs/media/chats.webp)

### Esquemas: desenhe sua equipe de agentes

Desenhe blocos de planejamento, programação e revisão, cada um com seu prompt do sistema, ferramentas (todas, somente leitura, selecionadas ou nenhuma), MCP e subagentes. Nas configurações avançadas do bloco, escolha modelo e provedor, raciocínio, temperatura e outros parâmetros, servidores e ferramentas MCP e quantos subagentes ele pode usar. Ligue os blocos e descreva com suas palavras quando o trabalho deve passar por cada conexão, por exemplo «os testes falharam» ou «o layout mudou». O bloco lê a condição e escolhe o caminho. Também há modelos prontos: sempre, se seguro, se inseguro ou quando algo for mencionado. O bloco principal verifica os critérios de conclusão e devolve o trabalho para outra rodada até que sejam atendidos. Ele pode retomar a conversa do bloco ou começá-la de novo. O cartão «Chegada» no esquema define o que conta como concluído, as verificações prévias e as ações seguintes: avisar, criar um commit, enviar alterações ou implantar. Quando uma verificação, como os testes, falha, a saída vai para o bloco escolhido.
([docs/SCHEMES.en.md](docs/SCHEMES.en.md))

![Um esquema com uma condição escrita com suas palavras, um revisor em seu próprio modelo e uma execução concluída depois de uma revisão](docs/media/schemes.webp)

### Cada agente recebe só o que precisa

Em um esquema, cada bloco tem suas próprias ferramentas, servidores MCP, modelo e permissões. Neste exemplo, o agente de pesquisa tem acesso à internet pelo servidor network. Nesse servidor, ele tem acesso apenas à ferramenta `http_request`. Com ela, lê a documentação atualizada do serviço. O agente de programação não tem acesso à internet nem a MCP. Ele só usa as ferramentas de arquivo que recebeu. Quando precisa de alguma informação da web, ele pede ao agente de pesquisa, que procura a informação e responde. Da mesma forma, você pode dar permissão para enviar dados para fora somente ao bloco que verifica se o envio é seguro.

![O agente de pesquisa tem acesso à internet e o de programação não tem. O agente de programação pergunta, e o agente de pesquisa lê a documentação atualizada e responde](docs/media/access.webp)

<sub>Para o vídeo, a página da documentação é servida neste computador. A solicitação passa pelo servidor network que vem com o aplicativo.</sub>

### Webhooks: chame o agente quando precisar

Cada webhook tem seu endereço e token, uma pasta e instruções. Envie uma mensagem e arquivos pelo `curl`, pela CI ou pelo tratamento de erros de um script, e o agente começa a trabalhar. Depois a aplicação pode criar um commit e enviar as alterações, rodar um comando e avisar no celular. Os pedidos de permissão durante a execução chegam aos canais de mão dupla. Num servidor, `main.py --server` roda sem janela. ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md))

![Uma tarefa noturna falha e chama o webhook. O agente corrige o código e pede permissão pelo ntfy antes de editar e enviar as alterações](docs/media/automation.webp)

<sub>O celular foi sobreposto ao vídeo. Ele mostra o que o aplicativo enviou a um servidor ntfy local, e os botões respondem por esse mesmo servidor, como no app do ntfy.</sub>

### Um servidor que se conserta sozinho: um webhook roda um esquema

Um webhook pode iniciar um esquema no lugar de um único agente. Às 3 da manhã, o parser no seu servidor para de funcionar e o tratamento de erros envia o log ao webhook. O esquema assume a tarefa na própria pasta. O agente encarregado da correção encontra a causa no log e corrige o código. O bloco principal revisa a correção, e o parser é executado para testá-la. Se o teste falhar, a tarefa volta para o agente encarregado da correção com a saída do parser. Depois, o esquema envia a correção ao repositório, implanta o parser de novo no servidor e avisa no seu celular o que falhou e o que foi feito. Ninguém precisa ficar acordado. ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md#a-scheme-instead-of-the-agent))

![O parser de um servidor falha e envia seu log. Um esquema corrige o código, revisa a correção, roda o parser, envia e implanta as alterações e avisa no celular](docs/media/oncall.webp)

<sub>O terminal do servidor e o celular foram sobrepostos ao vídeo. Eles mostram a saída real do parser antes e depois da correção e o que o aplicativo enviou a um servidor ntfy local.</sub>

### Ele fica de olho nas coisas por você

Dê ao aplicativo uma página, um feed, uma pasta, um servidor ou um comando e diga quando importa: o preço cai abaixo de um limite, surge algo novo, o servidor fica mudo. Um código simples olha e compara; um modelo só é consultado onde você quiser. Quando acontece, o aplicativo avisa, na janela ou no celular, e o agente pode já ter o próximo passo pronto. Cada vigia mantém um diário. ([docs/WATCHERS.en.md](docs/WATCHERS.en.md))

![Um vigia no preço de uma página, o preço cai abaixo do limite, e o rascunho do agente está pronto](docs/media/watchers.webp)

### Aprenda algo novo

Escreva o que você quer aprender, “matemática para a prova” ou “violão do zero”, e até que dia. Um modelo monta o plano, outro explica e responde às suas perguntas, um terceiro escreve os exercícios e um quarto os resolve sem ver as respostas; o que não passa na conferência nunca chega até você. Quem conduz o curso é o próprio aplicativo: ele calcula de novo tudo o que dá para calcular, lembra o que você confundiu e traz cada coisa de volta antes que seja esquecida.

Já sabe alguma coisa? Até dez exercícios curtos descobrem quanto, e o plano começa de onde você está. Você escolhe a profundidade, breve ou a fundo, para o curso inteiro ou para um só tema. Adicione o seu próprio livro, e as aulas seguem por ele e dizem a página. Tudo isso funciona tanto em um modelo seu quanto em um modelo na nuvem.

Alguns cursos em que isso já foi testado, e o que você faz neles:

- **Um idioma:** “Inglês para uma viagem: o hotel, o café, a estrada”. Você põe em ordem uma conversa na recepção, monta frases com peças e escreve o que diria; as explicações continuam no seu idioma.
- **Uma linguagem de programação:** “Pequenos programas em Python”, “JavaScript para uma página web”. Você diz o que um programa imprime, completa o que falta, põe as linhas em ordem e escreve um programa seu.
- **Defesa cibernética:** “Do zero: como invadem e como se proteger”. Você descobre o que denuncia um e-mail de phishing e escolhe o que é seguro fazer; depois vêm links, senhas, login em duas etapas e os primeiros passos após uma invasão.
- **Uma entrevista de emprego:** “Me preparar para uma entrevista de testador”. Você encontra o passo errado de um caso de teste, escreve um relatório de bug e diferencia os tipos de teste.
- **Escola e hobbies:** química do 8.º ano, as capitais da Europa, boas fotos com o celular, violão do zero.

![Um objetivo digitado, o plano por semanas, uma frase montada com um erro que é explicado, e uma pergunta ao Professor](docs/media/learning.webp)

### O modelo não vê as suas chaves

Feche o `.env` uma vez, e nenhum modelo na nuvem verá o que há nele, seja qual for a ferramenta ou o comando que ele tente; um modelo seu, só se você permitir. Mesmo assim, o agente pode levar para lá uma chave do seu código: um cartão mostra a linha que ele quer acrescentar, o resto do arquivo continua fechado, e nada é escrito sem o seu sim. ([docs/LOCKS.en.md](docs/LOCKS.en.md))

![Uma chave sai do código e vai para um .env fechado: o cartão com a linha a acrescentar e o código que a lê de lá](docs/media/envline.webp)

### Mudou de ideia? Desfaça o turno inteiro

Cada turno guarda cópias dos arquivos que alterou. Veja as mudanças e restaure tudo com dois cliques. Os turnos posteriores também são desfeitos, e o agente recebe a informação de que os arquivos foram restaurados.

![Os arquivos de um turno, as diferenças e o turno desfeito](docs/media/undo.webp)

### Ou feche o olho de um único pedido

Abaixo de cada resposta que mudou arquivos está o seu pedido, com um olho. Feche-o, e as linhas desse pedido saem do código, enquanto tudo o que você pediu depois fica. Abra-o, e elas voltam. Não é preciso modelo nem Git, e o que você mudou por conta própria em um editor não é tocado.

Um pedido antigo também pode ser dito com outras palavras: o agente muda só o que aquele pedido fez, e nada do que veio depois se perde. Quando pedidos posteriores se apoiam nele, porque usam uma função que ele acrescentou, o aplicativo diz quais e por quê, e você escolhe: o agente retira só este, ou eles saem juntos.

![Três pedidos para uma mesma página. O segundo é desligado e só a linha dele sai da página; ele volta e depois é dito com outras palavras](docs/media/layers.webp)

### Todas as alterações à vista

Veja os arquivos alterados durante um turno, linha por linha, em relação ao início do chat ou ao Git. Autorize as edições uma por uma, por trecho ou para toda a sessão. As imagens ficam lado a lado, antes e depois, e um `.csv` é uma tabela com as células alteradas marcadas.

![Alterações da sessão e diferenças de um arquivo](docs/media/changes.png)

### Em que o tempo foi gasto?

A linha do tempo do turno diz primeiro em palavras: o que o turno mais esperou e qual etapa levou mais tempo. Depois lista as etapas do turno, cada uma com sua duração e seu lugar no tempo; as etapas curtas e os subagentes se abrem com um clique. A visualização detalhada, escolhida nas configurações, traz mais números: uma faixa para o agente e para cada subagente, zoom até uma única etapa e o cache do servidor de cada um deles.

![Linha do tempo do turno: a maior espera em palavras, a divisão do tempo e as etapas do turno, cada uma no seu lugar no tempo](docs/media/timeline.png)

### Aparência do seu jeito

Troque de tema com um clique e veja o chat mudar atrás das configurações. Adicione sua própria animação em SVG, GIF ou WebP para quando o modelo raciocina ou uma ferramenta é executada.

![Vários temas em sequência e uma animação de raciocínio personalizada](docs/media/customize.webp)

### No seu idioma

English, العربية, বাংলা, Deutsch, Español, Français, हिन्दी, 한국어, Polski, Português, Русский, Українська, اردو, Tiếng Việt e 中文.

![A interface em todos os quinze idiomas, um após o outro](docs/media/languages.webp)

### Sem caracteres chineses perdidos nas respostas

Um modelo pequeno escreve em português, inglês ou alemão e de repente insere uma palavra chinesa, uma em cirílico ou uma vírgula larga. Ative **Configurações → Geração → Remover letras estrangeiras perdidas das respostas** e escolha “Remover”: a resposta é cortada logo antes dessa palavra e o modelo continua dali, então a palavra não chega nem ao chat nem ao histórico dele. As escritas que você usa ficam, assim como citações, traduções e código. Um comando ou nome de arquivo com uma letra que só se parece com a certa (`соnfig.py` com um “о” cirílico) é retido uma vez.

![Uma resposta em inglês contém uma palavra chinesa; depois de um interruptor nas configurações, a mesma resposta chega sem ela](docs/media/letters.webp)

<a name="download"></a>
## Baixar

Uma linha no terminal pega na **[página de versões](https://github.com/NjProVk/workroom-agent/releases/latest)** o arquivo para o seu sistema, confere e instala na sua conta. Digitada de novo mais tarde, ela traz a versão mais nova.

Windows, no PowerShell:

```powershell
irm https://github.com/NjProVk/workroom-agent/releases/latest/download/install.ps1 | iex
```

macOS e Linux:

```sh
curl -fsSL https://github.com/NjProVk/workroom-agent/releases/latest/download/install.sh | sh
```

Com Python 3.11 ou mais recente, pelo [uv](https://docs.astral.sh/uv/) ou pipx. Depois disso, `workroom-agent` abre a janela e `workroom` os mesmos chats no terminal:

```sh
uv tool install workroom
```

Em um contêiner. Do seu computador, o agente tem só a pasta que você der a ele ([mais detalhes](docs/GUIDE.pt.md#in-a-container)):

```sh
docker run -it --rm -v "${PWD}:/work" -v workroom:/data ghcr.io/njprovk/workroom-agent
```

Ou pegue um arquivo pronto. Ele inclui Python e tudo de que o aplicativo precisa:

| Sistema | Arquivo | Como usar |
|---|---|---|
| Windows 10/11 | `WorkroomAgent-<version>-windows-x64-setup.exe` | Instale na sua conta sem privilégios de administrador. O app aparece no menu Iniciar, o comando `workroom` nos seus terminais, e as atualizações entram sobre a instalação existente. |
| Windows, sem instalação | `WorkroomAgent-<version>-windows-x64-portable.zip` | Extraia onde quiser e execute `Workroom Agent.exe`. |
| macOS 13+ (Apple silicon / Intel) | `WorkroomAgent-<version>-macos-arm64.dmg` / `-macos-x64.dmg` | Arraste *Workroom Agent* para Aplicativos. |
| Debian 12+, Ubuntu 22.04+ | `WorkroomAgent-<version>-linux-x64.deb` | `sudo apt install ./WorkroomAgent-<version>-linux-x64.deb`. Adiciona o aplicativo ao menu e `workroom` ao seu terminal. |
| Linux x64 | `WorkroomAgent-<version>-linux-x64.AppImage` | Dê permissão de execução com `chmod +x` e rode o arquivo. |
| Linux x64, em pasta | `WorkroomAgent-<version>-linux-x64.tar.xz` | Extraia e execute `./workroom-agent`. `./install-desktop-entry.sh` adiciona o aplicativo ao menu e `workroom` ao seu terminal. |
| Qualquer sistema, versão leve | `WorkroomAgent-<version>-source.zip` | Cerca de 7 MB. Precisa de Python 3.11+. Descompacte e, na pasta `app/` do arquivo, rode `setup` e depois `start`. |

O arquivo `SHA256SUMS.txt` ao lado dos pacotes lista as somas de verificação dos arquivos. Os pacotes ainda não estão assinados. O Windows pode mostrar *O Windows protegeu o computador* (**Mais informações → Executar assim mesmo**). No macOS, na primeira vez clique com o botão direito no aplicativo e escolha **Abrir**.

Cada arquivo também traz a procedência de build do GitHub: `gh attestation verify <FILE> --repo NjProVk/workroom-agent` confirma que ele foi gerado a partir deste repositório pelo seu workflow de lançamento.

O comando `workroom` para o seu terminal vem com estas linhas, com o instalador do Windows e com o `.deb`; com qualquer outro arquivo, clique em **Configurações → Sobre → Adicionar ao terminal**.

**Você também precisa** do Google Chrome ou Microsoft Edge. O aplicativo abre em uma janela de um deles e usa uma janela integrada se os dois estiverem ausentes. Também precisa de um modelo: `llama-server` do [llama.cpp](https://github.com/ggml-org/llama.cpp), Ollama, LM Studio ou qualquer API compatível com OpenAI.

**Na primeira execução**, a configuração pede idioma e aparência, encontra um servidor de modelos no seu computador ou conecta a um serviço na nuvem com sua chave e pede a pasta de trabalho. Você pode reabrir essa etapa em **Configurações → Conexão**. O aplicativo verifica uma vez por dia se há uma versão nova no GitHub Releases. Para desativar a verificação, abra **Configurações → Sobre**. O instalador do Windows atualiza a instalação existente e conserva seus chats e configurações. **Configurações → Perfis** exporta as configurações para um arquivo sem chaves para levar a outro computador.

<details>
<summary><b>A partir do código-fonte</b></summary>

O motor faz parte deste repositório (`agent_sim/`). Só um clone tem tudo.

No Windows:

```powershell
git clone https://github.com/NjProVk/workroom-agent.git
cd workroom-agent
.\setup.bat      # cria .venv e instala as dependências do aplicativo e do motor
.\start.bat      # abre Workroom Agent
```

No macOS ou Linux:

```sh
git clone https://github.com/NjProVk/workroom-agent.git
cd workroom-agent
./setup.sh       # cria .venv com Python 3.11+ (no Mac, execute antes brew install python@3.12)
./start.sh       # abre Workroom Agent
```

No Mac, **Configurações → Sobre → Criar atalho** coloca *Workroom Agent.app* na pasta Aplicativos. Launchpad e Spotlight encontram o app lá. Nos atalhos, ⌘ tem a mesma função que Ctrl. No Windows, o mesmo botão adiciona o aplicativo ao menu Iniciar.

```powershell
.\start-console.bat    # com uma janela de console para ver a saída do aplicativo
.\.venv\Scripts\python.exe main.py --project "D:\work\my-project" --data-dir "D:\agent-data"
.\.venv\Scripts\python.exe main.py --qt-window   # janela Qt integrada no lugar do Chrome/Edge
```

Os arquivos de distribuição são gerados em cada sistema com `python packaging/build_bundle.py full`, ou `source` para o pacote leve. `.github/workflows/release.yml` gera todos os pacotes a partir de uma tag de versão.

</details>

<details>
<summary><b>Em um terminal, sem a janela</b></summary>

`setup` adiciona o comando `workroom` aos seus terminais. Na primeira vez ele pergunta com qual modelo trabalhar; depois disso, trabalha na pasta em que você o digita:

```sh
workroom                            # um chat novo nesta pasta
workroom "conserte o teste que falha"# ... com a primeira mensagem
workroom continue                   # o último chat desta pasta
workroom chats                      # todos; o que espera pode ser respondido na própria lista
workroom run "..." --allow "npm *"  # uma tarefa para um script, com código de saída
workroom check                      # o que há de errado com o modelo, a chave, a pasta ou a rede
workroom serve                      # a janela completa no seu navegador, de um servidor por SSH
workroom help
```

Para um servidor ou uma máquina pequena, instale só o terminal: `./setup.sh --console` (`setup.bat --console`) ocupa cerca de 750 MB em vez de 1,6 GB, sem a janela e sem as bibliotecas de um desktop.

O motor também tem um console simples próprio, que não precisa do Qt e funciona onde não há pacotes do Qt: `start-cli.bat` (`./start-cli.sh`), `workroom-cli.cmd` nos pacotes para Windows e `--cli` depois do iniciador nos de macOS e Linux. Ele tem configurações próprias em `~/.agent_sim/config.ini`. Tudo isso está no [guia](docs/GUIDE.pt.md#os-mesmos-chats-em-um-terminal).

</details>

<a name="all-features"></a>
## Todos os recursos

<details>
<summary><b>Chats e espaços de trabalho</b></summary>

- Espaços de trabalho com nome, uma ou mais pastas e seus chats, exibidos em árvore.
- Vários chats ao mesmo tempo, cada um com processo do motor, permissões, memória e conexões MCP próprios. A lista diz o que acontece em cada um: o agente trabalha, três subagentes estão ocupados, o chat espera a sua resposta.
- O próprio modelo dá nome a um chat novo, na primeira linha da primeira resposta; um nome dado por você nunca é tocado.
- Dois chats lado a lado, um índice para chats longos, favoritos, suas próprias notas e busca com filtros em todos os chats.
- Edite, exclua ou reenvie uma mensagem. Abra uma ramificação a partir de qualquer mensagem. Gere uma resposta novamente e preserve as anteriores como variantes.
- «Perguntar sobre isto»: selecione um trecho da resposta para citá-lo em sua próxima mensagem.
- Elementos visuais nas respostas, com mockups, diagramas e gráficos pequenos nas cores do seu tema e botões que inserem uma resposta no campo de mensagem.
- Mídia nas respostas: uma imagem, um GIF, um vídeo ou um áudio que o agente cita por caminho ou link aparece na conversa e abre maior com um clique. Os GIFs podem ficar parados até serem abertos; um arquivo da web só é baixado quando você permite.
- Os arquivos do projeto em uma aba acima do chat: as pastas à esquerda, o arquivo aberto ao lado e busca por parte do nome. Imagens, sons, vídeos, tabelas (`.csv`) e arrays do NumPy aparecem como são, e uma imagem alterada fica ao lado da anterior.
- O código em uma mensagem fica em um bloco próprio com linhas numeradas: digite três crases e um espaço, ou cole código. Uma lista iniciada continua sozinha.
- Os chats que esperam por você ficam acima da lista, cada um com o que quer; `F8` leva ao próximo.
- Uma mensagem espera enquanto o servidor de modelos está desligado ou carregando e sai sozinha assim que ele responde; dá para iniciar o servidor direto do chat.
- Caminhos de arquivos em respostas são links. Eles abrem o arquivo na linha certa ou mostram suas alterações.
- Arraste ou cole imagens e arquivos.
- Perguntas sobre qualquer coisa na tela: `Ctrl+Alt+S` em qualquer programa, depois uma janela ou uma parte da tela, e um pequeno cartão responde ao lado. “Continuar no chat” faz disso um chat.
- Importe sessões do console do motor e exporte chats em Markdown ou HTML.
- Chats excluídos ficam na lixeira. O banco de dados é copiado diariamente.

</details>

<details>
<summary><b>O agente em ação</b></summary>

- Modos de permissão (perguntar antes de alterar, aceitar edições, apenas planejar ou acesso total) e regras para permitir, perguntar ou negar.
- Menos perguntas: um tipo de comando (`npm run build *`) é permitido até o fim do chat, ou de vez neste projeto, no próprio cartão, e retirado com um clique.
- Uma breve explicação do agente sobre a finalidade de cada comando, exibida acima do comando no chat, na lista de comandos em segundo plano e no cartão de permissão.
- Uma etapa de planejamento antes de cada turno que pode ler o projeto. Você pode ativá-la ou desativá-la a cada mensagem.
- Lista de tarefas do agente atualizada em tempo real acima do campo de mensagem.
- `/goal <condition>` mantém o chat trabalhando turno após turno até uma verificação confirmar que a condição foi atendida.
- Subagentes em segundo plano ou um por vez, cada um com sua aba e conversa. Você pode escrever a um subagente enquanto ele trabalha: há um campo abaixo da conversa dele, e ele lê a mensagem quando o passo atual termina.
- Mensagens enviadas enquanto o agente trabalha esperam o passo atual terminar. **Enviar agora** envia de imediato.
- «Parar raciocínio» para um modelo que está demorando muito para raciocinar. Depois ele age com base no que já descobriu.
- Habilidades: `/skill-name task` executa uma habilidade instalada com sua mensagem e `/skills` mostra a lista.
- Seus próprios comandos de barra (Configurações → Comandos): um nome e um texto com espaços para o que você digita depois. Um comando envia o texto, coloca-o no campo de mensagem, abre um novo chat com ele ou o entrega a um subagente.
- Servidores MCP com acesso à internet (páginas da web em texto sem elementos desnecessários, APIs e DNS) e um navegador que o agente controla. Você pode acompanhar a atividade do navegador e assumir o controle.
- Hooks executam seus scripts antes ou depois das chamadas de ferramentas para verificar ou recusar chamadas, alterar argumentos ou rodar um linter.
- Desfazer um turno restaura os arquivos gravados pelo agente e os alterados por seus comandos. Um repositório Git oculto de cada chat guarda as cópias. O `.git` do seu projeto fica intacto.
- Pedidos que se desligam um a um: um olho abaixo da resposta tira dos arquivos as linhas de um pedido e as traz de volta, seja o que for que veio depois. Um pedido antigo pode ser reformulado, e o agente muda só as linhas dele.
- Memória: as notas do agente, comuns a todos os chats e próprias de cada projeto; cada uma diz de onde veio, quanto tempo vale e quantas vezes ajudou. Uma linha abaixo da resposta mostra as que ele usou; as instruções do projeto ficam em `AGENTS.md`.
- Mostrar uma vez: grave o que você faz em um site no painel do navegador, e o aplicativo refaz sozinho, sem modelo, por um botão, por agendamento ou para um vigia. Senhas não são gravadas, e antes de pagar, enviar ou excluir ele pergunta.
- Vigias: o aplicativo fica de olho em uma página, um feed, um valor, uma pasta, um servidor ou um comando e, quando acontece o que você pediu, avisa você ou dá uma tarefa ao agente ([docs/WATCHERS.en.md](docs/WATCHERS.en.md)).
- Os chats escrevem uns para os outros: o agente de um pede a outro que espere, pergunta algo ou repassa o que encontrou. Antes da primeira mensagem a pergunta vai para você, e um pedido para esperar sobrevive a uma reinicialização do computador.
- Aprender: um curso para qualquer objetivo. Os modelos que você escolher montam um plano, explicam e escrevem os exercícios; o aplicativo descobre o que você já sabe, confere cada exercício antes que ele chegue até você, mantém o ritmo e traz de volta o que vai sendo esquecido. Cada tema pode ser visto de forma breve ou a fundo.
- Ajuda de um modelo mais forte: quando os registros do próprio aplicativo mostram que o modelo do chat travou, um cartão oferece perguntar a outro, com o preço aproximado e o texto exato que sairia.
- Seus outros computadores, servidores e celulares (Configurações → Dispositivos): o agente executa comandos e move arquivos neles, vê uma tela que você abriu para ele e usa lá o mouse e o teclado, e cada chamada pergunta, com os dispositivos exatos no cartão.
- Pesquisa: o agente faz várias consultas ao mesmo tempo, lê as páginas, anota citações que o aplicativo confere e indica as fontes consultadas. Há perfis para questões técnicas, científicas, notícias e outros assuntos, busca integrada (DuckDuckGo, Wikipedia, arXiv, OpenAlex, GitHub, Stack Overflow) e serviços próprios, como sua instância do SearXNG ou uma API paga. Antes da primeira busca, o agente mostra um plano com o que entendeu e o que vai apurar, e aguarda a sua resposta.
- Escritas estrangeiras são tiradas das respostas enquanto elas chegam: uma palavra chinesa ou cirílica que um modelo local põe em outro idioma. Uma chamada cujo nome de arquivo ou comando tem letras de outro alfabeto com a mesma aparência é retida uma vez.
- Uma fila de tarefas que o agente faz uma depois da outra, com um resumo, e um quadro dos chats pelo que estão fazendo.
- A verificação do próprio projeto (linter, testes, build) ao fim de um turno; o que falha volta ao agente.
- Uma linha abaixo da resposta: o que foi verificado depois da última edição, o que falhou e o que não foi feito, segundo o que o próprio aplicativo registrou e sem consultar nenhum modelo.
- Uma biblioteca do projeto: PDF, Word, Markdown e páginas web que o agente pesquisa e cita.
- Sites que precisam de JavaScript são lidos por um Chrome oculto, e cada requisição da página é verificada como as do próprio agente.
- Uma página para o celular na sua rede.
- Tarefas agendadas e notificações na área de trabalho.
- O computador não dorme enquanto um agente trabalha e pode suspender ou desligar sozinho quando tudo termina.

</details>

<details>
<summary><b>O que continua sendo seu</b></summary>

- Cadeados: arquivos, pastas, padrões e projetos inteiros fechados para os modelos de IA. O conteúdo é cortado de cada solicitação logo antes de ela sair; aos seus próprios modelos você pode permitir a leitura ([docs/LOCKS.en.md](docs/LOCKS.en.md)).
- Segredos com nome: uma senha ou um token é anotado uma vez, e o modelo vê `[[SECRET:name]]` no lugar. O valor só entra quando uma ferramenta é executada, depois de uma pergunta que diz qual é o segredo e para onde ele vai.
- O agente pode acrescentar uma linha a um `.env` fechado sem ver o arquivo.
- Chaves e senhas encontradas durante o trabalho, com nome ou sem, ficam escondidas dos modelos fora do seu computador.
- Um commit ou push que levaria uma chave pergunta antes, com os arquivos e as linhas no cartão.
- Uma ferramenta MCP que o servidor dela mudou desde que você a viu fica retida até você ver o que mudou.
- A regra dos dois: um chat que leu conteúdo de fora e tocou em dados privados pergunta antes de enviar qualquer coisa para fora.
- Programas de segurança: limites para testes de segurança autorizados, com alvos, ritmo e um diário de cada solicitação ([docs/SECURITY_PROGRAMS.en.md](docs/SECURITY_PROGRAMS.en.md)).
- OpenRouter: um escudo ao lado de cada empresa diz o que ela faz com as suas solicitações, e uma chave deixa só as que não guardam nada.

</details>

<details>
<summary><b>Notificações, webhooks e esquemas</b></summary>

- Canais de notificação: Telegram, ntfy, Gotify, Pushover, Slack, Discord, e-mail (SMTP), Lark, Feishu, Mattermost, Matrix, Zulip e um webhook JSON genérico com modelo próprio para o corpo. Cada canal pode receber os eventos selecionados: turno concluído ou com erro, pedido de permissão, pergunta, mensagem do agente, tarefa de webhook ou esquema.
- Canais de mão dupla respondem ao agente: ntfy (botões), Matrix (palavras ou 👍 / 👎), Zulip (palavras), Telegram (botões e respostas) e seu servidor (pelo webhook genérico). Os canais de mão única só recebem. Vale a primeira resposta, venha de onde vier.
- Seu próprio canal é um arquivo Python na pasta de canais. O formulário em Configurações é criado a partir dos campos do arquivo ([docs/CHANNELS.en.md](docs/CHANNELS.en.md)). «Copiar o guia para uma IA» gera as instruções para a IA escrever o arquivo.
- Webhooks com token, pasta, instruções e modo de permissão próprios. Depois da execução, é possível criar um commit Git ou enviar as alterações, rodar um comando e enviar uma notificação. Há um endereço de status e `--server` para máquinas sem tela ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md)).
- Esquemas ligam blocos com prompts, ferramentas, MCP e subagentes próprios por meio de condições. Um bloco principal verifica o resultado e devolve o trabalho para correções. Você pode definir um limite de etapas e ações após a conclusão ([docs/SCHEMES.en.md](docs/SCHEMES.en.md)).

</details>

<details>
<summary><b>Modelos locais</b></summary>

- Seu próprio modelo com um clique: o aplicativo escolhe uma versão do motor e um modelo para a placa de vídeo e a memória deste computador, baixa os dois (uma queda ou uma pausa não faz perder nada), verifica o SHA-256, inicia o modelo e pede a ele uma resposta e uma chamada de ferramenta. O motor, a versão, o modelo, as pastas e um espelho do Hugging Face podem ser alterados.
- Conexões salvas: um modelo no seu computador e outro na nuvem, lado a lado, a um clique um do outro, e cada chat mantém a sua.
- Servidores de modelos que o app inicia (Configurações → Servidores de modelos): llama.cpp, Strata, Ollama, LM Studio, KoboldCpp, vLLM ou um comando próprio, com ajustes prontos. O programa e os modelos são encontrados neste computador, o arquivo de visão de um modelo vem junto e o servidor é acompanhado até responder.
- A solicitação de planejamento repete a de trabalho, de modo que as duas compartilham o cache do servidor.
- O histórico guarda cada mensagem como o servidor a leu, com seu plano e suas notas de trabalho, então a próxima requisição começa com a anterior. Servidores que guardam o cache só onde uma requisição terminou (Strata, llama.cpp com modelos híbridos) leem só o que é novo.
- O modo de permissão e a lista de ferramentas que pedem permissão acompanham a mensagem. Ferramentas adiadas são chamadas por uma ferramenta fixa, então a lista de ferramentas se mantém.
- Slots do llama.cpp: cada chat mantém o seu, e os subagentes usam os livres. Com `--slot-save-path`, o cache do chat fica no disco do servidor enquanto outra coisa usa seu slot e depois é carregado de volta.
- O medidor de contexto usa a contagem do servidor. O contexto pode ser compactado automaticamente. Se o modelo parar de responder, o aplicativo deixa de esperar. Quando a rede interrompe um turno, ele é tentado de novo e, se necessário, retomado num modelo de reserva.
- Uma compactação que você conduz: sua orientação fixa sobre o que um resumo mantém, mensagens fixadas que ficam palavra por palavra e as mensagens substituídas salvas por inteiro na pasta do chat para o agente consultar. O próprio resumo é escrito na requisição em cache do chat.
- Estatísticas de todos os chats: tokens, tempo e uso do cache por dia e modelo, além dos turnos mais longos.

</details>

<details>
<summary><b>Interface</b></summary>

- 15 idiomas, com a janela inteira espelhada para árabe e urdu; temas claros, escuros e próprios. Cole o JSON gerado por uma IA com base no guia de formato integrado.
- Acessibilidade: a escala da interface e o tamanho do texto, fontes mais fáceis de ler, alto contraste, cores para daltonismo, uma disposição para canhotos, teclas para uma só mão e leitores de tela ([docs/ACCESSIBILITY.en.md](docs/ACCESSIBILITY.en.md)).
- Ícones, logotipo e animações próprios (SVG, GIF, WebP ou PNG enquanto o modelo raciocina ou uma ferramenta roda).
- Extensões: pequenos blocos isolados com uma aba, um painel ou uma linha abaixo do campo de mensagem ([docs/EXTENSIONS.en.md](docs/EXTENSIONS.en.md)).
- Entrada por voz pelo seu próprio servidor de reconhecimento de fala (whisper.cpp ou compatível com OpenAI).
- Respostas lidas em voz alta com as vozes do sistema ou com um servidor de fala seu; código, links e tabelas são pulados.
- Atalhos de teclado para todas as ações, uma paleta de comandos e um ícone na bandeja.
- Teclas suas: qualquer comando da paleta, uma configuração, um chat, uma pasta, um link, um esquema, uma tarefa agendada ou um texto seu. Uma tecla ocupada diz o que a ocupa e oferece teclas livres por perto.

Qualquer recurso que altere o comportamento do agente pode ser desligado em Configurações.

</details>

<a name="faq"></a>
## FAQ

**Quais modelos funcionam?** Qualquer um com uma API compatível com OpenAI. O aplicativo é ajustado para o `llama-server` do llama.cpp e seu cache de prompts, slots e contagem de tokens. Ollama, OpenRouter e outros servidores compatíveis também funcionam. Modelos bons em chamar ferramentas funcionam melhor porque o agente usa essas ferramentas para editar arquivos e executar comandos.

**Para onde vai meu código?** Só para o servidor de modelos configurado por você. Se o llama.cpp for local, os dados ficam no seu computador.

**Por que o motor é separado?** O motor (`agent_sim/` neste repositório) também roda por conta própria como agente de console (`--cli`). O aplicativo de desktop roda um processo do motor por chat e preserva a configuração do motor.

**Onde estão meus dados?** Na pasta de dados do aplicativo, que você abre em **Configurações → Sobre**. Lá ficam os chats em SQLite, as configurações, o caderno e os anexos. A chave de API é protegida pelo Windows DPAPI ou pelo chaveiro do sistema no Linux. `scripts/recover_chats.py` encontra, em uma cópia da pasta, chats excluídos do banco.

**E o macOS?** Sim, a partir da versão 13, com Apple silicon e com Intel: o aplicativo vai para Aplicativos como qualquer outro, e uma cópia do código-fonte roda com `./setup.sh` e `./start.sh`. Antes de sair, cada versão é instalada e aberta nos dois tipos de Mac, nas máquinas do GitHub. Ninguém trabalhou nela por muito tempo lá ainda, então relatos de uso são bem-vindos.

**Posso responder ao agente pelo celular?** Sim. Configure Telegram, ntfy, Matrix ou Zulip em «Configurações → Notificações» para receber os pedidos de permissão e as perguntas do agente e responder de lá. Um celular da sua rede também pode abrir uma página própria (Configurações → Celular): os chats, as aprovações, uma mensagem ao agente e os arquivos alterados; ele entra com um código mostrado no computador.

**Já foi testado com modelos reais?** Sim, duas vezes em dezembro de 2026, no Windows, com 23 cenários de cada vez: de um chat simples a tarefas de código com permissões, subagentes, servidores MCP, esquemas e pesquisa. Primeiro com um Qwen4 35B-A3B local (Q6, servido pelo Strata em uma GPU): nada travou, mas o teste encontrou 13 bugs. Depois com o DeepSeek V4.1 Flash na nuvem, pelo OpenRouter, e também com um webhook e o navegador embutido: mais quatro. Todos foram corrigidos, e em seguida o segundo conjunto inteiro passou no código corrigido; os resultados foram conferidos no disco, não pelo que o modelo dizia. Essa última rodada custou US$ 0,09. Ainda não testados com um modelo: Linux (lá rodam os testes automáticos), macOS, canais de notificação, a página para celular e a voz. O autor usa o Workroom Agent todos os dias, com modelos locais e na nuvem.

## Limitações conhecidas

- Para salvar o cache do chat no disco, inicie llama.cpp com `--slot-save-path`. Os arquivos podem ocupar centenas de MB ou alguns GB em conversas longas.
- As visualizações de arquivos e diferenças são somente leitura. O agente faz as edições.
- Um esquema executa um bloco por vez. Ainda não há caminhos paralelos.
- No Mac, cada versão é instalada e aberta automaticamente, mas ninguém trabalhou nela por muito tempo lá ainda.

## Desenvolvimento

```powershell
.\.venv\Scripts\python.exe -m pip install pytest playwright psutil numpy
.\.venv\Scripts\python.exe -m playwright install chromium   # só se o Chrome não estiver instalado
.\.venv\Scripts\python.exe -m pytest -q tests
```

Os testes usam o motor real (`agent_sim/`) e um servidor local compatível com OpenAI com respostas predefinidas. Não chamam um modelo real. `scripts/demo/record.py` grava os GIFs acima da mesma forma e precisa de ffmpeg. Testes do motor: `.\.venv\Scripts\python.exe -m pytest -q agent_sim/tests/regression --noconftest`. Uma execução com um modelo real está descrita no [FAQ](#faq).

`scripts/check_private.py` verifica cada commit antes de aceitá-lo. `setup` ativa o hook. Manualmente, use `git config core.hooksPath .githooks`. A verificação bloqueia habilidades, ferramentas MCP, `config.ini`, chats e chaves da pasta do motor, além de arquivos que mencionem sua pasta pessoal.

```text
workroom-agent/
├── main.py                 # ponto de entrada: janela ou --cli para o console (sim_gui/launch.py)
├── agent_sim/              # motor: agente, ferramentas, MCP, habilidades, subagentes e console
├── sim_gui/
│   ├── app.py              # inicialização e janela Qt de reserva
│   ├── web_host.py         # janela do Chrome/Edge, WebSocket local e páginas
│   ├── bridge.py           # solicitações da página, chats e transmissão
│   ├── channel_hub.py      # canais de notificação: cartões e respostas
│   ├── webhooks.py         # servidor de webhooks e suas execuções
│   ├── schemes.py          # esquemas: blocos, conexões e bloco principal
│   ├── terminal_host.py    # consoles dos chats
│   ├── engine/             # processo do motor: worker, fila de modelo, slots, hooks, revisão…
│   ├── services/           # configurações, armazenamento, busca, habilidades, estatísticas, voz, console, canais…
│   ├── frontend/           # HTML, CSS e JavaScript da interface, traduções
│   └── builtin_extensions/ # linha do tempo do turno
├── scripts/                # traduções, recuperação de chats, gravação de demonstrações e verificação de arquivos privados
├── docs/                   # guia, formatos de extensões e temas, arquitetura e mídia
├── packaging/              # pacotes para Windows, macOS e Linux
└── tests/
```

HTML, CSS e JavaScript desenham a interface. Python gerencia os processos, as permissões, os arquivos, as configurações, as chaves e o armazenamento. Node.js e um build do frontend são dispensáveis.

## Traduções

Os textos da interface ficam em [sim_gui/frontend/locales](sim_gui/frontend/locales), com `en.json` como fonte. Para adicionar um idioma, copie `en.json`, use o código do idioma como nome (`pt-BR.json`), traduza os valores e defina `languageName`. [scripts/locales.py](scripts/locales.py) verifica se todos os idiomas estão completos:

```powershell
python scripts/locales.py check            # verifica todos os textos e os mesmos {placeholders} em cada idioma
python scripts/locales.py missing todo     # textos ausentes em inglês, um arquivo por idioma
python scripts/locales.py merge todo       # reintegra os arquivos traduzidos
```

O guia detalhado de cada parte do aplicativo está em [docs/GUIDE.pt.md](docs/GUIDE.pt.md).

## Licença

[Licença Apache 2.0](LICENSE). Use, modifique e compartilhe, inclusive em trabalhos comerciais; mantenha os avisos de copyright e de licença.
