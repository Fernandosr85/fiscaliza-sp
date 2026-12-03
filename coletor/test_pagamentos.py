"""Tests for the SOF payments matcher, using real responses captured by the diagnostic."""
import datetime as dt
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect  # noqa: E402
import pagamentos  # noqa: E402

# Real SOF /contratos item (Secretaria Municipal de Turismo, diagnostic of 2026-12-02).
TURISMO = {"txtDescricaoModalidade": "Inexigibilidade", "codEmpresa": "01", "codProcesso": "6076202600004201",
           "valAditamentos": 0.0, "codContrato": 18958, "valLiquidado": 36000000.0, "valPago": 36000000.0,
           "valEmpenhadoLiquido": 39991855.84, "valTotalEmpenhado": 39991855.84, "anoContrato": 2026,
           "numOriginalContrato": "015/2026-SMTUR", "valAnuladoEmpenho": 0.0, "valPrincipal": 39991855.84,
           "valReajustes": 0.0, "txtDescricaoOrgao": "Secretaria Municipal de Turismo"}
RECORD = {"id": "45000431000196-2-000027/2026", "processo": "6076.2026/0000420-1", "cnpj": "62002886000160",
          "assinatura": "2026-06-19", "publicacao": "2026-11-28", "fim": "2026-09-17", "valor_global": 39991855.84,
          "orgao_cnpj": "45000431000196", "orgao": "PMSP - SECRETARIA MUNICIPAL DE TURISMO", "numero": "015/2026"}


class FakeSof:
    def __init__(self, answers):
        self.answers, self.calls, self.requests, self.consecutive_failures = answers, [], 0, 0

    unavailable = property(lambda self: self.consecutive_failures >= 4)

    def clock(self):
        return 0

    def get(self, path, params):
        self.calls.append(dict(params))
        self.requests += 1
        ans = self.answers(params)
        if isinstance(ans, Exception):
            self.consecutive_failures += 1
            raise ans
        return ans


class PagamentosTests(unittest.TestCase):
    def test_match_uses_digits_only_process_and_cnpj(self):
        sof = FakeSof(lambda p: [{"lstContratos": [TURISMO]}] if p["numProcesso"] == "6076202600004201" else [{"lstContratos": []}])
        s = pagamentos.lookup(sof, RECORD, "2026-12-02")
        self.assertEqual(sof.calls[0], {"anoContrato": "2026", "numProcesso": "6076202600004201", "numCpfCnpj": "62002886000160"})
        self.assertEqual(s["status"], "forte")
        self.assertEqual(s["evidencia"], {"numero": "igual", "valor": True, "orgao": "compativel"})
        self.assertEqual(s["pago"], 36000000.0)
        self.assertEqual(s["numero"], "015/2026-SMTUR")

    def test_review_counterexample_same_value_different_number_is_rejected(self):
        # Same process, same company, same value, different contract number: never attributed.
        r = dict(RECORD, numero="012/2026")
        sof = FakeSof(lambda p: [{"lstContratos": [dict(TURISMO, numOriginalContrato="018/2026-SMTUR")]}])
        s = pagamentos.lookup(sof, r, "2026-12-02")
        self.assertEqual(s["status"], "conflito")
        self.assertNotIn("pago", s)
        self.assertEqual(s["candidatos"][0]["rel_numero"], "diferente")

    def test_same_number_different_value_is_strong_with_caveat(self):
        sof = FakeSof(lambda p: [{"lstContratos": [dict(TURISMO, valPrincipal=1000.0)]}])
        s = pagamentos.lookup(sof, RECORD, "2026-12-02")
        self.assertEqual(s["status"], "forte_ressalva")
        self.assertEqual(s["pago"], 36000000.0)

    def test_value_only_is_probable_and_not_shown(self):
        sof = FakeSof(lambda p: [{"lstContratos": [dict(TURISMO, numOriginalContrato=None)]}])
        s = pagamentos.lookup(sof, RECORD, "2026-12-02")
        self.assertEqual(s["status"], "provavel")
        self.assertNotIn(s["status"], ("forte", "forte_ressalva"))

    def test_incompatible_agency_blocks_strong_match(self):
        sof = FakeSof(lambda p: [{"lstContratos": [dict(TURISMO, txtDescricaoOrgao="Secretaria Municipal de Educação")]}])
        s = pagamentos.lookup(sof, RECORD, "2026-12-02")
        self.assertNotIn(s["status"], ("forte", "forte_ressalva"))

    def test_neither_number_nor_value_is_inconclusive(self):
        sof = FakeSof(lambda p: [{"lstContratos": [dict(TURISMO, numOriginalContrato=None, valPrincipal=5.0)]}])
        self.assertEqual(pagamentos.lookup(sof, RECORD, "2026-12-02")["status"], "inconclusivo")

    def test_cancelled_duplicate_is_ignored_not_summed(self):
        annulled = dict(TURISMO, codContrato=1, valPago=0.0, valLiquidado=0.0, valEmpenhadoLiquido=0.0, valAnuladoEmpenho=5.0)
        sof = FakeSof(lambda p: [{"lstContratos": [annulled, TURISMO]}])
        s = pagamentos.lookup(sof, RECORD, "2026-12-02")
        self.assertEqual(s["status"], "forte")
        self.assertEqual(s["registros"], 2)
        self.assertEqual(s["codigo"], 18958)
        self.assertEqual(s["principal"], 39991855.84)  # one record's value, never a sum

    def test_two_records_with_same_number_are_ambiguous(self):
        other = dict(TURISMO, codContrato=2, valPago=1.0)
        sof = FakeSof(lambda p: [{"lstContratos": [TURISMO, other]}])
        s = pagamentos.lookup(sof, RECORD, "2026-12-02")
        self.assertEqual(s["status"], "ambiguo")
        self.assertNotIn("pago", s)
        self.assertEqual(len(s["candidatos"]), 2)

    def test_contract_number_picks_the_right_lot(self):
        other = dict(TURISMO, codContrato=2, numOriginalContrato="016/2026-SMTUR", valPago=1.0)
        sof = FakeSof(lambda p: [{"lstContratos": [other, TURISMO]}])
        s = pagamentos.lookup(sof, RECORD, "2026-12-02")
        self.assertEqual((s["status"], s["codigo"]), ("forte", 18958))

    def test_number_parsing(self):
        self.assertEqual(pagamentos.number_parts("015/2026-SMTUR"), ("contrato", 15, 2026))
        self.assertEqual(pagamentos.number_parts("00038"), ("contrato", 38, None))
        self.assertEqual(pagamentos.number_parts("08/SMPED/2026"), ("contrato", 8, 2026))
        self.assertEqual(pagamentos.number_parts("02419-2025-PE"), ("contrato", 2419, 2025))
        self.assertEqual(pagamentos.number_parts("2024/6903 - IG"), ("contrato", 6903, 2024))   # year first
        self.assertEqual(pagamentos.number_parts("2050/2025"), ("contrato", 2050, 2025))       # later year wins
        self.assertEqual(pagamentos.number_parts("2024NE085952"), ("empenho", 85952, 2024))
        self.assertEqual(pagamentos.number_parts("2024 NE 85952"), ("empenho", 85952, 2024))
        self.assertIsNone(pagamentos.number_parts(None))
        rel = lambda sof, pncp: pagamentos.number_relation({"numOriginalContrato": sof}, {"numero": pncp})
        self.assertEqual(rel("015/2025", "15/2026"), "diferente")
        self.assertEqual(rel("2024/6715 - IG", "2024/6903 - IG"), "diferente")   # v3 called these equal
        self.assertEqual(rel("2024/6903-IG", "2024/6903 - IG"), "igual")
        self.assertEqual(rel("6903/2024", "2024/6903 - IG"), "igual")             # order does not matter
        self.assertEqual(rel("2024NE085955", "2024NE085952"), "diferente")       # v3 called these equal
        self.assertEqual(rel("024/2024", "2024NE085952"), "indisponivel")         # not comparable

    def test_year_only_coincidence_is_a_conflict_even_with_equal_value(self):
        # Real case found in the first draw of sample F (Cultura, 2024): same process, company and value,
        # different contract number. Version 3 classified it 'forte'.
        r = dict(RECORD, numero="2024/6903 - IG", valor_global=3600.0, orgao="SECRETARIA MUNICIPAL DE CULTURA")
        item = dict(TURISMO, numOriginalContrato="2024/6715 - IG", valPrincipal=3600.0, valPago=3600.0,
                    valEmpenhadoLiquido=3600.0, valTotalEmpenhado=3600.0, txtDescricaoOrgao="Secretaria Municipal de Cultura")
        s = pagamentos.summarize([item], "2024", "2026-12-02", r)
        self.assertEqual(s["status"], "conflito")
        self.assertNotIn("pago", s)

    def test_commitment_notes_are_never_matched_and_not_queried(self):
        r = dict(RECORD, numero="2024NE085952")
        sof = FakeSof(lambda p: [{"lstContratos": [TURISMO]}])
        s = pagamentos.lookup(sof, r, "2026-12-02")
        self.assertEqual((s["status"], sof.calls), ("empenho", []))
        self.assertEqual(pagamentos.summarize([TURISMO], "2026", "2026-12-02", r)["status"], "empenho")

    def test_matcher_version_is_shared(self):
        self.assertEqual(collect.SOF_MATCHER_VERSION, pagamentos.SOF_VERSION)
        self.assertEqual(pagamentos.SOF_VERSION, 4)

    def test_tries_other_years_then_marks_not_found(self):
        r = dict(RECORD, id="45000431000196-2-000027/2025", assinatura="2024-12-30")
        sof = FakeSof(lambda p: [{"lstContratos": []}])
        s = pagamentos.lookup(sof, r, "2026-12-02")
        self.assertEqual([c["anoContrato"] for c in sof.calls], ["2025", "2024", "2026"])
        self.assertEqual(s["status"], "nao_encontrado")

    def test_refresh_policy(self):
        today = dt.date(2026, 12, 2)
        ok = {"v": pagamentos.SOF_VERSION, "status": "forte", "pago": 1.0}
        self.assertTrue(pagamentos.due(RECORD, today))
        self.assertTrue(pagamentos.due(dict(RECORD, sof={"pago": 1.0, "em": "2026-12-01"}), today))  # old summing matcher
        self.assertTrue(pagamentos.due(dict(RECORD, sof={"v": 2, "status": "confirmado", "em": "2026-12-01"}), today))
        fresh = dict(RECORD, sof=dict(ok, em="2026-11-30"))
        self.assertFalse(pagamentos.due(fresh, today))
        self.assertTrue(pagamentos.due(dict(RECORD, sof=dict(ok, em="2026-11-20")), today))           # running: weekly
        self.assertFalse(pagamentos.due(dict(RECORD, fim="2023-01-01", sof=dict(ok, em="2026-11-01")), today))
        self.assertFalse(pagamentos.due(dict(RECORD, sof={"v": pagamentos.SOF_VERSION, "status": "ambiguo", "em": "2026-11-20"}), today))
        self.assertFalse(pagamentos.eligible(dict(RECORD, cnpj="")))                                 # individuals never queried

    def test_plan_prioritizes_never_checked_recent_first(self):
        a = dict(RECORD, id="a", publicacao="2026-01-01")
        b = dict(RECORD, id="b", publicacao="2026-11-01")
        c = dict(RECORD, id="c", sof={"v": pagamentos.SOF_VERSION, "status": "forte", "pago": 0.0, "em": "2026-10-01"})
        self.assertEqual([r["id"] for r in pagamentos.plan([c, a, b], dt.date(2026, 12, 2))], ["b", "a", "c"])

    def test_outage_stops_early_and_keeps_previous_values(self):
        recs = [dict(RECORD, id=f"x{i}", sof={"v": pagamentos.SOF_VERSION, "status": "forte", "pago": 7.0, "em": "2026-01-01"}) for i in range(20)]
        sof = FakeSof(lambda p: RuntimeError("503"))
        stats = pagamentos.run(recs, sof, dt.date(2026, 12, 2), 100, None)
        self.assertEqual(stats["erros"], 4)
        self.assertTrue(all(r["sof"]["pago"] == 7.0 for r in recs))

    def test_token_refresh_on_401(self):
        calls = []

        class Resp(io.BytesIO):
            status = 200
            def __enter__(self): return self
            def __exit__(self, *a): return False

        def opener(req, timeout):
            calls.append(req.full_url)
            if req.full_url.endswith("/token"):
                return Resp(json.dumps({"access_token": f"t{len(calls)}", "expires_in": 3600}).encode())
            if sum(u.endswith("/token") for u in calls) == 1:
                raise urllib.error.HTTPError(req.full_url, 401, "expired", {}, None)
            return Resp(json.dumps([{"lstContratos": [TURISMO]}]).encode())

        sof = pagamentos.Sof("k", "s", opener=opener, sleep=lambda s: None)
        self.assertEqual(pagamentos.contract_list(sof.get("/contratos", {"anoContrato": 2026}))[0]["codContrato"], 18958)
        self.assertEqual(sum(u.endswith("/token") for u in calls), 2)

    def _run_main(self, d, policy):
        out = Path(d)
        collect.write_outputs(out, [dict(RECORD, publicacao="2026-11-28")], {}, "pncp",
                              {"inicio": "2021-01-01", "fim": "2026-12-01"}, collect.DEFAULT_SITE_URL, [])
        sof = FakeSof(lambda p: [{"lstContratos": [TURISMO]}])
        pol = out / "politica_sof.json"
        approval = {"versao_matcher": collect.SOF_MATCHER_VERSION, "sha256_pagamentos": collect.matcher_fingerprint(),
                    "registro": "VALIDACAO.md (teste)"}
        pol.write_text(json.dumps({"exibir": policy, **({"aprovacao": approval} if policy else {})}), encoding="utf-8")
        old, collect.SOF_POLICY_FILE = collect.SOF_POLICY_FILE, pol
        try:
            self.assertEqual(pagamentos.main(["--saida", d], sof=sof), 0)
        finally:
            collect.SOF_POLICY_FILE = old
        return (json.loads((out / "contratos.json").read_text(encoding="utf-8")),
                json.loads((out / "meta.json").read_text(encoding="utf-8")),
                (out / "contratos.csv").read_text(encoding="utf-8"))

    def test_unapproved_status_is_classified_but_amounts_are_withheld(self):
        with tempfile.TemporaryDirectory() as d:
            data, meta, csv = self._run_main(d, [])
            s = data["registros"][0]["sof"]
            self.assertEqual(s["status"], "forte")
            for k in ("pago", "liquidado", "empenhado", "principal", "codigo", "numero", "evidencia"):
                self.assertNotIn(k, s)
            self.assertTrue(all("pago" not in c and "principal" not in c for c in s["candidatos"]))
            self.assertEqual(data["pagamentos_exibidos"], [])
            self.assertEqual((meta["pagamentos_sof"]["forte"], meta["pagamentos_sof"]["exibidos"]), (1, 0))
            self.assertNotIn("36000000", csv)

    def test_approved_status_publishes_amounts(self):
        with tempfile.TemporaryDirectory() as d:
            data, meta, csv = self._run_main(d, ["forte"])
            self.assertEqual(data["registros"][0]["sof"]["pago"], 36000000.0)
            self.assertEqual(data["pagamentos_exibidos"], ["forte"])
            self.assertEqual(meta["pagamentos_sof"]["exibidos"], 1)
            self.assertIn('"36000000.0"', csv)

    def test_status_approved_later_is_looked_up_again(self):
        withheld = dict(RECORD, sof={"v": pagamentos.SOF_VERSION, "status": "forte", "em": "2026-12-01", "registros": 1})
        self.assertFalse(pagamentos.due(withheld, dt.date(2026, 12, 2)))
        self.assertTrue(pagamentos.due(withheld, dt.date(2026, 12, 2), approved=["forte"]))

    def test_policy_rejects_statuses_without_a_chosen_record(self):
        with tempfile.TemporaryDirectory() as d:
            pol = Path(d) / "p.json"
            pol.write_text(json.dumps({"exibir": ["forte", "conflito"]}), encoding="utf-8")
            with self.assertRaises(ValueError):
                collect.sof_display_policy(pol)
            self.assertEqual(collect.sof_display_policy(Path(d) / "missing.json"), [])

    def test_repository_policy_starts_empty_until_validation(self):
        # Changing this requires a VALIDACAO.md entry showing criteria A1, A2 and A3 were met.
        self.assertEqual(collect.sof_display_policy(), [])

    def test_display_fails_closed_without_a_matching_approval(self):
        with tempfile.TemporaryDirectory() as d:
            pol, src = Path(d) / "p.json", Path(d) / "pagamentos.py"
            src.write_text("# matcher v4\n", encoding="utf-8")
            good = {"versao_matcher": collect.SOF_MATCHER_VERSION, "sha256_pagamentos": collect.matcher_fingerprint(src),
                    "registro": "VALIDACAO.md, seção 6"}
            cases = [({"exibir": ["forte"]}, "aprovação"),
                     ({"exibir": ["forte"], "aprovacao": dict(good, versao_matcher=3)}, "versão 3"),
                     ({"exibir": ["forte"], "aprovacao": dict(good, sha256_pagamentos="0" * 64)}, "código do cruzamento mudou")]
            for policy, reason in cases:
                pol.write_text(json.dumps(policy), encoding="utf-8")
                st = collect.sof_policy_status(pol, src)
                self.assertEqual((st["pedido"], st["exibir"]), (["forte"], []))
                self.assertIn(reason, st["suspenso"])
            pol.write_text(json.dumps({"exibir": ["forte"], "aprovacao": good}), encoding="utf-8")
            self.assertEqual(collect.sof_policy_status(pol, src), {"pedido": ["forte"], "exibir": ["forte"], "suspenso": None})
            src.write_text("# matcher v4, one comment changed\n", encoding="utf-8")  # any edit suspends display
            self.assertEqual(collect.sof_display_policy(pol, src), [])

    def test_suspension_reason_reaches_the_published_files(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            pol = out / "politica_sof.json"
            pol.write_text(json.dumps({"exibir": ["forte"]}), encoding="utf-8")
            old, collect.SOF_POLICY_FILE = collect.SOF_POLICY_FILE, pol
            try:
                rec = dict(RECORD, publicacao="2026-11-28",
                           sof={"v": collect.SOF_MATCHER_VERSION, "status": "forte", "em": "2026-12-01", "pago": 5.0, "codigo": 1})
                collect.write_outputs(out, [rec], {}, "pncp", {"inicio": "2021-01-01", "fim": "2026-12-01"},
                                      collect.DEFAULT_SITE_URL, [])
            finally:
                collect.SOF_POLICY_FILE = old
            data = json.loads((out / "contratos.json").read_text(encoding="utf-8"))
            meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
            self.assertEqual(data["pagamentos_exibidos"], [])
            self.assertIn("aprovação", data["pagamentos_suspensos"])
            self.assertIn("aprovação", meta["pagamentos_sof"]["suspenso"])
            self.assertNotIn("pago", data["registros"][0]["sof"])

    def test_older_matcher_results_are_never_displayed(self):
        s = {"v": collect.SOF_MATCHER_VERSION - 1, "status": "forte", "pago": 5.0, "codigo": 1}
        self.assertNotIn("pago", collect.public_sof(s, ["forte"]))

    def test_repository_policy_is_consistent(self):
        # A non-empty policy must carry an approval for the matcher as it is in this commit.
        st = collect.sof_policy_status()
        self.assertIsNone(st["suspenso"])
        self.assertEqual(st["pedido"], st["exibir"])
        self.assertEqual(collect.sof_releases(), {})


class QuarantineTests(unittest.TestCase):
    SHOWN = {"v": pagamentos.SOF_VERSION, "status": "forte", "em": "2026-11-01", "codigo": 101, "numero": "046/SMC-G/2024",
             "ano": 2024, "principal": 15399.96, "pago": 9000.0}

    def test_same_attribution_passes(self):
        new = dict(self.SHOWN, em="2026-12-01", pago=10000.0)  # payments move; the attribution does not
        self.assertNotIn("quarentena", pagamentos.guard_change(self.SHOWN, new, "x", "2026-12-01", {}))

    def test_changed_or_lost_attribution_is_quarantined_and_withheld(self):
        other = dict(self.SHOWN, codigo=202, em="2026-12-01")
        q = pagamentos.guard_change(self.SHOWN, other, "x", "2026-12-01", {})["quarentena"]
        self.assertEqual((q["desde"], q["motivo"], q["anterior"]["codigo"]), ("2026-12-01", "mudou: codigo", 101))
        self.assertNotIn("pago", collect.public_sof(other, ["forte"]))
        lost = pagamentos.guard_change(self.SHOWN, {"v": pagamentos.SOF_VERSION, "status": "nao_encontrado"}, "x",
                                       "2026-12-01", {})
        self.assertIn("deixou de existir", lost["quarentena"]["motivo"])
        value = pagamentos.guard_change(self.SHOWN, dict(self.SHOWN, principal=15400.0), "x", "2026-12-01", {})
        self.assertEqual(value["quarentena"]["motivo"], "mudou: principal")

    def test_quarantine_persists_until_a_matching_release(self):
        held = dict(self.SHOWN, codigo=202, quarentena={"desde": "2026-12-01", "motivo": "mudou: codigo", "anterior": {}})
        stripped = collect.public_sof(held, ["forte"])  # what the next run reads back from the public file
        again = pagamentos.guard_change(stripped, dict(self.SHOWN, codigo=202), "x", "2026-12-08", {})
        self.assertIn("quarentena", again)
        wrong = {("x", 999): {"data": "2026-12-09", "revisor": "Fernando"}}
        self.assertIn("quarentena", pagamentos.guard_change(stripped, dict(self.SHOWN, codigo=202), "x", "2026-12-09", wrong))
        ok = {("x", 202): {"data": "2026-12-09", "revisor": "Fernando"}}
        freed = pagamentos.guard_change(stripped, dict(self.SHOWN, codigo=202), "x", "2026-12-09", ok)
        self.assertNotIn("quarentena", freed)
        self.assertEqual(freed["liberado"], {"data": "2026-12-09", "revisor": "Fernando"})
        old_release = {("x", 202): {"data": "2026-11-30", "revisor": "Fernando"}}  # older than the change
        self.assertIn("quarentena", pagamentos.guard_change(stripped, dict(self.SHOWN, codigo=202), "x", "2026-12-09", old_release))

    def test_release_entries_need_reviewer_date_and_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "l.json"
            p.write_text(json.dumps({"liberacoes": [{"id": "x", "codigo": 202, "data": "2026-12-09", "revisor": "Fernando"}]}),
                         encoding="utf-8")
            with self.assertRaises(ValueError):
                collect.sof_releases(p)
            p.write_text(json.dumps({"liberacoes": [{"id": "x", "codigo": "202", "data": "2026-12-09", "revisor": "Fernando",
                                                     "evidencia": "https://pncp.gov.br/x"}]}), encoding="utf-8")
            self.assertIn(("x", 202), collect.sof_releases(p))

    def test_coverage_counts_quarantine_and_excludes_it_from_displayed(self):
        recs = [{"sof": dict(self.SHOWN)}, {"sof": dict(self.SHOWN, quarentena={"desde": "2026-12-01"})}]
        cov = collect.sof_coverage(recs, ["forte"])
        self.assertEqual((cov["forte"], cov["em_quarentena"], cov["exibidos"]), (2, 1, 1))

if __name__ == "__main__":
    unittest.main()
