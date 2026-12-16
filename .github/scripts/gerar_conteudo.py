#!/usr/bin/env python3
"""
Gera um documento HTML de "Mapa e Gerenciamento de Riscos" (pronto para web e PDF)
usando a API REST do Google Gemini e atualiza o catálogo posts.json.
"""

from __future__ import annotations

import html
import json
import os
import re
import sys
import unicodedata
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
TEMA = os.environ.get("TEMA", "").strip()
DETALHES = os.environ.get("DETALHES", "").strip()
ORGAO = os.environ.get("ORGAO", "").strip()
RESPONSAVEIS = os.environ.get("RESPONSAVEIS", "").strip()


def slugify(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    return slug[:60] or "mapa-de-riscos"


def normalizar_nivel(valor: str) -> str:
    v = unicodedata.normalize("NFKD", str(valor or "")).encode("ascii", "ignore").decode("ascii").strip().lower()
    if v.startswith("alt"):
        return "Alta"
    if v.startswith("med"):
        return "Média"
    return "Baixa"


def validar_ambiente() -> None:
    if not API_KEY:
        print(
            "ERRO: A variável de ambiente GEMINI_API_KEY está vazia ou não foi configurada.\n"
            "Verifique em: Settings > Secrets and variables > Actions > Repository secrets\n"
            "se existe um secret com o nome exato 'GEMINI_API_KEY' (e não apenas em Environment secrets).",
            file=sys.stderr,
        )
        sys.exit(1)

    if not TEMA:
        print("ERRO: A variável de ambiente TEMA está vazia.", file=sys.stderr)
        sys.exit(1)


def chamar_gemini(prompt: str) -> dict:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"

    response_schema = {
        "type": "OBJECT",
        "properties": {
            "titulo": {"type": "STRING"},
            "slug": {"type": "STRING"},
            "resumo": {"type": "STRING"},
            "tags": {"type": "ARRAY", "items": {"type": "STRING"}},
            "orgao": {"type": "STRING"},
            "subtitulo_orgao": {"type": "STRING"},
            "objeto": {"type": "STRING"},
            "fases": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "nome": {"type": "STRING"},
                        "riscos": {
                            "type": "ARRAY",
                            "items": {
                                "type": "OBJECT",
                                "properties": {
                                    "numero": {"type": "STRING"},
                                    "titulo": {"type": "STRING"},
                                    "probabilidade": {
                                        "type": "STRING",
                                        "enum": ["Baixa", "Média", "Alta"],
                                    },
                                    "impacto": {
                                        "type": "STRING",
                                        "enum": ["Baixa", "Média", "Alta"],
                                    },
                                    "causas": {
                                        "type": "ARRAY",
                                        "items": {"type": "STRING"},
                                    },
                                    "danos": {
                                        "type": "ARRAY",
                                        "items": {"type": "STRING"},
                                    },
                                    "acoes_preventivas": {
                                        "type": "ARRAY",
                                        "items": {"type": "STRING"},
                                    },
                                    "responsavel": {"type": "STRING"},
                                },
                                "required": [
                                    "numero",
                                    "titulo",
                                    "probabilidade",
                                    "impacto",
                                    "causas",
                                    "danos",
                                    "acoes_preventivas",
                                    "responsavel",
                                ],
                            },
                        },
                    },
                    "required": ["nome", "riscos"],
                },
            },
            "responsaveis_analise": {
                "type": "ARRAY",
                "items": {"type": "STRING"},
            },
        },
        "required": [
            "titulo",
            "slug",
            "resumo",
            "tags",
            "objeto",
            "fases",
        ],
    }

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": response_schema,
            "temperature": 0.4,
        },
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": API_KEY,
            "User-Agent": "MySchoolProjects-GeminiActions/1.0",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        corpo_erro = e.read().decode("utf-8", errors="replace")
        print(f"ERRO HTTP {e.code} ({e.reason}) ao chamar a API do Gemini.", file=sys.stderr)
        print("Detalhes retornados pela API:", file=sys.stderr)
        print(corpo_erro, file=sys.stderr)
        if e.code == 403:
            print(
                "\nCausas mais comuns para HTTP 403 Forbidden no Gemini:\n"
                "1. Chave de API revogada ou marcada como vazada (leaked) — gere uma nova no Google AI Studio.\n"
                "2. Restrições na chave (HTTP referrers ou IPs permitidos) bloqueando os runners do GitHub Actions.\n"
                "3. Generative Language API desativada no projeto Google Cloud associado à chave.\n"
                "4. Secret GEMINI_API_KEY vazio, com espaços extras ou configurado em Environment diferente.",
                file=sys.stderr,
            )
        sys.exit(1)
    except urllib.error.URLError as e:
        print(f"ERRO de conexão ao chamar a API do Gemini: {e.reason}", file=sys.stderr)
        sys.exit(1)

    try:
        raw_text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
    except (KeyError, IndexError, TypeError) as exc:
        print(f"ERRO: Resposta inesperada da API do Gemini: {json.dumps(data, ensure_ascii=False)}", file=sys.stderr)
        raise SystemExit(1) from exc

    # Remove eventuais cercas ```json ... ``` por segurança
    if raw_text.startswith("```"):
        raw_text = re.sub(r"^```(?:json)?\s*", "", raw_text)
        raw_text = re.sub(r"\s*```$", "", raw_text)

    return json.loads(raw_text)


def renderizar_lista_texto(itens: list[str]) -> str:
    limpos = [str(i).strip() for i in (itens or []) if str(i).strip()]
    if not limpos:
        return "<p>Não especificado.</p>"
    if len(limpos) == 1:
        return f"<p>{html.escape(limpos[0])}</p>"
    lis = "".join(f"<li>{html.escape(item)}</li>" for item in limpos)
    return f"<ul>{lis}</ul>"


def renderizar_risco(risco: dict, indice_fallback: int) -> str:
    numero = str(risco.get("numero") or f"{indice_fallback:02d}").strip()
    if numero.isdigit():
        numero = f"{int(numero):02d}"
    titulo = html.escape(str(risco.get("titulo") or "Risco identificado").strip())
    prob = normalizar_nivel(risco.get("probabilidade", "Baixa"))
    imp = normalizar_nivel(risco.get("impacto", "Média"))

    causas_html = renderizar_lista_texto(risco.get("causas", []))
    danos_html = renderizar_lista_texto(risco.get("danos", []))
    acoes_html = renderizar_lista_texto(risco.get("acoes_preventivas", []))
    responsavel = html.escape(str(risco.get("responsavel") or "Equipe de Planejamento / Unidade Requisitante").strip())

    def mark(atual: str, esperado: str) -> str:
        return "X" if atual == esperado else ""

    return f"""
    <section class="risk-block">
      <table class="risk-matrix">
        <colgroup>
          <col style="width: 31%;" />
          <col style="width: 11.5%;" />
          <col style="width: 11.5%;" />
          <col style="width: 11.5%;" />
          <col style="width: 11.5%;" />
          <col style="width: 11.5%;" />
          <col style="width: 11.5%;" />
        </colgroup>
        <thead>
          <tr>
            <th colspan="7" class="risk-banner">RISCO {html.escape(numero)}</th>
          </tr>
          <tr>
            <th colspan="7" class="risk-title">{titulo}</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th class="metric-label">Probabilidade:</th>
            <td class="level-name">Baixa</td>
            <td class="level-mark">{mark(prob, "Baixa")}</td>
            <td class="level-name">Média</td>
            <td class="level-mark">{mark(prob, "Média")}</td>
            <td class="level-name">Alta</td>
            <td class="level-mark">{mark(prob, "Alta")}</td>
          </tr>
          <tr>
            <th class="metric-label">Impacto:</th>
            <td class="level-name">Baixa</td>
            <td class="level-mark">{mark(imp, "Baixa")}</td>
            <td class="level-name">Média</td>
            <td class="level-mark">{mark(imp, "Média")}</td>
            <td class="level-name">Alta</td>
            <td class="level-mark">{mark(imp, "Alta")}</td>
          </tr>
        </tbody>
      </table>

      <table class="risk-details">
        <colgroup>
          <col style="width: 15%;" />
          <col style="width: 50%;" />
          <col style="width: 15%;" />
          <col style="width: 20%;" />
        </colgroup>
        <tbody>
          <tr>
            <th class="field-label">CAUSA</th>
            <td colspan="3" class="field-content">{causas_html}</td>
          </tr>
          <tr>
            <th class="field-label">DANO</th>
            <td colspan="3" class="field-content">{danos_html}</td>
          </tr>
          <tr>
            <th class="field-label">AÇÃO PREVENTIVA</th>
            <td class="field-content">{acoes_html}</td>
            <th class="field-label">RESPONSÁVEL</th>
            <td class="field-content responsible-cell">{responsavel}</td>
          </tr>
        </tbody>
      </table>
    </section>
"""


def renderizar_html_documento(doc: dict, data_iso: str) -> str:
    titulo_doc = html.escape(str(doc.get("titulo") or TEMA).strip())
    resumo_doc = html.escape(str(doc.get("resumo") or "").strip())
    orgao = html.escape(str(ORGAO or doc.get("orgao") or "Administração Pública / Órgão Requisitante").strip())
    subtitulo_orgao = html.escape(
        str(doc.get("subtitulo_orgao") or "Gerenciamento de Riscos — Lei nº 14.133/2021").strip()
    )
    objeto = html.escape(str(doc.get("objeto") or TEMA).strip())
    data_br = datetime.strptime(data_iso, "%Y-%m-%d").strftime("%d/%m/%Y")

    fases_html_parts: list[str] = []
    for fase in doc.get("fases", []):
        nome_fase = html.escape(str(fase.get("nome") or "Fase de Análise").strip())
        riscos = fase.get("riscos", []) or []
        riscos_html = "".join(renderizar_risco(r, idx + 1) for idx, r in enumerate(riscos))
        fases_html_parts.append(
            f"""
    <section class="phase-section">
      <table class="meta-table phase-header">
        <colgroup>
          <col style="width: 23%;" />
          <col style="width: 77%;" />
        </colgroup>
        <tbody>
          <tr>
            <th>FASE DE ANÁLISE</th>
            <td><strong>{nome_fase}</strong></td>
          </tr>
        </tbody>
      </table>
      {riscos_html}
    </section>
"""
        )

    responsaveis_lista = doc.get("responsaveis_analise") or []
    if RESPONSAVEIS:
        responsaveis_lista = [r.strip() for r in RESPONSAVEIS.split(";") if r.strip()]
    if not responsaveis_lista:
        responsaveis_lista = ["Equipe de Planejamento da Contratação"]

    responsaveis_html = "".join(
        f"<p class=\"signer\">{html.escape(str(nome).strip())}</p>" for nome in responsaveis_lista if str(nome).strip()
    )

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="description" content="{resumo_doc}" />
  <title>{titulo_doc} — Mapa e Gerenciamento de Riscos</title>
  <style>
    :root {{
      --primary: #12489f;
      --primary-dark: #0b3270;
      --header-tint: #b8cfe9;
      --border: #334155;
      --text: #111827;
      --muted: #475569;
      --bg-page: #e5e7eb;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: "Segoe UI", Calibri, Arial, sans-serif;
      background: var(--bg-page);
      color: var(--text);
      line-height: 1.45;
      font-size: 13.5px;
    }}
    .toolbar {{
      max-width: 900px;
      margin: 1rem auto 0;
      padding: 0 1rem;
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 1rem;
      flex-wrap: wrap;
    }}
    .toolbar a {{
      color: var(--primary);
      text-decoration: none;
      font-weight: 600;
    }}
    .toolbar a:hover {{ text-decoration: underline; }}
    .btn-print {{
      background: var(--primary);
      color: #fff;
      border: none;
      border-radius: 6px;
      padding: 0.5rem 1rem;
      font-size: 0.9rem;
      font-weight: 600;
      cursor: pointer;
    }}
    .btn-print:hover {{ background: var(--primary-dark); }}
    .document-sheet {{
      max-width: 900px;
      margin: 1rem auto 2.5rem;
      background: #ffffff;
      box-shadow: 0 8px 30px rgba(15, 23, 42, 0.12);
      border-radius: 4px;
      overflow: hidden;
    }}
    .doc-banner {{
      background: linear-gradient(120deg, var(--primary-dark) 0%, var(--primary) 60%, #1d63c6 100%);
      color: #ffffff;
      padding: 1.15rem 2rem;
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 1rem;
      flex-wrap: wrap;
      border-bottom: 4px solid #38bdf8;
    }}
    .doc-banner .org {{
      font-size: 1.05rem;
      font-weight: 700;
      letter-spacing: 0.02em;
    }}
    .doc-banner .sub {{
      font-size: 0.85rem;
      opacity: 0.9;
    }}
    .doc-banner .date-badge {{
      font-size: 0.82rem;
      background: rgba(255, 255, 255, 0.16);
      padding: 0.25rem 0.65rem;
      border-radius: 999px;
      white-space: nowrap;
    }}
    .doc-body {{
      padding: 1.75rem 2.25rem 2rem;
    }}
    h1.doc-title {{
      text-align: center;
      font-size: 1.2rem;
      letter-spacing: 0.04em;
      margin: 0 0 1.4rem;
      text-transform: uppercase;
      color: #0f172a;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      margin-bottom: 1.1rem;
    }}
    th, td {{
      border: 1px solid var(--border);
      padding: 0.5rem 0.65rem;
      vertical-align: middle;
    }}
    .meta-table th {{
      text-align: left;
      font-weight: 700;
      background: #f8fafc;
      text-transform: uppercase;
      font-size: 0.88rem;
    }}
    .meta-table td {{
      text-align: justify;
    }}
    .phase-header {{
      margin-top: 1.6rem;
    }}
    .risk-block {{
      margin-bottom: 1.5rem;
      break-inside: avoid;
      page-break-inside: avoid;
    }}
    .risk-matrix {{
      margin-bottom: 0.5rem;
    }}
    .risk-banner {{
      background: var(--header-tint);
      text-align: center;
      font-weight: 700;
      font-size: 0.95rem;
      letter-spacing: 0.03em;
    }}
    .risk-title {{
      background: #ffffff;
      text-align: center;
      font-weight: 700;
      font-size: 0.94rem;
    }}
    .metric-label {{
      text-align: center;
      font-weight: 700;
      background: #ffffff;
    }}
    .level-name {{
      text-align: center;
      font-weight: 700;
    }}
    .level-mark {{
      text-align: center;
      font-weight: 800;
      color: var(--primary-dark);
      font-size: 0.98rem;
    }}
    .field-label {{
      background: var(--header-tint);
      text-align: center;
      font-weight: 700;
      font-size: 0.85rem;
      text-transform: uppercase;
    }}
    .field-content {{
      text-align: justify;
      vertical-align: top;
    }}
    .field-content p {{
      margin: 0 0 0.45rem;
    }}
    .field-content p:last-child {{
      margin-bottom: 0;
    }}
    .field-content ul {{
      margin: 0;
      padding-left: 1.2rem;
    }}
    .field-content li {{
      margin-bottom: 0.35rem;
    }}
    .field-content li:last-child {{
      margin-bottom: 0;
    }}
    .responsible-cell {{
      text-align: center;
      vertical-align: middle;
      font-weight: 500;
    }}
    .conclusion {{
      margin-top: 1.75rem;
      text-align: justify;
      break-inside: avoid;
    }}
    .scales-table {{
      margin-top: 1rem;
      break-inside: avoid;
    }}
    .scales-table th.scale-head {{
      background: var(--header-tint);
      text-align: center;
      font-weight: 700;
    }}
    .scales-table td.scale-level {{
      text-align: center;
      font-weight: 700;
      width: 14%;
    }}
    .scales-table td.scale-desc {{
      text-align: center;
      width: 36%;
    }}
    .signers {{
      margin-top: 1.5rem;
      break-inside: avoid;
    }}
    .signers-title {{
      font-weight: 600;
      margin-bottom: 0.65rem;
    }}
    .signer {{
      margin: 0.35rem 0;
      font-weight: 500;
    }}
    .doc-footer {{
      border-top: 3px solid var(--primary);
      padding: 0.75rem 2rem;
      text-align: center;
      font-size: 0.78rem;
      color: var(--primary-dark);
      font-weight: 600;
      background: #f8fafc;
    }}
    @media (max-width: 680px) {{
      .doc-body {{ padding: 1.2rem 0.9rem; }}
      body {{ font-size: 12.5px; }}
      th, td {{ padding: 0.35rem 0.4rem; }}
    }}
    @media print {{
      body {{ background: #ffffff; font-size: 11pt; }}
      .toolbar {{ display: none; }}
      .document-sheet {{
        max-width: none;
        margin: 0;
        box-shadow: none;
        border-radius: 0;
      }}
      .doc-body {{ padding: 1rem 0.5rem; }}
      * {{
        -webkit-print-color-adjust: exact !important;
        print-color-adjust: exact !important;
      }}
    }}
  </style>
</head>
<body>
  <div class="toolbar">
    <a href="../index.html">&larr; Voltar para todos os documentos</a>
    <button class="btn-print" type="button" onclick="window.print()">Imprimir / Salvar PDF</button>
  </div>

  <main class="document-sheet">
    <header class="doc-banner">
      <div>
        <div class="org">{orgao}</div>
        <div class="sub">{subtitulo_orgao}</div>
      </div>
      <div class="date-badge">Emitido em {data_br}</div>
    </header>

    <div class="doc-body">
      <h1 class="doc-title">MAPA E GERENCIAMENTO DE RISCOS</h1>

      <table class="meta-table">
        <colgroup>
          <col style="width: 18%;" />
          <col style="width: 82%;" />
        </colgroup>
        <tbody>
          <tr>
            <th>OBJETO</th>
            <td>{objeto}</td>
          </tr>
        </tbody>
      </table>

      {"".join(fases_html_parts)}

      <section class="conclusion">
        <p>
          Este estudo identificou as hipóteses dos riscos na contratação, avaliou e mitigou possíveis
          obstáculos e problemas que podem surgir durante a fase preliminar, fase externa de divulgação
          e seleção do fornecedor, além de mensurar hipóteses de problemas durante a execução contratual.
        </p>
        <p>
          Este Mapa de Riscos deverá ser revisado periodicamente, acompanhado pelos Gestor e Fiscal de
          contrato, adaptando-o para suprir as necessidades de contingências aqui omissas e não observadas
          preliminarmente, contudo, sem alterar as restrições e previsões contratuais anteriormente impostas.
        </p>
      </section>

      <table class="scales-table">
        <thead>
          <tr>
            <th colspan="2" class="scale-head">Escala de Probabilidade</th>
            <th colspan="2" class="scale-head">Escala de Impacto</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td class="scale-level">Baixa</td>
            <td class="scale-desc"><strong>Pequena</strong> possibilidade de ocorrer.</td>
            <td class="scale-level">Alta</td>
            <td class="scale-desc">Poderá comprometer o alcance <strong>total do objetivo do processo.</strong></td>
          </tr>
          <tr>
            <td class="scale-level">Média</td>
            <td class="scale-desc"><strong>Provável</strong> que ocorra em <strong>várias circunstâncias.</strong></td>
            <td class="scale-level">Média</td>
            <td class="scale-desc">Poderá comprometer o alcance de <strong>parte relevante do objetivo do processo.</strong></td>
          </tr>
          <tr>
            <td class="scale-level">Alta</td>
            <td class="scale-desc"><strong>Deve</strong> ocorrer em algum momento.</td>
            <td class="scale-level">Baixa</td>
            <td class="scale-desc">Poderá comprometer o alcance de <strong>parte não relevante do objetivo do processo.</strong></td>
          </tr>
        </tbody>
      </table>

      <section class="signers">
        <div class="signers-title">Responsável pela Análise:</div>
        {responsaveis_html}
      </section>
    </div>

    <footer class="doc-footer">
      {orgao} &bull; Documento de Gerenciamento de Riscos (Lei nº 14.133/2021)
    </footer>
  </main>
</body>
</html>
"""


def main() -> None:
    validar_ambiente()

    prompt = f"""
Você é um especialista em contratações públicas brasileiras (Lei nº 14.133/2021 e IN SEGES/ME nº 65/2021) e gestão de riscos.
Elabore um documento técnico completo de "MAPA E GERENCIAMENTO DE RISCOS" em português do Brasil para o tema/objeto abaixo.

Tema / Objeto da Contratação:
"{TEMA}"

Instruções adicionais / Contexto:
{DETALHES or "Elabore uma análise completa, técnica e realista adequada à administração pública."}

Órgão/Secretaria (se informado):
{ORGAO or "Infira a partir do contexto ou utilize uma denominação institucional adequada."}

Responsáveis pela análise (se informado):
{RESPONSAVEIS or "Informe perfis técnicos compatíveis (ex.: Equipe de Planejamento da Contratação)."}

Regras obrigatórias de estrutura:
1. Organize o documento em 3 fases de análise:
   - "Planejamento da Contratação" (com 4 a 7 riscos numerados de 01 em diante, cobrindo prazos/planejamento, levantamento de mercado, requisitos da contratação, levantamento de quantidades, definição da solução, adequação do ambiente e pesquisa de preços conforme aplicável ao objeto);
   - "Fase interna com implicações na fase externa (Seleção do Fornecedor)" (com 1 a 2 riscos, começando em 01, como critérios de seleção/habilitação do fornecedor);
   - "Execução do Contrato: Gestão do contrato" (com 3 a 4 riscos, começando em 01, como falta de designação oficial dos fiscais, insuficiência de tempo para fiscalização, recebimento temporário e recebimento definitivo).
2. Para cada risco, preencha com rigor técnico:
   - probabilidade: "Baixa", "Média" ou "Alta"
   - impacto: "Baixa", "Média" ou "Alta"
   - causas: lista clara e objetiva de causas
   - danos: lista clara e objetiva de danos potenciais
   - acoes_preventivas: lista prática e detalhada de ações preventivas/controles
   - responsavel: setor ou papel responsável pela ação preventiva
3. Preencha "titulo" (título curto do mapa de riscos), "slug" (minúsculas sem acentos separadas por hífens), "resumo" (1 a 2 frases), "tags" (3 a 5 tags relevantes) e "objeto" (descrição formal completa do objeto da contratação).
""".strip()

    print(f"Chamando Gemini ({MODEL}) para gerar Mapa de Riscos: {TEMA}")
    doc = chamar_gemini(prompt)

    hoje = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    slug = slugify(doc.get("slug") or doc.get("titulo") or TEMA)
    arquivo_relativo = f"posts/{hoje}-{slug}.html"

    Path("posts").mkdir(exist_ok=True)
    html_pagina = renderizar_html_documento(doc, hoje)
    Path(arquivo_relativo).write_text(html_pagina, encoding="utf-8")

    indice_path = Path("posts.json")
    indice = []
    if indice_path.exists():
        conteudo_json = indice_path.read_text(encoding="utf-8").strip()
        if conteudo_json:
            indice = json.loads(conteudo_json)

    indice = [item for item in indice if item.get("arquivo", item.get("url")) != arquivo_relativo]
    tags = [str(t).strip() for t in (doc.get("tags") or []) if str(t).strip()]

    indice.insert(
        0,
        {
            "titulo": str(doc.get("titulo") or TEMA).strip(),
            "resumo": str(doc.get("resumo") or "").strip(),
            "data": hoje,
            "slug": slug,
            "arquivo": arquivo_relativo,
            "tags": tags,
        },
    )
    indice_path.write_text(json.dumps(indice, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as f:
            f.write(f"post_url={arquivo_relativo}\n")

    print(f"Mapa de Riscos gerado com sucesso: {arquivo_relativo}")


if __name__ == "__main__":
    main()
