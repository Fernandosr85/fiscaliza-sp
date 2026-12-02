"""Metrics for the PNCP x SOF validation samples, computed separately for each sample (VALIDACAO.md).

Inputs, in the restricted folder (never the public repository): resultado_algoritmo*.json and the
filled review sheets. In column codigo_sof_correto the reviewer writes the SOF codContrato that really is
this contract, "nenhum" when no listed candidate is, or "indeterminado" when the documents do not
settle it. Blank means not reviewed. Samples: R (representative), D (hard cases), F (fixed-size
extension of the 'forte' class).

Approval of a class (all required; VALIDACAO.md 5.6):
  A1  fixed-size sample of the class (F for 'forte'): one-sided 95% upper bound of the
      wrong-attribution rate <= 1% (99% precision), at most 10% undetermined, nothing pending
  A2  no wrong attribution of the class in D
  A3  no wrong attribution of the class in R

This script reports the criteria; it never edits coletor/politica_sof.json. Approving a class is a
human commit that cites these metrics in VALIDACAO.md.
"""
import argparse
import csv
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect  # noqa: E402
import pagamentos  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SHEETS = {"R": "revisao_representativa.csv", "D": "revisao_dificil.csv", "F": "revisao_forte.csv"}
RESULTS = ("resultado_algoritmo.json", "resultado_algoritmo_forte.json")
FIXED_SAMPLE = {"forte": "F"}  # class -> sample that criterion A1 is evaluated on
MAX_WRONG_UPPER = 0.01    # A1: one-sided 95% upper bound of the wrong-attribution rate (precision >= 99%)
MAX_UNDETERMINED = 0.10   # A1: share of the class left undetermined after review
ALPHA = 0.05


def binom_cdf(k: int, n: int, p: float) -> float:
    if p <= 0:
        return 1.0
    if p >= 1:
        return 0.0 if k < n else 1.0
    lp, lq = math.log(p), math.log1p(-p)
    return min(1.0, sum(math.exp(math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * lp + (n - i) * lq)
                        for i in range(k + 1)))


def upper_bound(errors: int, n: int, alpha: float = ALPHA) -> float | None:
    """Exact (Clopper-Pearson) one-sided upper confidence bound for a binomial proportion."""
    if n == 0:
        return None
    if errors >= n:
        return 1.0
    lo, hi = errors / n, 1.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if binom_cdf(errors, n, mid) > alpha:
            lo = mid
        else:
            hi = mid
    return hi


def truth_of(cell: str):
    v = (cell or "").strip().lower()
    if not v:
        return "pendente"
    if v in ("nenhum", "indeterminado"):
        return v
    digits = collect.digits(v)
    return int(digits) if digits else "invalido"


def human_confirmed(row: dict) -> bool:
    """A verdict counts only when a reviewer signed it; AI suggestions awaiting confirmation stay pending.

    The reviewer field must be filled and must not say the confirmation is still pending (for example
    "ChatGPT (triagem IA, conferência humana pendente)"); "Fernando (triagem IA conferida)" counts."""
    reviewer = (row.get("revisor") or "").strip().lower()
    return bool(reviewer) and "pendente" not in reviewer


def judge(entry: dict, truth) -> str:
    """correto | errado | indeterminado | pendente (chosen record) / recusou_certo | perdeu | indeterminado | pendente."""
    chosen = entry.get("codigo_escolhido")
    if truth in ("pendente", "invalido"):
        return "pendente"
    if truth == "indeterminado":
        return "indeterminado"
    if chosen is not None:
        return "correto" if truth == chosen else "errado"
    return "perdeu" if isinstance(truth, int) else "recusou_certo"


def financial_divergence(entry: dict) -> bool:
    chosen = next((c for c in entry.get("candidatos", []) if c.get("codContrato") == entry.get("codigo_escolhido")), None)
    return bool(chosen) and not pagamentos.near(chosen.get("valPrincipal"), entry.get("valor_global"))


def rate(a, b):
    return round(a / b, 4) if b else None


def sample_metrics(entries: list, weighted: bool) -> dict:
    n = len(entries)
    reviewed = [e for e in entries if e["julgamento"] != "pendente"]
    by_status = {}
    for e in entries:
        by_status[e["status"]] = by_status.get(e["status"], 0) + 1
    classes = {}
    for cls in collect.SOF_DISPLAYABLE:
        es = [e for e in entries if e["status"] == cls]
        ok = sum(e["julgamento"] == "correto" for e in es)
        bad = sum(e["julgamento"] == "errado" for e in es)
        und = sum(e["julgamento"] == "indeterminado" for e in es)
        pend = sum(e["julgamento"] == "pendente" for e in es)
        c = {"casos": len(es), "corretos": ok, "errados": bad, "indeterminados": und, "pendentes": pend,
             "precisao": rate(ok, ok + bad), "atribuicao_errada": rate(bad, ok + bad),
             "limite_superior_95_atribuicao_errada": upper_bound(bad, ok + bad),
             "limite_superior_95_indeterminados_como_erro": upper_bound(bad + und, ok + bad + und),
             "divergencia_financeira": rate(sum(financial_divergence(e) for e in es if e["julgamento"] == "correto"), ok),
             "ids_errados": [e["id"] for e in es if e["julgamento"] == "errado"]}
        if weighted:
            wd = sum(e["peso"] for e in es if e["julgamento"] in ("correto", "errado"))
            c["atribuicao_errada_ponderada"] = rate(sum(e["peso"] for e in es if e["julgamento"] == "errado"), wd)
        classes[cls] = c
    chosen = [e for e in entries if e.get("codigo_escolhido") is not None]
    decided = [e for e in chosen if e["julgamento"] in ("correto", "errado")]
    wrong = sum(e["julgamento"] == "errado" for e in decided)
    out = {
        "contratos": n, "revisados": len(reviewed), "pendentes": n - len(reviewed),
        "por_situacao": by_status,
        "cobertura_registro_escolhido": rate(len(chosen), n),
        "taxa_ambiguo": rate(by_status.get("ambiguo", 0), n),
        "taxa_nao_encontrado": rate(by_status.get("nao_encontrado", 0), n),
        "taxa_conflito": rate(by_status.get("conflito", 0), n),
        "taxa_inconclusivo": rate(by_status.get("inconclusivo", 0), n),
        "atribuicao_errada_geral": rate(wrong, len(decided)),
        "limite_superior_95_atribuicao_errada_geral": upper_bound(wrong, len(decided)),
        "correspondencias_perdidas": sum(e["julgamento"] == "perdeu" for e in entries),
        "ids_perdidos": [e["id"] for e in entries if e["julgamento"] == "perdeu"],
        "por_classe": classes,
    }
    if weighted:
        wn = sum(e["peso"] for e in entries)
        out["cobertura_registro_escolhido_ponderada"] = rate(sum(e["peso"] for e in chosen), wn)
    return out


def approval(metrics: dict) -> dict:
    out = {}
    for cls in collect.SOF_DISPLAYABLE:
        reasons = []
        fixed = FIXED_SAMPLE.get(cls)
        cf = metrics.get(fixed, {}).get("por_classe", {}).get(cls, {}) if fixed else {}
        if not fixed or not cf.get("casos"):
            reasons.append("A1: sem amostra de tamanho fixo revisada para a classe")
        else:
            ub = cf.get("limite_superior_95_atribuicao_errada")
            if cf.get("pendentes"):
                reasons.append(f"A1: {cf['pendentes']} caso(s) sem revisão na amostra {fixed}")
            if ub is None or ub > MAX_WRONG_UPPER:
                reasons.append(f"A1: limite superior de 95% da atribuição errada = {ub} (máximo {MAX_WRONG_UPPER})")
            if cf["indeterminados"] / cf["casos"] > MAX_UNDETERMINED:
                reasons.append(f"A1: mais de {MAX_UNDETERMINED:.0%} dos casos indeterminados")
        for code, sample in (("A2", "D"), ("A3", "R")):
            c = metrics.get(sample, {}).get("por_classe", {}).get(cls, {})
            if c.get("pendentes"):
                reasons.append(f"{code}: {c['pendentes']} caso(s) sem revisão na amostra {sample}")
            if c.get("errados"):
                reasons.append(f"{code}: {c['errados']} atribuição(ões) errada(s) na amostra {sample}")
        out[cls] = {"atende": not reasons, "motivos": reasons}
    return out


def parse_brl(value: str):
    v = (value or "").strip().replace(".", "").replace(",", ".")
    try:
        return float(v)
    except ValueError:
        return None


def reclassify(entry: dict, row: dict) -> dict:
    """Answer of the current matcher version for a sampled contract, from the stored SOF candidates.

    Reviewers name the true SOF record among the candidates, so their verdicts do not depend on the
    matcher version; only the algorithm's answer is recomputed. The candidates themselves are covered by
    the SHA-256 commitment of the sealed results file."""
    record = {"numero": row.get("numero_contrato_pncp"), "orgao": row.get("orgao"), "unidade": row.get("unidade"),
              "valor_global": parse_brl(row.get("valor_global"))}
    items = entry.get("candidatos") or []
    if pagamentos.is_empenho(record):
        status, chosen = "empenho", None
    elif not items:
        status, chosen = "nao_encontrado", None
    else:
        status, chosen, _ = pagamentos.classify(items, record)
    out = dict(entry, status=status, codigo_escolhido=chosen.get("codContrato") if chosen else None,
               versao_cruzamento=pagamentos.SOF_VERSION, status_no_sorteio=entry.get("status"))
    if not chosen:
        out.pop("codigo_escolhido")
    return out


def load(val_dir: Path, current_version: bool = True):
    algo = []
    for name in RESULTS:
        if (val_dir / name).exists():
            algo += json.loads((val_dir / name).read_text(encoding="utf-8"))
    truth, rows = {}, {}
    for sample, name in SHEETS.items():
        path = val_dir / name
        if path.exists():
            with path.open(encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f, delimiter=";"):
                    truth[(sample, row["id"])] = truth_of(row.get("codigo_sof_correto")) if human_confirmed(row) else "pendente"
                    rows[(sample, row["id"])] = row
    if current_version:
        algo = [reclassify(e, rows[(e["amostra"], e["id"])]) if (e["amostra"], e["id"]) in rows else e for e in algo]
    for e in algo:
        e["julgamento"] = judge(e, truth.get((e["amostra"], e["id"]), "pendente"))
        e["peso"] = e.get("peso") or 1.0
    return algo


def compute(val_dir: Path) -> dict:
    algo = load(val_dir)
    present = [s for s in SHEETS if any(e["amostra"] == s for e in algo)]
    metrics = {s: sample_metrics([e for e in algo if e["amostra"] == s], weighted=(s == "R")) for s in present}
    if "D" in metrics:
        metrics["D"]["por_categoria"] = {}
        for e in algo:
            if e["amostra"] == "D":
                c = metrics["D"]["por_categoria"].setdefault(e["estrato"], {"casos": 0, "errados": 0, "perdidos": 0})
                c["casos"] += 1
                c["errados"] += e["julgamento"] == "errado"
                c["perdidos"] += e["julgamento"] == "perdeu"
    metrics["criterios"] = approval(metrics)
    metrics["versao_cruzamento_avaliada"] = pagamentos.SOF_VERSION
    metrics["politica_atual"] = collect.sof_display_policy()
    return metrics


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Métricas das amostras de validação PNCP × SOF.")
    p.add_argument("--pasta", type=Path, required=True, help="pasta restrita com planilhas revisadas e resultados")
    a = p.parse_args(argv)
    metrics = compute(a.pasta)
    (a.pasta / "metricas.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    for s in (x for x in SHEETS if x in metrics):
        m = metrics[s]
        print(f"[{s}] {m['contratos']} contratos, {m['revisados']} revisados; atribuição errada geral "
              f"{m['atribuicao_errada_geral']} (limite 95%: {m['limite_superior_95_atribuicao_errada_geral']})")
    for cls, v in metrics["criterios"].items():
        print(f"  {cls}: {'atende' if v['atende'] else 'não atende'}" + ("" if v["atende"] else " · " + "; ".join(v["motivos"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
