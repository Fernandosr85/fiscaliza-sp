#!/usr/bin/env python3
"""Attach payment data from São Paulo's SOF (API-SOF v4) to PNCP contracts.

Candidate key, validated against real records: contract year + process number
(digits only) + supplier CNPJ on GET /contratos. A key can return several SOF
contracts (lots, re-registrations). Identity is decided by the contract number
(numOriginalContrato vs PNCP number) with a compatible agency; the amount is only
supporting evidence and never overrides a contradictory number. Amounts are never
summed across candidates. Only 'forte' and 'forte_ressalva' matches are displayed
until the validation samples (VALIDACAO.md) say otherwise.

Credentials (GitHub secrets): SOF_CONSUMER_KEY + SOF_CONSUMER_SECRET
(OAuth2 client_credentials). Without them the script exits doing nothing.

    python coletor/pagamentos.py --max 4000 --tempo-max 60
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect  # noqa: E402

BASE = "https://gateway.apilib.prefeitura.sp.gov.br/sf/sof/v4"
TOKEN_URL = "https://gateway.apilib.prefeitura.sp.gov.br/token"
AMOUNTS = {  # SOF field -> our field
    "valPrincipal": "principal", "valAditamentos": "aditamentos", "valReajustes": "reajustes",
    "valTotalEmpenhado": "empenhado_total", "valAnuladoEmpenho": "anulado",
    "valEmpenhadoLiquido": "empenhado", "valLiquidado": "liquidado", "valPago": "pago",
}
REFRESH_ACTIVE_DAYS = 7     # contracts still running: re-check weekly
REFRESH_ENDED_DAYS = 60     # finished contracts: payments may still trail for a while
RETRY_NOT_FOUND_DAYS = 30   # not found yet: SOF registration can lag behind PNCP


def log(*a):
    print(*a, flush=True)


class Sof:
    def __init__(self, key: str, secret: str, opener=urllib.request.urlopen, sleep=time.sleep,
                 delay: float = 0.2, clock=time.monotonic):
        self.key, self.secret = key, secret
        self.opener, self.sleep, self.delay, self.clock = opener, sleep, delay, clock
        self.token, self.expires = "", 0.0
        self.requests = 0
        self.consecutive_failures = 0

    def _token(self) -> str:
        if self.token and self.clock() < self.expires - 120:
            return self.token
        basic = base64.b64encode(f"{self.key}:{self.secret}".encode()).decode()
        req = urllib.request.Request(TOKEN_URL, data=b"grant_type=client_credentials",
                                     headers={"Authorization": f"Basic {basic}",
                                              "Content-Type": "application/x-www-form-urlencoded"})
        with self.opener(req, timeout=60) as resp:
            payload = json.loads(resp.read())
        self.token = payload["access_token"]
        self.expires = self.clock() + float(payload.get("expires_in") or 3000)
        return self.token

    def get(self, path: str, params: dict):
        url = f"{BASE}{path}?{urllib.parse.urlencode(params)}"
        last = None
        for attempt in range(3):
            if self.requests:
                self.sleep(self.delay)
            self.requests += 1
            try:
                req = urllib.request.Request(url, headers={"Authorization": f"Bearer {self._token()}",
                                                           "Accept": "application/json"})
                with self.opener(req, timeout=60) as resp:
                    body = resp.read()
                self.consecutive_failures = 0
                return json.loads(body) if body.strip() else None
            except urllib.error.HTTPError as exc:
                last = exc
                if exc.code == 401:
                    self.token = ""  # expired or revoked: fetch a new one and retry
                elif exc.code not in (429, 500, 502, 503, 504):
                    break
            except (OSError, ValueError, KeyError) as exc:
                last = exc
            self.sleep(3 * (attempt + 1))
        self.consecutive_failures += 1
        raise RuntimeError(f"SOF indisponível: {last}")

    @property
    def unavailable(self) -> bool:
        return self.consecutive_failures >= 4


def contract_list(payload) -> list:
    item = payload[0] if isinstance(payload, list) and payload else payload
    lst = (item or {}).get("lstContratos") if isinstance(item, dict) else None
    return lst if isinstance(lst, list) else []


def candidate_years(r: dict) -> list[str]:
    years = [r["id"][-4:], (r.get("assinatura") or "")[:4], (r.get("publicacao") or "")[:4]]
    return [y for y in dict.fromkeys(years) if re.fullmatch(r"\d{4}", y)]


def eligible(r: dict) -> bool:
    return len(r.get("cnpj", "")) == 14 and len(collect.digits(r.get("processo"))) >= 10


SOF_VERSION = 4  # 3 read only the first digit group of the contract number (see VALIDACAO.md)
ORG_STOPWORDS = {"secretaria", "municipal", "municipio", "prefeitura", "pmsp", "sao", "paulo", "fundo",
                 "das", "dos", "para", "com"}


def near(a, b) -> bool:
    return (isinstance(a, (int, float)) and isinstance(b, (int, float))
            and abs(a - b) <= max(1.0, 0.005 * abs(b)))


def alive(it: dict) -> bool:
    """False for SOF records whose commitments were fully cancelled (typical re-registration leftovers)."""
    return (it.get("valEmpenhadoLiquido") or 0) > 0 or (it.get("valPago") or 0) > 0 or not it.get("valTotalEmpenhado")


EMPENHO = re.compile(r"(?<!\d)((?:19|20)\d{2})\s*NE\s*0*(\d+)", re.I)  # nota de empenho: 2024NE085952
MAX_YEAR = dt.date.today().year + 1


def _is_year(group: str) -> bool:
    return len(group) == 4 and 2000 <= int(group) <= MAX_YEAR


def number_parts(value):
    """Contract number as (kind, sequence, year); None when there is no number.

    '015/2026-SMTUR' -> ('contrato', 15, 2026)    '00038' -> ('contrato', 38, None)
    '2024/6903 - IG' -> ('contrato', 6903, 2024)  (year first: the sequence is the next group)
    '2024NE085952'   -> ('empenho', 85952, 2024)  (a commitment note, not a contract)
    Version 3 kept only the first digit group, so a leading year was read as the contract number."""
    text = str(value or "")
    ne = EMPENHO.search(text)
    if ne:
        return "empenho", int(ne.group(2)), int(ne.group(1))
    groups = re.findall(r"\d+", text)
    if not groups:
        return None
    later_years = [g for g in groups[1:] if _is_year(g)]
    if later_years:                                   # 015/2026, 08/SMPED/2026, 02419-2025-PE
        return "contrato", int(groups[0]), int(later_years[-1])
    if len(groups) > 1 and _is_year(groups[0]):       # 2024/6903 - IG
        return "contrato", int(groups[1]), int(groups[0])
    return "contrato", int(groups[0]), None


def is_empenho(r: dict) -> bool:
    """PNCP records whose 'contract' number is a nota de empenho; the SOF answers per contract (hypothesis H9)."""
    parts = number_parts(r.get("numero"))
    return bool(parts) and parts[0] == "empenho"


def number_relation(it: dict, r: dict) -> str:
    """'igual' | 'diferente' | 'indisponivel' between SOF numOriginalContrato and PNCP contract number."""
    a, b = number_parts(it.get("numOriginalContrato")), number_parts(r.get("numero"))
    if not a or not b or a[0] != b[0]:  # a commitment note and a contract number are not comparable
        return "indisponivel"
    if a[1] != b[1] or (a[2] and b[2] and a[2] != b[2]):
        return "diferente"
    return "igual"


def _tokens(*names) -> set:
    words = set()
    for n in names:
        folded = unicodedata.normalize("NFD", str(n or "")).encode("ascii", "ignore").decode().lower()
        words |= {w for w in re.findall(r"[a-z]{4,}", folded) if w not in ORG_STOPWORDS}
    return words


def org_relation(it: dict, r: dict) -> str:
    sof, pncp = _tokens(it.get("txtDescricaoOrgao")), _tokens(r.get("orgao"), r.get("unidade"))
    if not sof or not pncp:
        return "indisponivel"
    return "compativel" if sof & pncp else "incompativel"


def classify(items: list, r: dict):
    """Return (status, chosen item or None, evidence per candidate). Amounts are never summed.

    Identity comes from the contract number, never from the amount alone:
      forte           exactly one candidate with the same contract number and a compatible agency,
                      and the same principal value
      forte_ressalva  same as forte, but the principal value differs (financial caveat)
      provavel        no number to compare; exactly one candidate with the same value and agency
      conflito        the candidates' numbers contradict the PNCP number (a matching value never
                      overrides a contradictory identifier)
      ambiguo         more than one candidate fits
      inconclusivo    a single candidate without number agreement and without value agreement
      empenho         the PNCP record is a nota de empenho, not a contract: contract-level SOF amounts
                      are never attributed to it (hypothesis H9)
    """
    if is_empenho(r):
        return "empenho", None, []
    base = r.get("valor_global") if isinstance(r.get("valor_global"), (int, float)) else r.get("valor_inicial")
    pool = [it for it in items if alive(it)] or list(items)
    ev = [{"item": it, "numero": number_relation(it, r), "valor": near(it.get("valPrincipal"), base),
           "orgao": org_relation(it, r)} for it in pool]
    strong = [e for e in ev if e["numero"] == "igual" and e["orgao"] != "incompativel"]
    if len(strong) == 1:
        e = strong[0]
        return ("forte" if e["valor"] else "forte_ressalva"), e["item"], ev
    if len(strong) > 1:
        return "ambiguo", None, ev
    probable = [e for e in ev if e["numero"] == "indisponivel" and e["valor"] and e["orgao"] != "incompativel"]
    if len(probable) == 1 and not any(e["numero"] == "igual" for e in ev):
        return "provavel", probable[0]["item"], ev
    if len(probable) > 1:
        return "ambiguo", None, ev
    if any(e["numero"] == "diferente" for e in ev):
        return "conflito", None, ev
    return "inconclusivo", None, ev


def summarize(items: list, year: str, when: str, r: dict | None = None) -> dict:
    status, it, ev = classify(items, r or {})
    out = {"v": SOF_VERSION, "status": status, "em": when, "ano": int(year), "registros": len(items)}
    if it is not None:
        for src, dst in AMOUNTS.items():
            v = it.get(src)
            out[dst] = round(float(v), 2) if isinstance(v, (int, float)) else 0.0
        chosen = next(e for e in ev if e["item"] is it)
        out.update(codigo=it.get("codContrato"), numero=str(it.get("numOriginalContrato") or "").strip(),
                   modalidade=it.get("txtDescricaoModalidade") or "",
                   evidencia={"numero": chosen["numero"], "valor": chosen["valor"], "orgao": chosen["orgao"]})
    out["candidatos"] = [collect.compact({"codigo": e["item"].get("codContrato"),
                                          "numero": str(e["item"].get("numOriginalContrato") or "").strip(),
                                          "orgao_sof": e["item"].get("txtDescricaoOrgao"),
                                          "principal": e["item"].get("valPrincipal"), "pago": e["item"].get("valPago"),
                                          "rel_numero": e["numero"], "rel_valor": e["valor"], "rel_orgao": e["orgao"]})
                         for e in ev[:5]]
    return out


def fetch_candidates(sof: Sof, r: dict):
    """(year, raw SOF items) for the first candidate year with any record; (None, []) when none has."""
    proc, cnpj = collect.digits(r["processo"]), r["cnpj"]
    for year in candidate_years(r):
        items = contract_list(sof.get("/contratos", {"anoContrato": year, "numProcesso": proc, "numCpfCnpj": cnpj}))
        if items:
            return year, items
    return None, []


def lookup(sof: Sof, r: dict, when: str) -> dict:
    if is_empenho(r):  # nothing to look up: the SOF /contratos answer is never attributed to a commitment note
        return {"v": SOF_VERSION, "status": "empenho", "em": when}
    year, items = fetch_candidates(sof, r)
    if not items:
        return {"v": SOF_VERSION, "status": "nao_encontrado", "em": when}
    return summarize(items, year, when, r)


def due(r: dict, today: dt.date, approved=()) -> bool:
    s = r.get("sof")
    if not s or s.get("v") != SOF_VERSION:  # never checked, or checked by the old summing matcher
        return True
    if s.get("status") in approved and "pago" not in s:  # approved after its amounts were withheld
        return True
    age = (today - dt.date.fromisoformat(s["em"])).days
    if s.get("status") not in collect.SOF_DISPLAYABLE:  # nothing chosen: retry the lookup monthly
        return age >= RETRY_NOT_FOUND_DAYS
    end = max([r.get("fim") or ""] + [t.get("fim") or "" for t in r.get("termos") or []])
    running = not end or end >= (today - dt.timedelta(days=90)).isoformat()
    return age >= (REFRESH_ACTIVE_DAYS if running else REFRESH_ENDED_DAYS)


def plan(records: list, today: dt.date, approved=()) -> list:
    todo = [r for r in records if eligible(r) and due(r, today, approved)]
    never = sorted((r for r in todo if (r.get("sof") or {}).get("v") != SOF_VERSION),
                   key=lambda r: r.get("publicacao", ""), reverse=True)
    stale = sorted((r for r in todo if (r.get("sof") or {}).get("v") == SOF_VERSION), key=lambda r: r["sof"]["em"])
    return never + stale


GUARD_FIELDS = ("codigo", "numero", "ano", "principal")  # what identifies the attribution shown on the site


def guard_change(prev, new: dict, rid: str, when: str, releases: dict) -> dict:
    """Quarantine an attribution that changed after being shown, until a person releases it.

    A previous result that kept its chosen record (only displayed ones do) is compared field by field with
    the new lookup of the same matcher version. A different code, number, year or principal, or the loss of
    the chosen record, puts the new result in quarantine: public_sof then withholds its amounts. A release
    in sof_liberacoes.json for this contract and the new code lifts it."""
    q = (prev or {}).get("quarentena")
    if prev and prev.get("v") == new.get("v") and prev.get("codigo") is not None:
        if new.get("status") not in collect.SOF_DISPLAYABLE:
            q = {"desde": when, "motivo": f"atribuição exibida antes deixou de existir (agora: {new.get('status')})",
                 "anterior": {k: prev.get(k) for k in GUARD_FIELDS}}
        else:
            changed = [k for k in GUARD_FIELDS if prev.get(k) != new.get(k)]
            if changed:
                q = {"desde": when, "motivo": "mudou: " + ", ".join(changed),
                     "anterior": {k: prev.get(k) for k in GUARD_FIELDS}}
    if q:
        release = releases.get((rid, new.get("codigo"))) if new.get("codigo") is not None else None
        if release and release["data"] >= q["desde"]:
            new["liberado"] = {"data": release["data"], "revisor": release["revisor"]}
        else:
            new["quarentena"] = q
    return new


def run(records: list, sof: Sof, today: dt.date, limit: int, deadline: float | None, clock=time.monotonic,
        approved=(), releases=None) -> dict:
    stats = {"consultados": 0, "forte": 0, "forte_ressalva": 0, "provavel": 0, "conflito": 0, "ambiguo": 0,
             "inconclusivo": 0, "nao_encontrado": 0, "empenho": 0, "erros": 0, "quarentena": 0}
    when = today.isoformat()
    releases = collect.sof_releases() if releases is None else releases
    for r in plan(records, today, approved)[:limit]:
        if (deadline is not None and clock() >= deadline) or sof.unavailable:
            break
        try:
            r["sof"] = guard_change(r.get("sof"), lookup(sof, r, when), r["id"], when, releases)
        except Exception as exc:  # keep going; the contract is retried next run
            stats["erros"] += 1
            log(f"  {r['id']}: {exc}")
            continue
        stats["consultados"] += 1
        stats[r["sof"]["status"]] += 1
        stats["quarentena"] += bool(r["sof"].get("quarentena"))
        if stats["consultados"] % 200 == 0:
            log(f"SOF: {stats}")
    return stats


def main(argv=None, sof: Sof | None = None) -> int:
    p = argparse.ArgumentParser(description="Cruza contratos do PNCP com pagamentos do SOF.")
    p.add_argument("--saida", type=Path, default=collect.DATA_DIR)
    p.add_argument("--max", type=int, default=4000, help="máximo de contratos consultados por execução")
    p.add_argument("--tempo-max", type=float, default=60, help="minutos antes de salvar e encerrar")
    p.add_argument("--site-url", default=os.environ.get("FISCALIZA_SITE_URL", collect.DEFAULT_SITE_URL))
    a = p.parse_args(argv)
    if sof is None:
        key, secret = os.environ.get("SOF_CONSUMER_KEY", ""), os.environ.get("SOF_CONSUMER_SECRET", "")
        if not (key and secret):
            log("SOF não configurado (SOF_CONSUMER_KEY / SOF_CONSUMER_SECRET); nada a fazer.")
            return 0
        sof = Sof(key, secret)
    path = a.saida / "contratos.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("modo") != "pncp":
        log("Base de amostra: cruzamento com o SOF ignorado.")
        return 0
    deadline = sof.clock() + a.tempo_max * 60 if a.tempo_max > 0 else None
    stats = run(data["registros"], sof, collect.today_sp(), a.max, deadline, sof.clock,
                collect.sof_display_policy())
    log(f"SOF concluído: {stats}, {sof.requests} requisições")
    meta = json.loads((a.saida / "meta.json").read_text(encoding="utf-8")) if (a.saida / "meta.json").exists() else {}
    avisos = [x for x in data.get("avisos", []) if not x.startswith("SOF")]
    if sof.unavailable:
        avisos.append("SOF indisponível nesta execução; pagamentos serão atualizados na próxima")
    site_url = a.site_url if a.site_url.endswith("/") else a.site_url + "/"
    orgs = json.loads(collect.ORGAOS_FILE.read_text(encoding="utf-8"))
    collect.write_outputs(a.saida, data["registros"], orgs, data["modo"], data.get("periodo", {}), site_url, avisos,
                          generated=dt.datetime.fromisoformat(data["gerado_em"]),
                          pending_windows=meta.get("janelas_pendentes", []))
    return 0


if __name__ == "__main__":
    sys.exit(main())
