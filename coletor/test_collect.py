"""Unit tests for the PNCP collector. Run: python -m unittest discover -s coletor -v"""
import datetime as dt
import json
import sys
import tempfile
import unittest
from unittest import mock
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect  # noqa: E402

SAMPLE = json.loads(collect.SAMPLE_FILE.read_text(encoding="utf-8"))
RAW = {x["numeroControlePNCP"]: x for x in SAMPLE["contratos"]}
LIMPEZA = "49269236000117-2-000104/2025"
CNPJ = "46395000000139"


def raw(**changes):
    x = json.loads(json.dumps(RAW["46395000000139-2-000007/2025"]))
    x.update(changes)
    return x


class FakeApi:
    """Answers by URL prefix; records every call."""

    def __init__(self, routes, budget=None):
        self.routes = routes
        self.calls = []
        self.requests = 0
        self.budget = budget  # max calls before "time is up"
        self.consecutive_failures = 0

    def out_of_time(self):
        return self.budget is not None and len(self.calls) >= self.budget

    @property
    def unavailable(self):
        return self.consecutive_failures >= 4

    def get(self, url, params=None):
        if self.out_of_time():
            raise collect.OutOfTime("budget")
        self.calls.append((url, dict(params or {})))
        self.requests += 1
        for prefix, handler in self.routes:
            if url.startswith(prefix):
                try:
                    result = handler(url, params or {})
                except Exception:
                    self.consecutive_failures += 1
                    raise
                self.consecutive_failures = 0
                return result
        return None


class NormalizeTests(unittest.TestCase):
    def test_real_sample_records(self):
        records = {r["id"]: r for r in collect.build_from_sample(SAMPLE)}
        self.assertEqual(len(records), 4)
        r = records[LIMPEZA]
        self.assertEqual(r["numero"], "00038")
        self.assertEqual(r["cnpj"], "57543001000108")
        self.assertEqual(r["valor_global"], 334062000.0)
        self.assertEqual(r["inicio"], "2026-06-01")
        self.assertEqual(r["url"], "https://pncp.gov.br/app/contratos/49269236000117/2025/104")
        self.assertEqual(r["compra_url"], "https://pncp.gov.br/app/editais/49269236000117/2023/1004")
        self.assertEqual(r["modalidade"], "Pregão - Eletrônico")
        self.assertEqual(len(r["termos"]), 2)
        self.assertEqual(r["termos"][0]["numero"], "00000/2025")
        self.assertEqual(r["arquivos"][0]["tipo"], "Contrato")
        self.assertFalse(collect.needs_details(r))
        self.assertTrue(collect.needs_details(records["46395000000139-2-000007/2025"]))

    def test_missing_values_are_not_zero(self):
        r = collect.normalize_contract(raw(valorGlobal=None, valorInicial=None))
        self.assertNotIn("valor_global", r)
        self.assertNotIn("valor_inicial", r)

    def test_individual_supplier_is_never_published(self):
        r = collect.normalize_contract(raw(tipoPessoa="PF", niFornecedor="12345678901",
                                           nomeRazaoSocialFornecedor="Fulano de Tal"))
        self.assertNotIn("cnpj", r)
        self.assertNotIn("Fulano", json.dumps(r, ensure_ascii=False))
        self.assertNotIn("12345678901", json.dumps(r))

    def test_foreign_supplier_keeps_name_only(self):
        r = collect.normalize_contract(raw(tipoPessoa="PE", niFornecedor="X99", nomeRazaoSocialFornecedor="ACME Inc"))
        self.assertEqual(r["fornecedor"], "ACME Inc")
        self.assertNotIn("cnpj", r)

    def test_amendment_individual_hidden(self):
        t = collect.normalize_amendment({"numeroTermoContrato": "1", "tipoPessoa": "PF",
                                         "niFornecedor": "12345678901", "nomeRazaoSocialFornecedor": "Fulano",
                                         "qualificacaoVigencia": True, "prazoAditadoDias": 90})
        self.assertNotIn("Fulano", json.dumps(t, ensure_ascii=False))
        self.assertEqual(t["altera"], ["prazo"])
        self.assertEqual(t["prazo_dias"], 90)

    def test_only_official_file_urls(self):
        self.assertIsNone(collect.normalize_file({"url": "https://evil.example/x"}))
        self.assertIsNone(collect.normalize_file({"url": "javascript:alert(1)"}))
        self.assertIsNotNone(collect.normalize_file({"url": "https://pncp.gov.br/pncp-api/v1/x"}))

    def test_bad_identifier_rejected(self):
        with self.assertRaises(ValueError):
            collect.normalize_contract(raw(numeroControlePNCP="abc"))


class CollectionTests(unittest.TestCase):
    def test_windows_are_contiguous_and_bounded(self):
        start, end = dt.date(2026, 1, 1), dt.date(2026, 12, 31)
        w = list(collect.windows(start, end))
        self.assertEqual(w[0][0], start)
        self.assertEqual(w[-1][1], end)
        self.assertTrue(all(b + dt.timedelta(days=1) == c for (_, b), (c, _) in zip(w, w[1:])))
        self.assertTrue(all((b - a).days < collect.WINDOW_DAYS for a, b in w))

    def test_pagination_dedup_and_wrong_org(self):
        a = raw(dataAtualizacao="2026-01-01T00:00:00")
        b = raw(dataAtualizacao="2026-01-02T00:00:00", valorGlobal=2000)
        other = raw(numeroControlePNCP="11111111111111-2-000001/2026")
        pages = {1: {"data": [a, other], "totalPaginas": 2}, 2: {"data": [b], "totalPaginas": 2}}
        api = FakeApi([(collect.API_CONSULTA + "/contratos", lambda u, p: pages[p["pagina"]])])
        stats = {"ignorados": 0}
        rows = collect.collect_org(api, CNPJ, dt.date(2026, 1, 1), dt.date(2026, 1, 2), stats)
        self.assertEqual(len(rows), 1)
        self.assertEqual(next(iter(rows.values()))["valor_global"], 2000)
        self.assertEqual(stats["ignorados"], 1)

    def test_no_content_ends_pagination(self):
        api = FakeApi([(collect.API_CONSULTA + "/contratos", lambda u, p: None)])
        rows = collect.collect_org(api, CNPJ, dt.date(2026, 1, 1), dt.date(2026, 1, 2), {"ignorados": 0})
        self.assertEqual(rows, {})

    def test_failed_window_is_split_and_recorded(self):
        rec = raw()

        def handler(url, p):
            if p["dataInicial"] <= "20231001" <= p["dataFinal"]:
                raise RuntimeError("HTTP Error 500")
            return {"data": [rec], "totalPaginas": 1}

        api = FakeApi([(collect.API_CONSULTA + "/contratos", handler)])
        failed = []
        rows = collect.collect_org(api, CNPJ, dt.date(2023, 9, 18), dt.date(2023, 12, 16), {"ignorados": 0}, failed)
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(failed), 1)
        w = failed[0]
        self.assertEqual(w["cnpj"], CNPJ)
        self.assertTrue(w["inicio"] <= "2023-10-01" <= w["fim"])
        span = (dt.date.fromisoformat(w["fim"]) - dt.date.fromisoformat(w["inicio"])).days + 1
        self.assertLessEqual(span, collect.MIN_SPLIT_DAYS)

    def test_window_size_sets_the_number_of_queries(self):
        api = FakeApi([(collect.API_CONSULTA + "/contratos", lambda u, p: {"data": [], "totalPaginas": 1})])
        collect.collect_org(api, CNPJ, dt.date(2021, 1, 1), dt.date(2026, 11, 30), {"ignorados": 0}, [], 365)
        spans = [(dt.datetime.strptime(p["dataFinal"], "%Y%m%d") - dt.datetime.strptime(p["dataInicial"], "%Y%m%d")).days
                 for _, p in api.calls]
        self.assertEqual(len(api.calls), 6)
        self.assertLessEqual(max(spans), 364)

    def test_outage_stops_quickly_and_keeps_everything_pending(self):
        def down(url, p):
            raise RuntimeError("HTTP Error 500")

        api = FakeApi([(collect.API_CONSULTA + "/contratos", down)])
        failed = []
        collect.collect_org(api, CNPJ, dt.date(2021, 1, 1), dt.date(2026, 11, 30), {"ignorados": 0}, failed)
        self.assertLessEqual(len(api.calls), 6)                       # circuit breaker, not hours of retries
        covered = sum((dt.date.fromisoformat(w["fim"]) - dt.date.fromisoformat(w["inicio"])).days + 1 for w in failed)
        self.assertEqual(covered, (dt.date(2026, 11, 30) - dt.date(2021, 1, 1)).days + 1)  # nothing lost

    def test_time_budget_saves_progress(self):
        detailed = collect.build_from_sample(SAMPLE)[0]
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            collect.write_outputs(out, [detailed], {}, "pncp", {"inicio": "2021-01-01", "fim": "2026-11-29"},
                                  collect.DEFAULT_SITE_URL, [])
            api = FakeApi([(collect.API_CONSULTA + "/contratos",
                            lambda u, p: {"data": [raw(dataPublicacaoPncp="2026-11-20T10:00:00")], "totalPaginas": 1})],
                          budget=3)
            self.assertEqual(collect.main(["--saida", d, "--fim", "2026-11-30", "--max-detalhes", "0"], api=api), 0)
            data = json.loads((out / "contratos.json").read_text(encoding="utf-8"))
            meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
            self.assertEqual(data["total"], 2)                    # old record kept + one new one saved
            self.assertTrue(meta["janelas_pendentes"])            # the rest is queued, not lost

    def test_full_outage_keeps_base_and_exits_cleanly(self):
        detailed = collect.build_from_sample(SAMPLE)[0]
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            collect.write_outputs(out, [detailed], {}, "pncp", {"inicio": "2021-01-01", "fim": "2026-11-29"},
                                  collect.DEFAULT_SITE_URL, [])

            def down(url, p):
                raise RuntimeError("HTTP Error 503")

            api = FakeApi([("https://pncp.gov.br", down)])
            self.assertEqual(collect.main(["--saida", d, "--fim", "2026-11-30"], api=api), 0)
            data = json.loads((out / "contratos.json").read_text(encoding="utf-8"))
            self.assertEqual(data["total"], 1)
            self.assertEqual(len(data["registros"][0]["termos"]), 2)
            self.assertTrue(any("PNCP" in a for a in data["avisos"]))
            self.assertLessEqual(len(api.calls), 12)

    def test_api_retries_then_raises(self):
        import urllib.error
        calls = []

        def opener(req, timeout):
            calls.append(req.full_url)
            raise urllib.error.HTTPError(req.full_url, 500, "err", {}, None)

        api = collect.Api(delay=0, opener=opener, sleep=lambda s: None, attempts=3)
        with self.assertRaises(RuntimeError):
            api.get("https://pncp.gov.br/x")
        self.assertEqual(len(calls), 3)
        self.assertEqual(api.consecutive_failures, 1)

    def test_main_backfills_empty_org_and_retries_pending_windows(self):
        detailed = collect.build_from_sample(SAMPLE)[0]  # org 49269236000117
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            collect.write_outputs(out, [detailed], {}, "pncp", {"inicio": "2021-01-01", "fim": "2026-11-29"},
                                  collect.DEFAULT_SITE_URL, [],
                                  pending_windows=[{"cnpj": "13864377000130", "inicio": "2023-01-01", "fim": "2023-01-31"}])
            api = FakeApi([])
            code = collect.main(["--saida", d, "--fim", "2026-11-30", "--max-detalhes", "0"], api=api)
            self.assertEqual(code, 0)
            first = {}
            for url, p in api.calls:
                first.setdefault(p.get("cnpjOrgao"), []).append((p["dataInicial"], p["dataFinal"]))
            self.assertEqual(first[CNPJ][0][0], "20210101")                 # no contracts yet: full backfill
            self.assertEqual(first["49269236000117"][0][0], "20261016")     # covered: last 45 days only
            self.assertIn(("20230101", "20230131"), first["13864377000130"])  # pending window retried
            data = json.loads((out / "contratos.json").read_text(encoding="utf-8"))
            self.assertEqual(len(data["registros"][0]["termos"]), 2)          # details preserved

    def test_interrupted_first_load_is_resumed_not_restarted(self):
        detailed = collect.build_from_sample(SAMPLE)[0]  # org 49269236000117
        history = [{"cnpj": "13864377000130", "inicio": a, "fim": b} for a, b in
                   (("2021-01-01", "2022-12-31"), ("2023-01-01", "2024-12-30"), ("2024-12-31", "2026-11-20"))]
        partial = [{"cnpj": CNPJ, "inicio": "2023-01-01", "fim": "2023-01-31"}]  # does not start in 2021
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            collect.write_outputs(out, [detailed], {}, "pncp", {"inicio": "2021-01-01", "fim": "2026-11-29"},
                                  collect.DEFAULT_SITE_URL, [], pending_windows=history + partial)
            api = FakeApi([])
            collect.main(["--saida", d, "--fim", "2026-11-30", "--max-detalhes", "0"], api=api)
            spans = {}
            for url, p in api.calls:
                spans.setdefault(p.get("cnpjOrgao"), set()).add((p["dataInicial"], p["dataFinal"]))
            fms = spans["13864377000130"]
            self.assertIn(("20261121", "20261130"), fms)                      # only the days after the queue
            self.assertFalse(any(a == "20210101" and b == "20261130" for a, b in fms))  # no second full load
            self.assertTrue(any(a == "20210101" for a, _ in fms) and any(b == "20261120" for _, b in fms))  # queue retried
            self.assertTrue(any(a == "20210101" for a, _ in spans[CNPJ]))      # gaps in the queue: full load

    def test_parallel_plan_keeps_order_and_merges_failures(self):
        made = []

        class Client:
            def __init__(self, delay=0.3, timeout=30, deadline=None):
                self.unavailable = False
                made.append(self)

        def fake_collect(api, cnpj, s, e, stats, failed, window_days):
            if cnpj == "2":
                failed.append({"cnpj": cnpj, "inicio": str(s), "fim": str(e)})
                stats["ignorados"] += 1
            return {cnpj: {"id": cnpj}}

        plan = [(c, dt.date(2025, 1, 1), dt.date(2025, 2, 1)) for c in ("1", "2", "3")]
        stats, failed = {"ignorados": 0}, []
        main_api = collect.Api(delay=0)
        with mock.patch.object(collect, "Api", Client), mock.patch.object(collect, "collect_org", fake_collect):
            rows = list(collect.run_plan(plan, {}, main_api, stats, failed, workers=3))
        self.assertEqual([list(r) for r in rows], [["1"], ["2"], ["3"]])
        self.assertEqual((stats["ignorados"], len(failed), len(made)), (1, 1, 3))

    def test_merge_keeps_details_and_newer_version(self):
        detailed = collect.build_from_sample(SAMPLE)[0]
        self.assertEqual(detailed["id"], LIMPEZA)
        fresh = collect.normalize_contract(RAW[LIMPEZA])
        merged = collect.merge({LIMPEZA: detailed}, {LIMPEZA: fresh})
        self.assertEqual(len(merged[LIMPEZA]["termos"]), 2)
        self.assertFalse(collect.needs_details(merged[LIMPEZA]))
        changed = dict(fresh, atualizacao_global="2027-01-01T00:00:00")
        self.assertTrue(collect.needs_details(collect.merge({LIMPEZA: detailed}, {LIMPEZA: changed})[LIMPEZA]))
        older = dict(fresh, atualizacao="2000-01-01", valor_global=1.0)
        self.assertEqual(collect.merge({LIMPEZA: detailed}, {LIMPEZA: older})[LIMPEZA]["valor_global"], 334062000.0)

    def test_discovery_filters_sao_paulo_municipal_executive(self):
        def org(cnpj, esfera="M", poder="E", ibge="3550308"):
            return {"orgaoEntidade": {"cnpj": cnpj, "razaoSocial": "ORG " + cnpj, "esferaId": esfera, "poderId": poder},
                    "unidadeOrgao": {"codigoIbge": ibge}}
        data = [org("22222222000122"), org("33333333000133", ibge="4202008"),
                org("44444444000144", esfera="F"), org("55555555000155", poder="L"), org(CNPJ)]
        api = FakeApi([(collect.API_CONSULTA + "/contratos", lambda u, p: {"data": data, "totalPaginas": 1})])
        found = collect.discover_orgs(api, [dt.date(2026, 11, 29)], {CNPJ: {}}, max_pages=5)
        self.assertEqual(list(found), ["22222222000122"])

    def test_fetch_details_calls_official_endpoints(self):
        r = collect.normalize_contract(RAW[LIMPEZA])
        api = FakeApi([
            (collect.API_PNCP + "/orgaos/49269236000117/contratos/2025/104/termos",
             lambda u, p: SAMPLE["detalhes"][LIMPEZA]["termos"]),
            (collect.API_PNCP + "/orgaos/49269236000117/contratos/2025/104/arquivos",
             lambda u, p: SAMPLE["detalhes"][LIMPEZA]["arquivos"]),
            (collect.API_CONSULTA + "/orgaos/49269236000117/compras/2023/1004",
             lambda u, p: SAMPLE["detalhes"][LIMPEZA]["compra"]),
        ])
        d = collect.fetch_details(api, r, "2026-11-30")
        self.assertEqual(len(api.calls), 4)  # contract record (rectifications) + termos + arquivos + compra
        self.assertEqual(d["amparo"], "Lei 14.133/2021, Art. 28, I")
        self.assertEqual(d["detalhes_em"], "2026-11-30")


class PrivacyAndRotationTests(unittest.TestCase):
    def test_cpfs_never_published(self):
        r = collect.normalize_contract(raw(
            nomeRazaoSocialFornecedor="MARIA DA SILVA 12345678901",
            objetoContrato="Contratação artística do Sr. João Souza - CPF: 123.456.789-01, para show; CPF 98765432100.",
            informacaoComplementar="Representante: CPF nº 111.222.333-44; outro CPF: 22.333.444-55 e CPF 999.888.777/66"))
        blob = json.dumps(r, ensure_ascii=False)
        for cpf in ("12345678901", "123.456.789-01", "98765432100", "111.222.333-44", "22.333.444-55", "999.888.777/66"):
            self.assertNotIn(cpf, blob)
        self.assertEqual(r["fornecedor"], "MARIA DA SILVA")
        self.assertIn("CPF [omitido]", r["objeto"])
        self.assertIn("31206387000160", blob)  # company CNPJs are kept

    def test_write_outputs_sanitizes_existing_base(self):
        old = dict(collect.build_from_sample(SAMPLE)[1], fornecedor="JOSE PEREIRA 12345678901",
                   objeto="Show do Sr. X - CPF: 123.456.789-01",
                   termos=[{"numero": "1", "objeto": "CPF 12345678901", "fornecedor": "ANA 98765432100"}])
        with tempfile.TemporaryDirectory() as d:
            collect.write_outputs(Path(d), [old], {}, "pncp", {}, collect.DEFAULT_SITE_URL, [])
            for name in ("contratos.json", "contratos.csv", "novos.xml", "aditivos.xml"):
                body = (Path(d) / name).read_text(encoding="utf-8")
                for cpf in ("12345678901", "123.456.789-01", "98765432100"):
                    self.assertNotIn(cpf, body, name)

    def test_running_contracts_rotate_after_30_days(self):
        today = dt.date(2026, 12, 2)
        base = dict(collect.build_from_sample(SAMPLE)[0])  # detailed, runs until 2029
        self.assertFalse(collect.stale_active(base, today))   # checked 2026-11-30
        old = dict(base, detalhes_em="2026-10-01")
        self.assertTrue(collect.stale_active(old, today))
        ended = dict(old, fim="2026-01-01", termos=[])
        self.assertFalse(collect.stale_active(ended, today))
        never = dict(base, id="x", detalhes_ref="other")
        self.assertEqual([r["id"] for r in collect.detail_queue([old, never], today)], ["x", old["id"]])


class OutputTests(unittest.TestCase):
    def test_outputs_are_safe_and_valid(self):
        evil = dict(collect.build_from_sample(SAMPLE)[1], objeto="</script><script>alert(1)</script> & <b>",
                    fornecedor="=HYPERLINK(\"http://x\")")
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            meta = collect.write_outputs(out, [evil], {CNPJ: {"nome": "Município"}}, "pncp",
                                         {"inicio": "2026-01-01", "fim": "2026-11-30"},
                                         collect.DEFAULT_SITE_URL, [])
            self.assertEqual(meta["total"], 1)
            data = json.loads((out / "contratos.json").read_text(encoding="utf-8"))
            self.assertEqual(data["registros"][0]["objeto"], evil["objeto"])
            csv_text = (out / "contratos.csv").read_text(encoding="utf-8")
            self.assertIn("\"'=HYPERLINK", csv_text)
            ET.fromstring((out / "novos.xml").read_text(encoding="utf-8").split("\n", 1)[1])

    def test_sample_mode_end_to_end(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(collect.main(["--amostra", "--saida", d]), 0)
            data = json.loads((Path(d) / "contratos.json").read_text(encoding="utf-8"))
            self.assertEqual(data["modo"], "amostra")
            self.assertEqual(data["total"], 4)
            self.assertEqual(data["registros"][0]["publicacao"], "2026-10-01")


if __name__ == "__main__":
    unittest.main()
