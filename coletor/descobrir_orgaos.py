"""Discover São Paulo municipal executive bodies in PNCP and size their contracts (diagnostic only).

Manual and read-only: writes diagnostico/orgaos_descoberta.json and never touches coletor/orgaos.json,
data/ or the site. Two passes:

1. Purchases published by bodies located in the city (``contratacoes/publicacao`` filtered by the IBGE
   code), every modality (bidding, waiver, unenforceability...), month by month: which CNPJs and units of
   the municipal executive buy through PNCP, and how.
2. For every CNPJ found, and every CNPJ already monitored, the number of contracts and commitment notes
   published since 2021 (``contratos``, ``totalRegistros`` per window): what the collector would bring in.

Only institutional data is written: CNPJ, legal name, unit codes and names, counts.
"""
import argparse
import datetime as dt
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from collect import (API_CONSULTA, BACKFILL_START, IBGE_SAO_PAULO, ORGAOS_FILE, WINDOW_DAYS, Api,  # noqa: E402
                     OutOfTime, digits, is_sp_municipal_executive, log, text, today_sp, windows)

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "diagnostico" / "orgaos_descoberta.json"
META_FILE = ROOT / "data" / "meta.json"
MODALITIES = range(1, 15)  # PNCP modality codes; unknown codes are skipped with a warning
PURCHASE_PAGE = 50


def months(start: dt.date, end: dt.date):
    a = start.replace(day=1)
    while a <= end:
        nxt = (a.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        yield max(a, start), min(nxt - dt.timedelta(days=1), end)
        a = nxt


def scan_purchases(api, start: dt.date, end: dt.date, found: dict, others: dict, warnings: list,
                   modalities=MODALITIES, max_pages: int = 400) -> dict:
    """Fill `found` (executive CNPJs) and `others` (other municipal powers) from purchases published in the city."""
    skip = set()
    totals = Counter()
    for a, b in months(start, end):
        for m in modalities:
            if m in skip:
                continue
            page = 1
            while True:
                params = dict(dataInicial=a.strftime("%Y%m%d"), dataFinal=b.strftime("%Y%m%d"),
                              codigoModalidadeContratacao=m, codigoMunicipioIbge=IBGE_SAO_PAULO,
                              pagina=page, tamanhoPagina=PURCHASE_PAGE)
                try:
                    res = api.get(f"{API_CONSULTA}/contratacoes/publicacao", params)
                except OutOfTime:
                    raise
                except Exception as exc:  # noqa: BLE001 - recorded, the scan goes on
                    msg = str(exc)
                    if page == 1 and any(c in msg for c in ("400", "422", "Bad Request")):
                        skip.add(m)
                        warnings.append(f"modalidade {m} recusada pelo PNCP ({msg[:80]}); ignorada")
                    else:
                        warnings.append(f"compras {a}..{b} modalidade {m} página {page}: {msg[:120]}")
                    break
                if not res or not isinstance(res.get("data"), list):
                    break
                for x in res["data"]:
                    org = x.get("orgaoEntidade") or {}
                    unit = x.get("unidadeOrgao") or {}
                    cnpj = digits(org.get("cnpj"))
                    if len(cnpj) != 14:
                        continue
                    name = text(org.get("razaoSocial")) or cnpj
                    if org.get("esferaId") == "M" and str(unit.get("codigoIbge") or "") == IBGE_SAO_PAULO \
                            and not is_sp_municipal_executive(x):
                        o = others.setdefault(cnpj, {"razao_social": name, "poder": org.get("poderId"), "compras": 0})
                        o["compras"] += 1
                        continue
                    if not is_sp_municipal_executive(x):
                        continue
                    e = found.setdefault(cnpj, {"razao_social": name, "compras": Counter(), "unidades": {}})
                    kind = text(x.get("modalidadeNome")) or f"modalidade {m}"
                    e["compras"][kind] += 1
                    totals[kind] += 1
                    code = text(unit.get("codigoUnidade")) or "?"
                    u = e["unidades"].setdefault(code, {"nome": text(unit.get("nomeUnidade")), "compras": 0})
                    u["compras"] += 1
                pages = int(res.get("totalPaginas") or 1)
                if page >= pages:
                    break
                if page >= max_pages:
                    warnings.append(f"compras {a}..{b} modalidade {m}: {pages} páginas, lidas {max_pages}")
                    break
                page += 1
        log(f"compras {a:%Y-%m}: {len(found)} CNPJs do Executivo municipal até aqui")
    return totals


def count_contracts(api, cnpj: str, start: dt.date, end: dt.date, window_days: int = WINDOW_DAYS) -> tuple[int, int]:
    """Contracts/commitment notes published by `cnpj` in [start, end]; returns (total, failed windows).

    Wide windows mean fewer slow calls; if PNCP refuses the window size, the count restarts with the
    collector's own window size.
    """
    total, failed = 0, 0
    for i, (a, b) in enumerate(windows(start, end, window_days)):
        params = dict(dataInicial=a.strftime("%Y%m%d"), dataFinal=b.strftime("%Y%m%d"), cnpjOrgao=cnpj, pagina=1)
        res = None
        for size in (10, 500):
            try:
                res = api.get(f"{API_CONSULTA}/contratos", dict(params, tamanhoPagina=size))
                break
            except OutOfTime:
                raise
            except Exception as exc:  # noqa: BLE001
                msg = str(exc)
                refused = any(c in msg for c in ("400", "422"))
                if refused and i == 0 and size == 500 and window_days > WINDOW_DAYS:
                    return count_contracts(api, cnpj, start, end, WINDOW_DAYS)
                if size == 500 or not refused:
                    failed += 1
                    res = False
                    break
        if res:
            total += int(res.get("totalRegistros") or 0)
    return total, failed


def count_all(cnpjs, start, end, api=None, workers: int = 4, delay: float = 0.3, deadline=None,
              window_days: int = 365) -> tuple[dict, bool]:
    """Count contracts for many CNPJs; with no injected api, one client per worker thread."""
    counts, timed_out = {}, False
    if api is not None or workers <= 1:
        client = api or Api(delay=delay, deadline=deadline, timeout=90)
        for cnpj in cnpjs:
            try:
                counts[cnpj] = count_contracts(client, cnpj, start, end, window_days)
            except OutOfTime:
                return counts, True
            log(f"{cnpj}: {counts[cnpj][0]} contratos desde {start}")
        return counts, False
    from concurrent.futures import ThreadPoolExecutor

    def one(cnpj):
        try:
            client = Api(delay=delay, deadline=deadline, timeout=90)  # PNCP takes 30-60 s per count query
            return cnpj, count_contracts(client, cnpj, start, end, window_days)
        except OutOfTime:
            return cnpj, None

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for cnpj, res in pool.map(one, cnpjs):
            if res is None:
                timed_out = True
                continue
            counts[cnpj] = res
            log(f"{cnpj}: {res[0]} contratos desde {start}")
    return counts, timed_out


def build_report(found: dict, others: dict, known: dict, counts: dict, in_base: dict, totals: Counter,
                 period: dict, warnings: list, generated: str) -> dict:
    totals = Counter()  # from the per-body tallies, so a scan cut short by the time limit still adds up
    for f in found.values():
        totals.update(f.get("compras", Counter()))
    rows = []
    for cnpj in sorted(set(found) | set(known)):
        f = found.get(cnpj, {})
        k = known.get(cnpj)
        name = f.get("razao_social") or (k.get("nome") if isinstance(k, dict) else k) or cnpj
        total, failed = counts.get(cnpj, (None, 0))
        units = sorted(({"codigo": c, **u} for c, u in f.get("unidades", {}).items()),
                       key=lambda u: (-u["compras"], u["codigo"]))
        rows.append({
            "cnpj": cnpj, "razao_social": name, "monitorado": cnpj in known,
            "contratos_desde_2021": total, "janelas_com_falha": failed, "na_base_atual": in_base.get(cnpj),
            "compras_no_periodo": sum(f.get("compras", Counter()).values()),
            "compras_por_modalidade": dict(f.get("compras", Counter()).most_common()),
            "unidades": units,
        })
    rows.sort(key=lambda r: (r["monitorado"], -(r["contratos_desde_2021"] or 0), r["razao_social"]))
    new = [r for r in rows if not r["monitorado"]]
    mon = [r for r in rows if r["monitorado"]]
    return {
        "gerado_em": generated,
        "descricao": ("Órgãos do Executivo municipal de São Paulo que publicam no PNCP. Diagnóstico manual: "
                      "não altera a lista de órgãos coletados nem a base do site."),
        "periodo": period,
        "resumo": {
            "cnpjs_executivo": len(rows), "monitorados": len(mon), "nao_monitorados": len(new),
            "contratos_monitorados": sum(r["contratos_desde_2021"] or 0 for r in mon),
            "contratos_nao_monitorados": sum(r["contratos_desde_2021"] or 0 for r in new),
            "compras_no_periodo": sum(totals.values()),
            "compras_por_modalidade": dict(totals.most_common()),
            "monitorados_sem_compras_no_periodo": [r["cnpj"] for r in mon if not r["compras_no_periodo"]],
        },
        "orgaos": rows,
        "outros_poderes_municipais": [{"cnpj": c, **o} for c, o in sorted(others.items())],
        "avisos": warnings,
    }


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--inicio-compras", type=dt.date.fromisoformat, default=dt.date(2025, 1, 1))
    p.add_argument("--inicio-contratos", type=dt.date.fromisoformat, default=BACKFILL_START)
    p.add_argument("--fim", type=dt.date.fromisoformat)
    p.add_argument("--max-paginas", type=int, default=400)
    p.add_argument("--atraso", type=float, default=0.3)
    p.add_argument("--tempo-max", type=float, default=0, help="minutos (0 = sem limite)")
    p.add_argument("--saida", type=Path, default=DEFAULT_OUT)
    p.add_argument("--paralelo", type=int, default=4, help="consultas de contagem simultâneas")
    p.add_argument("--janela-dias", type=int, default=365, help="janela das contagens (cai para 90 se recusada)")
    p.add_argument("--retomar", action="store_true",
                   help="reaproveita a varredura de compras do relatório em --saida e refaz as contagens nulas ou incompletas")
    return p.parse_args(argv)


def load_previous(path: Path):
    """Rebuild the purchase scan from an earlier report (for --retomar)."""
    rep = json.loads(path.read_text(encoding="utf-8"))
    found, counts = {}, {}
    for r in rep["orgaos"]:
        if r["compras_no_periodo"]:
            found[r["cnpj"]] = {"razao_social": r["razao_social"], "compras": Counter(r["compras_por_modalidade"]),
                                "unidades": {u["codigo"]: {"nome": u["nome"], "compras": u["compras"]}
                                             for u in r["unidades"]}}
        if r["contratos_desde_2021"] is not None and not r["janelas_com_falha"]:
            counts[r["cnpj"]] = (r["contratos_desde_2021"], 0)  # incomplete counts are redone
    others = {o["cnpj"]: {k: v for k, v in o.items() if k != "cnpj"} for o in rep["outros_poderes_municipais"]}
    totals = Counter(rep["resumo"]["compras_por_modalidade"])
    return found, others, totals, counts, list(rep["avisos"]), rep["periodo"]


def main(argv=None, api=None) -> int:
    a = parse_args(argv)
    injected = api
    api = api or Api(delay=a.atraso)
    if a.tempo_max > 0 and api.deadline is None:
        api.deadline = api.clock() + a.tempo_max * 60
    end = a.fim or today_sp()
    known = json.loads(ORGAOS_FILE.read_text(encoding="utf-8"))
    try:
        in_base = json.loads(META_FILE.read_text(encoding="utf-8")).get("contratos_por_orgao") or {}
    except (OSError, ValueError):
        in_base = {}
    found, others, warnings, totals, counts = {}, {}, [], Counter(), {}
    period = {"compras": [a.inicio_compras.isoformat(), end.isoformat()],
              "contratos": [a.inicio_contratos.isoformat(), end.isoformat()]}
    if a.retomar:
        found, others, totals, counts, warnings, period = load_previous(a.saida)
        warnings = [w for w in warnings if "contagem de contratos" not in w]
        end = dt.date.fromisoformat(period["contratos"][1])
        start_c = dt.date.fromisoformat(period["contratos"][0])
    else:
        try:
            totals = scan_purchases(api, a.inicio_compras, end, found, others, warnings, max_pages=a.max_paginas)
        except OutOfTime:
            warnings.append("tempo máximo atingido na varredura de compras; resultado parcial")
            api.deadline = api.clock() + 30 * 60 if api.deadline is not None else None  # keep time to count
        start_c = a.inicio_contratos
    todo = [c for c in sorted(set(found) | set(known)) if c not in counts]
    fresh, timed_out = count_all(todo, start_c, end, api=injected, workers=a.paralelo, delay=a.atraso,
                                 deadline=getattr(api, "deadline", None), window_days=a.janela_dias)
    counts.update(fresh)
    if timed_out:
        warnings.append("tempo máximo atingido na contagem de contratos; contagens faltantes ficam nulas")
    report = build_report(found, others, known, counts, in_base, totals, period, warnings,
                          dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"))
    a.saida.parent.mkdir(parents=True, exist_ok=True)
    a.saida.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    log(json.dumps(report["resumo"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
