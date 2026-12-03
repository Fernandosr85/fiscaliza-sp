"""Evidence archive for the validation of the PNCP x SOF match.

A verified attribution is only auditable while its evidence can be seen again. Links change: PNCP files
are replaced, SEI access links expire, the Secretarias re-upload their contract lists. This tool keeps a
copy of every evidence file as it was when a person checked it, and lets anyone check later whether the
link still serves the same bytes.

Subcommands
  urls      (private, local)  signed review sheet -> public list of evidence URLs, no contract ids or codes
  baixar    (workflow)        downloads each URL; raw files named by SHA-256 + manifest.jsonl, both sealed;
                              the public list of URL -> SHA-256 hashes and a summary with counts are committed
  conferir  (workflow)        downloads each URL again and compares with the archived hash:
                              'igual', 'mudou' or 'indisponivel' (counts public, details sealed)
  vincular  (private, local)  signed sheet + manifest -> which archived file supports which row and code

The files carry personal data (names, signatures, CPF of representatives), so they are only ever stored
encrypted. The URL -> hash list holds no document content and no verdict: it lets anyone holding a copy of a
document prove it is the one that was checked.
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect  # noqa: E402
import documentos_extrair as dx  # noqa: E402

DYNAMIC = ("/web/", "/w/")  # web pages: their HTML changes with menus and banners, so a new hash is expected


def strip_page(url: str) -> str:
    return (url or "").split("#", 1)[0].strip()


def evidence_urls(sheet: Path) -> list:
    """Unique https evidence URLs of the signed rows of a review sheet, in sheet order."""
    with sheet.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f, delimiter=";"))
    out = []
    for r in rows:
        revisor = (r.get("revisor") or "").strip()
        if not revisor or "pendente" in revisor.lower():
            continue
        u = strip_page(r.get("evidencia_url"))
        if u.startswith("https://") and u not in out:
            out.append(u)
    return out


def fetch_with_retry(url: str, fetch=dx.download, attempts=3, sleep=time.sleep):
    for i in range(attempts):
        try:
            return fetch(url), None
        except Exception as exc:  # recorded, never fatal
            if i == attempts - 1 or "limite" in str(exc):
                return None, str(exc)[:200]
            sleep(3 * (i + 1))


def archive(urls: list, out: Path, fetch=dx.download, now=None, sleep=time.sleep) -> dict:
    """Downloads every URL into out/arquivos/<sha256>; returns {url: manifest entry}."""
    when = (now or dt.datetime.now(dt.timezone.utc)).isoformat(timespec="seconds")
    files = out / "arquivos"
    files.mkdir(parents=True, exist_ok=True)
    manifest = {}
    for url in urls:
        data, err = fetch_with_retry(url, fetch, sleep=sleep)
        if data is None:
            manifest[url] = {"url": url, "status": "indisponivel", "erro": err, "obtido_em": when}
            continue
        sha = hashlib.sha256(data).hexdigest()
        (files / sha).write_bytes(data)
        manifest[url] = {"url": url, "status": "arquivado", "sha256": sha, "bytes": len(data),
                         "tipo": dx.sniff(data), "obtido_em": when}
    with (out / "manifesto.jsonl").open("w", encoding="utf-8") as f:
        for e in manifest.values():
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    return manifest


def failure_kind(err: str) -> str:
    """'removido' (404/410), 'bloqueado' (the site refused the automated check: 401/403/429) or 'indisponivel'.
    A block says nothing about the document: the Prefeitura's site refuses some cloud addresses."""
    if re.search(r"HTTP Error (404|410)\b", err or ""):
        return "removido"
    if re.search(r"HTTP Error (401|403|429)\b", err or ""):
        return "bloqueado"
    return "indisponivel"


def check(hashes: dict, fetch=dx.download, sleep=time.sleep) -> list:
    """Downloads every archived URL again: [{url, situacao, sha256_atual?}]."""
    out = []
    for url, sha in hashes.items():
        data, err = fetch_with_retry(url, fetch, sleep=sleep)
        if data is None:
            out.append({"url": url, "situacao": failure_kind(err), "erro": err})
            continue
        now = hashlib.sha256(data).hexdigest()
        if now == sha:
            out.append({"url": url, "situacao": "igual"})
        else:
            dynamic = any(p in url for p in DYNAMIC)
            out.append({"url": url, "situacao": "pagina_alterada" if dynamic else "mudou", "sha256_atual": now})
    return out


def link_rows(sheet: Path, manifest: dict) -> list:
    """Private map: each signed row with its decision and the archived file that supports it."""
    with sheet.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f, delimiter=";"))
    out = []
    for r in rows:
        revisor = (r.get("revisor") or "").strip()
        if not revisor or "pendente" in revisor.lower():
            continue
        u = strip_page(r.get("evidencia_url"))
        e = manifest.get(u) or {}
        page = (r.get("evidencia_url") or "").partition("#page=")[2]
        out.append({"id": r["id"], "codigo_sof_correto": r.get("codigo_sof_correto"), "evidencia_url": u,
                    "pagina": int(page) if page.isdigit() else None, "sha256": e.get("sha256"),
                    "situacao_arquivo": e.get("status", "sem_url" if not u else "fora_do_arquivo"),
                    "revisor": revisor, "data_revisao": r.get("data_revisao")})
    return out


def summary(items: list, key: str) -> dict:
    return dict(Counter(i[key] for i in items))


def main(argv=None, fetch=dx.download) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    a1 = sub.add_parser("urls")
    a1.add_argument("--planilha", type=Path, required=True)
    a1.add_argument("--saida", type=Path, required=True)
    a1.add_argument("--descricao", default="")
    a2 = sub.add_parser("baixar")
    a2.add_argument("--lista", type=Path, required=True)
    a2.add_argument("--saida", type=Path, required=True, help="pasta fora do repositório (será lacrada)")
    a2.add_argument("--hashes", type=Path, required=True, help="lista pública URL -> SHA-256")
    a2.add_argument("--resumo", type=Path, required=True)
    a3 = sub.add_parser("conferir")
    a3.add_argument("--hashes", type=Path, required=True)
    a3.add_argument("--saida", type=Path, required=True, help="pasta fora do repositório (será lacrada)")
    a3.add_argument("--resumo", type=Path, required=True)
    a4 = sub.add_parser("vincular")
    a4.add_argument("--planilha", type=Path, required=True)
    a4.add_argument("--manifesto", type=Path, required=True)
    a4.add_argument("--saida", type=Path, required=True)
    a = p.parse_args(argv)
    repo = collect.DATA_DIR.resolve().parent
    if a.cmd in ("baixar", "conferir") and a.saida.resolve().is_relative_to(repo):
        print("A pasta de saída não pode ficar dentro do repositório.", file=sys.stderr)
        return 4
    if a.cmd == "urls":
        urls = evidence_urls(a.planilha)
        a.saida.write_text(json.dumps({"descricao": a.descricao, "urls": urls}, ensure_ascii=False, indent=1) + "\n",
                           encoding="utf-8")
        print(f"{len(urls)} URLs")
    elif a.cmd == "baixar":
        urls = json.loads(a.lista.read_text(encoding="utf-8"))["urls"]
        bad = [u for u in urls if not u.startswith("https://")]
        if bad:
            print(f"URLs recusadas (só https): {bad[:3]}", file=sys.stderr)
            return 2
        manifest = archive(urls, a.saida, fetch)
        hashes = {u: e["sha256"] for u, e in manifest.items() if e.get("sha256")}
        a.hashes.write_text(json.dumps({"lista": str(a.lista), "obtido_em": next(iter(manifest.values()))["obtido_em"]
                                        if manifest else None, "sha256": hashes}, ensure_ascii=False, indent=1) + "\n",
                            encoding="utf-8")
        res = {"urls": len(urls), "por_situacao": summary(list(manifest.values()), "status"),
               "bytes": sum(e.get("bytes", 0) for e in manifest.values()),
               "por_tipo": summary([e for e in manifest.values() if e.get("tipo")], "tipo")}
        a.resumo.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(res, ensure_ascii=False))
    elif a.cmd == "conferir":
        hashes = json.loads(a.hashes.read_text(encoding="utf-8"))["sha256"]
        items = check(hashes, fetch)
        a.saida.mkdir(parents=True, exist_ok=True)
        (a.saida / "conferencia.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
        res = {"conferido_em": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
               "urls": len(items), "por_situacao": summary(items, "situacao")}
        a.resumo.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(res, ensure_ascii=False))
    else:
        manifest = {}
        for line in a.manifesto.read_text(encoding="utf-8").splitlines():
            if line.strip():
                e = json.loads(line)
                manifest[e["url"]] = e
        links = link_rows(a.planilha, manifest)
        a.saida.write_text(json.dumps(links, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps(summary(links, "situacao_arquivo"), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
