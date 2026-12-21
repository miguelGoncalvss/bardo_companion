# ruff: noqa: E501  (problem statements and tests are data, kept one per line)
"""Bardo's programming test: 20 problems in Portuguese, each checked by tests that really run.

``reference`` is a correct solution (the runner checks every test against it first, so a
wrong test cannot blame the model).
"""

from __future__ import annotations

PROBLEMS: list[dict[str, str]] = [
    {
        "id": "soma-pares",
        "kind": "função",
        "prompt": "Escreva uma função Python `soma_pares(numeros)` que recebe uma lista de inteiros e devolve a soma dos números pares.",
        "reference": "def soma_pares(numeros):\n    return sum(n for n in numeros if n % 2 == 0)",
        "tests": "assert soma_pares([1, 2, 3, 4]) == 6\nassert soma_pares([]) == 0\nassert soma_pares([-2, -3, 7]) == -2",
    },
    {
        "id": "palindromo",
        "kind": "texto",
        "prompt": "Escreva `eh_palindromo(texto)` que diz se a frase é um palíndromo, ignorando espaços, pontuação, maiúsculas e acentos. Ex.: 'Socorram-me, subi no ônibus em Marrocos' é palíndromo.",
        "reference": "import unicodedata\ndef eh_palindromo(texto):\n    t = unicodedata.normalize('NFKD', texto.lower())\n    s = [c for c in t if c.isalnum()]\n    return s == s[::-1]",
        "tests": "assert eh_palindromo('Socorram-me, subi no ônibus em Marrocos')\nassert eh_palindromo('A base do teto desaba')\nassert not eh_palindromo('Bardo')\nassert eh_palindromo('')",
    },
    {
        "id": "vogais",
        "kind": "texto",
        "prompt": "Escreva `contar_vogais(texto)` que conta as vogais do texto, incluindo vogais acentuadas (á, ê, õ, etc.) e maiúsculas.",
        "reference": "import unicodedata\ndef contar_vogais(texto):\n    t = unicodedata.normalize('NFKD', texto.lower())\n    return sum(1 for c in t if c in 'aeiou')",
        "tests": "assert contar_vogais('Avião') == 4\nassert contar_vogais('xyz') == 0\nassert contar_vogais('ÉÉ aa') == 4",
    },
    {
        "id": "fizzbuzz",
        "kind": "função",
        "prompt": "Escreva `fizzbuzz(n)` que devolve uma lista de strings de 1 até n: 'Fizz' para múltiplos de 3, 'Buzz' para múltiplos de 5, 'FizzBuzz' para múltiplos de ambos e o número como string nos outros casos.",
        "reference": "def fizzbuzz(n):\n    out = []\n    for i in range(1, n + 1):\n        out.append('FizzBuzz' if i % 15 == 0 else 'Fizz' if i % 3 == 0 else 'Buzz' if i % 5 == 0 else str(i))\n    return out",
        "tests": "assert fizzbuzz(5) == ['1', '2', 'Fizz', '4', 'Buzz']\nassert fizzbuzz(15)[-1] == 'FizzBuzz'\nassert fizzbuzz(0) == []",
    },
    {
        "id": "fatorial",
        "kind": "função",
        "prompt": "Escreva `fatorial(n)` que devolve n! e lança ValueError quando n é negativo.",
        "reference": "def fatorial(n):\n    if n < 0:\n        raise ValueError('negativo')\n    r = 1\n    for i in range(2, n + 1):\n        r *= i\n    return r",
        "tests": "assert fatorial(0) == 1\nassert fatorial(5) == 120\ntry:\n    fatorial(-1)\n    raise AssertionError('deveria falhar')\nexcept ValueError:\n    pass",
    },
    {
        "id": "fibonacci",
        "kind": "algoritmo",
        "prompt": "Escreva `fibonacci(n)` que devolve o n-ésimo número de Fibonacci (fibonacci(0) == 0, fibonacci(1) == 1). Precisa ser rápida para n = 90.",
        "reference": "def fibonacci(n):\n    a, b = 0, 1\n    for _ in range(n):\n        a, b = b, a + b\n    return a",
        "tests": "assert fibonacci(0) == 0\nassert fibonacci(10) == 55\nassert fibonacci(90) == 2880067194370816120",
    },
    {
        "id": "mesclar",
        "kind": "algoritmo",
        "prompt": "Escreva `mesclar_ordenado(a, b)` que recebe duas listas já ordenadas e devolve uma lista ordenada com todos os elementos, sem usar sort() nem sorted().",
        "reference": "def mesclar_ordenado(a, b):\n    i = j = 0\n    out = []\n    while i < len(a) and j < len(b):\n        if a[i] <= b[j]:\n            out.append(a[i]); i += 1\n        else:\n            out.append(b[j]); j += 1\n    return out + a[i:] + b[j:]",
        "tests": "assert mesclar_ordenado([1, 4, 9], [2, 3, 10]) == [1, 2, 3, 4, 9, 10]\nassert mesclar_ordenado([], [1]) == [1]\nassert mesclar_ordenado([1, 1], [1]) == [1, 1, 1]",
    },
    {
        "id": "agrupar",
        "kind": "dados",
        "prompt": "Escreva `agrupar_por_inicial(palavras)` que devolve um dicionário da letra inicial (minúscula) para a lista de palavras que começam com ela, mantendo a ordem original.",
        "reference": "def agrupar_por_inicial(palavras):\n    out = {}\n    for p in palavras:\n        if p:\n            out.setdefault(p[0].lower(), []).append(p)\n    return out",
        "tests": "assert agrupar_por_inicial(['Ana', 'bola', 'abacate']) == {'a': ['Ana', 'abacate'], 'b': ['bola']}\nassert agrupar_por_inicial([]) == {}",
    },
    {
        "id": "cpf",
        "kind": "algoritmo",
        "prompt": "Escreva `validar_cpf(cpf)` que recebe um CPF como string (com ou sem pontos e traço) e diz se é válido pelos dígitos verificadores. CPFs com todos os dígitos iguais são inválidos.",
        "reference": "def validar_cpf(cpf):\n    d = [int(c) for c in cpf if c.isdigit()]\n    if len(d) != 11 or len(set(d)) == 1:\n        return False\n    for n in (9, 10):\n        s = sum(d[i] * (n + 1 - i) for i in range(n))\n        if (s * 10 % 11) % 10 != d[n]:\n            return False\n    return True",
        "tests": "assert validar_cpf('529.982.247-25')\nassert validar_cpf('52998224725')\nassert not validar_cpf('529.982.247-24')\nassert not validar_cpf('111.111.111-11')\nassert not validar_cpf('123')",
    },
    {
        "id": "emails",
        "kind": "regex",
        "prompt": "Escreva `extrair_emails(texto)` que usa expressão regular para devolver a lista de e-mails encontrados no texto, na ordem em que aparecem.",
        "reference": "import re\ndef extrair_emails(texto):\n    return re.findall(r'[\\w.+-]+@[\\w-]+(?:\\.[\\w-]+)+', texto)",
        "tests": "assert extrair_emails('fale com ana@exemplo.com ou bruno.silva@empresa.com.br hoje') == ['ana@exemplo.com', 'bruno.silva@empresa.com.br']\nassert extrair_emails('sem contato') == []",
    },
    {
        "id": "datas",
        "kind": "texto",
        "prompt": "Escreva `converter_data(data_br)` que converte 'DD/MM/AAAA' para 'AAAA-MM-DD' e lança ValueError se a data não existir (por exemplo 31/02/2026).",
        "reference": "from datetime import datetime\ndef converter_data(data_br):\n    return datetime.strptime(data_br, '%d/%m/%Y').strftime('%Y-%m-%d')",
        "tests": "assert converter_data('25/12/2026') == '2026-12-25'\nassert converter_data('01/01/2000') == '2000-01-01'\ntry:\n    converter_data('31/02/2026')\n    raise AssertionError('deveria falhar')\nexcept ValueError:\n    pass",
    },
    {
        "id": "top-palavras",
        "kind": "dados",
        "prompt": "Escreva `top_palavras(texto, k)` que devolve as k palavras mais frequentes (em minúsculas, sem pontuação) como lista de tuplas (palavra, contagem), da mais frequente para a menos; empates em ordem alfabética.",
        "reference": "import re\nfrom collections import Counter\ndef top_palavras(texto, k):\n    c = Counter(re.findall(r'\\w+', texto.lower()))\n    return sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[:k]",
        "tests": "assert top_palavras('O gato e o rato. O gato fugiu!', 2) == [('o', 3), ('gato', 2)]\nassert top_palavras('b a', 2) == [('a', 1), ('b', 1)]",
    },
    {
        "id": "conta",
        "kind": "classe",
        "prompt": "Crie a classe `ContaBancaria` com `depositar(valor)`, `sacar(valor)` e `saldo()`. Valores menores ou iguais a zero e saques maiores que o saldo devem lançar ValueError. O saldo começa em 0.",
        "reference": "class ContaBancaria:\n    def __init__(self):\n        self._s = 0.0\n    def depositar(self, valor):\n        if valor <= 0:\n            raise ValueError\n        self._s += valor\n    def sacar(self, valor):\n        if valor <= 0 or valor > self._s:\n            raise ValueError\n        self._s -= valor\n    def saldo(self):\n        return self._s",
        "tests": "c = ContaBancaria()\nc.depositar(100)\nc.sacar(30)\nassert c.saldo() == 70\nfor bad in (lambda: c.sacar(500), lambda: c.depositar(0), lambda: c.sacar(-1)):\n    try:\n        bad()\n        raise AssertionError('deveria falhar')\n    except ValueError:\n        pass\nassert c.saldo() == 70",
    },
    {
        "id": "pilha",
        "kind": "classe",
        "prompt": "Crie a classe `Pilha` com `empilhar(x)`, `desempilhar()` (devolve o topo e remove; IndexError se vazia), `topo()` (devolve sem remover; IndexError se vazia) e `vazia()`.",
        "reference": "class Pilha:\n    def __init__(self):\n        self._d = []\n    def empilhar(self, x):\n        self._d.append(x)\n    def desempilhar(self):\n        if not self._d:\n            raise IndexError\n        return self._d.pop()\n    def topo(self):\n        if not self._d:\n            raise IndexError\n        return self._d[-1]\n    def vazia(self):\n        return not self._d",
        "tests": "p = Pilha()\nassert p.vazia()\np.empilhar(1); p.empilhar(2)\nassert p.topo() == 2 and p.desempilhar() == 2 and p.desempilhar() == 1\nassert p.vazia()\ntry:\n    p.desempilhar()\n    raise AssertionError('deveria falhar')\nexcept IndexError:\n    pass",
    },
    {
        "id": "sql",
        "kind": "sql",
        "prompt": "Escreva `clientes_por_cidade(conn)` que recebe uma conexão sqlite3 com a tabela clientes(nome, cidade) e devolve uma lista de tuplas (cidade, total) com quantos clientes há por cidade, do maior total para o menor; empates por nome da cidade.",
        "reference": "def clientes_por_cidade(conn):\n    return conn.execute('SELECT cidade, COUNT(*) FROM clientes GROUP BY cidade ORDER BY COUNT(*) DESC, cidade').fetchall()",
        "tests": "import sqlite3\nconn = sqlite3.connect(':memory:')\nconn.execute('create table clientes(nome text, cidade text)')\nconn.executemany('insert into clientes values (?, ?)', [('a', 'Recife'), ('b', 'Campinas'), ('c', 'Recife'), ('d', 'Belém')])\nassert [tuple(r) for r in clientes_por_cidade(conn)] == [('Recife', 2), ('Belém', 1), ('Campinas', 1)]",
    },
    {
        "id": "bug-media",
        "kind": "corrigir bug",
        "prompt": "Esta função tem bugs. Corrija-a para devolver a média da lista e 0.0 para lista vazia:\n```python\ndef media(numeros):\n    total = 0\n    for i in range(1, len(numeros)):\n        total += numeros[i]\n    return total / len(numeros)\n```",
        "reference": "def media(numeros):\n    return sum(numeros) / len(numeros) if numeros else 0.0",
        "tests": "assert media([2, 4, 6]) == 4\nassert media([]) == 0.0\nassert media([5]) == 5",
    },
    {
        "id": "bug-duplicados",
        "kind": "corrigir bug",
        "prompt": "Esta função deveria remover itens repetidos mantendo a ordem da primeira ocorrência, mas perde a ordem. Corrija:\n```python\ndef remover_duplicados(lista):\n    return list(set(lista))\n```",
        "reference": "def remover_duplicados(lista):\n    return list(dict.fromkeys(lista))",
        "tests": "assert remover_duplicados([3, 1, 3, 2, 1]) == [3, 1, 2]\nassert remover_duplicados(['b', 'a', 'b']) == ['b', 'a']\nassert remover_duplicados([]) == []",
    },
    {
        "id": "romanos",
        "kind": "algoritmo",
        "prompt": "Escreva `romano_para_int(s)` que converte um número romano válido (como 'MCMXCIV') para inteiro.",
        "reference": "def romano_para_int(s):\n    v = {'I': 1, 'V': 5, 'X': 10, 'L': 50, 'C': 100, 'D': 500, 'M': 1000}\n    total = 0\n    for a, b in zip(s, s[1:] + ' '):\n        total += -v[a] if b != ' ' and v[a] < v[b] else v[a]\n    return total",
        "tests": "assert romano_para_int('III') == 3\nassert romano_para_int('IX') == 9\nassert romano_para_int('MCMXCIV') == 1994\nassert romano_para_int('MMXXVI') == 2026",
    },
    {
        "id": "compressao",
        "kind": "texto",
        "prompt": "Escreva `comprimir(texto)` que faz compressão por contagem de repetições: 'aaabcc' vira 'a3b1c2'. Texto vazio devolve ''.",
        "reference": "from itertools import groupby\ndef comprimir(texto):\n    return ''.join(f'{c}{len(list(g))}' for c, g in groupby(texto))",
        "tests": "assert comprimir('aaabcc') == 'a3b1c2'\nassert comprimir('') == ''\nassert comprimir('aaaaaaaaaaaa') == 'a12'",
    },
    {
        "id": "csv",
        "kind": "dados",
        "prompt": "Escreva `ler_csv(texto)` que recebe o conteúdo de um CSV simples separado por vírgula (primeira linha é o cabeçalho, sem aspas) e devolve uma lista de dicionários com os valores como strings. Linhas vazias são ignoradas.",
        "reference": "def ler_csv(texto):\n    linhas = [l for l in texto.strip().splitlines() if l.strip()]\n    if not linhas:\n        return []\n    cab = linhas[0].split(',')\n    return [dict(zip(cab, l.split(','))) for l in linhas[1:]]",
        "tests": "assert ler_csv('nome,idade\\nAna,30\\n\\nBia,25\\n') == [{'nome': 'Ana', 'idade': '30'}, {'nome': 'Bia', 'idade': '25'}]\nassert ler_csv('') == []",
    },
]
