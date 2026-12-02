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


def population(big=400):
    recs = []
    for org, n in (("o1", big), ("o2", 120), ("o3", 15), ("o4", 6)):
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
    """Returns (public folder, restricted folder, summary)."""
    pub, res = Path(d) / "publico", Path(d) / "restrito"
    old_size, va.SIZE_R = va.SIZE_R, 60
    try:
        summary = va.build(population(), fake_sof(), "seed", "2026-12-02", max_lookups, None, out_dir=pub,
                           snapshot={"base_gerada_em": "x"}, restricted_dir=res)
    finally:
        va.SIZE_R = old_size
    return pub, res, summary


def review(res, verdict, reviewer="Fernando"):
    """Fill every restricted sheet's codigo_sof_correto with verdict(algorithm entry)."""
    algo = {}
    for name in vm.RESULTS:
        if (res / name).exists():
            algo.update({(e["amostra"], e["id"]): e for e in json.loads((res / name).read_text(encoding="utf-8"))})
    for sample, name in vm.SHEETS.items():
        path = res / name
        if not path.exists():
            continue
        with path.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f, delimiter=";"))
        for row in rows:
            row["codigo_sof_correto"] = verdict(algo[(sample, row["id"])])
            row["revisor"] = reviewer
        if rows:
            with path.open("w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0].keys()), delimiter=";")
                w.writeheader()
                w.writerows(rows)


class BuildTests(unittest.TestCase):
    def test_samples_are_disjoint_blind_and_restricted(self):
        with tempfile.TemporaryDirectory() as d:
            pub, res, summary = build_samples(d)
            algo = json.loads((res / "resultado_algoritmo.json").read_text(encoding="utf-8"))
            r_ids = {e["id"] for e in algo if e["amostra"] == "R"}
            d_ids = {e["id"] for e in algo if e["amostra"] == "D"}
            self.assertFalse(r_ids & d_ids)
            self.assertNotIn("pf", r_ids | d_ids)
            header = (res / "revisao_representativa.csv").read_text(encoding="utf-8-sig").splitlines()[0].split(";")
            for hidden in ("status", "codigo_escolhido", "evidencia", "categorias"):
                self.assertNotIn(hidden, header)
            self.assertIn("codigo_sof_correto", header)
            # the public folder holds only the summary: no SOF amounts, no algorithm answers
            self.assertEqual(sorted(x.name for x in pub.iterdir()), ["amostras.json"])
            public = (pub / "amostras.json").read_text(encoding="utf-8")
            for leaked in ("valPago", "valPrincipal", "forte", "codigo_escolhido"):
                self.assertNotIn(leaked, public)
            self.assertEqual(set(summary["ids"]["R"]), r_ids)
            for name, digest in summary["compromissos_sha256"].items():
                self.assertEqual(va.sha256_file(res / name), digest)
            self.assertEqual(privacy_gate.main([str(pub), str(res)]), 0)
            self.assertGreater(summary["dificil"]["obtido"]["multiplos_registros"], 0)
            self.assertGreater(summary["dificil"]["obtido"]["antigo"], 0)

    def test_reviewed_or_registered_draws_are_never_redone(self):
        with tempfile.TemporaryDirectory() as d:
            pub, res, _ = build_samples(d)
            review(res, lambda e: "nenhum")
            before = (res / "revisao_dificil.csv").read_bytes()
            self.assertGreater(va.reviewed_rows(res), 0)
            args = ["--semente", "x", "--saida", str(pub), "--restrito", str(res)]
            self.assertEqual(va.main(args, sof=fake_sof()), 3)
            self.assertEqual((res / "revisao_dificil.csv").read_bytes(), before)

    def test_restricted_folder_must_be_outside_the_repository(self):
        with tempfile.TemporaryDirectory() as d:
            args = ["--semente", "x", "--saida", d, "--restrito", str(va.ROOT / "validacao" / "x")]
            self.assertEqual(va.main(args, sof=fake_sof()), 4)

    def test_main_records_code_hashes_not_commit_ids(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d) / "contratos.json"
            data.write_text(json.dumps({"modo": "pncp", "gerado_em": "x", "registros": population()}), encoding="utf-8")
            old_size, va.SIZE_R = va.SIZE_R, 60
            try:
                va.main(["--semente", "s", "--dados", str(data), "--saida", str(Path(d) / "p"),
                         "--restrito", str(Path(d) / "r"), "--tempo-max", "0"], sof=fake_sof())
            finally:
                va.SIZE_R = old_size
            summary = json.loads((Path(d) / "p" / "amostras.json").read_text(encoding="utf-8"))
            self.assertEqual(sorted(summary["sha256_codigo"]), ["pagamentos.py", "politica_sof.json"])
            self.assertNotIn("commit", summary)

    def test_budget_exhaustion_is_reported_not_hidden(self):
        with tempfile.TemporaryDirectory() as d:
            _, _, summary = build_samples(d, max_lookups=20)
            self.assertLess(summary["representativa"]["tamanho_obtido"], 60)
            self.assertTrue(summary["representativa"]["nao_consultados"])
            self.assertTrue(summary["dificil"]["faltaram"])


class ForteExtensionTests(unittest.TestCase):
    def build(self, d, size=25, seed="f", max_lookups=5000):
        pub, res, rd = build_samples(d)
        exclude = set(rd["ids"]["R"]) | set(rd["ids"]["D"])
        summary = va.build_forte(population(), fake_sof(), seed, "2026-12-02", size, exclude, max_lookups, None,
                                 out_dir=pub, snapshot={}, restricted_dir=res)
        return pub, res, rd, summary

    def test_fixed_size_only_forte_and_outside_r_and_d(self):
        with tempfile.TemporaryDirectory() as d:
            pub, res, rd, summary = self.build(d)
            algo = json.loads((res / "resultado_algoritmo_forte.json").read_text(encoding="utf-8"))
            self.assertEqual((summary["tamanho_fixado"], summary["tamanho_obtido"], len(algo)), (25, 25, 25))
            self.assertTrue(all(e["status"] == "forte" and e["amostra"] == "F" for e in algo))
            self.assertFalse({e["id"] for e in algo} & (set(rd["ids"]["R"]) | set(rd["ids"]["D"])))
            self.assertGreater(sum(summary["triados_por_situacao"].values()), 25)  # other classes were screened out
            self.assertEqual(va.sha256_file(res / "revisao_forte.csv"), summary["compromissos_sha256"]["revisao_forte.csv"])
            self.assertNotIn("valPago", (pub / "amostra_forte.json").read_text(encoding="utf-8"))

    def test_draw_is_deterministic(self):
        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            self.assertEqual(self.build(d1)[3]["ids"], self.build(d2)[3]["ids"])

    def test_shortfall_is_reported(self):
        with tempfile.TemporaryDirectory() as d:
            summary = self.build(d, size=25, max_lookups=10)[3]
            self.assertLess(summary["tamanho_obtido"], 25)


class MetricsTests(unittest.TestCase):
    def test_upper_bound(self):
        self.assertAlmostEqual(vm.upper_bound(0, 6), 1 - 0.05 ** (1 / 6), places=6)
        self.assertLessEqual(vm.upper_bound(0, 299), 0.01)
        self.assertGreater(vm.upper_bound(0, 298), 0.01)
        self.assertLessEqual(vm.upper_bound(1, 473), 0.01)
        self.assertGreater(vm.upper_bound(1, 472), 0.01)
        self.assertLessEqual(vm.upper_bound(0, 149), 0.02)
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
        def m(f_cases=320, f_wrong=0, f_und=0, d_wrong=0, r_wrong=0):
            ok = f_cases - f_wrong - f_und
            f = {"casos": f_cases, "errados": f_wrong, "indeterminados": f_und, "pendentes": 0,
                 "limite_superior_95_atribuicao_errada": vm.upper_bound(f_wrong, ok + f_wrong)}
            return {"F": {"por_classe": {"forte": f}},
                    "D": {"por_classe": {"forte": {"errados": d_wrong, "pendentes": 0}}},
                    "R": {"por_classe": {"forte": {"errados": r_wrong, "pendentes": 0}}}}
        self.assertTrue(vm.approval(m())["forte"]["atende"])
        self.assertTrue(vm.approval(m(f_und=21))["forte"]["atende"])     # 299 decided, zero errors
        self.assertFalse(vm.approval(m(f_und=22))["forte"]["atende"])    # 298 decided: bound above 1%
        self.assertFalse(vm.approval(m(f_wrong=1))["forte"]["atende"])   # one error needs ~473 cases
        self.assertFalse(vm.approval(m(d_wrong=1))["forte"]["atende"])
        self.assertFalse(vm.approval(m(r_wrong=1))["forte"]["atende"])
        motives = " ".join(vm.approval(m())["provavel"]["motivos"])
        self.assertIn("sem amostra de tamanho fixo", motives)          # no fixed-size sample for the class

    def test_metrics_are_separate_and_criteria_follow_the_errors(self):
        with tempfile.TemporaryDirectory() as d:
            pub, res, _ = build_samples(d)
            m = vm.compute(res)
            self.assertEqual(sorted(k for k in m if len(k) == 1), ["D", "R"])
            self.assertEqual(m["R"]["pendentes"], m["R"]["contratos"])
            self.assertFalse(m["criterios"]["forte"]["atende"])
            review(res, lambda e: str(e.get("codigo_escolhido") or "nenhum"))
            m = vm.compute(res)
            self.assertEqual((m["R"]["pendentes"], m["D"]["pendentes"]), (0, 0))
            self.assertEqual(m["R"]["por_classe"]["forte"]["errados"], 0)
            self.assertIn("A1", " ".join(m["criterios"]["forte"]["motivos"]))  # no F sample yet
            first_d = next(e for e in json.loads((res / "resultado_algoritmo.json").read_text(encoding="utf-8"))
                           if e["amostra"] == "D" and e.get("codigo_escolhido") is not None)
            review(res, lambda e: "nenhum" if e["id"] == first_d["id"] and e["amostra"] == "D"
                   else str(e.get("codigo_escolhido") or "nenhum"))
            m = vm.compute(res)
            self.assertEqual(m["D"]["por_classe"][first_d["status"]]["errados"], 1)
            self.assertIn("A2", " ".join(m["criterios"][first_d["status"]]["motivos"]))
            self.assertEqual(m["politica_atual"], [])

    def test_unsigned_or_pending_verdicts_do_not_count(self):
        with tempfile.TemporaryDirectory() as d:
            _, res, _ = build_samples(d)
            review(res, lambda e: "indeterminado", reviewer="ChatGPT (triagem IA, conferência humana pendente)")
            m = vm.compute(res)
            self.assertEqual(m["R"]["pendentes"], m["R"]["contratos"])
            review(res, lambda e: "indeterminado", reviewer="")
            self.assertEqual(vm.compute(res)["R"]["revisados"], 0)
            review(res, lambda e: "indeterminado", reviewer="Fernando (triagem IA conferida)")
            self.assertEqual(vm.compute(res)["R"]["pendentes"], 0)

    def test_forte_passes_only_with_a_clean_fixed_sample(self):
        with tempfile.TemporaryDirectory() as d:
            pub, res, rd = build_samples(d)
            va.build_forte(population(1500), fake_sof(), "f", "2026-12-02", 320, set(rd["ids"]["R"]) | set(rd["ids"]["D"]),
                           5000, None, out_dir=pub, snapshot={}, restricted_dir=res)
            review(res, lambda e: str(e.get("codigo_escolhido") or "nenhum"))
            m = vm.compute(res)
            self.assertEqual(m["F"]["contratos"], 320)
            self.assertTrue(m["criterios"]["forte"]["atende"], m["criterios"]["forte"]["motivos"])


if __name__ == "__main__":
    unittest.main()
