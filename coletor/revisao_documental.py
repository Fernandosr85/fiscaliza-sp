"""Documentary evidence for the PNCP x SOF validation sheets (rules in VALIDACAO.md, section 5.4).

Given a review sheet (restricted: it lists the SOF candidates) and the documents read by
documentos_extrair.py, this module finds, for every row and every SOF candidate, where an official
document states the candidate's contract number with its year, and checks the same document for the
process number, the supplier CNPJ, the value, the kind of document and a signature mark. It then
PROPOSES a decision per row; it never signs a review (revisor and data_revisao stay untouched).

Decision rules (the reviewer's rules, applied conservatively):
  <cod>                   exactly one numbered candidate has strong evidence: its number with the
                          same sequence AND year, in a contract-type document (termo de contrato,
                          extrato, termo aditivo, apostila) of this contract, with the process or the
                          CNPJ in the same document, no unexplained value conflict, and not a draft.
                          The value alone, the CNPJ alone or the process alone never suffice.
  indeterminado           evidence exists but is inconclusive: more than one candidate supported,
                          number found only with another year, only in a draft or a purchase document,
                          or the contract document states a different value with no amendment.
  pendente_sem_documento  no readable document of this contract states any candidate's number.
Previous decisions are kept and compared: an earlier 'indeterminado' stays unless the user's reason
for it is resolved by a person; an earlier code with no confirmation here is reported, not removed.

Descriptions are built only from structured fields (kind, page, number, year, process, CNPJ, value),
never by copying document text, because documents print personal data.
"""
import argparse
import csv
import json
import re
import sys
import unicodedata
from urllib.parse import urlparse
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import privacy_gate  # noqa: E402

REVIEW = ["codigo_sof_correto", "evidencia_url", "evidencia_descricao", "observacao"]
CONTRACT_KINDS = ("termo_contrato", "extrato", "termo_aditivo", "apostila")
KIND_LABEL = {"termo_contrato": "Termo de contrato", "extrato": "Extrato", "termo_aditivo": "Termo aditivo",
              "apostila": "Apostila", "minuta": "Minuta", "edital": "Edital", "termo_referencia": "Termo de referência",
              "ata": "Ata", "nota_empenho": "Nota de empenho", "ratificacao": "Despacho/ratificação",
              "proposta": "Proposta", "outro": "Documento"}
KIND_RULES = [  # (kind, title/first-page patterns); order matters: drafts first
    ("minuta", r"\bminuta\b"),
    ("termo_aditivo", r"\b(termo\s+aditivo|aditamento|termo\s+de\s+aditamento|\d+\s*[ºo°]?\s*t\.?\s*a\b)"),
    ("apostila", r"\bapostil"),
    ("extrato", r"\bextrato\b"),
    ("termo_contrato", r"\b(termo\s+de\s+contrato|contrato\s+n|instrumento\s+contratual|contrato\s+de\s+presta)"),
    ("nota_empenho", r"\bnota\s+de\s+empenho\b"),
    ("ata", r"\bata\s+de\s+registro|\bata\b"),
    ("termo_referencia", r"\btermo\s+de\s+refer[êe]ncia\b"),
    ("edital", r"\bedital\b"),
    ("ratificacao", r"\b(ratifica|despacho|autoriza[çc][ãa]o)"),
    ("proposta", r"\bproposta\b"),
]
SIGNED = re.compile(r"assinad[oa]\s+(eletronicamente|digitalmente)|documento\s+assinado|assinatura\s+eletr[ôo]nica|"
                    r"c[óo]digo\s+verificador|sei\s*n[ºo°]", re.I)
NUMBER_CONTEXT = re.compile(r"(contrato|termo|instrumento|extrato|aditamento|aditivo|apostila|n[º°o.]|nº|ajuste)", re.I)
YEAR_MAX = 2099


ZERO_WIDTH = "\u200b\u200c\u200d\u2060\ufeff\u00ad"
SOURCE_HOSTS = {"contratos.comprasnet.gov.br": "Contratos.gov.br", "sei.prefeitura.sp.gov.br": "SEI da Prefeitura",
                "prefeitura.sp.gov.br": "site da Prefeitura", "capital.sp.gov.br": "site da Prefeitura"}


def source_label(url: str) -> str:
    """Where a document was published: PNCP, or the host it was fetched from (Contratos.gov.br, agency site)."""
    host = (urlparse(url or "").hostname or "").lower()
    if not host or host == "pncp.gov.br" or host.endswith(".pncp.gov.br"):
        return "PNCP"
    return SOURCE_HOSTS.get(host, host)


def normalise(s: str) -> str:
    s = "".join(str(unicodedata.decimal(c)) if c.isdecimal() and not c.isascii() else c for c in s or "")
    s = s.translate(dict.fromkeys(map(ord, "‐‑‒–—―−"), "-")).translate(dict.fromkeys(map(ord, "  "), " "))
    s = s.translate(dict.fromkeys(map(ord, ZERO_WIDTH)))  # 'N\u200bº 098/S\u200bMSUB/2026' in SEI exports
    return re.sub(r"[ \t]+", " ", s)


def plain(s: str) -> str:
    """Lower case without accents, for keyword rules."""
    return "".join(c for c in unicodedata.normalize("NFD", (s or "").lower()) if unicodedata.category(c) != "Mn")


# --------------------------------------------------------------------------- contract numbers

def parse_number(value: str):
    """(sequence, year or None, tags) of a contract number as written in PNCP or SOF.

    '02168-2026-PE/EM' -> (2168, 2026, {'PE','EM'})   '001/CRSO/2025' -> (1, 2025, {'CRSO'})
    '2024/7504 - IG'   -> (7504, 2024, {'IG'})        '141/024/EM'    -> (141, 2024, {'EM'})
    '00052'            -> (52, None, set())           '(sem número)'  -> None"""
    text = normalise(value or "")
    groups = re.findall(r"\d+", text)
    if not groups:
        return None
    tags = {t.upper() for t in re.findall(r"[A-Za-z][A-Za-z\-]*", text) if t.upper() not in ("N", "NO", "Nº")}
    def year_of(g):
        if len(g) == 4 and 2000 <= int(g) <= YEAR_MAX:
            return int(g)
        if len(g) == 3 and g.startswith("0"):  # '024' written for 2024
            return 2000 + int(g)
        return None
    later = [year_of(g) for g in groups[1:] if year_of(g)]
    if later:
        return int(groups[0]), later[-1], tags
    if len(groups) > 1 and len(groups[0]) == 4 and year_of(groups[0]):
        return int(groups[1]), int(groups[0]), tags
    return int(groups[0]), None, tags


def number_hits(text: str, seq: int, year, tags=frozenset(), unit_word=False):
    """Occurrences of a contract number in a text: list of (start, year found or None, in_context).

    A sequence counts only as a whole number (leading zeros allowed) followed by a year or by one of the
    number's own tags, with nothing in between but separators, those tags and, for sequences of 100 or
    more, the word 'de' ('contrato nº 2168 de 2026'). Year-first numbers ('2024/7504') are also read.
    Bare small numbers never count ('item 1', 'Lei nº 14.133, de 1º de abril de 2021')."""
    hits = []
    # parts of the number's own compound tags count too ('SMC-G' lets '/SMC-G/' through, 'G' included)
    allowed = {t for t in tags if len(t) >= 2} | {p for t in tags if "-" in t for p in t.split("-") if p} | \
        {t.replace("-", "") for t in tags if "-" in t} | ({"DE"} if seq >= 100 else set())  # 'SUB-CS' as 'SUBCS'

    for m in re.finditer(rf"(?<![\d.,])0*{seq}(?!\d)", text):
        window = text[m.end():m.end() + 24]
        with_year = re.match(r"(?P<gap>[^\d\n]{0,16}?)(?P<y>\d{4}|0\d{2})(?!\d)", window)
        gap = with_year.group("gap") if with_year else re.match(r"[^\d\n]{0,16}", window).group()
        words = {w.upper() for w in re.findall(r"[A-Za-z]+", gap)}
        # unit_word: the SOF number carries no unit tag ('025/2026') while documents write the unit
        # ('25/SMPED/2026'); one extra word of 3+ letters is then accepted between sequence and year
        extra = words - allowed
        gap_ok = bool(re.fullmatch(r"[\s/\-.ºª°]*(?:[A-Za-z\-]+[\s/\-.]*){0,3}", gap)) and \
            (not extra or (unit_word and len(extra) == 1 and len(next(iter(extra))) >= 3))
        found_year = None
        if with_year and gap_ok:
            y = with_year.group("y")
            found_year = int(y) if len(y) == 4 else 2000 + int(y)
            if not 2000 <= found_year <= YEAR_MAX:
                found_year = None
        tag_adjacent = bool(re.match(r"[\s/\-.]*([A-Za-z]+)", gap)) and \
            (re.match(r"[\s/\-.]*([A-Za-z]+)", gap).group(1).upper() in {t for t in tags if len(t) >= 2})
        if found_year is None and not tag_adjacent:
            continue
        before = text[max(0, m.start() - 45):m.start()]
        hits.append((m.start(), found_year, bool(NUMBER_CONTEXT.search(before)) or tag_adjacent))
    first = re.compile(rf"(?<!\d)(?P<y>20\d\d)\s*/\s*0*{seq}(?!\d)")
    for m in first.finditer(text):
        hits.append((m.start(), int(m.group("y")), True))
    return hits


# --------------------------------------------------------------------------- other identifiers

def digits_pattern(digits: str, allow_last_diff=False) -> re.Pattern:
    body = r"[\s./\-]?".join(re.escape(d) for d in (digits[:-1] if allow_last_diff else digits))
    tail = r"[\s./\-]?\d" if allow_last_diff else ""
    return re.compile(rf"(?<!\d){body}{tail}(?!\d)")


def process_status(text: str, processo: str) -> str:
    d = re.sub(r"\D", "", processo or "")
    if len(d) < 10:
        return "nao_informado"
    if digits_pattern(d).search(text):
        return "conferido"
    if digits_pattern(d, allow_last_diff=True).search(text):
        return "digito_final_diferente"
    return "nao_localizado"


def cnpj_found(text: str, cnpj: str) -> bool:
    d = re.sub(r"\D", "", cnpj or "")
    return len(d) == 14 and bool(digits_pattern(d).search(text))


def money_variants(value: str) -> list:
    v = (value or "").strip()
    if not re.fullmatch(r"[\d.]+,\d{2}", v):
        return []
    return list(dict.fromkeys([v, v.replace(".", "")]))


def value_status(text: str, values: list) -> str:
    vs = [v for v in values if v]
    if not vs:
        return "nao_informado"
    for v in vs:
        if re.search(rf"(?<![\d.,]){re.escape(v)}(?![\d,])", text):
            return "conferido"
    return "nao_localizado"


def document_kind(doc: dict, first_page: str) -> str:
    head = plain(" ".join([doc.get("titulo", ""), doc.get("tipo_pncp", ""), first_page[:1500]]))
    title = plain(" ".join([doc.get("titulo", ""), doc.get("tipo_pncp", "")]))
    for kind, pattern in KIND_RULES:  # the PNCP title decides when it is explicit
        if re.search(pattern, title):
            return kind
    for kind, pattern in KIND_RULES:
        if re.search(pattern, head):
            return kind
    return "outro"


# --------------------------------------------------------------------------- per row

def parse_candidates(text: str) -> list:
    out = []
    for part in (text or "").split("||"):
        m = re.search(r"cod (\d+) \| nº (.*?) \|.*?principal ([\d.]+,\d{2})", part)
        if m:
            num = m.group(2).strip()
            out.append({"cod": m.group(1), "numero": None if num.startswith("(sem") else num, "principal": m.group(3)})
    return out


def analyse_document(doc: dict, row: dict, cands: list) -> dict:
    pages = doc.get("paginas") or []
    texts = [normalise(p.get("texto", "")) for p in pages]
    full = "\n".join(texts)
    kind = document_kind(doc, texts[0] if texts else "")
    personal = any(privacy_gate.scan_text(t) for t in texts)
    res = {"url": doc.get("url"), "origem": doc.get("origem"), "kind": kind, "status": doc.get("status"),
           "signed": bool(SIGNED.search(full)), "personal": personal,
           "process": process_status(full, row["processo"]), "cnpj": cnpj_found(full, row["cnpj_fornecedor"]),
           "value": value_status(full, money_variants(row["valor_global"])), "ocr": any(p.get("metodo") == "ocr" for p in pages),
           "readable": any(t.strip() for t in texts), "cands": {}}
    for c in cands:
        parsed = parse_number(c["numero"]) if c["numero"] else None
        if not parsed:
            continue
        seq, year, tags = parsed
        if year is None:  # the SOF number has no year: expect the year of the PNCP number, if it has one
            pncp = parse_number(row["numero_contrato_pncp"])
            year = pncp[1] if pncp and pncp[0] == seq else None
        best = None
        untagged = not any(len(t) >= 2 for t in tags)
        for i, t in enumerate(texts):
            for start, fy, ctx in number_hits(t, seq, year, tags, unit_word=untagged):
                same = year is not None and fy == year
                score = (2 if same else 1 if fy is not None else 0) + (1 if ctx else 0)
                if best is None or score > best["score"]:
                    best = {"page": pages[i].get("n", i + 1), "year_found": fy, "same_year": bool(same), "ctx": ctx,
                            "score": score, "method": pages[i].get("metodo"), "untagged": untagged}
        if best:
            best["value"] = value_status(full, money_variants(c["principal"]) + money_variants(row["valor_global"]))
            res["cands"][c["cod"]] = best
    return res


def strong(d: dict, cod: str) -> bool:
    h = d["cands"].get(cod)
    return bool(h and h["same_year"] and h["ctx"] and d["kind"] in CONTRACT_KINDS and d["origem"] in ("contrato", "termo")
                and (d["process"] in ("conferido", "digito_final_diferente") or d["cnpj"])
                and (h["value"] == "conferido" or d["kind"] in ("termo_aditivo", "apostila")))


def describe(d: dict, cod: str, cand: dict) -> str:
    h = d["cands"][cod]
    src = source_label(d.get("url"))
    origin = {"contrato": f"arquivo do contrato no {src}", "termo": f"arquivo de termo aditivo no {src}",
              "compra": f"arquivo da compra de origem no {src}"}.get(d["origem"], src)
    proc = {"conferido": "processo conferido", "digito_final_diferente": "processo com dígito final diferente",
            "nao_localizado": "processo não localizado", "nao_informado": "processo não informado"}[d["process"]]
    val = {"conferido": "valor conferido", "nao_localizado": "valor não localizado no documento",
           "nao_informado": "valor não informado"}[h["value"]]
    year = f"/{h['year_found']}" if h.get("year_found") else " (sem ano no documento)"
    return (f"{KIND_LABEL[d['kind']]} ({origin}, p. {h['page']}{', lida por OCR' if h['method'] == 'ocr' else ''}): "
            f"nº {cand['numero']} localizado com ano{year}; {proc}; CNPJ {'conferido' if d['cnpj'] else 'não localizado'}; "
            f"{val}; {'com marca de assinatura' if d['signed'] else 'sem marca de assinatura'}."
            + (" O número no SOF não traz a sigla da unidade que o documento escreve entre sequencial e ano."
               if h.get("untagged") else ""))


def decide(row: dict, docs: list) -> dict:
    cands = parse_candidates(row["candidatos_sof"])
    numbered = [c for c in cands if c["numero"]]
    analysed = [analyse_document(d, row, cands) for d in docs]
    readable = [a for a in analysed if a["readable"]]
    support = {c["cod"]: [a for a in analysed if strong(a, c["cod"])] for c in numbered}
    supported = [c for c in numbered if support[c["cod"]]]
    weak = {c["cod"]: [a for a in analysed if c["cod"] in a["cands"]] for c in numbered}
    notes, prev = [], (row.get("codigo_sof_correto") or "").strip()
    unnumbered = [c["cod"] for c in cands if not c["numero"]]
    if unnumbered:
        notes.append(f"candidato(s) sem número {', '.join(unnumbered)} não vinculado(s) por documento")
    if any(a["personal"] for a in analysed):
        notes.append("documentos contêm dados pessoais (não transcritos)")
    failed = [a for a in analysed if not a["readable"]]
    if failed:
        notes.append(f"{len(failed)} documento(s) sem texto legível")
    if len(supported) == 1:
        c = supported[0]
        best = sorted(support[c["cod"]], key=lambda a: (a["kind"] != "termo_contrato", a["kind"] != "extrato", a["ocr"]))[0]
        if any(a["process"] == "digito_final_diferente" for a in support[c["cod"]]):
            notes.append("processo no documento com dígito final diferente do PNCP; registrar a correção")
        decision = {"codigo_sof_correto": c["cod"], "evidencia_url": f"{best['url']}#page={best['cands'][c['cod']]['page']}",
                    "evidencia_descricao": describe(best, c["cod"], c), "nivel": "sustentado"}
    elif len(supported) > 1:
        decision = {"codigo_sof_correto": "indeterminado", "evidencia_url": supported[0] and support[supported[0]["cod"]][0]["url"],
                    "evidencia_descricao": "Mais de um candidato numerado aparece em documento do contrato; não há como distinguir.",
                    "nivel": "indeterminado_com_prova"}
    elif cands and not numbered:
        contract_docs = [a for a in readable if a["origem"] in ("contrato", "termo")]
        a = contract_docs[0] if contract_docs else (readable[0] if readable else None)
        pside = (f" O documento do PNCP confirma o lado PNCP (processo {'conferido' if a['process'] == 'conferido' else 'não conferido'}, "
                 f"valor {'conferido' if a['value'] == 'conferido' else 'não conferido'})." if a else "")
        decision = {"codigo_sof_correto": "indeterminado",
                    "evidencia_url": f"{a['url']}#page=1" if a else "",
                    "evidencia_descricao": (f"O SOF não traz número de contrato para o(s) candidato(s) "
                                            f"{', '.join(c['cod'] for c in cands)}; sem número, a identidade não pode ser "
                                            f"demonstrada (processo, CNPJ e valor iguais não bastam)." + pside),
                    "nivel": "sem_numero_no_sof"}
    else:
        partial = [(c, a) for c in numbered for a in weak[c["cod"]]]
        if partial:
            c, a = max(partial, key=lambda ca: (ca[1]["kind"] in CONTRACT_KINDS, ca[1]["cands"][ca[0]["cod"]]["score"]))
            h = a["cands"][c["cod"]]
            why = []
            if not h["same_year"]:
                why.append("número encontrado só com outro ano ou sem ano" if h["year_found"] != parse_number(c["numero"])[1]
                           else "número sem contexto de instrumento")
            if a["kind"] not in CONTRACT_KINDS:
                why.append(f"documento é {KIND_LABEL[a['kind']].lower()}, não instrumento contratual")
            if a["origem"] == "compra":
                why.append("documento da compra de origem")
            if h["value"] != "conferido" and a["kind"] not in ("termo_aditivo", "apostila"):
                why.append("valor do contrato não localizado no documento")
            if a["process"] in ("nao_localizado", "nao_informado") and not a["cnpj"]:
                why.append("nem processo nem CNPJ no mesmo documento")
            decision = {"codigo_sof_correto": "indeterminado", "evidencia_url": f"{a['url']}#page={h['page']}",
                        "evidencia_descricao": f"Indício insuficiente para o candidato {c['cod']}: " + "; ".join(why or ["prova incompleta"]) + ".",
                        "nivel": "indeterminado_com_prova"}
        else:
            decision = {"codigo_sof_correto": "pendente_sem_documento",
                        "evidencia_url": " | ".join(a["url"] for a in analysed[:3]) if analysed else "",
                        "evidencia_descricao": (f"{len(readable)} documento(s) legível(is) de {len(analysed)}; nenhum traz o número "
                                                f"de um candidato com ano em contexto de instrumento." if analysed else
                                                "Nenhum documento publicado no PNCP para este contrato."),
                        "nivel": "sem_documento"}
    # previous decisions: never silently overturned
    if prev == "indeterminado":
        found = (f"esta revisão encontrou: {decision['evidencia_descricao']} ({decision['evidencia_url']})"
                 if decision["codigo_sof_correto"] != "pendente_sem_documento" else "esta revisão não encontrou documento novo")
        notes.insert(0, f"decisão anterior 'indeterminado' mantida até a pessoa conferir o motivo; {found}")
        decision = {**decision, "codigo_sof_correto": "indeterminado", "evidencia_url": row.get("evidencia_url", ""),
                    "evidencia_descricao": row.get("evidencia_descricao", ""), "nivel": "indeterminado_com_prova"}
    elif re.fullmatch(r"\d+", prev):
        if decision["codigo_sof_correto"] == prev:
            notes.insert(0, "confirma a sugestão anterior com documento do PNCP")
        elif decision["nivel"] == "sustentado":
            notes.insert(0, f"DIVERGE da sugestão anterior {prev}; conferir")
        else:
            notes.insert(0, f"sugestão anterior {prev} (prova externa: {row.get('evidencia_url') or 'sem link'}) "
                            f"não reconfirmada nos documentos do PNCP")
            decision = {**decision, "codigo_sof_correto": prev, "evidencia_url": row.get("evidencia_url", ""),
                        "evidencia_descricao": row.get("evidencia_descricao", ""), "nivel": "anterior_nao_reconfirmado"}
    decision["observacao"] = "Proposta da revisão documental (Claude), conferência humana pendente. " + "; ".join(notes) + ("." if notes else "")
    decision["docs"] = len(analysed)
    decision["docs_legiveis"] = len(readable)
    decision["docs_ocr"] = sum(a["ocr"] for a in analysed)
    return decision


def load_docs(path: Path) -> dict:
    by = defaultdict(list)
    with path.open(encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            by[d["id"]].append(d)
    return by


def flag_repeated_codes(out: list, report: list) -> None:
    """A SOF code proposed for more than one row is flagged on each: SOF codes repeat across fiscal years,
    so the code alone does not identify a contract and the reviewer must record the year with it."""
    by_code = {}
    for r in out:
        if re.fullmatch(r"\d+", r["codigo_sof_correto"]):
            by_code.setdefault(r["codigo_sof_correto"], []).append(r)
    for code, rows in by_code.items():
        if len(rows) < 2:
            continue
        for r in rows:
            others = ", ".join(f"{o['numero_contrato_pncp']} ({o['id']})" for o in rows if o is not r)
            note = (f"código SOF {code} também proposto para {others}; o código se repete entre exercícios, "
                    f"conferir e registrar o exercício junto com o código")
            r["observacao"] = f"{r['observacao']} {note}."
            for x in report:
                if x["id"] == r["id"]:
                    x["observacao"] = r["observacao"]
                    x["codigo_repetido"] = True


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Propõe decisões documentais para uma planilha de revisão.")
    p.add_argument("--planilha", type=Path, required=True)
    p.add_argument("--documentos", type=Path, required=True, help="documentos.jsonl de documentos_extrair.py")
    p.add_argument("--saida", type=Path, required=True, help="CSV de propostas (mesmas colunas da planilha)")
    p.add_argument("--relatorio", type=Path, required=True, help="JSON com exceções e indicadores")
    a = p.parse_args(argv)
    with a.planilha.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f, delimiter=";"))
    cols = list(rows[0].keys())
    docs = load_docs(a.documentos)
    report, out = [], []
    for r in rows:
        d = decide(r, docs.get(r["id"], []))
        new = dict(r)
        for k in REVIEW:
            new[k] = d.get(k, "") or ""
        out.append(new)
        report.append({"id": r["id"], "numero": r["numero_contrato_pncp"], "anterior": r.get("codigo_sof_correto", ""),
                       "proposta": d["codigo_sof_correto"], "nivel": d["nivel"], "docs": d["docs"],
                       "docs_legiveis": d["docs_legiveis"], "docs_ocr": d["docs_ocr"], "observacao": d["observacao"]})
    flag_repeated_codes(out, report)
    with a.saida.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, delimiter=";")
        w.writeheader()
        w.writerows(out)
    all_docs = [x for v in docs.values() for x in v if x["id"] in {r["id"] for r in rows}]
    indicators = {
        "linhas": len(rows), "documentos": len(all_docs),
        "documentos_acessados": sum(1 for x in all_docs if x.get("status", "").startswith("ok")),
        "documentos_com_ocr": sum(1 for x in all_docs if any(p.get("metodo") == "ocr" for p in x.get("paginas", []))),
        "por_nivel": dict(Counter(x["nivel"] for x in report)),
        "propostas": dict(Counter("codigo" if re.fullmatch(r"\d+", x["proposta"]) else x["proposta"] for x in report)),
        "codigos_repetidos": sum(1 for x in report if x.get("codigo_repetido")),
        "paginas_ocr_tempo_esgotado": sum(1 for x in all_docs for p in x.get("paginas", [])
                                         if p.get("metodo") == "ocr_tempo_esgotado"),
    }
    a.relatorio.write_text(json.dumps({"indicadores": indicators, "linhas": report}, ensure_ascii=False, indent=1),
                           encoding="utf-8")
    print(json.dumps(indicators, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
