"""Tests for the validation sampler and metrics (VALIDACAO.md)."""
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import privacy_gate  # noqa: E402
import validacao_amostra as va  # noqa: E402
import validacao_metricas as vm  # noqa: E402
from test_pagamentos import RECORD, TURISMO, FakeSof  # noqa: E402

SIZES = {"a": 9652, "b": 6062, "c": 2922, "d": 246, "e": 210, "f": 179, "g": 123, "h": 75, "i": 68, "j": 60, "k": 32}


def population():
    recs = []
    for org, n in (("o1", 400), ("o2", 120), ("o3", 15), ("o4", 6)):
        for i in range(n):
            recs.append(dict(RECORD, id=f"{org}-{i}", orgao_cnpj=org, numero=f"{i % 40 + 1:03d}/2026",
                             processo=f"6076.2026/{i:07d}-{i % 10}",
                             assinatura="2023-05-01" if i % 10 == 0 else "2025-03-01"))
    recs.append(dict(RECORD, id="pf", cnpj=""))  # individual supplier: not eligible
    return recs


def fake_sof():
    """Numbers follow the synthetic record i: most agree, some contradict, some lots, some value gaps."""
    def answer(p):
        i = int(p["numProcesso"][8:15])
        own = dict(TURISMO, codContrato=1000 + i, numOriginalContrato=f"{i % 40 + 1:03d}/2026-X",
                   valPrincipal=TURISMO["valPrincipal"] * (2 if i % 5 == 0 else 1))
        if i % 7 == 0:
            own["numOriginalContrato"] = "999/2026"
        items = [own] + ([dict(TURISMO, codContrato=5000 + i, numOriginalContrato="098/2026")] if i % 2 else [])
        return [{"lstContratos": items}]
    return FakeSof(answer)


class AllocationTests(unittest.TestCase):
    def test_allocation_matches_total_with_floor(self):
        alloc = va.allocate(SIZES, 300, 10)
        self.assertEqual(sum(alloc.values()), 300)
        self.assertTrue(all(alloc[h] >= min(10, SIZES[h]) for h in SIZES))
        self.assertTrue(alloc["a"] > alloc["b"] > alloc["c"] > alloc["d"])

    def test_small_strata_taken_whole_and_total_larger_than_population(self):
        self.assertEqual(va.allocate({"x": 3, "y": 500}, 50, 10), {"x": 3, "y": 47})
        self.assertEqual(va.allocate({"x": 3, "y": 4}, 50, 10), {"x": 3, "y": 4})

    def test_draw_is_deterministic_and_seed_dependent(self):
        recs = [r for r in population() if va.pagamentos.eligible(r)]
        a, _ = va.representative(recs, "s1", 60, 10)
        b, _ = va.representative(recs, "s1", 60, 10)
        c, _ = va.representative(recs, "s2", 60, 10)
        self.assertEqual([r["id"] for r, _, _ in a], [r["id"] for r, _, _ in b])
        self.assertNotEqual([r["id"] for r, _, _ in a], [r["id"] for r, _, _ in c])

    def test_weights_reconstruct_population(self):
        recs = [r for r in population() if va.pagamentos.eligible(r)]
        chosen, design = va.representative(recs, "s", 60, 10)
        self.assertAlmostEqual(sum(w for _, _, w in chosen), len(recs), places=6)
        self.assertEqual(design["o4"]["amostra"], 6)


def build_samples(d, max_lookups=5000):
    out = Path(d)
    old_size, va.SIZE_R = va.SIZE_R, 60
    try:
        summary = va.build(population(), fake_sof(), "seed", "2026-12-02", max_lookups, None, out_dir=out,
                           snapshot={"commit": "abc"})
    finally:
        va.SIZE_R = old_size
    return out, summary


class BuildTests(unittest.TestCase):
    build = staticmethod(build_samples)

    def test_samples_are_disjoint_blind_and_private(self):
        with tempfile.TemporaryDirectory() as d:
            out, summary = self.build(d)
            algo = json.loads((out / "resultado_algoritmo.json").read_text(encoding="utf-8"))
            r_ids = {e["id"] for e in algo if e["amostra"] == "R"}
            d_ids = {e["id"] for e in algo if e["amostra"] == "D"}
            self.assertFalse(r_ids & d_ids)
            self.assertNotIn("pf", r_ids | d_ids)
            header = (out / "revisao_representativa.csv").read_text(encoding="utf-8-sig").splitlines()[0].split(";")
            for hidden in ("status", "codigo_escolhido", "evidencia", "categorias"):
                self.assertNotIn(hidden, header)
            self.assertIn("codigo_sof_correto", header)
            self.assertEqual(privacy_gate.main([str(out)]), 0)
            self.assertEqual(summary["commit"], "abc")
            self.assertGreater(summary["dificil"]["obtido"]["multiplos_registros"], 0)
            self.assertGreater(summary["dificil"]["obtido"]["antigo"], 0)

    def test_reviewed_sheets_are_never_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            out, _ = build_samples(d)
            self.assertEqual(va.reviewed_rows(out), 0)
            MetricsTests()._review(out, lambda e: "nenhum")
            before = (out / "revisao_dificil.csv").read_bytes()
            self.assertGreater(va.reviewed_rows(out), 0)
            self.assertEqual(va.main(["--semente", "x", "--saida", d], sof=fake_sof()), 3)
            self.assertEqual((out / "revisao_dificil.csv").read_bytes(), before)

    def test_main_records_code_hashes(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d) / "contratos.json"
            data.write_text(json.dumps({"modo": "pncp", "gerado_em": "x", "registros": population()}), encoding="utf-8")
            old_size, va.SIZE_R = va.SIZE_R, 60
            try:
                va.main(["--semente", "s", "--dados", str(data), "--saida", d, "--tempo-max", "0"], sof=fake_sof())
            finally:
                va.SIZE_R = old_size
            summary = json.loads((Path(d) / "amostras.json").read_text(encoding="utf-8"))
            self.assertEqual(len(summary["sha256_codigo"]["pagamentos.py"]), 64)

    def test_budget_exhaustion_is_reported_not_hidden(self):
        with tempfile.TemporaryDirectory() as d:
            _, summary = self.build(d, max_lookups=20)
            self.assertLess(summary["representativa"]["tamanho_obtido"], 60)
            self.assertTrue(summary["representativa"]["nao_consultados"])
            self.assertTrue(summary["dificil"]["faltaram"])


class MetricsTests(unittest.TestCase):
    def test_upper_bound(self):
        self.assertAlmostEqual(vm.upper_bound(0, 6), 1 - 0.05 ** (1 / 6), places=6)
        self.assertLessEqual(vm.upper_bound(0, 149), 0.02)
        self.assertGreater(vm.upper_bound(0, 148), 0.02)
        self.assertGreater(vm.upper_bound(1, 200), 0.02)
        self.assertIsNone(vm.upper_bound(0, 0))

    def test_judge(self):
        chosen = {"codigo_escolhido": 7}
        self.assertEqual(vm.judge(chosen, 7), "correto")
        self.assertEqual(vm.judge(chosen, 8), "errado")
        self.assertEqual(vm.judge(chosen, "nenhum"), "errado")
        self.assertEqual(vm.judge(chosen, "indeterminado"), "indeterminado")
        self.assertEqual(vm.judge({}, 9), "perdeu")
        self.assertEqual(vm.judge({}, "nenhum"), "recusou_certo")
        self.assertEqual(vm.judge(chosen, "pendente"), "pendente")
        self.assertEqual(vm.truth_of(" 18958 "), 18958)
        self.assertEqual(vm.truth_of("Nenhum"), "nenhum")

    def test_approval_rule(self):
        def metrics(r_cases, r_wrong, d_wrong=0, undetermined=0):
            ok = r_cases - r_wrong - undetermined
            r = {"casos": r_cases, "errados": r_wrong, "indeterminados": undetermined, "pendentes": 0,
                 "limite_superior_95_atribuicao_errada": vm.upper_bound(r_wrong, ok + r_wrong)}
            return {"R": {"por_classe": {"forte": r}}, "D": {"por_classe": {"forte": {"errados": d_wrong, "pendentes": 0}}}}
        self.assertTrue(vm.approval(metrics(160, 0))["forte"]["atende"])
        self.assertFalse(vm.approval(metrics(140, 0))["forte"]["atende"])        # too few cases
        self.assertFalse(vm.approval(metrics(160, 1))["forte"]["atende"])        # one error needs ~236 cases
        self.assertTrue(vm.approval(metrics(240, 1))["forte"]["atende"])
        self.assertFalse(vm.approval(metrics(160, 0, d_wrong=1))["forte"]["atende"])
        self.assertFalse(vm.approval(metrics(200, 0, undetermined=25))["forte"]["atende"])
        self.assertFalse(vm.approval(metrics(160, 0))["provavel"]["atende"])     # no cases at all

    def _review(self, out, verdict):
        for name in vm.SHEETS.values():
            path = out / name
            with path.open(encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f, delimiter=";"))
            algo = {e["id"]: e for e in json.loads((out / "resultado_algoritmo.json").read_text(encoding="utf-8"))}
            for row in rows:
                row["codigo_sof_correto"] = verdict(algo[row["id"]])
            with path.open("w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0].keys()), delimiter=";")
                w.writeheader()
                w.writerows(rows)

    def test_metrics_are_separate_and_criteria_follow_the_errors(self):
        with tempfile.TemporaryDirectory() as d:
            out, _ = build_samples(d)
            m = vm.compute(out)
            self.assertEqual(m["R"]["pendentes"], m["R"]["contratos"])
            self.assertFalse(m["criterios"]["forte"]["atende"])
            # Every chosen record confirmed by the reviewer: still not approved, because fewer than 149 cases.
            self._review(out, lambda e: str(e.get("codigo_escolhido") or "nenhum"))
            m = vm.compute(out)
            self.assertEqual((m["R"]["pendentes"], m["D"]["pendentes"]), (0, 0))
            self.assertEqual(m["R"]["por_classe"]["forte"]["errados"], 0)
            self.assertEqual(m["R"]["contratos"] + m["D"]["contratos"],
                             len(json.loads((out / "resultado_algoritmo.json").read_text(encoding="utf-8"))))
            self.assertIn("A1", " ".join(m["criterios"]["forte"]["motivos"]))
            # One wrong attribution in the hard sample blocks the class regardless of R.
            first_d = next(e for e in json.loads((out / "resultado_algoritmo.json").read_text(encoding="utf-8"))
                           if e["amostra"] == "D" and e.get("codigo_escolhido") is not None)
            self._review(out, lambda e: "nenhum" if e["id"] == first_d["id"] else str(e.get("codigo_escolhido") or "nenhum"))
            m = vm.compute(out)
            self.assertEqual(m["D"]["por_classe"][first_d["status"]]["errados"], 1)
            self.assertIn("A2", " ".join(m["criterios"][first_d["status"]]["motivos"]))
            self.assertEqual(m["politica_atual"], [])


if __name__ == "__main__":
    unittest.main()
