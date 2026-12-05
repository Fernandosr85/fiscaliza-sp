"""Tests for the prioritized, measured detail step. Run: python -m unittest discover -s coletor -v"""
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

TODAY = dt.date(2026, 12, 4)


def rec(i, **kw):
    base = {"id": f"46392114000125-2-{i:06d}/2026", "publicacao": "2023-05-01", "valor_global": 1.0,
            "atualizacao_global": "2026-01-01T00:00:00"}
    return {**base, **kw}


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        self.t += 1.0
        return self.t


class StubApi:
    """Minimal client for run_details: a call budget stands in for the run's time limit."""

    def __init__(self, budget=None):
        self.requests, self.errors, self.consecutive_failures, self.budget = 0, {}, 0, budget
        self.deadline = None

    def out_of_time(self):
        return self.budget is not None and self.requests >= self.budget

    @property
    def unavailable(self):
        return self.consecutive_failures >= 4


def fake_fetch(fail=()):
    def fetch(api, r, when):
        if api.out_of_time():
            raise collect.OutOfTime("budget")
        api.requests += 1
        if r["id"] in fail:
            raise RuntimeError("504")
        return {**r, "detalhes_em": when, "detalhes_ref": r["atualizacao_global"],
                "arquivos": [{"titulo": "x"}], "termos": [] if r["valor_global"] < 50 else [{"tipo": "aditivo"}],
                "valor_global": r["valor_global"] + (1 if r["id"].endswith("3/2026") else 0)}
    return fetch


class QueueTests(unittest.TestCase):
    def test_priority_groups_then_value(self):
        listed = rec(1, valor_global=10)
        active_small = rec(2, valor_global=5, inicio="2026-01-01", fim="2027-01-01")
        active_big = rec(3, valor_global=500, inicio="2026-01-01", fim="2027-01-01")
        # Ended contracts fall back to the publication year.
        this_year = rec(4, valor_global=1, publicacao="2026-03-01", inicio="2026-01-01", fim="2026-02-01")
        last_year = rec(5, valor_global=900, publicacao="2025-03-01")
        two_back = rec(6, valor_global=900, publicacao="2024-03-01")
        older = rec(7, valor_global=9e9, publicacao="2023-03-01")
        typo = rec(8, valor_global=6e11, publicacao="2025-03-01")  # impossible value: ordered as 0
        done = rec(9, detalhes_em="2026-12-01", detalhes_ref="2026-01-01T00:00:00")
        records = [older, typo, two_back, last_year, this_year, active_small, active_big, listed, done]
        q = collect.detail_queue(records, TODAY, focus={listed["id"]})
        self.assertEqual([r["id"] for r in q], [r["id"] for r in
                         [listed, active_big, active_small, this_year, last_year, typo, two_back, older]])
        self.assertEqual(collect.detail_group(active_big, TODAY), "vigente")
        self.assertEqual(collect.plausible_value(typo), 0.0)
        # A value that repeats the process number is a typing error too.
        self.assertEqual(collect.plausible_value(rec(10, valor_global=6025202400135.0, processo="6025.2024/0013528-2")), 0.0)

    def test_priority_file_lists_existing_ids(self):
        ids = collect.priority_ids()
        self.assertTrue(all(collect.CONTRACT_ID.fullmatch(i) for i in ids))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "p.json"
            path.write_text('{"ids": ["46392114000125-2-001006/2026"]}', encoding="utf-8")
            self.assertEqual(collect.priority_ids(path), {"46392114000125-2-001006/2026"})
            self.assertEqual(collect.priority_ids(Path(d) / "missing.json"), set())


class RunDetailsTests(unittest.TestCase):
    def test_measures_and_resumes_after_interruption(self):
        records = [rec(i, valor_global=100 - i) for i in range(1, 7)]
        merged = {r["id"]: r for r in records}
        queue = collect.detail_queue(merged.values(), TODAY)
        api = StubApi(budget=3)
        m = collect.run_details(queue, merged, api, "2026-12-04", TODAY, fetch=fake_fetch(fail={records[1]["id"]}),
                                clock=Clock())
        self.assertEqual((m["processados"], m["com_sucesso"], m["falhas"], m["nao_processados"]), (3, 2, 1, 3))
        self.assertEqual((m["com_arquivos"], m["arquivos"], m["com_termos"]), (2, 2, 2))
        self.assertEqual(m["registro_alterado"], 1)  # the third record came back with a new value
        self.assertEqual(m["por_prioridade"], {"demais": 2})
        self.assertEqual((m["requisicoes"], m["fila_inicial"], m["paralelo"]), (3, 6, 1))
        self.assertGreater(m["por_minuto"], 0)
        # The next run takes the queue again: done records leave it, the failed one stays first.
        left = collect.detail_queue(merged.values(), TODAY)
        self.assertEqual([r["id"] for r in left], [records[1]["id"]] + [r["id"] for r in records[3:]])

    def test_parallel_workers_process_everything(self):
        records = [rec(i, valor_global=i) for i in range(1, 41)]
        merged = {r["id"]: r for r in records}
        api = StubApi()
        m = collect.run_details(collect.detail_queue(merged.values(), TODAY), merged, api, "2026-12-04", TODAY,
                                workers=4, fetch=fake_fetch())
        self.assertEqual((m["processados"], m["com_sucesso"], m["paralelo"]), (40, 40, 4))
        self.assertTrue(all(r.get("detalhes_em") for r in merged.values()))


class ApiErrorCountTests(unittest.TestCase):
    def test_counts_each_failed_attempt_by_kind(self):
        def opener(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 504, "Gateway Timeout", {}, io.BytesIO(b""))
        api = collect.Api(delay=0, opener=opener, sleep=lambda s: None, attempts=3)
        with self.assertRaises(RuntimeError):
            api.get("https://pncp.gov.br/x")
        self.assertEqual(api.errors, {"504": 3, "falha_final": 1})

    def test_unavailable_worker_marks_the_run_unavailable(self):
        api = collect.Api(delay=0)
        api.consecutive_failures = 4
        self.assertTrue(api.unavailable)


class RateLimitTests(unittest.TestCase):
    def test_gate_pause_doubles_and_resets(self):
        now = [0.0]
        gate = collect.RateGate(clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
        gate.throttle()
        self.assertEqual(gate.resume_at, 30)
        gate.throttle()
        self.assertEqual(gate.resume_at, 60)        # second 429 in a row: 60 s from now
        gate.ok()
        gate.throttle(retry_after=1000)
        self.assertEqual(gate.resume_at, 300)       # capped at 5 minutes
        gate.wait(deadline=100)
        self.assertEqual(now[0], 100)               # never sleeps past the run's deadline
        self.assertEqual(gate.pauses, 3)

    def test_api_waits_on_the_gate_instead_of_retrying_fast(self):
        now, slept, answers = [0.0], [], [429, 200]

        def sleep(sec):
            slept.append(sec)
            now[0] += sec

        class Resp(io.BytesIO):
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def opener(req, timeout):
            code = answers.pop(0)
            if code == 429:
                raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {}, io.BytesIO(b""))
            return Resp(b'{"ok": 1}')

        gate = collect.RateGate(clock=lambda: now[0], sleep=sleep)
        api = collect.Api(delay=0, opener=opener, sleep=sleep, clock=lambda: now[0], gate=gate)
        self.assertEqual(api.get("https://pncp.gov.br/x"), {"ok": 1})
        self.assertIn(30.0, slept)                  # the shared pause, not the 3 s retry
        self.assertNotIn(3, slept)
        self.assertEqual((api.errors, gate.streak), ({"429": 1}, 0))

    def test_detail_step_stops_when_most_records_fail(self):
        records = [rec(i, valor_global=i) for i in range(1, 121)]
        merged = {r["id"]: r for r in records}
        m = collect.run_details(collect.detail_queue(merged.values(), TODAY), merged, StubApi(), "2026-12-04", TODAY,
                                fetch=fake_fetch(fail={r["id"] for r in records}))
        self.assertEqual((m["processados"], m["falhas"], m["nao_processados"]), (50, 50, 70))
        self.assertIn("50 dos últimos 50", m["parada"])

    def test_scattered_failures_do_not_stop_it(self):
        records = [rec(i, valor_global=i) for i in range(1, 121)]
        merged = {r["id"]: r for r in records}
        m = collect.run_details(collect.detail_queue(merged.values(), TODAY), merged, StubApi(), "2026-12-04", TODAY,
                                fetch=fake_fetch(fail={r["id"] for r in records[::2]}))
        self.assertEqual((m["processados"], m["parada"]), (120, None))


class DetailsOnlyTests(unittest.TestCase):
    def test_details_only_keeps_publication_coverage(self):
        from unittest import mock
        from test_collect import FakeApi
        base = collect.build_from_sample(json.loads(collect.SAMPLE_FILE.read_text(encoding="utf-8")))[0]
        todo = {k: v for k, v in base.items() if k not in ("detalhes_em", "detalhes_ref")}
        todo["id"] = base["id"][:-9] + "000999/2026"
        pending = [{"cnpj": base["orgao_cnpj"], "inicio": "2024-01-01", "fim": "2024-03-31"}]
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            first = collect.write_outputs(out, [base, todo], {}, "pncp", {"inicio": "2021-01-01", "fim": "2026-11-29"},
                                          collect.DEFAULT_SITE_URL, ["aviso anterior"],
                                          generated=dt.datetime(2026, 11, 29, 20, 0, tzinfo=dt.timezone.utc),
                                          pending_windows=pending)
            api = FakeApi([])  # any publication query would fail loudly: there is no route
            with mock.patch.object(collect, "fetch_details", fake_fetch()):
                self.assertEqual(collect.main(["--saida", d, "--somente-detalhes", "--max-detalhes", "10"], api=api), 0)
            data = json.loads((out / "contratos.json").read_text(encoding="utf-8"))
            meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
            self.assertEqual(api.calls, [])
            self.assertEqual((data["periodo"], data["gerado_em"]), ({"inicio": "2021-01-01", "fim": "2026-11-29"},
                                                                     first["gerado_em"]))
            self.assertEqual((meta["janelas_pendentes"], meta["erros"]), (pending, ["aviso anterior"]))
            run = meta["detalhes_execucao"]
            self.assertEqual((run["modo"], run["com_sucesso"], run["fila_inicial"]), ("somente_detalhes", 1, 1))
            self.assertTrue(next(r for r in data["registros"] if r["id"] == todo["id"])["detalhes_em"])

    def test_details_only_needs_a_collected_base(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit):
                collect.main(["--saida", d, "--somente-detalhes"], api=StubApi())


class MetaTests(unittest.TestCase):
    def test_detail_measurements_reach_meta(self):
        r = collect.build_from_sample(json.loads(collect.SAMPLE_FILE.read_text(encoding="utf-8")))[0]
        with tempfile.TemporaryDirectory() as d:
            meta = collect.write_outputs(Path(d), [r], {}, "pncp", {}, collect.DEFAULT_SITE_URL, [],
                                         extra_meta={"detalhes_execucao": {"processados": 3}, "vazio": None})
            self.assertEqual(meta["detalhes_execucao"], {"processados": 3})
            self.assertNotIn("vazio", meta)
            # The payments step rewrites the outputs without extra_meta: the measurements stay.
            again = collect.write_outputs(Path(d), [r], {}, "pncp", {}, collect.DEFAULT_SITE_URL, [])
            self.assertEqual(again["detalhes_execucao"], {"processados": 3})


if __name__ == "__main__":
    unittest.main()
