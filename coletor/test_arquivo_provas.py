import csv
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import arquivo_provas as ap  # noqa: E402

PDF = b"%PDF-1.4 contrato 046/SMC-G/2024"
HEAD = ["id", "codigo_sof_correto", "evidencia_url", "revisor", "data_revisao"]


def sheet(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(HEAD)
        w.writerows(rows)


def fake(store):
    def fetch(url):
        if url not in store:
            raise OSError("HTTP Error 404")
        return store[url]
    return fetch


class ArchiveTests(unittest.TestCase):
    def test_urls_only_from_signed_rows_without_page_and_repeats(self):
        with tempfile.TemporaryDirectory() as d:
            s = Path(d) / "s.csv"
            sheet(s, [["a", "1", "https://pncp.gov.br/f/1#page=2", "Fernando", "2026-12-03"],
                      ["b", "2", "https://pncp.gov.br/f/1#page=5", "Fernando", "2026-12-03"],
                      ["c", "3", "https://pncp.gov.br/f/2", "", ""],
                      ["d", "4", "https://pncp.gov.br/f/3", "ChatGPT (triagem IA, conferência humana pendente)", ""],
                      ["e", "indeterminado", "", "Fernando", "2026-12-03"]])
            self.assertEqual(ap.evidence_urls(s), ["https://pncp.gov.br/f/1"])

    def test_archive_names_files_by_hash_and_records_failures(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "out"
            m = ap.archive(["https://x.gov.br/a", "https://x.gov.br/gone"], out, fake({"https://x.gov.br/a": PDF}),
                           sleep=lambda s: None)
            sha = hashlib.sha256(PDF).hexdigest()
            self.assertEqual((out / "arquivos" / sha).read_bytes(), PDF)
            self.assertEqual((m["https://x.gov.br/a"]["status"], m["https://x.gov.br/a"]["tipo"]), ("arquivado", "pdf"))
            self.assertEqual(m["https://x.gov.br/gone"]["status"], "indisponivel")
            self.assertEqual(len((out / "manifesto.jsonl").read_text(encoding="utf-8").splitlines()), 2)

    def test_check_tells_same_changed_gone_and_dynamic_pages_apart(self):
        sha = hashlib.sha256(PDF).hexdigest()
        hashes = {"https://x.gov.br/a": sha, "https://x.gov.br/b": sha, "https://x.gov.br/c": sha,
                  "https://prefeitura.sp.gov.br/web/capela/w/1": sha}
        store = {"https://x.gov.br/a": PDF, "https://x.gov.br/b": PDF + b"x",
                 "https://prefeitura.sp.gov.br/web/capela/w/1": b"<html>new banner</html>"}
        got = {i["url"]: i["situacao"] for i in ap.check(hashes, fake(store), sleep=lambda s: None)}
        self.assertEqual(got, {"https://x.gov.br/a": "igual", "https://x.gov.br/b": "mudou",
                               "https://x.gov.br/c": "removido",
                               "https://prefeitura.sp.gov.br/web/capela/w/1": "pagina_alterada"})

    def test_refusals_are_told_apart_from_removals(self):
        self.assertEqual(ap.failure_kind("HTTP Error 403: Forbidden"), "bloqueado")
        self.assertEqual(ap.failure_kind("HTTP Error 429: Too Many Requests"), "bloqueado")
        self.assertEqual(ap.failure_kind("HTTP Error 410: Gone"), "removido")
        self.assertEqual(ap.failure_kind("timed out"), "indisponivel")

    def test_link_rows_keeps_page_and_flags_missing_files(self):
        with tempfile.TemporaryDirectory() as d:
            s = Path(d) / "s.csv"
            sheet(s, [["a", "101", "https://x.gov.br/a#page=3", "Fernando", "2026-12-03"],
                      ["b", "202", "https://x.gov.br/z", "Fernando", "2026-12-03"]])
            links = ap.link_rows(s, {"https://x.gov.br/a": {"status": "arquivado", "sha256": "f" * 64}})
            self.assertEqual((links[0]["pagina"], links[0]["sha256"], links[0]["situacao_arquivo"]), (3, "f" * 64, "arquivado"))
            self.assertEqual(links[1]["situacao_arquivo"], "fora_do_arquivo")

    def test_main_download_writes_public_hashes_and_counts_only(self):
        with tempfile.TemporaryDirectory() as d:
            lst, hashes, res = Path(d) / "l.json", Path(d) / "h.json", Path(d) / "r.json"
            lst.write_text(json.dumps({"urls": ["https://x.gov.br/a"]}), encoding="utf-8")
            rc = ap.main(["baixar", "--lista", str(lst), "--saida", str(Path(d) / "out"), "--hashes", str(hashes),
                          "--resumo", str(res)], fetch=fake({"https://x.gov.br/a": PDF}))
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(hashes.read_text())["sha256"], {"https://x.gov.br/a": hashlib.sha256(PDF).hexdigest()})
            self.assertNotIn("contrato", res.read_text())  # counts, no content
            inside = ap.collect.DATA_DIR / "tmp_provas"
            self.assertEqual(ap.main(["baixar", "--lista", str(lst), "--saida", str(inside), "--hashes", str(hashes),
                                      "--resumo", str(res)], fetch=fake({})), 4)
            lst.write_text(json.dumps({"urls": ["http://x.gov.br/a"]}), encoding="utf-8")
            self.assertEqual(ap.main(["baixar", "--lista", str(lst), "--saida", str(Path(d) / "o2"), "--hashes", str(hashes),
                                      "--resumo", str(res)], fetch=fake({})), 2)


if __name__ == "__main__":
    unittest.main()
