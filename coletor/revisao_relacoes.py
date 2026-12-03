"""Documentary review of pending rows against the agencies' official contract lists.

Each Secretaria publishes a list of the contracts it signed each year (spreadsheet, PDF or web page). A row
of such a list is official evidence when, in that same row, it shows the SOF candidate's contract number
(sequence and year), the process number of the PNCP record and the value. This script reads the lists
extracted by documentos_extrair.py (one page per sheet, one line per spreadsheet row) and proposes, for rows
still marked `pendente_sem_documento`, a candidate code, `indeterminado` or nothing (row stays pending).

Rules, stricter than in the contract documents because a list has no signatures:
  - number (sequence and year), process and value must all be in the same spreadsheet row; for PDF or HTML
    lists, within the same record (the text between two process numbers);
  - the value must equal the candidate's principal (or the PNCP value when both are equal);
  - only the lists of the row's own agency are searched;
  - two candidates matching the same row, or one candidate matching with a different value or process,
    give `indeterminado`; `nenhum` is never proposed.
Proposals only: reviewer and review date stay blank. No personal data is copied: the description carries
structured fields only.

Usage:
  python coletor/revisao_relacoes.py --planilha <signed sheet.csv> --documentos <documentos.jsonl>
         --saida <proposals.csv> --relatorio <report.json>
"""
import argparse
import csv
import json
import re
import sys
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import revisao_documental as rd  # noqa: E402

PENDING = "pendente_sem_documento"
PREFIX = "Proposta da revisão por relação oficial (Claude), conferência humana pendente."
AGENCY_LISTS = (  # (pattern on the 'orgao' column, list id prefix, sub-unit tags the agency writes inside numbers)
    (r"EDUCA", "SME-", {"SME", "COMPS"}),
    (r"CULTURA", "SMC-", set()),
    (r"CAPELA", "SUB-CS-", {"SUB", "CS"}),
    (r"GOVERNO M", "SGM-", {"SGM"}),
)
TAG_ALIASES = {"SEM": "SME"}  # known typos in SOF numbers ('205/SEM/2026' for '205/SME/2026')
# series markers: a number written with one of these that the candidate lacks is another contract series
# ('00044-2026-PE' is not '044/SMC-G/2026-A'). 'EM' is left out: it is also a registration suffix
# ('02380-2025-PE/EM'); the '/0YY/EM' series is still kept apart by the shared-tag rule.
SERIES = {"PE", "IG", "SMC", "SME", "SUB", "CS", "CRSO", "SMS", "SVMA", "SMSUB", "COGEL", "SMPED", "SMTUR", "SGM"}
MONEY = re.compile(r"(?<![\d.,])(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{2})?(?![\d,])|(?<![\d.,])\d+\.\d{2}(?![\d.,])")


def agency(orgao: str):
    for pattern, prefix, acronyms in AGENCY_LISTS:
        if re.search(pattern, (orgao or "").upper()):
            return prefix, acronyms
    return None, set()


def money(value: str):
    """Decimal from '45.000,00', '45000', '15399.96' or '15.399,96'; None when not a number."""
    v = (value or "").strip()
    try:
        if "," in v:
            return Decimal(v.replace(".", "").replace(",", "."))
        if re.fullmatch(r"\d+\.\d{2}", v):
            return Decimal(v)
        return Decimal(v.replace(".", ""))
    except InvalidOperation:
        return None


def values_in(text: str) -> set:
    out = set()
    for m in MONEY.finditer(text):
        d = money(m.group())
        if d is not None and d >= 100:
            out.add(d.quantize(Decimal("0.01")))
    return out


def records(doc: dict):
    """(locator, text) units of a list: spreadsheet rows, or records of a PDF/HTML list split by process."""
    for page in doc.get("paginas", []):
        # typed or OCR'd lists sometimes carry a letter O inside numbers ('034/SMC-G/2O25-A')
        text = re.sub(r"(?<=\d)[Oo](?=\d)", "0", rd.normalise(page.get("texto", "")))
        # two-digit years after a unit tag ('45/SUBCS/24', web lists of the Subprefeituras); dates are untouched
        text = re.sub(r"(?<=[A-Za-z]/)(\d{2})(?![\d/])", r"20\1", text)
        if page.get("metodo") == "planilha":
            rows = []
            for line in text.splitlines():  # a cell with line breaks continues its row on the next lines
                m = re.match(r"\[linha (\d+)\] ?(.*)", line)
                if m:
                    rows.append([m.group(1), m.group(2)])
                elif rows:
                    rows[-1][1] += " " + line
            for n, row_text in rows:
                yield f"aba {page.get('aba', page['n'])}, linha {n}", row_text
        else:
            starts = [m.start() for m in re.finditer(r"(?<!\d)\d{4}\.\d{4}/\d{7}-\d(?!\d)", text)] or [0]
            bounds = starts + [len(text)]
            for i in range(len(starts)):
                lo = bounds[i - 1] if i else 0
                chunk = text[max(lo, starts[i] - 400):bounds[i + 1]]
                yield f"p. {page['n']}, registro {i + 1}", chunk


def tag_set(tags) -> set:
    """Tags for the series check: compound tags split ('SMC-G' -> SMC, G) and joined ('SUB-CS' -> SUBCS),
    known typos corrected."""
    out = set()
    for t in tags:
        for part in [t, *t.split("-"), t.replace("-", "")]:
            part = TAG_ALIASES.get(part.upper(), part.upper())
            if len(part) >= 2:
                out.add(part)
    return out


def same_series(text: str, pos: int, cand_tags: set) -> bool:
    """The number as written at pos carries the candidate's series and no other series marker."""
    token = re.split(r"[|\n]", text[pos:pos + 24])[0]
    words = {w.upper() for w in re.findall(r"[A-Za-z]{2,}", token)}
    if words & (SERIES - cand_tags):
        return False
    return not cand_tags or bool(words & cand_tags)


def match_candidate(text: str, cand: dict, row: dict, extra: set):
    parsed = rd.parse_number(cand.get("numero") or "")
    if not parsed:
        return None
    seq, year, tags = parsed
    pn = rd.parse_number(row["numero_contrato_pncp"])
    if year is None and pn and pn[0] == seq:
        year = pn[1]
    if year is None:
        return None
    cand_tags = tag_set(tags) | (tag_set(pn[2]) if pn and pn[0] == seq else set())
    hits = [h for h in rd.number_hits(text, seq, year, frozenset(cand_tags | set(tags) | extra))
            if h[1] == year and same_series(text, h[0], cand_tags)]
    if not hits:
        return None
    pos = hits[0][0]
    # an amendment row cites the contract (in the 'Contrato' column or as 'AO TERMO DE CONTRATO Nº ...');
    # the amendment's own number ('TERMO DE ADITAMENTO Nº 163/SME/2025 - TERMO DE CONTRATO 348/...') is not it
    upper = text.upper()
    own_number = bool(re.search(r"(ADITAMENTO|APOSTILAMENTO|ADITIVO)\s*N?[º°O.]?\s*$", upper[max(0, pos - 25):pos]))
    amendment = bool(re.search(r"ADITAMENTO|APOSTILAMENTO|ADITIVO|PRORROGA", upper)) and not own_number
    proc = rd.process_status(text, row.get("processo", ""))
    principal = money(cand.get("principal"))
    value_ok = principal is not None and principal.quantize(Decimal("0.01")) in values_in(text)
    return {"cod": cand["cod"], "numero": cand.get("numero"), "processo": proc, "valor": value_ok,
            "aditamento": amendment}


def review_row(row: dict, docs: list) -> dict:
    prefix, extra = agency(row.get("orgao", ""))
    cands = rd.parse_candidates(row.get("candidatos_sof", ""))
    found = []
    # spreadsheets first: their rows are exact records, while PDF/HTML records are cut around process numbers
    ordered = sorted(docs, key=lambda d: not any(p.get("metodo") == "planilha" for p in d.get("paginas", [])))
    for doc in ordered:
        if not prefix or not doc.get("id", "").startswith(prefix):
            continue
        for where, text in records(doc):
            for cand in cands:
                m = match_candidate(text, cand, row, extra)
                if m:
                    found.append({**m, "doc": doc, "onde": where})
    # the contract's own row (number, process and value) first; an amendment row that cites the contract by
    # number with the same process is accepted when no own row exists, and flagged as such
    own = [f for f in found if f["processo"] == "conferido" and f["valor"] and not f["aditamento"]]
    amend = [f for f in found if f["processo"] == "conferido" and f["aditamento"]]
    for group, level in ((own, "sustentado_relacao"), (amend, "sustentado_relacao_aditamento")):
        codes = {f["cod"] for f in group}
        if len(codes) == 1:
            return {"proposta": group[0]["cod"], "nivel": level, "achado": group[0], "outros": len(found) - 1}
        if len(codes) > 1:
            return {"proposta": "indeterminado", "nivel": "relacao_ambigua", "achado": group[0], "outros": len(found) - 1}
    if found:
        return {"proposta": "indeterminado", "nivel": "relacao_divergente", "achado": found[0], "outros": len(found) - 1}
    return {"proposta": PENDING, "nivel": "sem_relacao", "achado": None, "outros": 0}


def describe(result: dict) -> str:
    f = result["achado"]
    if not f:
        return ""
    proc = {"conferido": "processo conferido", "digito_final_diferente": "processo com dígito final diferente",
            "nao_localizado": "processo não localizado na linha", "nao_informado": "processo não informado"}[f["processo"]]
    val = "valor igual ao principal do SOF" if f["valor"] else "valor do SOF não localizado na linha"
    if f["aditamento"]:
        val += " (linha de aditamento ou apostilamento que cita o contrato pelo número; valor não conferido)"
    head = {"sustentado_relacao": "", "sustentado_relacao_aditamento": "",
            "relacao_ambigua": "Mais de um candidato na mesma relação: ",
            "relacao_divergente": "Indício insuficiente: "}[result["nivel"]]
    return f"{head}{f['doc'].get('titulo', 'relação oficial')}, {f['onde']}: nº {f['numero']} (candidato {f['cod']}); {proc}; {val}."


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--planilha", type=Path, required=True)
    p.add_argument("--documentos", type=Path, required=True)
    p.add_argument("--saida", type=Path, required=True)
    p.add_argument("--relatorio", type=Path, required=True)
    a = p.parse_args(argv)
    with a.planilha.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=";")
        head, rows = reader.fieldnames, list(reader)
    docs = [json.loads(l) for l in a.documentos.read_text(encoding="utf-8").splitlines() if l.strip()]
    report = []
    for row in rows:
        if row["codigo_sof_correto"] != PENDING:
            continue
        res = review_row(row, docs)
        report.append({"id": row["id"], "numero": row["numero_contrato_pncp"], "proposta": res["proposta"],
                       "nivel": res["nivel"], "evidencia": describe(res), "outros_achados": res["outros"]})
        if res["proposta"] == PENDING:
            continue
        row["codigo_sof_correto"] = res["proposta"]
        row["evidencia_url"] = res["achado"]["doc"]["url"]
        row["evidencia_descricao"] = describe(res)
        row["observacao"] = f"{PREFIX} {row.get('observacao', '')}".strip()
    with a.saida.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=head, delimiter=";")
        w.writeheader()
        w.writerows(rows)
    summary = {"pendentes_examinadas": len(report), "por_nivel": dict(Counter(x["nivel"] for x in report)),
               "documentos": len(docs), "documentos_com_texto": sum(1 for d in docs if d.get("paginas"))}
    a.relatorio.write_text(json.dumps({"indicadores": summary, "linhas": report}, ensure_ascii=False, indent=1),
                           encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
