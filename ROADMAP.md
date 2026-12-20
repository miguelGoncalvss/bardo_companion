# Bardo — Roadmap

> Atualizado em 19/12/2026 · versão **0.9** · cada entrega tem seu commit no git (`git log`).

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
- ⬜ Iniciar com o Windows.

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

### ⬜ Ainda em aberto
- ⬜ Criptografia opcional do banco.
- ⬜ Instalador (Inno Setup), atualização automática e iniciar com o Windows.

*Integração com o MigOS foi descartada.*

---

## Limitações conhecidas

- **Modelo de 4B alucina fatos específicos** quando não há fonte; a base de conhecimento resolve para os seus próprios documentos (testado com uma receita de brigadeiro).
- **4 GB de VRAM:** o modelo não cabe inteiro na GPU; parte roda na CPU. Fechar programas que usam a GPU ajuda.
- **`qwen3:4b` sempre raciocina** (não aceita `think: false`); por isso o padrão é o `qwen3.5:4b`.
- **Respostas com ferramentas levam mais tempo** (10–40 s no RTX 2050): o modelo responde duas vezes, antes e depois da ferramenta.
- **Primeira imagem/voz é lenta:** o projetor de visão e o modelo de ditado carregam no primeiro uso.
