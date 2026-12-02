"""Build the two validation samples for the PNCP x SOF identity matcher (protocol in VALIDACAO.md).

Representative sample (R): eligible contracts stratified by agency (proportional allocation with a
per-agency floor), drawn deterministically from a public seed. Its weights allow population estimates.

Hard-case sample (D): contracts chosen because they are hard to match (several SOF records, oldest
contracts, amendments, value divergences, other ambiguities). It is used for error analysis only and
never mixed with R.

Outputs in validacao/:
  revisao_representativa.csv, revisao_dificil.csv  blind review sheets: SOF candidates are listed, but
                                                    not which one the matcher chose
  resultado_algoritmo.json                          the matcher's answer for every sampled contract
  amostras.json                                     seed, snapshot, allocation, quotas and shortfalls
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect  # noqa: E402
import pagamentos  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "validacao"
SIZE_R = 300
MIN_PER_STRATUM = 10
HARD_QUOTAS = {  # order is the assignment priority when a contract qualifies for several
    "multiplos_registros": 30,
    "antigo": 20,
    "aditamento": 20,
    "divergencia_valor": 20,
    "outras_ambiguidades": 10,
}
OLD_BEFORE = "2024-01-01"  # the base has no contract signed before 2023, so "old" means signed in 2023
CANDIDATE_FIELDS = ("codContrato", "numOriginalContrato", "anoContrato", "txtDescricaoOrgao",
                    "txtDescricaoModalidade", "valPrincipal", "valAditamentos", "valReajustes",
                    "valTotalEmpenhado", "valAnuladoEmpenho", "valEmpenhadoLiquido", "valLiquidado", "valPago")
REVIEW_COLUMNS = ["codigo_sof_correto", "evidencia_url", "evidencia_descricao", "revisor", "data_revisao", "observacao"]


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def draw_key(seed: str, rid: str) -> str:
    """Deterministic, auditable pseudo-random order: anyone can recompute it from the seed and the ids."""
    return hashlib.sha256(f"{seed}|{rid}".encode("utf-8")).hexdigest()


def allocate(sizes: dict, total: int, minimum: int) -> dict:
    """Proportional allocation with a floor per stratum (or the whole stratum if smaller), largest remainder."""
    if total >= sum(sizes.values()):
        return dict(sizes)
    fixed, free = {}, dict(sizes)
    while True:
        remaining = total - sum(fixed.values())
        pop = sum(free.values())
        prop = {h: remaining * n / pop for h, n in free.items()}
        pinned = {h: min(sizes[h], minimum) for h, x in prop.items() if x < min(sizes[h], minimum)}
        pinned.update({h: sizes[h] for h, x in prop.items() if x > sizes[h]})
        if not pinned:
            break
        fixed.update(pinned)
        for h in pinned:
            free.pop(h)
        if not free:
            return fixed
    base = {h: int(x) for h, x in prop.items()}
    left = remaining - sum(base.values())
    for h in sorted(prop, key=lambda h: (prop[h] - base[h], h), reverse=True)[:left]:
        base[h] += 1
    return {**fixed, **base}


def representative(eligible: list, seed: str, size: int | None = None, minimum: int | None = None):
    size, minimum = size or SIZE_R, minimum or MIN_PER_STRATUM
    strata = {}
    for r in eligible:
        strata.setdefault(r["orgao_cnpj"], []).append(r)
    alloc = allocate({h: len(v) for h, v in strata.items()}, size, minimum)
    chosen, design = [], {}
    for h in sorted(strata):
        n_h, N_h = alloc[h], len(strata[h])
        weight = N_h / n_h if n_h else 0.0
        design[h] = {"populacao": N_h, "amostra": n_h, "peso": round(weight, 4)}
        for r in sorted(strata[h], key=lambda r: draw_key(seed, r["id"]))[:n_h]:
            chosen.append((r, h, weight))
    return chosen, design


def safe_candidate(it: dict) -> dict:
    """Whitelisted SOF fields only; free text goes through the CPF scrubber (the gate checks again)."""
    out = {k: it.get(k) for k in CANDIDATE_FIELDS if it.get(k) is not None}
    for k in ("numOriginalContrato", "txtDescricaoOrgao", "txtDescricaoModalidade"):
        if k in out:
            out[k] = collect.scrub_cpf(out[k])
    return out


def has_amendment(r: dict, items: list) -> bool:
    return bool(r.get("termos")) or any((it.get("valAditamentos") or 0) > 0 or (it.get("valReajustes") or 0) > 0
                                        for it in items)


def value_divergence(r: dict, status: str, items: list) -> bool:
    if status == "forte_ressalva":
        return True
    alive = [it for it in items if pagamentos.alive(it)] or items
    return len(alive) == 1 and not pagamentos.near(alive[0].get("valPrincipal"), r.get("valor_global"))


def hard_categories(r: dict, result: dict, items: list) -> list:
    status = result["status"]
    cats = []
    if len(items) > 1:
        cats.append("multiplos_registros")
    if (r.get("assinatura") or "9999") < OLD_BEFORE:
        cats.append("antigo")
    if has_amendment(r, items):
        cats.append("aditamento")
    if items and value_divergence(r, status, items):
        cats.append("divergencia_valor")
    if status in ("ambiguo", "conflito", "inconclusivo", "provavel"):
        cats.append("outras_ambiguidades")
    return cats


class Prober:
    """Runs the production matcher on one contract and keeps the raw candidates for the review sheet."""

    def __init__(self, sof, when: str, max_lookups: int, deadline: float | None, clock=time.monotonic):
        self.sof, self.when, self.max, self.deadline, self.clock = sof, when, max_lookups, deadline, clock
        self.done, self.errors = 0, 0

    @property
    def exhausted(self) -> bool:
        return (self.done >= self.max or self.sof.unavailable
                or (self.deadline is not None and self.clock() >= self.deadline))

    def probe(self, r: dict):
        if self.exhausted:
            return None
        self.done += 1
        try:
            year, items = pagamentos.fetch_candidates(self.sof, r)
        except Exception as exc:
            self.errors += 1
            log(f"  {r['id']}: {exc}")
            return None
        result = (pagamentos.summarize(items, year, self.when, r) if items
                  else {"v": pagamentos.SOF_VERSION, "status": "nao_encontrado", "em": self.when})
        return result, items


def hard_sample(eligible: list, exclude: set, seed: str, prober: Prober, quotas: dict = HARD_QUOTAS):
    pool = sorted((r for r in eligible if r["id"] not in exclude), key=lambda r: draw_key(seed + "|D", r["id"]))
    need = dict(quotas)
    picked, seen = [], set()

    def take(r, probe, allowed):
        cats = hard_categories(r, probe[0], probe[1])
        for c in quotas:  # priority order
            if c in allowed and c in cats and need[c] > 0:
                need[c] -= 1
                picked.append((r, c, probe, cats))
                return True
        return False

    # Strata defined by PNCP attributes first, so they are not crowded out by the scan.
    for cat, pred in (("antigo", lambda r: (r.get("assinatura") or "9999") < OLD_BEFORE),
                      ("aditamento", lambda r: bool(r.get("termos")))):
        for r in pool:
            if need[cat] <= 0 or prober.exhausted:
                break
            if r["id"] in seen or not pred(r):
                continue
            seen.add(r["id"])
            probe = prober.probe(r)
            if probe:
                take(r, probe, set(quotas))
    # Then scan the shuffled pool for SOF-side difficulties.
    for r in pool:
        if not any(v > 0 for v in need.values()) or prober.exhausted:
            break
        if r["id"] in seen:
            continue
        seen.add(r["id"])
        probe = prober.probe(r)
        if probe:
            take(r, probe, {c for c, v in need.items() if v > 0})
    return picked, {c: v for c, v in need.items() if v > 0}, len(seen)


def fmt_money(v) -> str:
    return f"{v:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".") if isinstance(v, (int, float)) else ""


def candidates_text(items: list) -> str:
    parts = []
    for it in (safe_candidate(x) for x in items):
        parts.append(" | ".join([f"cod {it.get('codContrato', '')}", f"nº {it.get('numOriginalContrato', '') or '(sem número)'}",
                                 it.get("txtDescricaoOrgao", ""), f"principal {fmt_money(it.get('valPrincipal'))}",
                                 f"empenhado líq. {fmt_money(it.get('valEmpenhadoLiquido'))}",
                                 f"pago {fmt_money(it.get('valPago'))}"]))
    return " || ".join(parts)


def sheet_row(sample: str, stratum: str, weight, r: dict, items: list) -> dict:
    return {
        "amostra": sample, "estrato": stratum, "peso": "" if weight is None else f"{weight:.4f}",
        "id": r["id"], "orgao": r.get("orgao", ""), "unidade": r.get("unidade", ""),
        "numero_contrato_pncp": r.get("numero", ""), "processo": r.get("processo", ""),
        "cnpj_fornecedor": r.get("cnpj", ""), "fornecedor": collect.scrub_name(r.get("fornecedor", "")),
        "objeto": collect.scrub_cpf(r.get("objeto", ""))[:240], "valor_global": fmt_money(r.get("valor_global")),
        "assinatura": r.get("assinatura", ""), "url_pncp": r.get("url", ""),
        "n_candidatos_sof": len(items), "candidatos_sof": candidates_text(items),
        **{c: "" for c in REVIEW_COLUMNS},
    }


def algorithm_entry(sample: str, stratum: str, weight, r: dict, result: dict, items: list, cats=None) -> dict:
    return collect.compact({
        "amostra": sample, "estrato": stratum, "peso": weight, "id": r["id"], "orgao_cnpj": r["orgao_cnpj"],
        "status": result["status"], "codigo_escolhido": result.get("codigo"),
        "evidencia": result.get("evidencia"), "ano_sof": result.get("ano"), "registros": len(items),
        "valor_global": r.get("valor_global"), "categorias": cats,
        "candidatos": [safe_candidate(x) for x in items],
    })


def write_sheet(path: Path, rows: list):
    cols = list(rows[0].keys()) if rows else ["id"]
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, delimiter=";")
        w.writeheader()
        w.writerows(rows)


def reviewed_rows(out_dir: Path) -> int:
    """Rows that already carry any reviewer input; such work must never be overwritten silently."""
    count = 0
    for name in ("revisao_representativa.csv", "revisao_dificil.csv"):
        path = out_dir / name
        if path.exists():
            with path.open(encoding="utf-8-sig", newline="") as f:
                count += sum(any((row.get(c) or "").strip() for c in REVIEW_COLUMNS)
                             for row in csv.DictReader(f, delimiter=";"))
    return count


def build(records: list, sof, seed: str, when: str, max_lookups: int, deadline, clock=time.monotonic,
          out_dir: Path = OUT_DIR, snapshot: dict | None = None) -> dict:
    eligible = [r for r in records if pagamentos.eligible(r)]
    prober = Prober(sof, when, max_lookups, deadline, clock)
    sample_r, design = representative(eligible, seed)
    rows_r, algo = [], []
    missing_r = []
    for r, h, w in sample_r:
        probe = prober.probe(r)
        if not probe:
            missing_r.append(r["id"])
            continue
        result, items = probe
        rows_r.append(sheet_row("R", h, w, r, items))
        algo.append(algorithm_entry("R", h, round(w, 4), r, result, items))
    picked, shortfall, scanned = hard_sample(eligible, {r["id"] for r, _, _ in sample_r}, seed, prober)
    rows_d = []
    for r, cat, (result, items), cats in picked:
        rows_d.append(sheet_row("D", cat, None, r, items))
        algo.append(algorithm_entry("D", cat, None, r, result, items, cats))
    out_dir.mkdir(parents=True, exist_ok=True)
    write_sheet(out_dir / "revisao_representativa.csv", rows_r)
    write_sheet(out_dir / "revisao_dificil.csv", rows_d)
    (out_dir / "resultado_algoritmo.json").write_text(json.dumps(algo, ensure_ascii=False, indent=1), encoding="utf-8")
    summary = {
        "semente": seed, "consulta_sof_em": when, "versao_cruzamento": pagamentos.SOF_VERSION,
        **(snapshot or {}),
        "populacao_elegivel": len(eligible), "nao_elegiveis": len(records) - len(eligible),
        "representativa": {"tamanho_planejado": len(sample_r), "tamanho_obtido": len(rows_r), "minimo_por_orgao": MIN_PER_STRATUM,
                           "estratos": design, "nao_consultados": missing_r},
        "dificil": {"cotas": HARD_QUOTAS, "obtido": {c: sum(1 for x in picked if x[1] == c) for c in HARD_QUOTAS},
                    "faltaram": shortfall, "contratos_examinados": scanned, "antigo_significa": f"assinatura antes de {OLD_BEFORE}"},
        "consultas_sof": prober.done, "erros_sof": prober.errors,
    }
    (out_dir / "amostras.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main(argv=None, sof=None) -> int:
    p = argparse.ArgumentParser(description="Sorteia as amostras de validação do cruzamento PNCP × SOF.")
    p.add_argument("--semente", required=True)
    p.add_argument("--dados", type=Path, default=collect.DATA_DIR / "contratos.json")
    p.add_argument("--saida", type=Path, default=OUT_DIR)
    p.add_argument("--max-consultas", type=int, default=3000)
    p.add_argument("--tempo-max", type=float, default=55, help="minutos")
    p.add_argument("--substituir-revisao", action="store_true",
                   help="sobrescreve planilhas já revisadas (registre o motivo no VALIDACAO.md)")
    a = p.parse_args(argv)
    done = reviewed_rows(a.saida)
    if done and not a.substituir_revisao:
        log(f"{done} linha(s) já revisada(s) em {a.saida}; nada foi alterado. Um novo sorteio exige "
            "registrar no VALIDACAO.md por que a amostra anterior foi descartada.")
        return 3
    if sof is None:
        key, secret = os.environ.get("SOF_CONSUMER_KEY", ""), os.environ.get("SOF_CONSUMER_SECRET", "")
        if not (key and secret):
            log("SOF não configurado (SOF_CONSUMER_KEY / SOF_CONSUMER_SECRET).")
            return 1
        sof = pagamentos.Sof(key, secret)
    data = json.loads(a.dados.read_text(encoding="utf-8"))
    if data.get("modo") != "pncp":
        log("Base de amostra: nada a sortear.")
        return 1
    deadline = sof.clock() + a.tempo_max * 60 if a.tempo_max > 0 else None
    here = Path(__file__).resolve().parent
    snapshot = {"base_gerada_em": data.get("gerado_em"), "commit": os.environ.get("GITHUB_SHA", ""),
                # commit ids change if history is rewritten; file hashes keep the frozen matcher verifiable
                "sha256_codigo": {n: hashlib.sha256((here / n).read_bytes()).hexdigest()
                                  for n in ("pagamentos.py", "collect.py", "politica_sof.json")}}
    summary = build(data["registros"], sof, a.semente, collect.today_sp().isoformat(), a.max_consultas, deadline,
                    sof.clock, a.saida, snapshot)
    log(json.dumps({k: summary[k] for k in ("consultas_sof", "erros_sof")}, ensure_ascii=False),
        f"R={summary['representativa']['tamanho_obtido']}", f"D={summary['dificil']['obtido']}",
        f"faltaram={summary['dificil']['faltaram']}")
    incomplete = summary["representativa"]["tamanho_obtido"] < summary["representativa"]["tamanho_planejado"]
    return 2 if incomplete else 0


if __name__ == "__main__":
    sys.exit(main())
