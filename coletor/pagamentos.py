#!/usr/bin/env python3
"""Attach payment data from São Paulo's SOF (API-SOF v4) to PNCP contracts.

Matching key, validated against real records: contract year + process number
(digits only) + supplier CNPJ on GET /contratos. When the SOF holds more than
one record for the same key, amounts are summed and the count is kept.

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


def summarize(items: list, year: str, when: str) -> dict:
    out = {k: 0.0 for k in AMOUNTS.values()}
    for it in items:
        for src, dst in AMOUNTS.items():
            v = it.get(src)
            if isinstance(v, (int, float)):
                out[dst] += v
    out = {k: round(v, 2) for k, v in out.items()}
    numbers = [str(it.get("numOriginalContrato")).strip() for it in items if it.get("numOriginalContrato")]
    out.update(registros=len(items), ano=int(year), em=when,
               codigos=sorted({it.get("codContrato") for it in items if it.get("codContrato") is not None}),
               numero=numbers[0] if numbers else "",
               modalidade=next((it.get("txtDescricaoModalidade") for it in items if it.get("txtDescricaoModalidade")), ""))
    return collect.compact(out)


def lookup(sof: Sof, r: dict, when: str) -> dict:
    proc, cnpj = collect.digits(r["processo"]), r["cnpj"]
    for year in candidate_years(r):
        items = contract_list(sof.get("/contratos", {"anoContrato": year, "numProcesso": proc, "numCpfCnpj": cnpj}))
        if items:
            return summarize(items, year, when)
    return {"nao_encontrado": True, "em": when}


def due(r: dict, today: dt.date) -> bool:
    s = r.get("sof")
    if not s:
        return True
    age = (today - dt.date.fromisoformat(s["em"])).days
    if s.get("nao_encontrado"):
        return age >= RETRY_NOT_FOUND_DAYS
    end = max([r.get("fim") or ""] + [t.get("fim") or "" for t in r.get("termos") or []])
    running = not end or end >= (today - dt.timedelta(days=90)).isoformat()
    return age >= (REFRESH_ACTIVE_DAYS if running else REFRESH_ENDED_DAYS)


def plan(records: list, today: dt.date) -> list:
    todo = [r for r in records if eligible(r) and due(r, today)]
    never = sorted((r for r in todo if "sof" not in r), key=lambda r: r.get("publicacao", ""), reverse=True)
    stale = sorted((r for r in todo if "sof" in r), key=lambda r: r["sof"]["em"])
    return never + stale


def run(records: list, sof: Sof, today: dt.date, limit: int, deadline: float | None, clock=time.monotonic) -> dict:
    stats = {"consultados": 0, "encontrados": 0, "nao_encontrados": 0, "erros": 0}
    when = today.isoformat()
    for r in plan(records, today)[:limit]:
        if (deadline is not None and clock() >= deadline) or sof.unavailable:
            break
        try:
            r["sof"] = lookup(sof, r, when)
        except Exception as exc:  # keep going; the contract is retried next run
            stats["erros"] += 1
            log(f"  {r['id']}: {exc}")
            continue
        stats["consultados"] += 1
        stats["nao_encontrados" if r["sof"].get("nao_encontrado") else "encontrados"] += 1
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
    stats = run(data["registros"], sof, collect.today_sp(), a.max, deadline, sof.clock)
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
