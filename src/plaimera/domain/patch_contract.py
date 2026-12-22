"""Pure structural contracts for generated patches; no firmware solution content."""
import json
import re
from pathlib import PurePosixPath

PATCH_CONTRACT_VERSION = 5
INTEGRATION_FIELDS = ('file', 'anchor', 'text')


def marker_spans(source: str, step_id: str) -> dict[str, str]:
    """Explicit replacements offered for this step on the accepted C source.

    Include only immediately adjacent standalone unused-argument casts and
    simple return stubs. Display the entire span before the model chooses it.
    No fuzzy matching, scanning through braces, or access to reference code.
    """
    key = re.escape(step_id.partition(":")[2])
    if not key:
        return {}
    marker = re.compile(r"[ \t]*/\* MIGRATE\[" + key + r"\]: [^*]+\*/[ \t]*")
    stub = re.compile(r"[ \t]*(?:\(void\)[a-zA-Z_]\w*|return (?:-?\d+|[A-Za-z_]\w*));[ \t]*")
    lines = source.split("\n")
    spans = {}
    for i, line in enumerate(lines):
        if not marker.fullmatch(line) or source.count(line.strip()) != 1:
            continue
        end = i + 1
        while end < len(lines) and stub.fullmatch(lines[end]):
            end += 1
            if lines[end - 1].lstrip().startswith("return "):
                break
        spans[f"@M{i + 1}"] = "\n".join(lines[i:end])
    return spans


def integration_document_errors(text, catalog=None):
    try:
        data = json.loads(text)
    except (TypeError, json.JSONDecodeError) as exc:
        return ['invalid integration JSON: ' + str(exc)]
    if not isinstance(data, dict) or not isinstance(data.get('edits'), list):
        return ['integration document must contain an edits array']
    errors = []
    seen = set()
    for number, entry in enumerate(data['edits'], 1):
        prefix = f'integration entry {number}: '
        if not isinstance(entry, dict):
            errors.append(prefix + 'expected an object with file, anchor and text')
            continue
        missing = [key for key in INTEGRATION_FIELDS if key not in entry]
        if missing:
            errors.append(prefix + 'missing required field(s): ' + ', '.join(missing))
        unexpected = set(entry) - set(INTEGRATION_FIELDS)
        if unexpected:
            errors.append(prefix + 'unexpected field(s): ' + ', '.join(sorted(unexpected)))
        if missing:
            continue
        if any(not isinstance(entry[key], str) or not entry[key].strip() for key in INTEGRATION_FIELDS):
            errors.append(prefix + 'file, anchor and text must be nonempty strings')
            continue
        signature = tuple(entry[key] for key in INTEGRATION_FIELDS)
        if signature in seen:
            errors.append(prefix + 'duplicate SDK insertion. Keep only one copy of this edit')
        seen.add(signature)
        path = PurePosixPath(entry['file'])
        if path.is_absolute() or '..' in path.parts or '\\' in entry['file'] or ':' in entry['file']:
            errors.append(prefix + 'file must be a relative path inside the copied SDK project')
        if catalog:
            if entry['file'] not in catalog:
                errors.append(prefix + 'file is not an SDK integration target. Use an outer replace edit for application C files; '
                              'allowed SDK files: ' + ', '.join(catalog))
            elif entry['anchor'] not in catalog[entry['file']]:
                errors.append(prefix + 'anchor is not in the pinned SDK catalog for ' + entry['file']
                              + '; select an exact file/anchor pair from the supplied catalog')
    return errors


def step_catalog(step, catalog):
    """Project the verified SDK catalog onto an optional SPL edit destination."""
    target = getattr(step, "integration_target", None)
    if target is None:
        return catalog
    file, anchor = target
    return {file: [anchor]}


def patch_schema(permitted_files, citation_ids, integration_file=None, catalog=None):
    """Constrain operation fields and integration-entry shape before decoding."""
    permitted = list(permitted_files)
    replaceable = [p for p in permitted if p != integration_file]
    operations = [{
        'type': 'object',
        'properties': {'file': {'type': 'string', 'enum': replaceable},
                       'op': {'type': 'string', 'enum': ['replace']},
                       'old': {'type': 'string', 'minLength': 1}, 'new': {'type': 'string'}},
        'required': ['file', 'op', 'old', 'new'], 'additionalProperties': False}] if replaceable else []
    ordinary_json = [p for p in permitted if p.endswith('.json') and p != integration_file]
    if ordinary_json:
        operations.append({
            'type': 'object',
            'properties': {'file': {'type': 'string', 'enum': ordinary_json},
                           'op': {'type': 'string', 'enum': ['json_append']},
                           'key': {'type': 'string'}, 'value': {'type': 'object'}},
            'required': ['file', 'op', 'key', 'value'], 'additionalProperties': False})
    if integration_file in permitted:
        pairs = list(catalog.items()) if catalog else [(None, None)]
        for sdk_file, anchors in pairs:
            fields = {key: {'type': 'string', 'minLength': 1} for key in INTEGRATION_FIELDS}
            if sdk_file is not None:
                fields['file'] = {'type': 'string', 'enum': [sdk_file]}
                fields['anchor'] = {'type': 'string', 'enum': list(anchors)}
            operations.append({
                'type': 'object',
                'properties': {'file': {'type': 'string', 'enum': [integration_file]},
                               'op': {'type': 'string', 'enum': ['json_append']},
                               'key': {'type': 'string', 'enum': ['edits']},
                               'value': {'type': 'object', 'properties': fields,
                                         'required': list(INTEGRATION_FIELDS), 'additionalProperties': False}},
                'required': ['file', 'op', 'key', 'value'], 'additionalProperties': False})
    return {'type': 'object',
            'properties': {'edits': {'type': 'array', 'items': {'anyOf': operations}},
                           'rationale': {'type': 'string'},
                           'citations': {'type': 'array', 'minItems': 1,
                                         'items': {'type': 'string', 'enum': list(dict.fromkeys(citation_ids))}}},
            'required': ['edits', 'rationale', 'citations'], 'additionalProperties': False}
