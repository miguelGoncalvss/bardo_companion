# Bardo — Roadmap

> Levantamento feito em 19/12/2026, sobre o código da **v0.3 — Ferramentas** (+ a rodada de UI: tema novo, mascote, botão "Pensar", raciocínio visível e estatísticas por resposta).
> 53 testes passando · ~10 mil linhas de Python · roda em RTX 2050 (4 GB) com `qwen3.5:4b`.

## Como ler

- **Prioridade:** 🔴 alta (risco ou bloqueio real) · 🟡 média (ganho claro) · 🟢 baixa (bom ter).
- **Esforço:** **P** = algumas horas · **M** = 1–3 dias · **G** = uma semana ou mais.
- Cada item diz **o problema**, **a proposta** e **onde mexer**.
- A ordem das fases importa: as fundações (Fase 0) destravam quase tudo o que vem depois.

---

## Vitórias rápidas (fazer já)

Mudanças pequenas e com ganho imediato:

| | Item | Esforço | Onde |
|---|---|---|---|
| 🔴 | **Manter o modelo carregado.** O Ollama descarrega o modelo após 5 min parado, e a primeira mensagem seguinte leva +4 s. Enviar `keep_alive: "30m"` (configurável) em cada pedido. | P | `ai/ollama_client.py`, `config/settings.py` |
| 🔴 | **Janela de contexto explícita.** O Ollama roda com `num_ctx` 4096, e o Bardo nunca o define. Só o prompt e as ferramentas usam ~800 tokens; em conversas longas, o início é cortado em silêncio. Definir `num_ctx` (ex.: 8192) nas configurações, avisando do custo em VRAM. | P | `ChatOptions.num_ctx` já existe; falta usar em `core/orchestrator.py` |
| 🔴 | **Caminho do banco fixo em `D:\BARDODNB`.** Em outra máquina (sem drive D:) o app não abre. Usar `%APPDATA%\Bardo` como padrão e manter o caminho atual só nas suas configurações. | P | `config/settings.py` (`DEFAULT_DATABASE_PATH`) |
| 🟡 | **README desatualizado.** Ainda fala em "sci-fi ciano", `data/conversations.json` e páginas "preview". Atualizar para o estado real e apontar para este roadmap. | P | `README.md` |
| 🟡 | **Avisar quando o modelo não cabe na GPU.** O `ollama ps` mostra a divisão CPU/GPU (hoje 48% na CPU). Mostrar isso no card "Modelo ativo", com a dica de liberar VRAM. | P | `ai/model_manager.py`, `interface/pages/home_page.py` |

---

## Fase 0 — Fundações

Nada aqui aparece na tela, mas cada item reduz risco ou destrava funcionalidades das próximas fases.

### 🔴 Controle de versão (git) · P
**Problema:** o projeto não é um repositório git. Durante esta sessão, dois processos editaram os mesmos arquivos e um apagou o trabalho do outro (estatísticas no `assistant.py`, textos dos idiomas). Sem histórico não dá para ver o que mudou nem voltar atrás; o "backup" hoje é a pasta `.ui_backup_2026-12-19/`.
**Proposta:** `git init`, primeiro commit com o estado atual, `.gitignore` já existe. Depois de versionado, apagar `.ui_backup_*`. Opcional: repositório privado no GitHub como backup remoto.

### 🔴 Migrações de banco · M
**Problema:** o banco só usa `create_all`, que cria tabelas mas **não adiciona colunas** a tabelas existentes. Por isso as estatísticas e o raciocínio de cada resposta não puderam ser salvos (somem ao reabrir o app).
**Proposta:** controle de versão do esquema com `PRAGMA user_version` + uma lista de passos de migração (leve, sem dependências), ou Alembic se o esquema for crescer muito. Primeira migração: colunas `stats_json` e `thinking` em `messages`.
**Onde:** `memory/database.py`, `memory/conversation_store.py`.

### 🔴 Contexto por tokens, não por mensagens · M
**Problema:** o limite é "últimas 30 mensagens", sem olhar o tamanho. Uma resposta longa com código pode sozinha estourar a janela.
**Proposta:** orçamento de tokens (estimativa ~4 caracteres/token, calibrada pelo `prompt_eval_count` que o Ollama já devolve), sempre preservando o prompt do sistema e a última mensagem. Quando faltar espaço, **resumir** as mensagens antigas (o próprio modelo gera um resumo curto que fica no lugar delas).
**Onde:** `memory/short_term.py`, `core/context.py`.

### 🟡 Salvamento de conversas incremental · M
**Problema:** a cada mensagem, `save_all` relê e regrava **todas** as conversas; na abertura do app, todas são carregadas com todas as mensagens. Fica lento com o histórico grande.
**Proposta:** `append_message(conversation_id, message)` grava só a mensagem nova; carregar só os títulos na lista e as mensagens ao abrir a conversa.
**Onde:** `memory/conversation_store.py`, `core/context.py`.

### 🟡 Qualidade de código automatizada · P
**Proposta:** `ruff` (lint + formatação) e `mypy` configurados no `pyproject.toml`; `pytest-cov` para ver a cobertura; um hook de pre-commit rodando os três. Opcional: GitHub Actions se o repositório for para o GitHub.

### 🟡 Dividir o `chat_page.py` (988 linhas) · M
**Problema:** a página do chat acumula histórico, composer, streaming, estatísticas, humor do mascote e confirmação de ferramentas. O próprio `PROMPT.MD` pede "nada de arquivos monolíticos".
**Proposta:** extrair `HistoryPanel`, `Composer`, `LiveStatsTracker` (estatísticas/CPU/GPU) e `MoodTracker` para `interface/components/`.

### 🟢 Pacote Python de verdade · P
`pyproject.toml` com `[project]` (nome, versão, dependências) no lugar do `requirements.txt` solto; versões mínimas testadas.

---

## v0.4 — Consciência do sistema

Do plano original, com o que já existe aproveitado.

| | Item | Esforço | Notas |
|---|---|---|---|
| 🟡 | **Histórico de atividades persistente** | P | Hoje é uma `deque` de 40 itens em memória (`core/events.py`) e some ao fechar. Gravar no SQLite, com filtro por tipo e data. |
| 🟡 | **GPU no painel inicial** | P | O medidor da RTX já existe (`monitoring/gpu_monitor.py`); falta o card com uso, VRAM e temperatura. |
| 🟡 | **Gráficos de histórico** | M | Últimos 10–60 min de CPU/RAM/GPU (sparkline nos cards). Amostras em memória, sem banco. |
| 🟡 | **Análise do sistema pela IA** | M | Botão "Analisar meu PC": junta `get_system_info` + `analyze_storage` + processos que mais consomem e pede ao modelo um diagnóstico com sugestões. Nada é executado sem confirmação. |
| 🟢 | **Alertas** | P | Notificação quando disco > 90% (hoje está em 93%) ou RAM sustentada > 90%. |
| 🟢 | **Ferramenta `list_processes`** | P | Somente leitura: top processos por CPU/RAM. Útil para "por que meu PC está lento?". |

---

## v0.5 — Conhecimento local (RAG)

A "base local" que você mencionou. É a resposta real para as alucinações do modelo de 4B (como o brigadeiro): em vez de **lembrar**, o modelo **consulta** e cita a fonte.

### 🔴 Embeddings locais via Ollama · M
O banco já tem as colunas `embedding_json` / `embedding_model` prontas e nunca usadas. Usar um modelo de embedding pequeno do Ollama (`/api/embed`). Na escolha, confirmar o que cabe junto com o modelo de chat nos 4 GB. A memória de longo prazo passa a ser buscada por **significado**, e não só por palavras iguais (`memory/long_term.py → retrieve_relevant`, que já foi pensado como esse ponto de extensão).

### 🔴 Base de documentos local · G
- Você aponta pastas (as mesmas "pastas autorizadas" das ferramentas) e o Bardo indexa `.md`, `.txt`, `.pdf`, `.docx`, código.
- Os textos são divididos em trechos, cada um com seu embedding, guardados no SQLite (busca vetorial simples em Python resolve dezenas de milhares de trechos; `sqlite-vec` se precisar de mais).
- Nova ferramenta `search_knowledge` que o modelo chama sozinho, com **citação da fonte** na resposta ("segundo `receitas.md`, …").
- Reindexação incremental (só arquivos modificados) em segundo plano.
- Nova página "Conhecimento": pastas indexadas, número de documentos, botão de reindexar.

### 🟡 Busca nas conversas antigas · M
"Do que a gente falou sobre decorators semana passada?": busca semântica no histórico de conversas usando os mesmos embeddings.

### 🟢 Busca na web opcional · M
Ferramenta `web_search`, **desligada por padrão**: é a única que tiraria dados da máquina, então precisa de opt-in explícito e aviso claro na interface.

---

## v0.6 — Personalidade e interação

Do plano original (que era a v0.5), reordenado por impacto.

| | Item | Esforço | Notas |
|---|---|---|---|
| 🟡 | **Editor de personalidade** | M | `PersonalityProfile` já é configurável no código (`ai/prompts.py`); falta a tela. Presets: "Técnico direto", "Amigável", "Professor". |
| 🟡 | **Janela rápida com atalho global** | M | `Ctrl+Espaço` abre uma caixinha flutuante tipo Spotlight para perguntar sem abrir o app inteiro. Ícone na bandeja do sistema. |
| 🟡 | **Anexar imagens no chat** | M | O `qwen3.5:4b` tem capacidade de **visão** (aparece em `capabilities`). Arrastar uma imagem ou print para o chat e perguntar sobre ela. |
| 🟡 | **Voz: entrada** | G | Transcrição local (ex.: `faster-whisper` modelo pequeno) com botão "segurar para falar". |
| 🟢 | **Voz: saída** | M | TTS local (ex.: Piper) com voz em português; o mascote "fala" enquanto o áudio toca. |
| 🟢 | **Notificações** | P | Aviso do sistema quando uma resposta longa termina com o app minimizado. |
| 🟢 | **Mascote: mais vida** | P | Reagir a clique, cumprimentar ao abrir, expressões para "salvou na memória" e "pesquisando na base". Quadros em `interface/components/mascot_sprites.py`. |

---

## v0.7 — Distribuição

| | Item | Esforço | Notas |
|---|---|---|---|
| 🟡 | **Executável com PyInstaller** | M | Previsto no `PROMPT.MD`. Um `.exe` com ícone do mascote; atenção aos plugins do Qt (SVG) e à pasta `localization/`. |
| 🟡 | **Assistente de primeira execução** | M | Detecta se o Ollama está instalado e rodando, mostra os modelos e baixa o recomendado **com barra de progresso** (`/api/pull` em streaming). |
| 🟢 | **Instalador e atualização** | M | Inno Setup ou similar; checagem de nova versão. |
| 🟢 | **Iniciar com o Windows** | P | Opcional, junto com a bandeja do sistema. |

---

## Ideias para depois

- **Roteamento de modelos:** perguntas simples no modelo rápido; "Pensar" ligado ou problemas difíceis num modelo maior (quando houver hardware).
- **Exportar conversa** para Markdown/PDF.
- **Fixar e favoritar conversas**, renomear títulos, pastas.
- **Modo claro** do tema (os tokens de cor já estão centralizados em `interface/styles/theme.py`).
- **Plugins de ferramentas:** carregar ferramentas de uma pasta, seguindo o mesmo contrato do `BaseTool` (validação + permissão + auditoria).
- **Integração com o MigOS**, objetivo de longo prazo do `PROMPT.MD`.

---

## Limitações conhecidas (para não esquecer)

- **Modelo de 4B alucina fatos específicos** (receitas, datas, nomes). Testado: prompt de honestidade, temperatura e "Pensar" não resolvem; a correção real é a v0.5 (RAG).
- **4 GB de VRAM:** o modelo não cabe inteiro na GPU; parte roda na CPU. Fechar o AnythingLLM (que mantém o próprio `llama-server` na GPU) ajuda.
- **`qwen3:4b` sempre raciocina:** não aceita `think: false`; por isso o padrão passou a ser o `qwen3.5:4b`.
- **Estatísticas e raciocínio das respostas** existem só durante a sessão (dependem da migração de banco da Fase 0).

---

## Ordem sugerida

1. Vitórias rápidas + **git** (um dia).
2. Fase 0: migrações → contexto por tokens → salvamento incremental → dividir o chat.
3. v0.5 (conhecimento local) **antes** da v0.4: é o que mais melhora a qualidade das respostas no seu hardware.
4. v0.4, v0.6, v0.7 conforme o interesse.
