# Bardo — Roadmap

> Atualizado em 21/12/2026 · versão **1.0** · cada entrega tem seu commit no git (`git log`).

## Como ler

- ✅ feito · 🟡 parcial / com ressalva · ⬜ a fazer
- **Prioridade:** 🔴 alta · 🟡 média · 🟢 baixa — **Esforço:** P (horas) · M (1–3 dias) · G (semana+)

---

## Entregue

### Vitórias rápidas
- ✅ Modelo mantido carregado (`keep_alive`, padrão 30 min) — some a espera de ~4 s após ficar parado.
- ✅ Janela de contexto explícita (padrão 8192; medido no `qwen3.5:4b`: +0,1 GB e ~7% mais lento que 4096).
- ✅ Banco fora de `D:\BARDODNB` em máquinas novas (`%APPDATA%\Bardo`; o banco existente continua sendo usado).
- ✅ Card "Modelo ativo" mostra quanto do modelo está na GPU.
- ✅ README atualizado.

### Fase 0 — Fundações
- ✅ Git + hook de pre-commit (ruff, mypy, pytest).
- ✅ Migrações de banco com backup automático (`memory/migrations.py`, `PRAGMA user_version`).
- ✅ Contexto por tokens com resumo automático das mensagens antigas (calibrado pelo `prompt_eval_count`).
- ✅ Salvamento incremental de conversas e carregamento sob demanda.
- ✅ Ruff/mypy limpos, cobertura medida; `pyproject.toml` como pacote com extras (`gpu`, `documents`, `voice`, `dev`).
- ✅ `chat_page.py` dividido em componentes (composer, histórico, estatísticas, boas-vindas).

### v0.4 — Consciência do sistema
- ✅ Histórico de atividades persistente.
- ✅ Card de GPU (uso, VRAM, temperatura) e gráficos dos últimos minutos.
- ✅ "Analisar meu PC" e ferramenta `list_processes` (somente leitura).
- ✅ Alertas de disco e RAM (com notificação).

### v0.5 — Conhecimento local
- ✅ Embeddings locais na CPU (`nomic-embed-text`) e memória buscada por significado.
- ✅ Base de documentos (Markdown, texto, código, PDF, Word) com indexação incremental e citação da fonte.
- ✅ OCR de PDFs escaneados (Tesseract, opcional): só nas páginas sem texto, ~2 s por página, com cache por página (retoma de onde parou). Limite por arquivo: 100 MB.
- ✅ Busca em conversas antigas.
- ✅ Busca na web (DuckDuckGo) — **desligada por padrão**.

### v0.6 — Personalidade e interação
- ✅ Estilos de personalidade + instruções extras.
- ✅ Janela rápida **Ctrl+Alt+B** (o Ctrl+Espaço do plano original foi trocado: é o autocompletar do VS Code), bandeja e notificações.
- ✅ Imagens no chat (botão, arrastar, Ctrl+V) para modelos com visão.
- ✅ Voz: ditado (Whisper) e respostas faladas (Piper), offline.
- ✅ Mascote: acena, pula ao clique, coração ao salvar memória, lupa ao pesquisar, óculos ao programar, cochila.

### v0.7 — Distribuição
- ✅ Executável PyInstaller (`python packaging/build.py`, com autoteste).
- 🟡 Sem voz no `.exe` (deixaria o pacote centenas de MB maior); os controles de voz se escondem sozinhos.
- ✅ Assistente de primeira execução (checa o Ollama e baixa os modelos com progresso).
- ⬜ Instalador (Inno Setup) e checagem de atualização.
- ✅ Iniciar com o Windows.

---

## Próximos passos

### ✅ Qualidade das respostas
- ✅ **Embedding multilíngue `bge-m3`** — em 10 perguntas em português sem palavras em comum com a resposta: acerto no 1º lugar 9/10 (antes 4/10), MRR 0,95 (antes 0,55). Cortes de similaridade calibrados por modelo.
- ✅ **Fontes clicáveis** embaixo das respostas (arquivos da base e links da web).
- ✅ **Bardo sugere memórias** ("quer que eu lembre disso?") ao detectar preferências e fatos pessoais.
- ✅ **Aviso de GPU disputada** (AnythingLLM, LM Studio…, ou outros programas ocupando VRAM).

### ✅ Chat mais prático
- ✅ Copiar código e resposta · regenerar · editar e reenviar.
- ✅ Busca no histórico (títulos e conteúdo) · renomear, fixar, exportar em Markdown/PDF.
- ✅ Atalhos de teclado (F1 mostra a lista).

### ✅ Novas ferramentas
- ✅ `read_file` (resumir arquivos) · `capture_screen` (com confirmação) · `read_clipboard` (com confirmação).
- ✅ Lembretes e timers locais com notificação · `save_note` grava anotações na base (com confirmação).

### ✅ Robustez e conforto
- ✅ Backup/restauração com um botão · ✅ visualizador de logs.
- ✅ **Backup automático semanal** em `Documentos\Bardo Backups` (guarda os 4 últimos; pausa quando o banco é criptografado).
- ✅ Repositório no GitHub ([bardo_companion](https://github.com/miguelGoncalvss/bardo_companion)). Os testes rodam localmente antes de cada commit (hook de pre-commit), não no GitHub.
- ✅ Tamanho do texto (90–125%) · ✅ tema claro · ✅ navegação completa por teclado (F6, setas, F2/Delete, anel de foco).
- ✅ Roteamento de modelos (rápido × forte, desligado por padrão) · ✅ plugins de ferramentas (pasta de plugins, ativação um a um).

### ✅ Um Bardo que se lembra e se antecipa
- ✅ **Resumo do dia** ao abrir: saudação com seu nome, lembretes de hoje, a conversa que ficou de ontem, alerta do sistema e memórias a confirmar. O mascote conta numa frase (uma vez por dia) e o Início mostra um card com atalhos.
- ✅ **Memória que se organiza:** junta memórias repetidas (por palavras ou significado) e marca contradições ("moro em SP" × "moro em Campinas"), perguntando qual vale.
- ✅ **Perfil** — "O que o Bardo sabe sobre você", agrupado em pessoal, trabalho, saúde e preferências.

### ✅ Personalidade e mascote
- ✅ O mascote reage ao assunto: óculos escuros (viagem), chapéu de chef (receitas), fones (música), capelo (estudos).
- ✅ Estilos de personalidade criados por você (nome, descrição e características), além dos 4 prontos.

### ✅ Interface e experiência (UI/UX)
Detalhes, capturas e critérios no relatório [Bardo — Roadmap de UI/UX e relatório de mudanças](https://claude.ai/artifact/42fKWLfGLZpYck8fQUUL7q). Cada fase só começa quando a anterior passa no seu portão.

**Fase 1 — Correções e base** (impacto alto · esforço baixo)
- ✅ Cabeçalho da Conversa sem cortes a 1100 px com o histórico aberto.
- ✅ Configurações sem vazar da tela a 820 px.
- ✅ Resumo do dia sem o botão "Ver perfil" duplicado.
- ✅ Contraste mínimo de 4,5:1 (texto discreto nos dois temas, botão principal no escuro).
- ✅ Arquivo único de tokens (`interface/styles/tokens.py`): 5 tamanhos de fonte, 3 raios, grade de 4 px.
- ✅ Zero `setStyleSheet` com cor escrita à mão (hoje 20).
- *Portão:* 0 cortes nas 7 telas · contraste ≥ 4,5:1 · 0 estilos inline.

**Fase 2 — Navegação e linguagem** (impacto alto · esforço médio)
- ✅ Barra lateral com 5 itens: Memória e Perfil numa página só; Ferramentas dentro de Configurações.
- ✅ Memória com abas Perfil · Todas · Sugestões.
- ✅ Textos sem jargão técnico (Ferramentas, Memória, Conhecimento).
- ✅ Configurações com Básico e Avançado, busca e salvamento automático.
- *Portão:* nova conversa em 1 clique · mudar o tema em 2 cliques.

**Fase 3 — Responsividade** (impacto alto · esforço médio)
- ✅ Três faixas de largura: compacta (760–899 px), média (900–1279 px) e larga (≥ 1280 px).
- ✅ Histórico de conversas como gaveta na faixa compacta.
- ✅ Prioridades no cabeçalho do chat e menu "⋯" para o que não couber.
- ✅ Teste automático de cortes em 760, 820, 1100 e 1440 px, com texto em 100% e 125%.
- *Portão:* teste de cortes passando em todas as larguras e escalas.

**Fase 4 — Movimento e retorno** (impacto médio · esforço médio)
- ✅ Transições de 120, 180 e 240 ms, com opção "Reduzir movimento".
- ✅ Avisos com "Desfazer" no lugar de diálogos de confirmação.
- ✅ Esqueletos de carregamento.
- ✅ Fila de indexação com estado por arquivo, tempo estimado e aviso ao terminar.
- *Portão:* transições até 240 ms · nada se apaga sem Desfazer.

**Fase 5 — Polimento** (impacto médio · esforço médio)
- ✅ Paleta de comandos global (Ctrl+K).
- ✅ Separadores "Hoje" e "Ontem" no chat; ações da mensagem ao passar o mouse.
- ✅ Tema trocado ao vivo, sem reiniciar.
- ✅ Texto até 150% e conferência em telas HiDPI (150% e 200%).

### ✅ Palco do Bardo e novas habilidades
- ✅ **Palco ao lado da conversa:** na margem esquerda, o Bardo encena o que está fazendo. Em pedidos de programação ele joga o alaúde, abre o notebook, põe os óculos e digita; em perguntas sobre os seus documentos vai até a estante, lê e volta com o livro. Há cenas para busca na web (luneta), lembretes (ampulheta), anotações (pena), captura de tela (câmera), limpeza de metadados e memória (baú com coração). Clique para ele pular; três cliques e ele fica tonto. Respeita "Reduzir movimento" e pode ser desligado em Configurações.
- ✅ **Alaúde no card lateral** com reações próprias (brilho, cordas vibrando, notas, corda arrebentada, "z").
- ✅ **Recolher o menu principal** com um botão (a escolha fica salva).
- ✅ **Perguntar a um documento:** botão em cada documento da página Conhecimento; a conversa só busca nele.
- ✅ **Página citada** nos trechos de PDF (documentos novos ou reindexados).
- ✅ **Aviso quando um resultado é cortado** para caber no contexto ("30 de 100").
- ✅ **Limpar metadados** também de PDF, Word, Excel e PowerPoint (autor, empresa, datas, revisões, autores de comentários e miniatura), de uma pasta inteira, ou soltando os arquivos em cima do Bardo.
- ✅ **Ler o texto da tela** (OCR com Tesseract) e **histórico de copiados** (só na memória). Ambos perguntam antes.
- ✅ **Organizar pasta** (Downloads por padrão): mostra o plano, move só com confirmação, nunca sobrescreve e pode ser desfeito.
- ✅ **Iniciar com o Windows** (Configurações › Geral).
- ✅ Janela de contexto padrão de 16 mil tokens; resultados grandes de ferramentas são encurtados e, se o Ollama recusar, o Bardo tenta de novo com menos histórico.

### ✅ Mais rápido e mais esperto na RTX 2050 (4 GB)
Medido em 20/12/2026 com o `qwen3.5:4b` (prompt de ~1.900 tokens, 120 tokens gerados). Hoje o Ollama põe só ~18 das 33 camadas na GPU, por conservadorismo, e 1,3 GB da VRAM está ocupado por Chrome, Edge WebView, o overlay da NVIDIA e o Windows. A RAM estava em 97%.

| Configuração | Gera | Lê o prompt |
|---|---|---|
| Padrão do Ollama (~18 camadas, 16 mil de contexto) | 11–14 tok/s | ~600 tok/s |
| 30 camadas, 16 mil de contexto | **25,5 tok/s** | **948 tok/s** |
| 28 camadas, 32 mil de contexto | **24,7 tok/s** | **881 tok/s** |
| 32–33 camadas (estoura a VRAM e usa a RAM) | 15–27 tok/s | ~100 tok/s |
| `qwen3:4b` (guarda contexto em todas as camadas) | 12–14 tok/s | — |

**Fase A — velocidade, sem baixar nada** (ganho alto · esforço baixo)
- ✅ **Camadas na GPU calibradas:** um botão "Calibrar desempenho" mede de 20 a 32 camadas e escolhe a mais rápida que não estoura a VRAM (sinal de que estourou: a leitura do prompt cai para ~100 tok/s). Recalibra quando a VRAM livre muda muito. Esperado: ~2× na geração e ~1,5× na leitura.
- ✅ **Threads da CPU:** medir junto (6 threads deram 14,5 tok/s contra 11,2 no padrão, num processador com núcleos P e E).
- ✅ **Início do prompt sempre igual:** levar as memórias lembradas, o documento em foco e avisos para o fim do prompt, perto da pergunta. Medido: tempo até a primeira palavra de 7,5 s para 4,0 s numa conversa de 5,5 mil tokens.
- ✅ **Modelo sempre pronto:** carregar o modelo ao abrir o Bardo e mantê-lo na memória enquanto o Bardo estiver aberto (hoje: 30 min). Ao fechar, liberar a VRAM. Evita os ~10 s de carga na primeira pergunta.
- ✅ **Aviso de VRAM e RAM:** o Início mostra quando outros programas ocupam a VRAM, com a dica de desligar a aceleração de hardware do Chrome e do Edge e o overlay da NVIDIA, e quando a RAM passa de 90%.

**Fase B — mais esperto** (ganho alto · esforço médio)
- ✅ **Menos ferramentas por pergunta:** hoje as 20 ferramentas (~11 mil caracteres, ~3,5 mil tokens) vão em toda mensagem. Mandar só as do assunto (arquivos, sistema, web, rotina) deixa o prompt menor e um modelo de 4B escolhe melhor.
- ✅ **Pensar só quando vale:** ligar o raciocínio sozinho em perguntas difíceis (o roteador já detecta) e desligar no papo simples, que responde na hora.
- ✅ **Busca melhor nos documentos:** busca híbrida (palavras + significado) de verdade, reescrever perguntas de continuação ("e o capítulo 2?") usando a conversa, trazer o trecho vizinho e mais trechos agora que cabem 32 mil tokens, e dizer "não achei" quando a confiança for baixa.
- ✅ **Prova de qualidade:** um conjunto fixo de ~30 perguntas em português (documentos, ferramentas, memória, conversa) que mede acerto e velocidade a cada mudança, para "mais esperto" ser um número e não uma impressão.

**Fase C — modelo rápido** (medido em 20/12/2026, prova de qualidade com 30 perguntas)

| | `qwen3.5:4b` | `qwen3.5:2b` |
|---|---|---|
| Acertos | 29/30 | 29/30 |
| Tempo médio por resposta | 26,0 s | **11,8 s** |
| Até a primeira palavra | 15,8 s | **7,0 s** |
| Velocidade (calibrado, 24 camadas na GPU) | 18,9 tok/s | **40,4 tok/s** |

- ✅ O `qwen3.5:2b` virou o modelo do dia a dia (cabe inteiro na GPU). O `qwen3.5:4b` ficou como modelo forte: perguntas difíceis, "Pensar", código e textos longos vão para ele, e ele sai da memória 5 min depois (os dois juntos ocupariam ~7,6 GB de RAM). Primeira troca ~19 s; as seguintes ~4–5 s.
- ✅ Cada modelo guarda a sua calibração; "Calibrar desempenho" calibra os dois.
- ✅ `qwen3:4b` removido (2,5 GB).
- *Ressalva:* a prova é fácil para os dois; em conhecimento geral o 2B erra mais (errou a capital da Austrália). Por isso o 4B segue nas perguntas difíceis.

**Fase D — produto**
- ✅ Instalador por usuário, sem pedir administrador (`packaging/installer.iss`; `python packaging/build.py --installer`, precisa do Inno Setup: `winget install JRSoftware.InnoSetup`).
- 🟡 Atualizações: o Bardo avisa quando sai uma versão nova no GitHub (opção em Configurações › Geral, desligada por padrão porque é a única conexão que ele faz sozinho). Baixar e instalar a versão nova ainda é manual.
- ✅ Criptografia opcional do banco enquanto o Bardo está fechado (AES-256-GCM, chave protegida pela conta do Windows). Não cobre o banco com o Bardo aberto nem os backups automáticos de atualização.
- ✅ Fotos HEIC do iPhone na limpeza de metadados (recodificadas em qualidade 95, já de pé; precisa do `pillow-heif`).

### ✅ Fase E — Bardo programador (último recurso quando Claude, Gemini e ChatGPT batem o limite)
Máquina: Acer Nitro V 15 (ANV15-51), RTX 2050 4 GB, 2×8 GB DDR5-5600 (os dois slots ocupados).

**Prova de programação** (`evals/coding/`, 20 problemas em português com testes que rodam de verdade, 20–21/12/2026):

| Modelo | Raciocina antes | Acertos | Tempo por problema | Velocidade |
|---|---|---|---|---|
| `qwen3.5:9b` | sim | **19/20** | 59 s | 6 tok/s |
| `qwen3.5:4b` | não | **18/20** | **15 s** | 21 tok/s |
| `qwen3.5:9b` | não | 17/20 | 30 s | 6 tok/s |
| `qwen2.5-coder:7b` | não | 16/20 | 15 s | 11 tok/s |
| `qwen3.5:4b` | sim | 16/20 | 118 s | 21 tok/s |
| `qwen3.5:2b` | não | 13/20 | 11 s | 36 tok/s |

São problemas pequenos (uma função ou classe); em tarefas de projeto inteiro os modelos da nuvem continuam bem à frente.

- ✅ Modelos do Ollama no D: (`OLLAMA_MODELS=D:\Ollama\models`) (6,9 GB saíram do C:).
- ✅ **Pedido de código vai sozinho para o `qwen3.5:4b`**, respondendo direto (raciocinar piorou o 4B em código).
- ✅ **Botão "Programador"** no chat: o `qwen3.5:9b` raciocina antes de responder. Lento, mas o que mais acertou; avisa que vai demorar e dá para parar.
- ✅ **`@arquivo.py`** na mensagem: o Bardo lê o arquivo da pasta do projeto (Configurações) ou das pastas liberadas.
- ✅ Guia para usar os mesmos modelos no VS Code: [docs/vscode-local.md](docs/vscode-local.md).
- ⬜ (Hardware, opcional) 32 GB de RAM (2×16 GB) para testar o `qwen3-coder:30b` (~19 GB) na mesma prova.

### ✅ BardoCode autônomo — uma pasta de projeto por conversa
- ✅ **Você escolhe a pasta** (botão de pasta no chat); vale só para aquela conversa e fica salva com ela. Pastas amplas demais (disco inteiro, pasta do usuário, Documentos, Windows) são recusadas.
- ✅ **Trabalha sozinho dentro dela:** lista, lê, procura, cria pastas e arquivos e altera trechos, em até 40 passos por pedido, sem perguntar a cada um. O pedido original nunca sai do contexto.
- ✅ **Não sai da pasta:** `..`, caminhos absolutos e atalhos que levam para fora são recusados; `.git` e `.vscode` são protegidos.
- ✅ **Desfazer a última rodada** em um clique; o que você editou depois do Bardo não é tocado.
- ✅ **Abrir no VS Code** pela barra do projeto; o editor mostra as mudanças ao vivo.
- ✅ **Pesquisa na internet** para achar soluções, inclusive lendo a página (só links que a busca devolveu, nunca a rede local). Pode ser desligada em Configurações. O Stack Overflow recusa leitura automática: dele vem só o trecho da busca.
- ✅ **Confere o que escreveu** sem rodar: erro de sintaxe e `import` esquecido (Python), JSON e TOML.
- ✅ **Roda os testes do projeto e corrige o que falhar** (`pytest` ou o `npm test` do projeto). O comando é fixo, o modelo não escreve comandos, e o Bardo mostra o comando e pergunta **toda vez, dentro do próprio chat**: um programa em execução pode mexer fora da pasta, e "Desfazer" não volta o que ele fizer. Para sozinho após 2 minutos.
- ✅ **Resposta final curta e sem saída inventada**; não pede para rodar testes que ainda não existem.
- ✅ **Ver o que mudou:** embaixo de cada resposta, os arquivos da rodada; um clique mostra as linhas em verde e vermelho. Fica na conversa mesmo depois de reabrir.
- ✅ **Exportar mostra o trabalho:** arquivos escritos, testes rodados com o resultado, pesquisas e o que você permitiu ou não.
- ✅ **Arquivos longos sem travar:** o Ollama fica em silêncio enquanto escreve um arquivo; o Bardo espera até 20 minutos, e o botão parar funciona na hora.

*Integração com o MigOS foi descartada.*

### ✅ Versão 1.0 — rápido, vivo e confiável
- ✅ **Mensagem sai na hora:** lembrar de você não espera mais o modelo de busca carregar; ele aquece em segundo plano.
- ✅ **Índice dos documentos enxuto** (medido no banco real): de 345 MB para 39 MB na memória; comparação de ~590 ms para 1 ms. A voz só carrega quando usada.
- ✅ **Bardo redesenhado e animado em partes:** respira, pisca, segue o mouse, pena que balança, anda com suavidade; cenas novas para escrever arquivos, rodar testes, organizar pastas, comemorar e se preocupar.
- ✅ **Início novo:** Bardo em cena e "Continue de onde parou"; telas vazias com o Bardo explicando o próximo passo.
- ✅ **Abre o Ollama sozinho** quando ele está fechado (dá para desligar em Configurações).
- ✅ **Acesso pedido dentro do chat:** pasta ou programa que o Bardo ainda não pode usar vira uma pergunta com Permitir / Não. "Downloads" e "Documentos" são entendidos pelo nome. Disco inteiro, Windows e pastas de senhas nunca são oferecidos.
- ✅ **Resposta interrompida não se perde:** se a conexão cair no meio, o que já foi escrito fica na conversa.
- ✅ **Alertas de disco e memória sem repetição:** memória no máximo uma vez por dia (e só após 5 minutos cheia), disco uma vez por semana.
- ✅ **Pesquisa protegida:** depois de ler algo seu, uma busca com palavras que você não digitou é mostrada antes de sair do computador.
- ✅ **Pronto para publicar:** receita do `.exe` no repositório, dependências completas, versões testadas em `constraints.txt`, README com imagens.
- ✅ **Visual System 7:** janelas com listras sobre uma mesa, barra de menus, menu lateral com ícones em pixel, Ajustes como Painéis de Controle, memórias em fichas que dá para editar, documentos em lista por pasta. Dia, noite ou igual ao Windows.
- ✅ **Barra de título própria** que continua encaixando nas bordas e maximizando como qualquer janela do Windows.
- ⬜ Publicar a versão no GitHub (o aviso de versão nova só funciona depois disso) e escolher a licença.

### ✅ Caderno — notas, tarefas e lembretes
- ✅ **Post-its na mesa do Bardo:** escrever, editar no lugar, colorir, marcar como feito, arrastar para ordenar; apagar tem desfazer.
- ✅ **Entende o horário escrito:** "dentista amanhã às 15h", "remédio todo dia às 8". Mostra o que entendeu antes de colar, e dá para dizer que não é lembrete.
- ✅ **Lembretes que repetem** (todo dia, dias úteis, toda semana) e que ficam no caderno até você marcar.
- ✅ **Hoje no Início:** o que vence hoje ou atrasou, com a caixinha para marcar ali mesmo.
- ✅ **Pela conversa, na hora:** "anota na lista: leite, pão", "me lembra do dentista amanhã às 15h", "já comprei o leite" são gravados sem passar pelo modelo.
- ✅ **Sem promessa falsa:** se o modelo disser "anotado!" sem ter gravado nada, o Bardo avisa na própria resposta.

### ✅ Impressão 3D — orçamento, desgaste e produção
- ✅ **Orçamento a partir do arquivo fatiado:** Creality (`.cxdlp`, `.cxdlpv4`), Chitubox, Elegoo, Anycubic e Prusa; `.stl` vira estimativa. Só os números são lidos.
- ✅ **Custo de verdade:** resina, energia, desgaste da máquina, da tela e da película, falhas, acabamento, pintura e taxa de venda, com os seus preços.
- ✅ **Contador de desgaste:** cada impressão soma horas e camadas e desconta a resina da garrafa; "Troquei a tela" zera.
- ✅ **Kanban no Caderno:** a fazer, fazendo, cura e acabamento, pintura e finalização, entregar. Aviso quando a impressão deve ter terminado; entregas do dia no Início.
- ✅ **Porta-comandas:** os pedidos ficam pendurados em trilhos como comandas de lanchonete; editar um pedido abre a comanda inteira.
- ✅ **A oficina do Bardo atrás do quadro:** ele sacode a resina, vigia e conserta a impressora, pinta, lixa, embala e varre, em volta contínua. Fica mais onde há pedidos e corre para onde algo acabou de chegar.
- ✅ **O Bardo leva a comanda:** ao mudar de etapa, ele corre até ela, pega o papel no ar, carrega e pendura no trilho seguinte; na entrega, ela vira miniatura na prateleira.
- ✅ **Oficina viva:** gato que dorme, passeia e corre quando o Bardo toca; luzinhas, janela com nuvens ou estrelas, café fumegando, relógio e calendário de verdade. Cada pedido entregue vira uma miniatura na prateleira.
- ✅ **Impressora animada** que mostra a impressão em andamento, na cor da resina.
- ✅ **Pergunte qualquer coisa sobre a oficina:** lucro por período, prazos, clientes, resinas, desgaste, um pedido em particular e problemas de impressão. As contas são feitas antes e o modelo só recebe as linhas que respondem (56 perguntas de prova com o `qwen3.5:2b`, ~1 s cada).
- ✅ **Pergunte dentro da oficina:** clique no Bardo e ele para, escuta, pensa e responde num balão ao lado dele. A conversa do chat e o rascunho ficam como estavam.
- ✅ **Pelo chat:** "quanto cobrar por 45 ml e 6h30?", "terminei de imprimir o dragão".
- ✅ **Conferido com um arquivo real da Halot R6** (`.cxdlpv4`): resina, camadas e altura; o tempo, que o HALOT BOX deixa em zero, é calculado pelas camadas.
- ✅ **Tela com cara de oficina:** orçamento em comanda que é destacada do bloco, atravessa a troca de tela e é pendurada no trilho, impressora na bancada com o Bardo (e o desgaste à vista), resinas como garrafas com o nível que resta.
- ✅ **Foto da peça:** a prévia do arquivo vira pixel art na cor da resina, com os suportes clarinhos atrás; aparece no orçamento, nas comandas e saindo da impressora.
- ✅ **Formulário em três passos** (a peça, o trabalho, o preço); o resto fica em "Mais opções".
- ✅ **Orçamento para o cliente:** papel timbrado com nome, contato e logo da oficina, número, validade, entrega, pagamento e observações; a peça na cor da resina ou uma foto sua. Copiar, salvar ou só o texto, sem nenhum custo à vista.
- ⬜ Próximo: Modo Estudo com os seus PDFs.

---

## Limitações conhecidas

- **Modelo de 4B alucina fatos específicos** quando não há fonte; a base de conhecimento resolve para os seus próprios documentos (testado com uma receita de brigadeiro).
- **4 GB de VRAM:** o modelo não cabe inteiro na GPU; parte roda na CPU. Fechar programas que usam a GPU ajuda. *Flash attention* e cache de contexto em 8 bits foram testados (dez/2026) e não ajudaram: o qwen3.5 já usa pouca memória com o contexto; o que não cabe são os pesos.
- **`qwen3:4b` sempre raciocina** (não aceita `think: false`); por isso o padrão é o `qwen3.5:4b`.
- **Respostas com ferramentas levam mais tempo** (10–40 s no RTX 2050): o modelo responde duas vezes, antes e depois da ferramenta.
- **Primeira imagem/voz é lenta:** o projetor de visão e o modelo de ditado carregam no primeiro uso.
