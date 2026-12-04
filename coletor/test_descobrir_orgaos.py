import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import descobrir_orgaos as do


def purchase(cnpj, name, esfera="M", poder="E", ibge="3550308", unit="1001", unit_name="UNIDADE", kind="Dispensa"):
    return {"orgaoEntidade": {"cnpj": cnpj, "razaoSocial": name, "esferaId": esfera, "poderId": poder},
            "unidadeOrgao": {"codigoIbge": ibge, "codigoUnidade": unit, "nomeUnidade": unit_name},
            "modalidadeNome": kind}


class FakeApi:
    def __init__(self, purchases, contracts, refuse=()):
        self.purchases, self.contracts, self.refuse = purchases, contracts, set(refuse)
        self.calls = []

    def get(self, url, params=None):
        self.calls.append((url, dict(params or {})))
        if url.endswith("/contratacoes/publicacao"):
            if params["codigoModalidadeContratacao"] in self.refuse:
                raise RuntimeError("HTTP Error 400: Bad Request")
            data = self.purchases.get((params["dataInicial"][:6], params["codigoModalidadeContratacao"]), [])
            if not data:
                return None
            size = params["tamanhoPagina"]
            chunk = data[(params["pagina"] - 1) * size: params["pagina"] * size]
            return {"data": chunk, "totalPaginas": -(-len(data) // size)}
        if url.endswith("/contratos"):
            return {"data": [], "totalRegistros": self.contracts.get(params["cnpjOrgao"], 0)}
        raise AssertionError(url)


class DiscoveryTests(unittest.TestCase):
    def test_months_cover_the_period_exactly(self):
        ms = list(do.months(dt.date(2025, 1, 15), dt.date(2025, 3, 2)))
        self.assertEqual(ms, [(dt.date(2025, 1, 15), dt.date(2025, 1, 31)),
                              (dt.date(2025, 2, 1), dt.date(2025, 2, 28)),
                              (dt.date(2025, 3, 1), dt.date(2025, 3, 2))])

    def test_scan_keeps_city_executive_and_separates_other_powers(self):
        p = {("202501", 8): [purchase("11111111000111", "SUBPREFEITURA A", unit="10", unit_name="SUB A")] * 60
             + [purchase("22222222000122", "CAMARA MUNICIPAL", poder="L"),
                purchase("33333333000133", "GOVERNO DO ESTADO", esfera="E")],
             ("202501", 6): [purchase("11111111000111", "SUBPREFEITURA A", kind="Pregão - Eletrônico")]}
        api = FakeApi(p, {}, refuse={14})
        found, others, warnings = {}, {}, []
        totals = do.scan_purchases(api, dt.date(2025, 1, 1), dt.date(2025, 1, 31), found, others, warnings)
        self.assertEqual(set(found), {"11111111000111"})
        self.assertEqual(found["11111111000111"]["compras"]["Dispensa"], 60)  # two pages of 50
        self.assertEqual(found["11111111000111"]["unidades"]["10"]["compras"], 60)
        self.assertEqual(set(others), {"22222222000122"})
        self.assertEqual(totals["Pregão - Eletrônico"], 1)
        self.assertTrue(any("modalidade 14 recusada" in w for w in warnings))

    def test_truncated_scan_is_reported(self):
        p = {("202501", 8): [purchase("11111111000111", "SUB A")] * 120}
        warnings = []
        do.scan_purchases(FakeApi(p, {}), dt.date(2025, 1, 1), dt.date(2025, 1, 31), {}, {}, warnings,
                          modalities=[8], max_pages=2)
        self.assertTrue(any("3 páginas, lidas 2" in w for w in warnings))

    def test_contract_count_sums_windows(self):
        api = FakeApi({}, {"11111111000111": 7})
        total, failed = do.count_contracts(api, "11111111000111", dt.date(2025, 1, 1), dt.date(2025, 12, 31))
        self.assertEqual((total, failed), (7 * 5, 0))  # five 90-day windows
        self.assertEqual(do.count_contracts(api, "11111111000111", dt.date(2025, 1, 1), dt.date(2025, 12, 31), 365),
                         (7, 0))

    def test_refused_wide_window_falls_back_to_collector_windows(self):
        class Refusing(FakeApi):
            def get(self, url, params=None):
                a, b = (dt.datetime.strptime(params[k], "%Y%m%d") for k in ("dataInicial", "dataFinal"))
                if (b - a).days >= 90:
                    raise RuntimeError("HTTP Error 422: Unprocessable")
                return super().get(url, params)
        api = Refusing({}, {"11111111000111": 2})
        self.assertEqual(do.count_contracts(api, "11111111000111", dt.date(2025, 1, 1), dt.date(2025, 12, 31), 365),
                         (2 * 5, 0))

    def test_parallel_counts_use_one_client_per_worker(self):
        made = []

        class Client(FakeApi):
            def __init__(self, delay=0.3, deadline=None, timeout=30):
                super().__init__({}, {"1": 1, "2": 2, "3": 3})
                made.append(self)
        with mock.patch.object(do, "Api", Client):
            counts, late = do.count_all(["1", "2", "3"], dt.date(2025, 1, 1), dt.date(2025, 3, 31), workers=3)
        self.assertEqual({k: v[0] for k, v in counts.items()}, {"1": 1, "2": 2, "3": 3})
        self.assertFalse(late)
        self.assertEqual(len(made), 3)

    def test_main_writes_report_without_touching_the_agency_list(self):
        p = {("202501", 8): [purchase("11111111000111", "SUBPREFEITURA A")]}
        api = FakeApi(p, {"11111111000111": 3, "46395000000139": 9})
        with tempfile.TemporaryDirectory() as tmp:
            orgs = Path(tmp) / "orgaos.json"
            orgs.write_text(json.dumps({"46395000000139": {"nome": "Município"}}))
            before = orgs.read_text()
            out = Path(tmp) / "d.json"
            with mock.patch.object(do, "ORGAOS_FILE", orgs), mock.patch.object(do, "META_FILE", Path(tmp) / "m.json"):
                do.main(["--inicio-compras", "2025-01-01", "--inicio-contratos", "2025-01-01", "--fim", "2025-01-31",
                         "--saida", str(out)], api=api)
            self.assertEqual(orgs.read_text(), before)
            rep = json.loads(out.read_text())
        self.assertEqual(rep["resumo"]["nao_monitorados"], 1)
        self.assertEqual(rep["orgaos"][0]["cnpj"], "11111111000111")
        self.assertEqual(rep["orgaos"][0]["contratos_desde_2021"], 3)
        self.assertEqual(rep["resumo"]["monitorados_sem_compras_no_periodo"], ["46395000000139"])
        self.assertEqual(rep["resumo"]["compras_no_periodo"], 1)

    def test_resume_completes_only_missing_counts(self):
        p = {("202501", 8): [purchase("11111111000111", "SUBPREFEITURA A")]}
        with tempfile.TemporaryDirectory() as tmp:
            orgs = Path(tmp) / "orgaos.json"
            orgs.write_text(json.dumps({"46395000000139": {"nome": "Município"}}))
            out = Path(tmp) / "d.json"
            args = ["--inicio-compras", "2025-01-01", "--inicio-contratos", "2025-01-01", "--fim", "2025-01-31",
                    "--saida", str(out)]
            with mock.patch.object(do, "ORGAOS_FILE", orgs), mock.patch.object(do, "META_FILE", Path(tmp) / "m.json"):
                do.main(args, api=FakeApi(p, {"11111111000111": 3, "46395000000139": 9}))
                rep = json.loads(out.read_text())
                rep["orgaos"][1]["contratos_desde_2021"] = None  # as if time ran out before this count
                rep["orgaos"][0]["janelas_com_falha"] = 1  # and this count missed a window
                out.write_text(json.dumps(rep))
                api = FakeApi({}, {"46395000000139": 4, "11111111000111": 5})
                do.main(args + ["--retomar"], api=api)
                rep = json.loads(out.read_text())
        self.assertFalse(any(u.endswith("/contratacoes/publicacao") for u, _ in api.calls))
        by = {r["cnpj"]: r for r in rep["orgaos"]}
        self.assertEqual(by["11111111000111"]["contratos_desde_2021"], 5)  # redone
        self.assertEqual(by["11111111000111"]["janelas_com_falha"], 0)
        self.assertEqual(by["46395000000139"]["contratos_desde_2021"], 4)
        self.assertEqual(by["11111111000111"]["compras_no_periodo"], 1)


if __name__ == "__main__":
    unittest.main()
