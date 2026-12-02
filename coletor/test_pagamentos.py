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
           "valReajustes": 0.0}
RECORD = {"id": "45000431000196-2-000027/2026", "processo": "6076.2026/0000420-1", "cnpj": "62002886000160",
          "assinatura": "2026-06-19", "publicacao": "2026-11-28", "fim": "2026-09-17", "valor_global": 39991855.84,
          "orgao_cnpj": "45000431000196", "orgao": "TURISMO"}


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
        self.assertEqual(s["pago"], 36000000.0)
        self.assertEqual(s["empenhado"], 39991855.84)
        self.assertEqual(s["numero"], "015/2026-SMTUR")
        self.assertEqual(s["registros"], 1)

    def test_cancelled_duplicate_is_ignored_not_summed(self):
        annulled = dict(TURISMO, codContrato=1, valPago=0.0, valLiquidado=0.0, valEmpenhadoLiquido=0.0, valAnuladoEmpenho=5.0)
        sof = FakeSof(lambda p: [{"lstContratos": [annulled, TURISMO]}])
        s = pagamentos.lookup(sof, RECORD, "2026-12-02")
        self.assertEqual(s["status"], "confirmado")
        self.assertEqual(s["registros"], 2)
        self.assertEqual(s["codigo"], 18958)
        self.assertEqual(s["pago"], 36000000.0)
        self.assertEqual(s["principal"], 39991855.84)  # one record's value, never a sum

    def test_two_live_candidates_are_ambiguous_and_show_no_payment(self):
        other = dict(TURISMO, codContrato=2, numOriginalContrato="016/2026-SMTUR", valPago=1.0)
        sof = FakeSof(lambda p: [{"lstContratos": [TURISMO, other]}])
        s = pagamentos.lookup(sof, dict(RECORD, numero=""), "2026-12-02")
        self.assertEqual(s["status"], "ambiguo")
        self.assertNotIn("pago", s)
        self.assertEqual(len(s["candidatos"]), 2)

    def test_contract_number_breaks_ties(self):
        other = dict(TURISMO, codContrato=2, numOriginalContrato="016/2026-SMTUR", valPago=1.0)
        sof = FakeSof(lambda p: [{"lstContratos": [other, TURISMO]}])
        s = pagamentos.lookup(sof, dict(RECORD, numero="015/2026"), "2026-12-02")
        self.assertEqual((s["status"], s["codigo"]), ("confirmado", 18958))

    def test_single_record_with_different_value_is_divergent(self):
        sof = FakeSof(lambda p: [{"lstContratos": [dict(TURISMO, valPrincipal=1000.0, numOriginalContrato="")]}])
        s = pagamentos.lookup(sof, RECORD, "2026-12-02")
        self.assertEqual(s["status"], "divergente")
        self.assertNotIn("pago", s)

    def test_tries_other_years_then_marks_not_found(self):
        r = dict(RECORD, id="45000431000196-2-000027/2025", assinatura="2024-12-30")
        sof = FakeSof(lambda p: [{"lstContratos": []}])
        s = pagamentos.lookup(sof, r, "2026-12-02")
        self.assertEqual([c["anoContrato"] for c in sof.calls], ["2025", "2024", "2026"])
        self.assertEqual(s["status"], "nao_encontrado")

    def test_refresh_policy(self):
        today = dt.date(2026, 12, 2)
        ok = {"v": 2, "status": "confirmado", "pago": 1.0}
        self.assertTrue(pagamentos.due(RECORD, today))
        self.assertTrue(pagamentos.due(dict(RECORD, sof={"pago": 1.0, "em": "2026-12-01"}), today))  # old summing matcher
        fresh = dict(RECORD, sof=dict(ok, em="2026-11-30"))
        self.assertFalse(pagamentos.due(fresh, today))
        self.assertTrue(pagamentos.due(dict(RECORD, sof=dict(ok, em="2026-11-20")), today))           # running: weekly
        self.assertFalse(pagamentos.due(dict(RECORD, fim="2023-01-01", sof=dict(ok, em="2026-11-01")), today))
        self.assertFalse(pagamentos.due(dict(RECORD, sof={"v": 2, "status": "ambiguo", "em": "2026-11-20"}), today))
        self.assertFalse(pagamentos.eligible(dict(RECORD, cnpj="")))                                 # individuals never queried

    def test_plan_prioritizes_never_checked_recent_first(self):
        a = dict(RECORD, id="a", publicacao="2026-01-01")
        b = dict(RECORD, id="b", publicacao="2026-11-01")
        c = dict(RECORD, id="c", sof={"v": 2, "status": "confirmado", "pago": 0.0, "em": "2026-10-01"})
        self.assertEqual([r["id"] for r in pagamentos.plan([c, a, b], dt.date(2026, 12, 2))], ["b", "a", "c"])

    def test_outage_stops_early_and_keeps_previous_values(self):
        recs = [dict(RECORD, id=f"x{i}", sof={"v": 2, "status": "confirmado", "pago": 7.0, "em": "2026-01-01"}) for i in range(20)]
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

    def test_main_updates_dataset_and_csv(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            collect.write_outputs(out, [dict(RECORD, publicacao="2026-11-28")], {}, "pncp",
                                  {"inicio": "2021-01-01", "fim": "2026-12-01"}, collect.DEFAULT_SITE_URL, [])
            sof = FakeSof(lambda p: [{"lstContratos": [TURISMO]}])
            self.assertEqual(pagamentos.main(["--saida", d], sof=sof), 0)
            data = json.loads((out / "contratos.json").read_text(encoding="utf-8"))
            self.assertEqual(data["registros"][0]["sof"]["pago"], 36000000.0)
            meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["pagamentos_sof"]["confirmados"], 1)
            self.assertIn('"36000000.0"', (out / "contratos.csv").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
