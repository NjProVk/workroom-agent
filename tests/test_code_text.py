"""What is known of code in a message's words (code_text.js): its language by its own signs, and whether a pasted text is code at all."""
import pytest

playwright = pytest.importorskip("playwright.sync_api")

from test_frontend import page, preload  # noqa: F401,E402 (fixture)

CODE = {
    "python": ["def pay(cart, user):\n    total = cart.total()\n    if total <= 0:\n        raise ValueError('empty')\n    return total",
               "import os\nfrom pathlib import Path\n\nfor name in os.listdir('.'):\n    print(name)",
               "class Order:\n    def __init__(self, total):\n        self.total = total",
               "@app.get('/')\nasync def home(request: Request):\n    return {'ok': True}",
               "with open('a.txt') as f:\n    data = f.read()\ntry:\n    x = int(data)\nexcept ValueError:\n    x = 0"],
    "javascript": ["const a = 1;\nlet b = () => a + 1;\nconsole.log(b());", "function sum(a, b) {\n  return a + b;\n}\nmodule.exports = { sum };",
                   "import fs from 'fs';\nexport default async function run() {\n  await fs.promises.readFile('a');\n}", "document.querySelector('#a').addEventListener('click', (event) => {\n  event.preventDefault();\n});"],
    "typescript": ["interface User {\n  name: string;\n  age?: number;\n}", "type Id = string | number;\nexport const find = (id: number): Promise<User> => api.get(id);", "export function add(a: number, b: number): number {\n  return a + b;\n}"],
    "html": ["<!DOCTYPE html>\n<html>\n<body>\n<p>Hi</p>\n</body>\n</html>", "<div class=\"card\">\n  <h1>Title</h1>\n  <button onclick=\"go()\">Go</button>\n</div>"],
    "css": [".card {\n  color: red;\n  margin: 0 auto;\n}\n\n@media (max-width: 600px) {\n  .card { display: none; }\n}", "body { margin: 0; }\na:hover {\n  color: blue;\n}"],
    "json": ['{\n  "name": "app",\n  "version": "1.0.0"\n}', '[{"id": 1}, {"id": 2}]', '{\n  "name": "app",\n  "scripts": {\n    "test": "x",\n'],
    "bash": ["#!/bin/bash\nset -e\nfor f in *.txt; do\n  echo \"$f\"\ndone", "git add -A\ngit commit -m 'x'\ngit push", "sudo apt update\nsudo apt install -y nginx\ncurl -s http://localhost"],
    "powershell": ["$files = Get-ChildItem -Path .\nforeach ($f in $files) {\n  Write-Host $f.Name\n}", "Get-Process | Where-Object { $_.CPU -gt 10 }\nStop-Service -Name x"],
    "sql": ["SELECT id, name\nFROM users\nWHERE age > 18\nORDER BY name;", "create table orders (\n  id integer primary key,\n  total numeric not null\n);", "UPDATE users SET name = 'x' WHERE id = 1;"],
    "java": ["public class Main {\n    public static void main(String[] args) {\n        System.out.println(\"hi\");\n    }\n}", "import java.util.List;\n\npublic interface Repo {\n    List<String> all();\n}"],
    "csharp": ["using System;\n\nnamespace App\n{\n    class Program\n    {\n        static void Main() => Console.WriteLine(\"hi\");\n    }\n}"],
    "cpp": ["#include <iostream>\nint main() {\n  std::cout << \"hi\";\n  return 0;\n}", "template <typename T>\nT max(T a, T b) { return a > b ? a : b; }"],
    "c": ["#include <stdio.h>\nint main(void) {\n  printf(\"hi\\n\");\n  return 0;\n}"],
    "go": ["package main\n\nimport \"fmt\"\n\nfunc main() {\n\tfmt.Println(\"hi\")\n}", "func (s *Server) Run() error {\n\tif err := s.start(); err != nil {\n\t\treturn err\n\t}\n\treturn nil\n}"],
    "rust": ["fn main() {\n    let mut x = 5;\n    println!(\"{}\", x);\n}", "use std::collections::HashMap;\n\npub fn get(map: &HashMap<String, i32>) -> i32 {\n    map[\"a\"]\n}"],
    "php": ["<?php\n$name = 'x';\necho \"Hi $name\";"],
    "ruby": ["class User\n  def name\n    @name\n  end\nend", "[1, 2].each do |x|\n  puts x\nend"],
    "kotlin": ["fun main() {\n    val name = \"x\"\n    println(\"Hi $name\")\n}"],
    "swift": ["import SwiftUI\n\nstruct Card: View {\n    var body: some View { Text(\"Hi\") }\n}", "func greet(name: String) -> String {\n    return \"Hi \\(name)\"\n}"],
    "yaml": ["name: tests\non:\n  push:\n    branches: [main]\njobs:\n  build:\n    runs-on: ubuntu-latest", "services:\n  web:\n    image: nginx\n    ports:\n      - 80:80"],
    "dockerfile": ["FROM python:3.12\nWORKDIR /app\nCOPY . .\nRUN pip install -r requirements.txt"],
    "diff": ["diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -1 +1 @@\n-a\n+b"],
    "markdown": ["# Title\n\nSome words.\n\n- one\n- two"],
    "": ["x = 1", "привет", "", "42", "just a line of words"],
}
WORDS = [
    "Привет! Посмотри, пожалуйста, на это.\nУ меня не собирается проект.\nЧто делать?",
    "- купить молоко;\n- забрать посылку;\n- позвонить маме;\n- оплатить счёт.",
    "1. Открой настройки.\n2. Нажми «Подключение».\n3. Вставь ключ (он в письме).",
    "Dear team,\n\nPlease update the readme before Friday.\nSelect the second option from the list.\nCreate a table of contents.\n\nThanks!",
    "If you want this to work, read the docs first.\nFor each file, open it and look.\nReturn to me when you are done.",
    "Import the data, then export it.\nClass starts at 9.\nLet me know if it works for you.",
    "Name: John\nEmail: john@example.com\nCity: Lviv",
    "2026-12-29 12:01 server started\n2026-12-29 12:02 request took 20 ms\n2026-12-29 12:03 request took 31 ms",
    "https://example.com/a\nhttps://example.com/b?x=1\nhttps://example.com/c",
    "Замовлення №1: 250 ₴\nЗамовлення №2: 310 ₴\nРазом: 560 ₴",
    "| a | b |\n|---|---|\n| 1 | 2 |",
    "print(1)\nprint(2)",  # two lines are easily read as they are
    "Крок 1 (підготовка);\nКрок 2 (запуск);\nКрок 3 (перевірка).",
    "まず設定を開きます。\n次に保存します。\n終わりです。",
    "Hola, ¿cómo estás?\nNecesito ayuda con el proyecto (urgente);\nGracias.",
    "def is short for definition.\nclass is a group of pupils.\nreturn means to come back.",
]


def test_the_language_is_told_by_the_codes_own_signs(page):  # noqa: F811
    asked = [(name, code) for name, codes in CODE.items() for code in codes]
    found = page.evaluate("(codes) => codes.map((code) => CodeText.guess(code))", [code for _, code in asked])
    wrong = [(name, got, code[:60]) for (name, code), got in zip(asked, found, strict=True) if name != got]
    assert not wrong, wrong


def test_code_is_told_from_words(page):  # noqa: F811
    codes = [code for name, rows in CODE.items() if name not in {"", "markdown", "yaml"} for code in rows if code.count("\n") > 1]
    asked = "(texts) => texts.map((text) => CodeText.looksLikeCode(text))"
    assert not [code[:60] for code, is_code in zip(codes, page.evaluate(asked, codes), strict=True) if not is_code]
    assert not [words[:60] for words, is_code in zip(WORDS, page.evaluate(asked, WORDS), strict=True) if is_code]


@pytest.mark.parametrize("text,codes", [
    ("a\n```py\nx\n```\nb", [["py", "x"]]), ("```\n\n```", [["", ""]]), ("~~~ sh title\nx\n~~~", [["sh title", "x"]]), ("```a`b\nx\n```", []), ("a ```\nx\n```\ny", []),
    ("````\n```\nx\n```\n````", [["", "```\nx\n```"]]), ("```\nx\n~~~\n```", [["", "x\n~~~"]]), ("  ```js\n  a\n    b\n  ```", [["js", "a\n  b"]]), ("    ```\n    x\n    ```", []),
    ("```\r\nx\r\n```\r\n", [["", "x"]]), ("```\na\n```\n```\nb\n```", [["", "a"], ["", "b"]]), ("```\nбез конца", []),
])
def test_where_markdown_has_code(page, text, codes):  # noqa: F811
    assert page.evaluate("(text) => CodeText.split(text).filter((part) => part.fence).map((part) => [part.info, part.code])", text) == codes


def test_a_long_text_is_read_at_once(page):  # noqa: F811
    """The words of a message are looked through at every key, a pasted log of a megabyte too."""
    took = page.evaluate("""() => { const line = 'select a line of a long log, with words and no end; {', long = Array(20000).fill(line).join('\\n'), many = Array(3000).fill('```\\nx\\n```').join('\\n');
      return [() => CodeText.guess(long), () => CodeText.looksLikeCode(long), () => CodeText.split(long), () => CodeText.split(many), () => CodeText.inFence(long), () => CodeText.split('```\\n' + long)]
        .map((work) => { const at = performance.now(); work(); return performance.now() - at; }); }""")
    assert max(took) < 250, took
