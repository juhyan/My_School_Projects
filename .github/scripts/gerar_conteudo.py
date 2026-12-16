import json
import os
import re
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API_KEY = os.environ["GEMINI_API_KEY"]
TEMA = os.environ["TEMA"].strip()
DETALHES = os.environ.get("DETALHES", "").strip()

PROMPT = f"""
Crie um artigo/ideia bem estruturado em português sobre o tema: "{TEMA}".
Instruções adicionais: {DETALHES or "Nenhuma"}.

Retorne APENAS um JSON válido com as chaves:
- "title": título atrativo do texto
- "slug": identificador curto em minúsculas sem acentos separado por hífens
- "summary": resumo de 1 a 2 frases
- "content_html": corpo do artigo em HTML semântico (use apenas h2, h3, p, ul, li, pre, code, blockquote)
"""

url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
payload = {
    "contents": [{"parts": [{"text": PROMPT}]}],
    "generationConfig": {"responseMimeType": "application/json"},
}

req = urllib.request.Request(
    url,
    data=json.dumps(payload).encode("utf-8"),
    headers={
        "Content-Type": "application/json",
        "x-goog-api-key": API_KEY,
    },
    method="POST",
)

with urllib.request.urlopen(req, timeout=60) as resp:
    data = json.loads(resp.read().decode("utf-8"))

raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
artigo = json.loads(raw_text)

hoje = datetime.now(timezone.utc).strftime("%Y-%m-%d")
slug = re.sub(r"[^a-z0-9-]+", "-", artigo["slug"].lower()).strip("-") or "post"
arquivo_relativo = f"posts/{hoje}-{slug}.html"

# 1. Cria a pasta posts/ (se não existir) e salva a página da ideia
Path("posts").mkdir(exist_ok=True)

html_pagina = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{artigo['title']}</title>
  <style>
    body {{ font-family: system-ui, sans-serif; max-width: 720px; margin: 3rem auto; padding: 0 1rem; line-height: 1.6; color: #1f2937; }}
    a {{ color: #2563eb; text-decoration: none; }}
    .meta {{ color: #6b7280; font-size: 0.9rem; margin-bottom: 2rem; }}
  </style>
</head>
<body>
  <p><a href="../index.html">← Voltar para todas as ideias</a></p>
  <h1>{artigo['title']}</h1>
  <div class="meta">Publicado em {hoje}</div>
  <article>{artigo['content_html']}</article>
</body>
</html>
"""
Path(arquivo_relativo).write_text(html_pagina, encoding="utf-8")

# 2. Cria ou atualiza o catálogo posts.json na raiz
indice_path = Path("posts.json")
indice = json.loads(indice_path.read_text(encoding="utf-8")) if indice_path.exists() else []
indice.insert(0, {
    "title": artigo["title"],
    "summary": artigo["summary"],
    "date": hoje,
    "url": arquivo_relativo,
})
indice_path.write_text(json.dumps(indice, ensure_ascii=False, indent=2), encoding="utf-8")

github_output = os.environ.get("GITHUB_OUTPUT")
if github_output:
    with open(github_output, "a", encoding="utf-8") as f:
        f.write(f"post_url={arquivo_relativo}\n")