#!/usr/bin/env python3
"""One-off diagnostic for the São Paulo SOF v4 API (apilib.prefeitura.sp.gov.br).

Checks whether PNCP contracts can be matched to SOF contracts (and their paid
amounts) using year + process number + supplier CNPJ, and records which
process-number format the API accepts. Writes diagnostico/sof.json, which
holds only public budget data and HTTP statuses, never credentials.

Credentials (GitHub secrets), in order of preference:
    SOF_CONSUMER_KEY + SOF_CONSUMER_SECRET  -> OAuth2 client_credentials token
    SOF_TOKEN                               -> a ready access token
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://gateway.apilib.prefeitura.sp.gov.br/sf/sof/v4"
TOKEN_URL = "https://gateway.apilib.prefeitura.sp.gov.br/token"
OUT = ROOT / "diagnostico" / "sof.json"


def scrub(text: str, secrets: list[str]) -> str:
    for s in secrets:
        if s:
            text = text.replace(s, "***")
    return text


def http(url: str, headers: dict, data: bytes | None = None):
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except OSError as exc:
        return None, f"{type(exc).__name__}: {exc}"


def get_token(report: dict) -> str:
    key, secret = os.environ.get("SOF_CONSUMER_KEY", ""), os.environ.get("SOF_CONSUMER_SECRET", "")
    if key and secret:
        basic = base64.b64encode(f"{key}:{secret}".encode()).decode()
        status, body = http(TOKEN_URL, {"Authorization": f"Basic {basic}",
                                        "Content-Type": "application/x-www-form-urlencoded"},
                            b"grant_type=client_credentials")
        report["token"] = {"metodo": "client_credentials", "status": status}
        try:
            payload = json.loads(body)
            report["token"]["expira_em_s"] = payload.get("expires_in")
            if payload.get("access_token"):
                return payload["access_token"]
        except ValueError:
            pass
        report["token"]["erro"] = scrub(body[:300], [key, secret])
    token = os.environ.get("SOF_TOKEN", "")
    report.setdefault("token", {})["fallback_sof_token"] = bool(token)
    return token


def pick_samples(n: int = 6) -> list[dict]:
    data = json.loads((ROOT / "data" / "contratos.json").read_text(encoding="utf-8"))
    seen_orgs, out = set(), []
    rows = sorted(data["registros"], key=lambda r: r.get("publicacao", ""), reverse=True)
    for r in rows:
        if r.get("processo") and len(r.get("cnpj", "")) == 14 and r["orgao_cnpj"] not in seen_orgs:
            seen_orgs.add(r["orgao_cnpj"])
            out.append(r)
        if len(out) >= n:
            break
    return out


def main() -> int:
    report = {"executado_em": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "base": BASE}
    token = get_token(report)
    secrets = [token, os.environ.get("SOF_CONSUMER_KEY", ""), os.environ.get("SOF_CONSUMER_SECRET", "")]
    if not token:
        report["conclusao"] = "Sem credenciais: configure SOF_CONSUMER_KEY/SOF_CONSUMER_SECRET ou SOF_TOKEN."
    else:
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        tests = []
        for r in pick_samples():
            year_id = r["id"][-4:]
            years = list(dict.fromkeys([year_id, (r.get("assinatura") or "")[:4]]))
            procs = list(dict.fromkeys([r["processo"], re.sub(r"\D", "", r["processo"])]))
            case = {"pncp_id": r["id"], "processo": r["processo"], "cnpj": r["cnpj"],
                    "valor_global_pncp": r.get("valor_global"), "tentativas": []}
            for year in filter(None, years):
                for proc in procs:
                    for with_cnpj in (True, False):
                        params = {"anoContrato": year, "numProcesso": proc}
                        if with_cnpj:
                            params["numCpfCnpj"] = r["cnpj"]
                        status, body = http(f"{BASE}/contratos?{urllib.parse.urlencode(params)}", headers)
                        attempt = {"params": params, "status": status}
                        try:
                            payload = json.loads(body)
                            item = payload[0] if isinstance(payload, list) and payload else payload
                            lst = (item or {}).get("lstContratos") or []
                            attempt["retorno"] = (item or {}).get("retorno") or (item or {}).get("metadados")
                            attempt["n"] = len(lst)
                            if lst:
                                attempt["primeiro"] = lst[0]
                        except (ValueError, AttributeError, TypeError):
                            attempt["corpo"] = scrub(body[:300], secrets)
                        case["tentativas"].append(attempt)
                        if attempt.get("n"):
                            break
                    if case["tentativas"][-1].get("n"):
                        break
                if case["tentativas"] and case["tentativas"][-1].get("n"):
                    break
            case["encontrado"] = bool(case["tentativas"] and case["tentativas"][-1].get("n"))
            tests.append(case)
        report["contratos"] = tests

        # Shape of /empenhos (does it carry the process number?)
        if tests:
            cnpj = tests[0]["cnpj"]
            month = (dt.date.today().replace(day=1) - dt.timedelta(days=1))
            status, body = http(f"{BASE}/empenhos?" + urllib.parse.urlencode(
                {"anoEmpenho": month.year, "mesEmpenho": month.month, "numCpfCnpj": cnpj}), headers)
            emp = {"status": status}
            try:
                payload = json.loads(body)
                item = payload[0] if isinstance(payload, list) and payload else payload
                lst = next((v for v in (item or {}).values() if isinstance(v, list)), [])
                emp["n"] = len(lst)
                emp["campos"] = sorted(lst[0].keys()) if lst else []
                emp["primeiro"] = lst[0] if lst else None
            except (ValueError, AttributeError, TypeError, StopIteration):
                emp["corpo"] = scrub(body[:300], secrets)
            report["empenhos"] = emp
        found = sum(c["encontrado"] for c in tests)
        report["conclusao"] = f"{found} de {len(tests)} contratos do PNCP encontrados no SOF."

    OUT.parent.mkdir(exist_ok=True)
    text = scrub(json.dumps(report, ensure_ascii=False, indent=2), secrets)
    OUT.write_text(text + "\n", encoding="utf-8")
    print(report["conclusao"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
