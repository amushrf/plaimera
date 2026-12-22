#!/usr/bin/env python3
"""Pin the first PC runtime, warm it, and refuse CPU spill before trial generation."""
import argparse
import hashlib
import json
import pathlib
import time
import urllib.request

from plaimera.domain.models import Blocked, require
from plaimera.studies.ledger import atomic_json


def request(endpoint, route, body=None, timeout=1800):
    req = urllib.request.Request(endpoint.rstrip('/') + route,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.load(response)


def pin_config(out, endpoint, model, context, output, tokenizer_url=None):
    require(context > output > 0, 'context/output budgets are invalid')
    config_path = out / 'model-config.json'
    tags = request(endpoint, '/api/tags')
    matches = [m for m in tags.get('models', []) if m.get('name') == model]
    require(len(matches) == 1, 'requested model is not installed; run ollama pull ' + model)
    digest = matches[0]['digest']
    version = request(endpoint, '/api/version')['version']
    settings = {'OLLAMA_FLASH_ATTENTION': '1', 'OLLAMA_KV_CACHE_TYPE': 'q8_0',
                'OLLAMA_NUM_PARALLEL': '1', 'OLLAMA_CONTEXT_LENGTH': str(context)}
    if config_path.exists():
        config = json.loads(config_path.read_text())
        expected = {'endpoint': endpoint, 'model': model, 'model_digest': digest,
                    'context_tokens': context, 'output_tokens': output, 'runtime_version': version,
                    'runtime_settings': settings, 'wrapper': 'chatml_nothink'}
        require(all(config.get(k) == v for k, v in expected.items()),
                'runtime/settings changed since the first run; keep this evidence and choose a new OUT')
        tok = pathlib.Path(config['tokenizer_path'])
        require(tok.is_file() and hashlib.sha256(tok.read_bytes()).hexdigest() == config['tokenizer_sha256'],
                'pinned tokenizer missing or changed; restore it before resuming')
        return config
    tokenizer_revision = None
    if not tokenizer_url:
        metadata = request('https://huggingface.co', '/api/models/Qwen/Qwen3-8B')
        tokenizer_revision = metadata['sha']
        require(len(tokenizer_revision) == 40, 'missing immutable Qwen3 tokenizer revision')
        tokenizer_url = f'https://huggingface.co/Qwen/Qwen3-8B/resolve/{tokenizer_revision}/tokenizer.json'
    tok = (out / 'tokenizer.json').resolve()
    temporary = tok.with_suffix('.partial')
    urllib.request.urlretrieve(tokenizer_url, temporary)
    from tokenizers import Tokenizer
    Tokenizer.from_file(str(temporary))
    temporary.replace(tok)
    config = {'backend': 'ollama', 'endpoint': endpoint, 'model': model, 'model_digest': digest,
              'tokenizer_path': str(tok), 'tokenizer_sha256': hashlib.sha256(tok.read_bytes()).hexdigest(),
              'tokenizer_url': tokenizer_url, 'tokenizer_revision': tokenizer_revision,
              'context_tokens': context, 'output_tokens': output, 'wrapper': 'chatml_nothink',
              'seed': 1, 'timeout_s': 1800, 'allow_prompt_cache': True, 'runtime_version': version,
              'runtime_settings': settings}
    atomic_json(config_path, config)
    return config


def warmup(config, out):
    endpoint = config['endpoint']
    # The same context allocation as the actual trial is checked now.
    # This warmup is archived separately and never counted as a migration call.
    response = request(endpoint, '/api/generate', {
        'model': config['model'], 'prompt': 'Reply OK.', 'raw': True, 'stream': False,
        'keep_alive': '30m', 'options': {'num_ctx': config['context_tokens'], 'num_predict': 1,
                                      'temperature': 0, 'seed': 1}})
    atomic_json(out / 'warmup.json', response)
    loaded = request(endpoint, '/api/ps')
    atomic_json(out / 'loaded-models.json', loaded)
    matches = [m for m in loaded.get('models', []) if m.get('digest') == config['model_digest']]
    require(len(matches) == 1, 'model not resident after warmup')
    model = matches[0]
    require(model.get('size', 0) > 0 and model.get('size_vram', 0) >= model['size'],
            'model is partly on CPU; free GPU memory or use a smaller CONTEXT in a new OUT')
    require(model.get('context_length', 0) >= config['context_tokens'],
            'loaded model context is smaller than requested (or Ollama cannot report it)')
    details = model.get('details') or {}
    require(details.get('family') == 'qwen3' and details.get('parameter_size', '').startswith('8')
            and details.get('quantization_level') == 'Q4_K_M',
            'pilot expects Qwen3-8B Q4_K_M; choose a matching MODEL')
    from plaimera.adapters.llm import FrozenModel
    adapter = FrozenModel(out / 'model-config.json')
    return {'status': 'READY', 'checked_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
            'model': model, 'runtime_fingerprint': adapter.info['runtime_fingerprint'],
            'note': 'GPU/model readiness only; not a migration result or physical evidence'}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=pathlib.Path, required=True)
    parser.add_argument('--endpoint', required=True)
    parser.add_argument('--model', default='qwen3:8b')
    parser.add_argument('--context', type=int, default=16384)
    parser.add_argument('--output', type=int, default=4096)
    parser.add_argument('--tokenizer-url')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    try:
        config = pin_config(args.out, args.endpoint, args.model, args.context, args.output, args.tokenizer_url)
        result = warmup(config, args.out)
    except (Blocked, OSError, ValueError, KeyError) as exc:
        result = {'status': 'BLOCKED', 'reason': str(exc), 'note': 'no migration trial launched'}
    atomic_json(args.out / 'preflight.json', result)
    print(json.dumps(result, indent=1))
    return 0 if result['status'] == 'READY' else 1


if __name__ == '__main__':
    raise SystemExit(main())
