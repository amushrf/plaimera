"""Discover the common SDK edit surface without reading reference migration edits."""
import json
import pathlib
import re


def integration_catalog(firmware, vendor, descriptor):
    settings = json.loads((pathlib.Path(firmware) / descriptor).read_text())
    project = (pathlib.Path(vendor) / settings['repo'] / settings['root']).resolve()
    catalog = {}
    for rel in settings['files']:
        path = (project / rel).resolve()
        if not path.is_relative_to(project):
            raise ValueError('integration template path escapes the pinned SDK project: ' + rel)
        text = path.read_text()
        markers = re.findall(r'/\*[ \t]*USER CODE BEGIN[^\r\n]*?\*/', text)
        unique = list(dict.fromkeys(marker for marker in markers if text.count(marker) == 1))
        if unique:
            catalog[rel] = unique
    if not catalog:
        raise ValueError('no unique USER CODE BEGIN anchors found in configured SDK templates')
    return catalog
