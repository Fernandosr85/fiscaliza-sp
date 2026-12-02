#!/usr/bin/env python3
"""Prepare the per-subprefeitura indicator (stage 3).

1. Wide discovery of São Paulo municipal agencies publishing on PNCP (default: last
   30 business days), so the 32 subprefeituras and SIURB enter coletor/orgaos.json.
   The next scheduled collection backfills every newly added agency.
2. Sample of SOF budget execution (/orgaos and /despesas) to learn the fields that
   give budgeted / committed / paid amounts per agency and programme.
3. Header and first rows of the open-data budget execution CSV, to check whether
   GitHub runners can download it.

Writes diagnostico/etapa3.json (public data only, never credentials).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect  # noqa: E402
import pagamentos  # noqa: E402

OUT = collect.REPO / "diagnostico" / "etapa3.json"
CSV_2025 = ("https://dados.prefeitura.sp.gov.br/dataset/7c34e3cc-e978-4810-a834-f8172c6ef81d/resource/"
            "399a4bee-8610-4815-a875-1fdf271fe27c/download/basedadosexecucao_1225.csv")


def business_days(end: dt.date, n: int) -> list[dt.date]:
    out, d = [], end
    while len(out) < n:
        d -= dt.timedelta(days=1)
        if d.weekday() < 5:
            out.append(d)
    return out


def discovery(days: int) -> dict:
    orgs = json.loads(collect.ORGAOS_FILE.read_text(encoding="utf-8"))
    api = collect.Api(delay=0.3)
    api.deadline = api.clock() + 40 * 60
    found = {}
    try:
        found = collect.discover_orgs(api, business_days(collect.today_sp(), days), orgs, max_pages=40)
    except Exception as exc:  # keep whatever was found before the failure
        print("descoberta interrompida:", exc)
    if found:
        orgs.update(found)
        collect.write_atomic(collect.ORGAOS_FILE, json.dumps(orgs, ensure_ascii=False, indent=2) + "\n")
    return {"dias_uteis": days, "requisicoes": api.requests, "novos": found, "total_orgaos": len(orgs)}


def sof_sample() -> dict:
    key, secret = os.environ.get("SOF_CONSUMER_KEY", ""), os.environ.get("SOF_CONSUMER_SECRET", "")
    if not (key and secret):
        return {"erro": "sem credenciais do SOF"}
    sof = pagamentos.Sof(key, secret)
    year = collect.today_sp().year
    month = collect.today_sp().month - 1 or 12
    out = {}
    try:
        orgaos = sof.get("/orgaos", {"anoExercicio": year})
        item = orgaos[0] if isinstance(orgaos, list) and orgaos else orgaos
        lst = next((v for v in (item or {}).values() if isinstance(v, list)), [])
        out["orgaos"] = [{k: v for k, v in o.items() if k in ("codOrgao", "txtDescricaoOrgao", "codEmpresa")} for o in lst]
        subs = [o for o in lst if "subprefeit" in str(o.get("txtDescricaoOrgao", "")).lower()]
        out["orgaos_subprefeituras"] = len(subs)
        if subs:
            code = subs[0]["codOrgao"]
            desp = sof.get("/despesas", {"anoDotacao": year, "mesDotacao": month, "codOrgao": code})
            item = desp[0] if isinstance(desp, list) and desp else desp
            lst = next((v for v in (item or {}).values() if isinstance(v, list)), [])
            out["despesas_exemplo_orgao"] = subs[0]
            out["despesas_linhas"] = len(lst)
            out["despesas_campos"] = sorted(lst[0].keys()) if lst else []
            out["despesas_amostra"] = lst[:5]
            out["despesas_bruto_inicio"] = None if lst else json.dumps(desp, ensure_ascii=False)[:600]
    except Exception as exc:
        out["erro"] = str(exc)
    return out


def csv_sample() -> dict:
    req = urllib.request.Request(CSV_2025, headers={"User-Agent": collect.USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            head = resp.read(20000)
            status, ctype = resp.status, resp.headers.get("Content-Type")
    except urllib.error.HTTPError as exc:
        return {"status": exc.code}
    except OSError as exc:
        return {"erro": str(exc)}
    text = head.decode("utf-8", "replace") if b"\xc3" in head else head.decode("latin-1", "replace")
    lines = text.splitlines()
    return {"status": status, "content_type": ctype, "bloqueado_html": text.lstrip().lower().startswith("<!doctype"),
            "linhas": lines[:6]}


def main() -> int:
    days = int(os.environ.get("DESCOBRIR_DIAS", "30"))
    report = {"executado_em": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
              "descoberta": discovery(days), "sof": sof_sample(), "csv_execucao": csv_sample()}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"novos_orgaos": len(report["descoberta"]["novos"]),
                      "sof_subprefeituras": report["sof"].get("orgaos_subprefeituras")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
