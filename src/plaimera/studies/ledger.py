"""Durable trial journal, locked per evaluation and bound to its exact inputs."""
from contextlib import contextmanager
import fcntl
import hashlib
import importlib.metadata
import json
import os
import pathlib
import platform
import subprocess
import uuid

from ..domain.models import Blocked, require


def file_digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree_digest(paths):
    rows = []
    for label, root in paths:
        candidates = root.rglob('*') if root.is_dir() else [root]
        for path in sorted(candidates):
            # Judge the path inside the tree: the checkout itself may lie below a folder named build.
            inside = path.relative_to(root).parts if root.is_dir() else (path.name,)
            if (not path.is_file() or any(p in ('.git', '__pycache__', 'build') for p in inside)
                    or inside[0] == 'artifacts'):       # fetched inputs, covered by artifact_digests
                continue
            name = '/'.join(inside)
            rows.append((label + '/' + name, file_digest(path)))
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


def artifact_digests(case_dir, spec):
    """Digests of the fetched files and of every document text that retrieval can cite."""
    from ..stages.prepare.acquire import indexed_documents, pin_files
    return {e['id']: e['sha256'] for find in (pin_files, indexed_documents) for e in find(case_dir, spec)[0]}


def study_header(case_dir, proto, protocol, methods, settings, seeds, model_config, trials):
    root = pathlib.Path(__file__).resolve().parents[3]
    implementation = [(p, root / p) for p in ('src/plaimera', 'scripts',
                                               'requirements.lock', 'requirements.txt', 'Makefile', 'pyproject.toml')]
    case_inputs = [('case', case_dir)]
    vendor_commits, artifacts = {}, {}
    if (case_dir / 'case.yaml').is_file() or (case_dir / 'case.json').is_file():
        from ..stages.prepare.a04_case import CasePreparer
        spec = CasePreparer.load_spec(case_dir)
        case_root = (case_dir / spec['root']).resolve()
        artifacts = artifact_digests(pathlib.Path(case_dir), spec)
        case_inputs += [('document:' + d['path'], case_root / d['path']) for d in spec.get('documents', [])]
        case_inputs.append(('firmware', case_root / spec['firmware']))
        case_inputs += [('embedding:' + rel, case_root / rel)
                        for rel in spec.get('embedding', {}).get('assets', {})]
        for repo in spec.get('vendor_repos', []):
            try:
                result = subprocess.run(['git', '-C', str(case_root / spec['vendor'] / repo['name']),
                                         'rev-parse', 'HEAD'], capture_output=True, text=True, timeout=10)
                vendor_commits[repo['name']] = result.stdout.strip() if result.returncode == 0 else None
            except (OSError, subprocess.TimeoutExpired):
                vendor_commits[repo['name']] = None
    versions = {}
    for package in ('tokenizers', 'onnxruntime', 'numpy', 'PyYAML'):
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = None
    for command in ('arm-none-eabi-gcc', 'cc', 'make'):
        try:
            result = subprocess.run([command, '--version'], capture_output=True, text=True, timeout=10)
            versions[command] = result.stdout if result.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired):
            versions[command] = None
    try:
        result = subprocess.run(['nvidia-smi', '--query-gpu=name,uuid,memory.total,driver_version',
                                 '--format=csv,noheader'], capture_output=True, text=True, timeout=10)
        versions['gpu'] = result.stdout if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        versions['gpu'] = None
    return {'schema_version': 3, 'protocol': protocol, 'vendor_commits': vendor_commits,
            'artifact_sha256': artifacts,
            'protocol_sha256': hashlib.sha256(json.dumps(proto, sort_keys=True).encode()).hexdigest(),
            'case_path': str(case_dir.resolve()), 'case_sha256': tree_digest(case_inputs),
            'implementation_sha256': tree_digest(implementation),
            'methods': list(methods), 'method_settings': {m: settings[m] for m in methods},
            'seeds': list(seeds), 'trial_order': [list(t) for t in trials],
            'environment': {'python': platform.python_version(), **versions},
            'model_config_sha256': file_digest(pathlib.Path(model_config)) if model_config else None}


@contextmanager
def evaluation_lock(workdir):
    workdir = pathlib.Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    with (workdir / '.evaluation.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise Blocked('another evaluation is using ' + str(workdir)) from exc
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def append_row(path, row):
    with path.open('a') as stream:
        stream.write(json.dumps(row, default=str) + '\n')
        stream.flush()
        os.fsync(stream.fileno())


def read_ledger(path, recover=False):
    raw = path.read_bytes()
    if raw and not raw.endswith(b'\n'):
        require(recover, 'incomplete trial journal: ' + str(path))
        end = raw.rfind(b'\n') + 1
        require(end > 0, 'incomplete journal header: use a new --workdir')
        # Keep the uncommitted tail for inspection; only newline-terminated rows count.
        backup = path.with_name(path.name + '.incomplete-' + uuid.uuid4().hex[:8])
        backup.write_bytes(raw[end:])
        with path.open('r+b') as stream:
            stream.truncate(end)
            stream.flush()
            os.fsync(stream.fileno())
        raw = raw[:end]
    try:
        lines = [json.loads(line) for line in raw.splitlines() if line.strip()]
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise Blocked('invalid trial journal: ' + str(path)) from exc
    require(lines and isinstance(lines[0], dict) and 'header' in lines[0], 'missing trial journal header')
    return lines[0]['header'], lines[1:]


def atomic_json(path, value):
    temporary = path.with_name(path.name + '.tmp-' + uuid.uuid4().hex[:8])
    with temporary.open('w') as stream:
        stream.write(json.dumps(value, indent=1, default=str) + '\n')
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)
