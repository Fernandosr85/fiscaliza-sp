#!/usr/bin/env python3
"""One-off diagnostic for stage 3 sources: GeoSampa WFS, the open-data portal (CKAN) and Obras Abertas.

Writes diagnostico/geo.json with feature counts, field names and small samples.
For SP 156 request layers only field names are stored (no addresses or free text).
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "diagnostico" / "geo.json"
WFS = "https://wfs.geosampa.prefeitura.sp.gov.br/geoserver/geoportal/wfs"
LAYERS = [
    "subprefeitura", "distrito_municipal", "sac_tapa_buraco", "sac_limpeza_bueiro", "sac_remocao_entulho",
    "sac_falta_varricao", "controle_uso_via_publica_geoinfra", "obra_drenagem_planejada",
    "intervencao_caderno_drenagem", "servico_varricao_lote_amlurb", "iluminacao_publica",
    "risco_ocorrencia_alagamento", "obra_arte",
]
UA = {"User-Agent": "FiscalizaSP/0.3 (+https://github.com/Fernandosr85/fiscaliza-sp)"}


def get(url: str, timeout: int = 90):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except OSError as exc:
        return None, f"{type(exc).__name__}: {exc}".encode()


def wfs(layer: str) -> dict:
    out = {"camada": layer}
    q = {"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": f"geoportal:{layer}"}
    status, body = get(WFS + "?" + urllib.parse.urlencode(dict(q, resultType="hits")))
    out["status_contagem"] = status
    m = re.search(rb'numberMatched="(\d+)"', body or b"")
    out["total"] = int(m[1]) if m else None
    status, body = get(WFS + "?" + urllib.parse.urlencode(dict(q, count=2, outputFormat="application/json",
                                                                srsName="EPSG:4326")))
    out["status_amostra"] = status
    try:
        fc = json.loads(body)
        feats = fc.get("features") or []
        out["geometria"] = feats[0]["geometry"]["type"] if feats and feats[0].get("geometry") else None
        out["campos"] = sorted(feats[0]["properties"].keys()) if feats else []
        if feats and not layer.startswith("sac_"):
            out["exemplo"] = {k: v for k, v in feats[0]["properties"].items() if not isinstance(v, (dict, list))}
        elif feats:  # 156 requests: keep only date-like fields
            out["exemplo_datas"] = {k: v for k, v in feats[0]["properties"].items() if re.search(r"dat|ano|mes", k, re.I)}
    except (ValueError, KeyError, TypeError, IndexError):
        out["corpo"] = (body or b"")[:200].decode("utf-8", "replace")
    return out


def ckan(query: str) -> dict:
    url = "http://dados.prefeitura.sp.gov.br/api/3/action/package_search?" + urllib.parse.urlencode({"q": query, "rows": 10})
    status, body = get(url)
    out = {"consulta": query, "status": status}
    try:
        res = json.loads(body)["result"]
        out["total"] = res["count"]
        out["conjuntos"] = [{"nome": p["name"], "titulo": p["title"], "atualizado": p.get("metadata_modified"),
                             "recursos": [{"nome": r.get("name"), "formato": r.get("format"), "url": r.get("url")}
                                          for r in p.get("resources", [])][:8]} for p in res["results"]]
    except (ValueError, KeyError, TypeError):
        out["corpo"] = (body or b"")[:200].decode("utf-8", "replace")
    return out


def obras_abertas() -> dict:
    status, body = get("https://obrasabertas.prefeitura.sp.gov.br/")
    text = (body or b"").decode("utf-8", "replace")
    title = re.search(r"<title>(.*?)</title>", text, re.S)
    endpoints = sorted(set(re.findall(r"""["'](/?(?:api|dados|services?)/[^"'\s]{2,120})["']""", text)))
    scripts = sorted(set(re.findall(r"""<script[^>]+src=["']([^"']+)["']""", text)))[:10]
    return {"status": status, "titulo": title[1].strip() if title else None, "endpoints_no_html": endpoints[:30],
            "scripts": scripts, "inicio": text[:300]}


def main() -> int:
    report = {"executado_em": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
              "geosampa_wfs": [wfs(layer) for layer in LAYERS],
              "dados_abertos": [ckan(q) for q in ("obras abertas", "obras", "execução orçamentária")],
              "obras_abertas": obras_abertas()}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({l["camada"]: l.get("total") for l in report["geosampa_wfs"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
