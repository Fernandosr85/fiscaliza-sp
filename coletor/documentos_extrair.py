"""Download and read the PNCP documents of a list of contracts, for documentary validation (VALIDACAO.md).

For every contract id it lists the files published for the contract itself, for each of its amendments
(termos) and for its originating purchase (compra), downloads them, and extracts text page by page:
pdftotext first, Tesseract OCR (Portuguese) for pages without a text layer, and the inner files of ZIP
archives and DOCX documents. Nothing here decides anything: it only records what each document says.

The output folder holds personal data printed in public documents (names, CPFs, signatures), so it must
stay outside the repository; the workflow encrypts it before committing. Only counts go to the public
summary.

Usage:
  python coletor/documentos_extrair.py --ids validacao/amostra_forte.json --saida /tmp/docs [--tempo-max 300]
Outputs in --saida:
  documentos.jsonl   one line per document: contract id, origin, title, type, url, sha256, status, pages
  contratos.json     per contract: documents listed, listing errors
  resumo.json        counts only (also written to --resumo, the public summary)
"""
import argparse
import concurrent.futures as cf
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect  # noqa: E402

DOWNLOAD_BASE = "https://pncp.gov.br/pncp-api/v1"
MAX_BYTES = 60 * 1024 * 1024
OCR_MIN_CHARS = 40          # a page with fewer extracted characters is treated as scanned
OCR_MAX_PAGES = 60          # per document; later pages are recorded as not read
OCR_SCALES = (2400, 1600)   # longest side in pixels (about 200 and 135 dpi on A4); the second is the retry
OCR_TIMEOUT = 240           # seconds per Tesseract call
# One OpenMP thread per Tesseract process: with several workers in parallel, the default (all cores per
# process) makes them compete and a single page can take minutes (run documentos-F-v4: 82 timeouts).
OCR_ENV = {**os.environ, "OMP_THREAD_LIMIT": "1"}
OCR_TIMED_OUT = "ocr_tempo_esgotado"
W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def log(*a):
    print(*a, file=sys.stderr, flush=True)


# --------------------------------------------------------------------------- listing

def file_entries(listing, origin: str, contract_id: str, base_url: str) -> list:
    """Normalise a PNCP 'arquivos' listing into document descriptors."""
    out = []
    for f in listing or []:
        if not isinstance(f, dict):
            continue
        seq = f.get("sequencialDocumento")
        url = f.get("url") or f.get("uri") or (f"{base_url}/arquivos/{seq}" if seq is not None else None)
        if not url:
            continue
        out.append({"id": contract_id, "origem": origin, "titulo": collect.text(f.get("titulo")),
                    "tipo_pncp": collect.text(f.get("tipoDocumentoNome") or f.get("tipoDocumentoDescricao")),
                    "url": url, "publicado": collect.text(f.get("dataPublicacaoPncp"))[:10]})
    return out


def list_documents(api, record: dict) -> tuple[list, list]:
    """Documents of the contract, of its amendments and of its originating purchase."""
    cnpj, seq, year = collect.parse_contract_id(record["id"])
    base = f"{collect.API_PNCP}/orgaos/{cnpj}/contratos/{year}/{seq}"
    dl = f"{DOWNLOAD_BASE}/orgaos/{cnpj}/contratos/{year}/{seq}"
    docs, errors = [], []

    def safe(url):
        try:
            return api.get(url)
        except Exception as exc:  # recorded, never fatal
            errors.append(f"{url}: {exc}")
            return None

    docs += file_entries(safe(f"{base}/arquivos"), "contrato", record["id"], dl)
    for t in safe(f"{base}/termos") or []:
        tseq = t.get("sequencialTermoContrato") if isinstance(t, dict) else None
        if tseq is None:
            continue
        for d in file_entries(safe(f"{base}/termos/{tseq}/arquivos"), "termo", record["id"], f"{dl}/termos/{tseq}"):
            d["termo"] = collect.text(t.get("numeroTermoContrato") or tseq)
            docs.append(d)
    m = collect.PURCHASE_ID.fullmatch(record.get("compra", ""))
    if m:
        cbase = f"{collect.API_PNCP}/orgaos/{m[1]}/compras/{m[3]}/{int(m[2])}"
        cdl = f"{DOWNLOAD_BASE}/orgaos/{m[1]}/compras/{m[3]}/{int(m[2])}"
        docs += file_entries(safe(f"{cbase}/arquivos"), "compra", record["id"], cdl)
    seen, unique = set(), []
    for d in docs:
        if d["url"] not in seen:
            seen.add(d["url"])
            unique.append(d)
    return unique, errors


# --------------------------------------------------------------------------- reading

def sniff(data: bytes) -> str:
    head = data[:8]
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"PK"):
        try:
            names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        except zipfile.BadZipFile:
            return "desconhecido"
        if "word/document.xml" in names:
            return "docx"
        return "xlsx" if "xl/workbook.xml" in names else "zip"
    if head.lstrip().lower().startswith((b"<!doc", b"<html")):
        return "html"
    try:
        data[:2000].decode("utf-8")
        return "texto"
    except UnicodeDecodeError:
        return "desconhecido"


def docx_text(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    paras = []
    for p in root.iter(f"{W_NS}p"):
        paras.append("".join(t.text or "" for t in p.iter(f"{W_NS}t")))
    return "\n".join(paras)


def cell_text(v) -> str:
    """Spreadsheet cell as text; whole floats lose the '.0', others keep two decimals (money)."""
    if v is None:
        return ""
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else f"{v:.2f}"
    return str(v).strip()


def xlsx_pages(data: bytes) -> list:
    """One page per sheet; each row is a line '[linha N] cell | cell | ...' so a match can cite its row."""
    import openpyxl  # imported here: only the spreadsheet path needs it
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    pages = []
    for n, ws in enumerate(wb.worksheets, 1):
        lines = []
        for i, row in enumerate(ws.iter_rows(values_only=True), 1):
            cells = [cell_text(v) for v in row]
            if any(cells):
                lines.append(f"[linha {i}] " + " | ".join(cells))
        pages.append({"n": n, "metodo": "planilha", "aba": ws.title, "texto": "\n".join(lines)})
    wb.close()
    return pages


def split_pages(text: str) -> list:
    pages = text.split("\f")
    if pages and not pages[-1].strip():
        pages = pages[:-1]
    return pages


def needs_ocr(page_text: str) -> bool:
    return len(re.sub(r"\s", "", page_text or "")) < OCR_MIN_CHARS


def run(cmd, timeout=180, env=None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, timeout=timeout, env=env)


OCR_THRESHOLDS = (150, 110, 190)  # gray levels for the binarized retry
OCR_BINARIZED = "ocr_binarizado"
PDF_AS_TEXT = "pdf_bruto_como_texto"


def binarized_copies(image: Path) -> list:
    """Black-and-white copies of a page image. Tesseract's own thresholding can return nothing on phone
    photos of paper (dark border, uneven light): run documentos-F-v4 read a 10-page signed contract as
    empty text, while a fixed threshold reads it."""
    from PIL import Image, ImageOps  # imported here: only this fallback needs Pillow
    gray = ImageOps.grayscale(Image.open(image))
    out = []
    for t in OCR_THRESHOLDS:
        p = image.with_name(f"{image.stem}-bin{t}.png")
        gray.point(lambda v, t=t: 255 if v > t else 0).save(p)
        out.append(p)
    return out


def ocr_page(pdf: Path, n: int, workdir: Path, binarize=False):
    """Text of page n by OCR, or None when every attempt timed out. With binarize, the page is read from
    black-and-white copies and the longest text is kept."""
    for scale in OCR_SCALES:
        prefix = workdir / f"p{n}"
        try:
            run(["pdftoppm", "-scale-to", str(scale), "-f", str(n), "-l", str(n), "-gray", "-png", str(pdf), str(prefix)])
            images = sorted(workdir.glob(f"p{n}-*.png")) or sorted(workdir.glob(f"p{n}*.png"))
            if not images:
                return ""
            sources = binarized_copies(images[0]) if binarize else [images[0]]
            texts = [run(["tesseract", str(src), "stdout", "-l", "por", "--psm", "3"], timeout=OCR_TIMEOUT,
                         env=OCR_ENV).stdout.decode("utf-8", "replace") for src in sources]
            return max(texts, key=lambda t: len(t.strip()))
        except subprocess.TimeoutExpired:
            continue
        finally:
            for im in workdir.glob(f"p{n}*.png"):
                im.unlink(missing_ok=True)
    return None


def pdf_pages(data: bytes) -> tuple[list, str]:
    """[(page number, method, text)], status."""
    with tempfile.TemporaryDirectory() as d:
        pdf = Path(d) / "doc.pdf"
        pdf.write_bytes(data)
        res = run(["pdftotext", "-layout", "-enc", "UTF-8", str(pdf), "-"])
        if res.returncode != 0:
            return [], "erro_pdftotext"
        pages = split_pages(res.stdout.decode("utf-8", "replace"))
        out, ocr_done, status = [], 0, "ok"
        for i, t in enumerate(pages, 1):
            if t.lstrip().startswith("%PDF-"):  # the page shows the raw bytes of another PDF: nothing to read
                out.append((i, PDF_AS_TEXT, ""))
                status = "ok_parcial"
                continue
            if needs_ocr(t):
                if ocr_done >= OCR_MAX_PAGES:
                    out.append((i, "nao_lida_limite_ocr", ""))
                    status = "ok_parcial"
                    continue
                ocr_done += 1
                text = ocr_page(pdf, i, Path(d))
                method = "ocr"
                if text is not None and len(text.strip()) < OCR_MIN_CHARS:
                    retry = ocr_page(pdf, i, Path(d), binarize=True)
                    if retry and len(retry.strip()) > len(text.strip()):
                        text, method = retry, OCR_BINARIZED
                if text is None:  # keep the rest of the document; the page is recorded as not read
                    out.append((i, OCR_TIMED_OUT, ""))
                    status = "ok_parcial"
                else:
                    out.append((i, method, text))
            else:
                out.append((i, "texto", t))
        return out, status


def read_document(data: bytes) -> tuple[str, list, str]:
    """(type, pages, status). Pages are dicts {n, metodo, texto, arquivo_interno?}."""
    kind = sniff(data)
    if kind == "pdf":
        pages, status = pdf_pages(data)
        return kind, [{"n": n, "metodo": m, "texto": t} for n, m, t in pages], status
    if kind == "docx":
        return kind, [{"n": 1, "metodo": "docx", "texto": docx_text(data)}], "ok"
    if kind == "xlsx":
        pages = xlsx_pages(data)
        return kind, pages, ("ok" if any(p["texto"] for p in pages) else "sem_texto")
    if kind == "zip":
        pages, statuses = [], []
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for name in z.namelist():
                if name.endswith("/"):
                    continue
                inner = z.read(name)
                if len(inner) > MAX_BYTES:
                    statuses.append("interno_grande")
                    continue
                k, ps, st = read_document(inner)
                statuses.append(st)
                for p in ps:
                    pages.append({**p, "arquivo_interno": name, "tipo_interno": k})
        return kind, pages, ("ok" if statuses and all(s == "ok" for s in statuses) else "ok_parcial" if pages else "sem_texto")
    if kind in ("html", "texto"):
        text = data.decode("utf-8", "replace")
        if kind == "html":
            text = re.sub(r"<[^>]+>", " ", text)
        return kind, [{"n": 1, "metodo": kind, "texto": text}], "ok"
    return kind, [], "tipo_nao_suportado"


def download(url: str, timeout=120) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": collect.USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("arquivo maior que o limite")
    return data


def process(doc: dict, fetch=download, keep_dir=None) -> dict:
    out = dict(doc)
    for attempt in range(3):
        try:
            data = fetch(doc["url"])
            break
        except Exception as exc:
            if attempt == 2 or "limite" in str(exc):
                out.update(status="erro_download", erro=str(exc)[:200], paginas=[])
                return out
            time.sleep(3 * (attempt + 1))
    out["sha256"] = hashlib.sha256(data).hexdigest()
    out["bytes"] = len(data)
    if keep_dir:  # diagnostic runs keep the raw file (inside the sealed output folder only)
        Path(keep_dir).mkdir(parents=True, exist_ok=True)
        (Path(keep_dir) / out["sha256"]).write_bytes(data)
    try:
        kind, pages, status = read_document(data)
    except Exception as exc:
        kind, pages, status = sniff(data), [], f"erro_leitura: {str(exc)[:120]}"
    out.update(tipo_arquivo=kind, status=status, paginas=pages)
    return out


def summarize(docs: list, contracts: dict) -> dict:
    pages = [p for d in docs for p in d.get("paginas", [])]
    by = lambda key: {k: sum(1 for d in docs if d.get(key) == k) for k in sorted({d.get(key) for d in docs}, key=str)}
    return {
        "contratos": len(contracts), "documentos": len(docs),
        "documentos_por_origem": by("origem"), "documentos_por_status": by("status"),
        "documentos_por_tipo": by("tipo_arquivo"),
        "paginas": len(pages), "paginas_por_metodo": {m: sum(1 for p in pages if p["metodo"] == m)
                                                      for m in sorted({p["metodo"] for p in pages})},
        "contratos_sem_documento": sum(1 for c in contracts.values() if not c["documentos"]),
        "contratos_com_erro_de_listagem": sum(1 for c in contracts.values() if c["erros"]),
    }


def main(argv=None, api=None, fetch=download) -> int:
    p = argparse.ArgumentParser(description="Baixa e lê os documentos PNCP de uma lista de contratos.")
    p.add_argument("--ids", type=Path, required=True, help="JSON com a lista 'ids' (ex.: validacao/amostra_forte.json)")
    p.add_argument("--dados", type=Path, default=collect.DATA_DIR / "contratos.json")
    p.add_argument("--saida", type=Path, required=True, help="pasta fora do repositório")
    p.add_argument("--resumo", type=Path, help="cópia pública do resumo (só contagens)")
    p.add_argument("--tempo-max", type=float, default=300, help="minutos")
    p.add_argument("--paralelo", type=int, default=4)
    p.add_argument("--guardar-brutos", action="store_true", help="guarda os arquivos baixados em <saida>/brutos")
    a = p.parse_args(argv)
    if a.saida.resolve().is_relative_to(collect.DATA_DIR.resolve().parent):
        log("A pasta de saída não pode ficar dentro do repositório.")
        return 4
    deadline = time.monotonic() + a.tempo_max * 60
    listing = json.loads(a.ids.read_text(encoding="utf-8"))
    contracts, queue = {}, []
    if "documentos" in listing:  # explicit public documents (e.g. official contract lists), no PNCP lookup
        ids = []
        for d in listing["documentos"]:
            if not str(d.get("url", "")).startswith("https://"):
                log(f"URL recusada (só https): {d.get('url')}")
                return 2
            queue.append({"id": d["id"], "origem": d.get("origem", "relacao"), "titulo": d.get("titulo", ""),
                          "tipo_pncp": d.get("tipo", ""), "url": d["url"]})
            contracts.setdefault(d["id"], {"documentos": [], "erros": []})["documentos"].append(d["url"])
    else:
        ids = listing["ids"]
    records = {r["id"]: r for r in json.loads(a.dados.read_text(encoding="utf-8"))["registros"]} if ids else {}
    api = api or (collect.Api(deadline=deadline) if ids else None)
    for cid in ids:
        rec = records.get(cid)
        if not rec:
            contracts[cid] = {"documentos": [], "erros": ["contrato fora da base"]}
            continue
        docs, errors = list_documents(api, rec)
        contracts[cid] = {"documentos": [d["url"] for d in docs], "erros": errors}
        queue += docs
    log(f"{len(queue)} documentos listados para {len(contracts)} entradas")
    a.saida.mkdir(parents=True, exist_ok=True)
    done = []
    with (a.saida / "documentos.jsonl").open("w", encoding="utf-8") as out, \
            cf.ThreadPoolExecutor(max_workers=a.paralelo) as pool:
        pending = {}
        it = iter(queue)
        for doc in it:
            if time.monotonic() >= deadline:
                done.append({**doc, "status": "nao_processado_tempo", "paginas": []})
                continue
            pending[pool.submit(process, doc, fetch, (a.saida / "brutos") if a.guardar_brutos else None)] = doc
            if len(pending) >= a.paralelo * 2:
                finished, _ = cf.wait(pending, return_when=cf.FIRST_COMPLETED)
                for f in finished:
                    pending.pop(f)
                    r = f.result()
                    done.append(r)
                    out.write(json.dumps(r, ensure_ascii=False) + "\n")
        for f in cf.as_completed(pending):
            r = f.result()
            done.append(r)
            out.write(json.dumps(r, ensure_ascii=False) + "\n")
        for r in done:
            if r["status"] == "nao_processado_tempo":
                out.write(json.dumps(r, ensure_ascii=False) + "\n")
    (a.saida / "contratos.json").write_text(json.dumps(contracts, ensure_ascii=False, indent=1), encoding="utf-8")
    summary = summarize(done, contracts)
    (a.saida / "resumo.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    if a.resumo:
        a.resumo.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    log(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
