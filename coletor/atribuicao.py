"""Which monitored body made each contract.

The CNPJ in a PNCP publication is not always the body that bought: several subprefeituras publish
under another body's CNPJ (in December 2026, every record under the Butantã CNPJ named another unit).
The publication keeps its CNPJ (orgao_cnpj, never changed); this module adds:

  orgao_atribuido  CNPJ of the monitored body the record is attributed to
  atribuicao       'unidade'  purchasing unit found in the reviewed table (coletor/unidades.json)
                   'cnpj'     unit not in the table: attributed to the publishing CNPJ, as before
                   'ambigua'  unit in the table but not tied to a single body: publishing CNPJ kept

Only exact matches of the normalized unit name count. Nothing here touches ids, values or the
SOF match, which keep using the publication's own fields.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

UNITS_FILE = Path(__file__).with_name("unidades.json")


def normalize_unit(name) -> str:
    s = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().upper()
    s = re.sub(r"\s*-\s*", " - ", s)
    s = re.sub(r"\s*/\s*", "/", s)
    return re.sub(r"\s+", " ", s).strip()


def load_table(path: Path | None = None) -> dict:
    """Normalized unit name -> CNPJ of the body (None for an ambiguous unit)."""
    path = path or UNITS_FILE
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    return {normalize_unit(k): (v or {}).get("orgao") for k, v in (doc.get("unidades") or {}).items()}


def attribute(record: dict, table: dict, orgs) -> tuple[str, str]:
    """(orgao_atribuido, atribuicao) for one record."""
    publisher = record.get("orgao_cnpj") or ""
    key = normalize_unit(record.get("unidade"))
    if key not in table:
        return publisher, "cnpj"
    target = table[key]
    if not target or (orgs and target not in orgs):
        return publisher, "ambigua"
    return target, "unidade"


def apply(records, orgs, table: dict | None = None) -> dict:
    """Set the attribution fields in place; returns {unit name: count} of units without a rule."""
    table = load_table() if table is None else table
    missing: dict = {}
    for r in records:
        r["orgao_atribuido"], r["atribuicao"] = attribute(r, table, orgs)
        if r["atribuicao"] == "cnpj" and r.get("unidade"):
            missing[r["unidade"]] = missing.get(r["unidade"], 0) + 1
    return dict(sorted(missing.items(), key=lambda kv: (-kv[1], kv[0])))
