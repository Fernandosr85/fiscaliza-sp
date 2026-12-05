"""Publications of the same contractual obligation (PNCP sometimes has one contract under two ids).

The reviewed table coletor/publicacoes_repetidas.json links records into groups. Nothing is removed:
each member gets a 'repeticao' field

  {"grupo": "PR-0001", "situacao": "confirmada" | "inconclusiva" | "descartada",
   "canonico": <reference id or null>, "validacao": <ledger reference>}

and only the non-reference members of a 'confirmada' group stay out of the sums (on the site).
Each group keeps the decision fields of its members as checked ('conferido'). If PNCP later changes
one of them, the group's effective status becomes 'em_revisao' (no financial effect) and meta.json
lists it, so a decision that was right never turns wrong silently. Files and amendments are not
decision fields: a new attachment does not reopen a group.
'candidates' finds new groups for review; it never keys on a natural person, whose supplier is not
published and so would make different contracts look alike.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

TABLE_FILE = Path(__file__).with_name("publicacoes_repetidas.json")
STATUSES = ("confirmada", "inconclusiva", "descartada")
DECISION_FIELDS = ("orgao_cnpj", "numero", "processo", "cnpj", "compra", "tipo", "valor_inicial", "valor_global",
                   "assinatura", "inicio", "fim")


def load_groups(path: Path | None = None) -> list:
    try:
        doc = json.loads((path or TABLE_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    return doc.get("grupos") or []


def check(groups) -> list:
    """Problems in the table (empty when it is consistent)."""
    problems, seen = [], set()
    for g in groups:
        name, members, status, ref = g.get("grupo"), g.get("registros") or [], g.get("situacao"), g.get("canonico")
        if status not in STATUSES:
            problems.append(f"{name}: situação inválida {status!r}")
        if len(members) < 2 or len(set(members)) != len(members):
            problems.append(f"{name}: precisa de dois ou mais registros distintos")
        if status == "confirmada" and ref not in members:
            problems.append(f"{name}: grupo confirmado sem registro de referência entre os membros")
        if status != "confirmada" and ref:
            problems.append(f"{name}: só grupo confirmado tem registro de referência")
        if not g.get("validacao"):
            problems.append(f"{name}: sem referência à validação")
        if set(g.get("conferido") or {}) != set(members):
            problems.append(f"{name}: campos conferidos ausentes para algum registro")
        for m in members:
            if m in seen:
                problems.append(f"{name}: {m} está em mais de um grupo")
            seen.add(m)
    return problems


def changed_fields(record: dict, checked: dict) -> list:
    """Decision fields whose current value differs from the one checked by hand."""
    return [k for k in DECISION_FIELDS if k in checked and record.get(k) != checked[k]]


def apply(records, groups: list | None = None) -> dict:
    """Set 'repeticao' on group members (in place); returns a summary for meta.json."""
    groups = load_groups() if groups is None else groups
    by_id = {r.get("id"): r for r in records}
    for r in records:
        r.pop("repeticao", None)
    out = {"confirmadas": 0, "inconclusivas": 0, "descartadas": 0, "em_revisao": [], "registros_fora_da_soma": 0,
           "valor_fora_da_soma": 0.0, "registros_ausentes": []}
    for g in groups:
        status = g.get("situacao")
        changes = {m: changed_fields(by_id[m], (g.get("conferido") or {}).get(m) or {})
                   for m in g["registros"] if m in by_id}
        changes = {m: f for m, f in changes.items() if f}
        if changes:  # the source changed after the check: no financial effect until a new review
            out["em_revisao"].append({"grupo": g["grupo"], "situacao_conferida": status, "alteracoes": changes})
            status = "em_revisao"
        else:
            out[{"confirmada": "confirmadas", "inconclusiva": "inconclusivas", "descartada": "descartadas"}[status]] += 1
        tag = {"grupo": g["grupo"], "situacao": status,
               "canonico": g.get("canonico") if status == "confirmada" else None, "validacao": g.get("validacao")}
        for m in g["registros"]:
            r = by_id.get(m)
            if r is None:
                out["registros_ausentes"].append(m)
                continue
            r["repeticao"] = {k: v for k, v in tag.items() if v}
            if status == "confirmada" and m != g.get("canonico"):
                out["registros_fora_da_soma"] += 1
                out["valor_fora_da_soma"] += r.get("valor_global") or 0
    out["valor_fora_da_soma"] = round(out["valor_fora_da_soma"], 2)
    return out


def _number(value) -> str:
    return re.sub(r"\s+", "", str(value or "")).upper()


def candidates(records, groups: list | None = None) -> list:
    """Possible repeated publications not yet in the table: same body, contract number, supplier CNPJ,
    value and signature date. Natural persons (no published supplier CNPJ) are never keyed."""
    groups = load_groups() if groups is None else groups
    reviewed = {m for g in groups for m in g.get("registros") or []}
    keyed: dict = {}
    for r in records:
        supplier = str(r.get("cnpj") or "")
        if not re.fullmatch(r"\d{14}", supplier) or not _number(r.get("numero")) or not r.get("assinatura"):
            continue
        key = (r.get("orgao_cnpj"), _number(r.get("numero")), supplier, r.get("valor_global"), r.get("assinatura"))
        keyed.setdefault(key, []).append(r.get("id"))
    return [sorted(ids) for ids in keyed.values() if len(ids) > 1 and not set(ids) <= reviewed]
