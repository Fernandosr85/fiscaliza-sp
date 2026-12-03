"""Tests for the PNCP document reader (no network: listings and downloads are faked)."""
import io
import json
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import documentos_extrair as dx  # noqa: E402

try:
    import PIL  # noqa: F401
    import reportlab  # noqa: F401
    LIBS = True
except ImportError:
    LIBS = False
try:
    import openpyxl  # noqa: F401  (spreadsheet reading; installed in the document workflow, not in the site CI)
    XLSX = True
except ImportError:
    XLSX = False
TOOLS = LIBS and all(shutil.which(t) for t in ("pdftotext", "pdftoppm", "tesseract"))
CONTRACT_TEXT = "TERMO DE CONTRATO Nº 02168-2026-PE/EM PROCESSO SEI 6025.2026/0008684-6 VALOR R$ 27.000,00"


def text_pdf(lines) -> bytes:
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for page in lines:
        y = 780
        for line in page:
            c.drawString(40, y, line)
            y -= 20
        c.showPage()
    c.save()
    return buf.getvalue()


def scanned_pdf(text: str) -> bytes:
    """A PDF whose only content is a picture of the text (no text layer), like a scanned contract."""
    from PIL import Image, ImageDraw, ImageFont
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    img = Image.new("L", (1700, 300), 255)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 34)
    except OSError:
        font = ImageFont.load_default()
    ImageDraw.Draw(img).text((30, 120), text, fill=0, font=font)
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawImage(ImageReader(img), 20, 600, width=560, height=99)
    c.showPage()
    c.save()
    return buf.getvalue()


def docx(text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml",
                   '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
                   f'<w:p><w:r><w:t>{text}</w:t></w:r></w:p><w:p><w:r><w:t>segunda linha</w:t></w:r></w:p>'
                   '</w:body></w:document>')
    return buf.getvalue()


class FakeApi:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def get(self, url):
        self.calls.append(url)
        for suffix, value in self.routes.items():
            if url.endswith(suffix):
                if isinstance(value, Exception):
                    raise value
                return value
        return None


RECORD = {"id": "49269244000163-2-001030/2026", "compra": "49269244000163-1-001231/2026"}


class ListingTests(unittest.TestCase):
    def test_contract_amendment_and_purchase_files_are_listed_once(self):
        api = FakeApi({
            "/contratos/2026/1030/arquivos": [{"sequencialDocumento": 1, "titulo": "Contrato", "tipoDocumentoNome": "Contrato",
                                                "url": "https://pncp.gov.br/pncp-api/v1/orgaos/x/contratos/2026/1030/arquivos/1"}],
            "/contratos/2026/1030/termos": [{"sequencialTermoContrato": 2, "numeroTermoContrato": "1º TA"}],
            "/contratos/2026/1030/termos/2/arquivos": [{"sequencialDocumento": 1, "titulo": "Aditivo"}],
            "/compras/2026/1231/arquivos": [{"sequencialDocumento": 5, "titulo": "Edital"},
                                             {"sequencialDocumento": 5, "titulo": "Edital (repetido)"}],
        })
        docs, errors = dx.list_documents(api, RECORD)
        self.assertEqual([d["origem"] for d in docs], ["contrato", "termo", "compra"])
        self.assertEqual(docs[1]["termo"], "1º TA")
        self.assertTrue(docs[1]["url"].endswith("/contratos/2026/1030/termos/2/arquivos/1"))
        self.assertTrue(docs[2]["url"].endswith("/compras/2026/1231/arquivos/5"))
        self.assertEqual(errors, [])

    def test_listing_errors_are_recorded_not_fatal(self):
        api = FakeApi({"/contratos/2026/1030/arquivos": RuntimeError("HTTP 500")})
        docs, errors = dx.list_documents(api, RECORD)
        self.assertEqual(docs, [])
        self.assertEqual(len(errors), 1)


class ReadingTests(unittest.TestCase):
    def test_sniff(self):
        self.assertEqual(dx.sniff(b"%PDF-1.4 ..."), "pdf")
        self.assertEqual(dx.sniff(docx("x")), "docx")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("a.txt", "x")
        self.assertEqual(dx.sniff(buf.getvalue()), "zip")
        self.assertEqual(dx.sniff(b"<html><body>x</body></html>"), "html")
        self.assertEqual(dx.sniff(b"\x89PNG\r\n\x1a\n\x00\xff\xfe"), "desconhecido")

    def test_docx_and_zip_with_docx_inside(self):
        kind, pages, status = dx.read_document(docx(CONTRACT_TEXT))
        self.assertEqual((kind, status), ("docx", "ok"))
        self.assertIn("02168-2026-PE/EM", pages[0]["texto"])
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("anexos/termo.docx", docx(CONTRACT_TEXT))
            z.writestr("leia.txt", "observações")
        kind, pages, status = dx.read_document(buf.getvalue())
        self.assertEqual(kind, "zip")
        self.assertEqual({p["arquivo_interno"] for p in pages}, {"anexos/termo.docx", "leia.txt"})

    def test_ocr_threshold(self):
        self.assertTrue(dx.needs_ocr("  \n  12 \n"))
        self.assertFalse(dx.needs_ocr(CONTRACT_TEXT))

    @unittest.skipUnless(TOOLS, "pdftotext/pdftoppm/tesseract not installed")
    def test_pdf_text_layer_page_by_page(self):
        data = text_pdf([[CONTRACT_TEXT], ["CLAUSULA SEGUNDA - DO VALOR", "R$ 27.000,00 (vinte e sete mil reais)"]])
        kind, pages, status = dx.read_document(data)
        self.assertEqual((kind, status, len(pages)), ("pdf", "ok", 2))
        self.assertEqual([p["metodo"] for p in pages], ["texto", "texto"])
        self.assertIn("6025.2026/0008684-6", pages[0]["texto"])
        self.assertIn("CLAUSULA SEGUNDA", pages[1]["texto"])

    @unittest.skipUnless(TOOLS, "pdftotext/pdftoppm/tesseract not installed")
    def test_scanned_pdf_goes_through_ocr(self):
        kind, pages, status = dx.read_document(scanned_pdf("CONTRATO 02168-2026 PROCESSO 6025.2026"))
        self.assertEqual(pages[0]["metodo"], "ocr")
        self.assertIn("02168-2026", pages[0]["texto"].replace(" ", ""))

    @unittest.skipUnless(TOOLS, "pdftotext/pdftoppm/tesseract not installed")
    def test_ocr_timeout_keeps_the_document_and_retries_smaller(self):
        calls = []
        real_run = dx.run

        def slow_tesseract(cmd, timeout=180, env=None):
            if cmd[0] == "tesseract":
                calls.append(env.get("OMP_THREAD_LIMIT") if env else None)
                raise dx.subprocess.TimeoutExpired(cmd, timeout)
            return real_run(cmd, timeout, env)

        dx.run = slow_tesseract
        try:
            kind, pages, status = dx.read_document(scanned_pdf("CONTRATO 02168-2026"))
        finally:
            dx.run = real_run
        self.assertEqual(status, "ok_parcial")
        self.assertEqual(pages[0]["metodo"], dx.OCR_TIMED_OUT)
        self.assertEqual(calls, ["1"] * len(dx.OCR_SCALES))  # one try per scale, single-threaded

    @unittest.skipUnless(TOOLS, "pdftotext/pdftoppm/tesseract not installed")
    def test_empty_ocr_is_retried_on_black_and_white_copies(self):
        real_run = dx.run

        def picky_tesseract(cmd, timeout=180, env=None):
            if cmd[0] == "tesseract":  # reads nothing from the gray page, only from a binarized copy
                class R: pass
                r = R()
                r.stdout = b"TERMO DE CONTRATO 2024/8584 - IG Processo 6025.2024/0017859-3" if "-bin" in cmd[1] else b""
                return r
            return real_run(cmd, timeout, env)

        dx.run = picky_tesseract
        try:
            kind, pages, status = dx.read_document(scanned_pdf("CONTRATO"))
        finally:
            dx.run = real_run
        self.assertEqual((status, pages[0]["metodo"]), ("ok", dx.OCR_BINARIZED))
        self.assertIn("2024/8584", pages[0]["texto"])

    @unittest.skipUnless(LIBS, "reportlab/pillow not installed")
    def test_page_showing_raw_pdf_bytes_is_not_text(self):
        from reportlab.pdfgen import canvas
        buf = io.BytesIO()
        c = canvas.Canvas(buf)
        c.drawString(40, 800, "%PDF-1.7 4 0 obj (Identity) endobj 5 0 obj (Adobe) endobj 8 0 obj stream")
        c.showPage()
        c.save()
        kind, pages, status = dx.read_document(buf.getvalue())
        self.assertEqual((status, pages[0]["metodo"], pages[0]["texto"]), ("ok_parcial", dx.PDF_AS_TEXT, ""))

    def test_process_records_download_errors_and_hashes(self):
        doc = {"id": "x", "url": "u", "origem": "contrato"}
        ok = dx.process(doc, fetch=lambda u: docx("abc"))
        self.assertEqual((ok["status"], len(ok["sha256"])), ("ok", 64))
        too_big = dx.process(doc, fetch=lambda u: (_ for _ in ()).throw(ValueError("arquivo maior que o limite")))
        self.assertEqual(too_big["status"], "erro_download")


def xlsx(rows) -> bytes:
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Contratos"
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class MainTests(unittest.TestCase):
    def test_end_to_end_with_fakes_and_output_outside_repository(self):
        with tempfile.TemporaryDirectory() as d:
            ids = Path(d) / "ids.json"
            ids.write_text(json.dumps({"ids": [RECORD["id"], "00000000000000-2-000001/2026"]}), encoding="utf-8")
            data = Path(d) / "contratos.json"
            data.write_text(json.dumps({"registros": [RECORD]}), encoding="utf-8")
            api = FakeApi({"/contratos/2026/1030/arquivos": [{"sequencialDocumento": 1, "titulo": "Contrato"}]})
            out = Path(d) / "out"
            resumo = Path(d) / "resumo_publico.json"
            rc = dx.main(["--ids", str(ids), "--dados", str(data), "--saida", str(out), "--resumo", str(resumo)],
                         api=api, fetch=lambda u: docx(CONTRACT_TEXT))
            self.assertEqual(rc, 0)
            docs = [json.loads(l) for l in (out / "documentos.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(docs), 1)
            summary = json.loads(resumo.read_text(encoding="utf-8"))
            self.assertEqual((summary["contratos"], summary["documentos"], summary["contratos_sem_documento"]), (2, 1, 1))
            self.assertNotIn("texto", resumo.read_text(encoding="utf-8"))  # counts only, no document text
            inside = dx.collect.DATA_DIR / "tmp_docs"
            self.assertEqual(dx.main(["--ids", str(ids), "--dados", str(data), "--saida", str(inside)], api=api,
                                     fetch=lambda u: b""), 4)

    @unittest.skipUnless(XLSX, "openpyxl not installed")
    def test_spreadsheet_rows_become_numbered_lines(self):
        data = xlsx([["Nº", "Processo", "Valor"], ["102/SME/2025", "6016.2025/0036033-5", 45000.0],
                     [None, None, None], ["96/SME/2025", "6016.2025/0030574-1", 15399.96]])
        self.assertEqual(dx.sniff(data), "xlsx")
        kind, pages, status = dx.read_document(data)
        self.assertEqual((kind, status, pages[0]["aba"], pages[0]["metodo"]), ("xlsx", "ok", "Contratos", "planilha"))
        lines = pages[0]["texto"].splitlines()
        self.assertEqual(lines[1], "[linha 2] 102/SME/2025 | 6016.2025/0036033-5 | 45000")
        self.assertEqual(lines[2], "[linha 4] 96/SME/2025 | 6016.2025/0030574-1 | 15399.96")  # empty row skipped

    def test_explicit_url_list_needs_no_pncp_lookup_and_only_https(self):
        with tempfile.TemporaryDirectory() as d:
            lst = Path(d) / "relacoes.json"
            lst.write_text(json.dumps({"documentos": [
                {"id": "SME-2025", "url": "https://example.gov.br/c.xlsx", "titulo": "Contratos 2025"}]}), encoding="utf-8")
            out = Path(d) / "out"
            rc = dx.main(["--ids", str(lst), "--dados", str(Path(d) / "absent.json"), "--saida", str(out)],
                         api=None, fetch=lambda u: docx("102/SME/2025 45.000,00"))
            self.assertEqual(rc, 0)
            docs = [json.loads(l) for l in (out / "documentos.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual((docs[0]["id"], docs[0]["origem"], docs[0]["tipo_arquivo"]), ("SME-2025", "relacao", "docx"))
            lst.write_text(json.dumps({"documentos": [{"id": "x", "url": "http://example.gov.br/c.xlsx"}]}), encoding="utf-8")
            self.assertEqual(dx.main(["--ids", str(lst), "--saida", str(out)], api=None, fetch=lambda u: b""), 2)

if __name__ == "__main__":
    unittest.main()
