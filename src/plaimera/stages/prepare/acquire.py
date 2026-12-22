"""Acquire and pin the external inputs of one case.

A case names its inputs in artifacts.yaml. Each input has an origin:

    manufacturer  vendor site or vendor repository
    internet      any other public source
    attached      supplied by the engineer with `plaimera attach`

`acquire` puts them in cases/<group>/<case>/artifacts/ at migration time and records
the retrieval (address, digest or commit, time) in artifacts.lock.json. A Git
input is pinned by its commit. A file is pinned by the digest in artifacts.yaml
or, when that is absent, by the digest of its first retrieval. A later file
with another digest is refused, never silently accepted. A file that somebody
copied into the folder has no known source, so `acquire` does not adopt it: it
reports the file as unpinned until `plaimera attach` records it as attached.

PDF inputs also get a text copy with page markers next to them, so a person or
a later indexing step can cite a page.
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import time
import urllib.request
from typing import Any

import yaml

from ...domain.models import Blocked, require, sha256_file

ORIGINS = ("manufacturer", "internet", "attached")
FOLDER = "artifacts"
LOCK = "artifacts.lock.json"


def declared(case_dir: pathlib.Path, spec: dict) -> dict:
    """The artifact declaration of a case, checked for shape."""
    name = spec.get("artifacts")
    if not name:
        return {"git": [], "files": []}
    data = yaml.safe_load((case_dir / name).read_text()) or {}
    out = {"git": list(data.get("git") or []), "files": list(data.get("files") or [])}
    seen = set()
    for kind, rows in out.items():
        for row in rows:
            require(row.get("name") and pathlib.PurePosixPath(row["name"]).name == row["name"],
                    f"artifact needs a plain file or folder name: {row}")
            require(row["name"] not in seen, f"artifact {row['name']} is declared twice")
            seen.add(row["name"])
            require(row.get("origin") in ORIGINS, f"artifact {row['name']}: origin must be one of {ORIGINS}")
            if kind == "git":
                require(len(str(row.get("commit", ""))) == 40, f"artifact {row['name']} needs a full commit")
            require(row.get("url") or row["origin"] == "attached", f"artifact {row['name']} needs a url")
            require(str(row.get("url", "https://")).startswith("https://"),
                    f"artifact {row['name']}: only https addresses are fetched")
    return out


def read_lock(case_dir: pathlib.Path) -> dict:
    path = case_dir / LOCK
    return json.loads(path.read_text()) if path.is_file() else {}


def _record(case_dir: pathlib.Path, name: str, entry: dict) -> None:
    lock = read_lock(case_dir)
    old = {k: v for k, v in lock.get(name, {}).items() if k != "retrieved_at"}
    if old == entry:
        return
    lock[name] = {**entry, "retrieved_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    (case_dir / LOCK).write_text(json.dumps(dict(sorted(lock.items())), indent=1) + "\n")


def pinned_digest(case_dir: pathlib.Path, row: dict) -> str | None:
    return row.get("sha256") or read_lock(case_dir).get(row["name"], {}).get("sha256")


def artifact_identity(case_dir: pathlib.Path, spec: dict) -> str:
    """Name for the case and its declared pins, used to keep derived trees apart."""
    case_dir = pathlib.Path(case_dir).resolve()
    items = declared(case_dir, spec)
    pins = [str(case_dir)] + [[r["name"], r["commit"]] for r in items["git"]] + \
           [[r["name"], pinned_digest(case_dir, r)] for r in items["files"]]
    return f"{case_dir.name}-{hashlib.sha256(json.dumps(pins).encode()).hexdigest()[:12]}"


def _git(repo: pathlib.Path, *args: str) -> str:
    p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=1800)
    require(p.returncode == 0, f"git {args[0]} failed for {repo.name}: {p.stderr.strip()[-300:]}")
    return p.stdout.strip()


def _fetch_git(folder: pathlib.Path, row: dict) -> str:
    repo = folder / row["name"]
    if (repo / ".git").is_dir():
        head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True)
        if head.stdout.strip() == row["commit"]:
            return "present"
        raise Blocked(f"{repo} is at {head.stdout.strip() or 'no commit'}, the case pins {row['commit']}; "
                      "move that folder away and fetch again")
    partial = folder / (row["name"] + ".partial")
    if partial.exists():
        shutil.rmtree(partial)
    partial.mkdir(parents=True)
    _git(partial, "init", "-q")
    _git(partial, "remote", "add", "origin", row["url"])
    _git(partial, "config", "remote.origin.promisor", "true")
    _git(partial, "config", "remote.origin.partialclonefilter", "blob:none")
    _git(partial, "fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", row["commit"])
    if row.get("sparse"):
        _git(partial, "sparse-checkout", "set", "--no-cone", *row["sparse"])
    _git(partial, "-c", "advice.detachedHead=false", "checkout", "-q", "FETCH_HEAD")
    require(_git(partial, "rev-parse", "HEAD") == row["commit"], f"{row['name']} is not at its pinned commit")
    partial.rename(repo)
    return "fetched"


def _link(folder: pathlib.Path, row: dict) -> None:
    for rel, target in (row.get("links") or {}).items():
        path, dest = folder / row["name"] / rel, folder / target
        if not dest.exists() or (path.is_symlink() and path.resolve() == dest.resolve()):
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_symlink():
            path.unlink()
        elif path.is_dir():
            path.rmdir()          # an empty submodule folder; anything else is refused
        path.symlink_to(os.path.relpath(dest, path.parent), target_is_directory=True)


def extract_text(path: pathlib.Path) -> str | None:
    """Text copy of a PDF with one marker per page; None when no extractor is installed."""
    if path.suffix.lower() != ".pdf" or shutil.which("pdftotext") is None:
        return None
    p = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True, timeout=300)
    require(p.returncode == 0, f"text extraction failed for {path.name}: {p.stderr.strip()[-200:]}")
    out = path.with_name(path.name + ".txt")
    out.write_text("\n".join(f"[page {n}]\n{page.rstrip()}" for n, page in
                             enumerate(p.stdout.split("\f"), 1) if page.strip()) + "\n")
    return out.name


def _keep_file(case_dir: pathlib.Path, row: dict, incoming: pathlib.Path, url: str | None) -> None:
    digest, pin = sha256_file(incoming), pinned_digest(case_dir, row)
    require(pin in (None, digest), f"{row['name']} has SHA-256 {digest}, the case pins {pin}")
    target = case_dir / FOLDER / row["name"]
    incoming.replace(target)
    _record_file(case_dir, row, url, digest)


def _record_file(case_dir: pathlib.Path, row: dict, url: str | None, digest: str) -> None:
    """Write the lock entry of a file that is in place, with a fresh text copy when it is a PDF."""
    target = case_dir / FOLDER / row["name"]
    text = extract_text(target)
    entry = {"origin": row["origin"], "url": url, "sha256": digest, "bytes": target.stat().st_size, "text": text}
    if text:
        entry["text_sha256"] = sha256_file(target.with_name(text))
    _record(case_dir, row["name"], entry)


def _text_problem(case_dir: pathlib.Path, row: dict) -> str | None:
    """Why the text copy of a PDF cannot be cited, or None."""
    if not row["name"].lower().endswith(".pdf"):
        return None
    entry = read_lock(case_dir).get(row["name"], {})
    text = entry.get("text")
    if not text or not (case_dir / FOLDER / text).is_file():
        return f"{row['name']} has no extracted text; install pdftotext and run python -m plaimera fetch"
    if entry.get("text_sha256") != sha256_file(case_dir / FOLDER / text):
        return f"the text copy of {row['name']} changed after extraction; run python -m plaimera fetch"
    return None


def acquire(case_dir: pathlib.Path, spec: dict, only: str | None = None) -> list:
    """Bring every declared input into the case folder. Returns (name, state, detail) rows."""
    case_dir = pathlib.Path(case_dir).resolve()
    folder = case_dir / FOLDER
    folder.mkdir(exist_ok=True)
    items, rows = declared(case_dir, spec), []
    names = {r["name"] for r in items["git"] + items["files"]}
    require(only is None or only in names, f"no artifact named {only}")
    for row in items["git"]:
        if only in (None, row["name"]):
            state = _fetch_git(folder, row)
            _record(case_dir, row["name"], {"origin": row["origin"], "url": row["url"], "commit": row["commit"]})
            rows.append((row["name"], state, row["commit"]))
    for row in items["git"]:
        if (folder / row["name"]).is_dir():
            _link(folder, row)
    for row in items["files"]:
        if only not in (None, row["name"]):
            continue
        target, required = folder / row["name"], row.get("required", True)
        if target.is_file():
            digest, pin = sha256_file(target), pinned_digest(case_dir, row)
            if pin is None:
                rows.append((row["name"], "UNPINNED", f"its source is unknown; run plaimera attach --file {target} "
                                                      "to pin it, or remove it and fetch again"))
                continue
            require(pin == digest, f"{row['name']} has SHA-256 {digest}, the case pins {pin}")
            known = read_lock(case_dir).get(row["name"])
            if known is None or _text_problem(case_dir, row):
                # The bytes match the pin, so only the record or the text copy is missing.
                _record_file(case_dir, {**row, "origin": (known or row)["origin"]}, (known or row).get("url"), digest)
            rows.append((row["name"], "present", digest))
            continue
        problem = "supply it with `plaimera attach`"
        if row.get("url"):
            partial = folder / (row["name"] + ".partial")
            try:
                request = urllib.request.Request(row["url"], headers={"User-Agent": "plaimera-fetch"})
                with urllib.request.urlopen(request, timeout=120) as r, partial.open("wb") as out:
                    shutil.copyfileobj(r, out)
                if row["name"].lower().endswith(".pdf"):
                    require(partial.read_bytes()[:5] == b"%PDF-", f"{row['url']} did not return a PDF")
                _keep_file(case_dir, row, partial, row["url"])
                rows.append((row["name"], "fetched", sha256_file(target)))
                continue
            except OSError as exc:
                problem = f"download failed ({exc}); supply a copy with `plaimera attach`"
            finally:
                partial.unlink(missing_ok=True)
        rows.append((row["name"], "MISSING" if required else "optional, missing", problem))
    return rows


def attach(case_dir: pathlib.Path, spec: dict, source: pathlib.Path, name: str | None = None) -> dict:
    """Copy a file supplied by the engineer into the case and pin its digest."""
    case_dir, source = pathlib.Path(case_dir).resolve(), pathlib.Path(source)
    require(source.is_file(), f"no file at {source}")
    name = name or source.name
    items = declared(case_dir, spec)
    row = next((r for r in items["files"] if r["name"] == name), None)
    require(row is not None, f"declare {name} under files: in {spec.get('artifacts')} first, so the case "
                             "lists every input it uses")
    folder = case_dir / FOLDER
    folder.mkdir(exist_ok=True)
    partial = folder / (name + ".partial")
    shutil.copyfile(source, partial)
    try:
        _keep_file(case_dir, {**row, "origin": "attached"}, partial, row.get("url"))
    finally:
        partial.unlink(missing_ok=True)
    return read_lock(case_dir)[name]


def pin_files(case_dir: pathlib.Path, spec: dict) -> tuple:
    """Manifest entries and problems for the declared files (Git inputs are checked by A4)."""
    entries, problems = [], []
    for row in declared(case_dir, spec)["files"]:
        path, pin = case_dir / FOLDER / row["name"], pinned_digest(case_dir, row)
        if not path.is_file():
            if row.get("required", True):
                problems.append(f"artifact {row['name']} missing (python -m plaimera fetch, or attach)")
            continue
        digest = sha256_file(path)
        if pin is None:
            problems.append(f"artifact {row['name']} has no recorded digest; pin it with python -m plaimera attach")
        elif digest != pin:
            problems.append(f"artifact {row['name']} has SHA-256 {digest}, the case pins {pin}")
        entries.append({"id": f"artifact:{row['name']}", "kind": "artifact", "origin": row["origin"],
                        "url": row.get("url"), "sha256": digest})
    return entries, problems


def indexed_documents(case_dir: pathlib.Path, spec: dict) -> tuple:
    """Documents whose passages join the evidence graph, with the digest of the text used."""
    entries, problems = [], []
    items = declared(case_dir, spec)
    wanted = [(f"{row['name']}/{rel}", rel, True) for row in items["git"] for rel in row.get("index", ())]
    for row in items["files"]:
        if row.get("index") and (case_dir / FOLDER / row["name"]).is_file():
            problem = _text_problem(case_dir, row)
            if problem:
                problems.append(problem)
                continue
            wanted.append((read_lock(case_dir).get(row["name"], {}).get("text") or row["name"], row["name"], False))
    for path, label, _ in wanted:
        file = case_dir / FOLDER / path
        if file.is_file():
            entries.append({"id": f"document:{path}", "kind": "indexed_document", "path": path, "label": label,
                            "sha256": sha256_file(file)})
        else:
            problems.append(f"document to index missing: {path}")
    return entries, problems


def case_files(case_dir: pathlib.Path) -> list:
    """Files of a case that belong to the repository, without its fetched artifacts or build output."""
    out: list[Any] = []
    for folder, dirs, files in os.walk(case_dir):
        here = pathlib.Path(folder)
        dirs[:] = sorted(d for d in dirs if d not in ("__pycache__", "build")
                         and not (here == pathlib.Path(case_dir) and d == FOLDER))
        out += [here / f for f in files]
    return sorted(out)
