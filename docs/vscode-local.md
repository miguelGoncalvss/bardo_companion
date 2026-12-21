# Usar o modelo local do Bardo no VS Code

Quando os limites do Claude, do Gemini e do ChatGPT acabarem, o mesmo modelo que o Bardo usa
para programar pode responder dentro do VS Code — de graça, sem limite e sem o código sair do
seu computador. Ele é mais lento e menos capaz que os da nuvem: bom para funções, bugs de um
arquivo, SQL, explicar e revisar código; fraco em tarefas que mexem no projeto inteiro.

## 1. Instale a extensão Continue

No VS Code: **Extensões** (Ctrl+Shift+X) → procure **Continue** → **Instalar**.
Ela conversa com o Ollama que já roda no seu PC (o mesmo do Bardo).

## 2. Aponte a Continue para o Ollama

Abra o painel da Continue, clique na engrenagem e edite o arquivo de configuração
(`%USERPROFILE%\.continue\config.yaml`). Deixe assim:

```yaml
name: Bardo local
version: 1.0.0
schema: v1
models:
  - name: Programador rápido (4B)
    provider: ollama
    model: qwen3.5:4b
    roles: [chat, edit, apply]
    defaultCompletionOptions:
      contextLength: 16384
  - name: Programador caprichado (9B, lento)
    provider: ollama
    model: qwen3.5:9b
    roles: [chat, edit]
    defaultCompletionOptions:
      contextLength: 16384
  - name: Autocompletar
    provider: ollama
    model: qwen2.5-coder:1.5b
    roles: [autocomplete]
```

- Os dois modelos venceram a prova de programação do Bardo (ROADMAP, Fase E): o 4B acertou
  18/20 respondendo direto (~15 s), e o 9B 19/20 raciocinando antes (~1 min por função).
  Escolha qual usar no seletor de modelos do chat da Continue.
- **Autocompletar** (opcional): sugestões enquanto você digita precisam de um modelo pequeno e
  rápido. Baixe com `ollama pull qwen2.5-coder:1.5b` (~1 GB). Sem ele, apague esse bloco.

Os nomes dos campos seguem a documentação da Continue; se uma versão nova mudar o formato,
confira em <https://docs.continue.dev>.

## 3. Use

- **Ctrl+L**: abre o chat com o código selecionado.
- **Ctrl+I**: pede uma alteração no trecho selecionado.
- **@arquivo** no chat da Continue inclui outros arquivos, como no Bardo.

## Dicas para ficar rápido

- Feche o Bardo enquanto usa o modelo grande no VS Code, ou espere ele liberar a memória
  (o modelo de programação sai sozinho 5 minutos depois de responder): os dois modelos juntos
  não cabem na placa de 4 GB.
- Feche abas do navegador: a RAM é o que mais pesa nesta máquina.
- Com 32 GB de RAM (2×16 GB DDR5-5600 no Acer Nitro V 15), dá para usar o `qwen3-coder:30b`,
  bem melhor em código — veja a Fase E do ROADMAP.
