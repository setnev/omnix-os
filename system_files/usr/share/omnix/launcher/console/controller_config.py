"""Edit emulator input sections without reserializing unrelated settings."""

import json
import os
from pathlib import Path
import re
import tempfile


SECTION = re.compile(r'^(?:\ufeff)?\[([^\]\n]+)\][^\S\n]*(?:[;#][^\n]*)?\r?$', re.MULTILINE)
KEY = re.compile(r'^(\s*)([^#;=\n][^=\n]*?)\s*=.*$')


def sections(content):
    bom = '\ufeff' if content.startswith('\ufeff') else ''
    content = content.removeprefix(bom) if bom else content
    matches = list(SECTION.finditer(content))
    result = {'': bom + (content[:matches[0].start()] if matches else content)}
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(content)
        result[match[1]] = content[match.end():end]
    return result


def section_content(document):
    return document.get('', '') + ''.join(f'[{name}]{body}' for name, body in document.items() if name)


def set_keys(body, fields):
    pending = dict(fields)
    lines = []
    for line in body.strip('\n').splitlines():
        match = KEY.match(line)
        key = match[2].strip() if match else None
        if key in fields:
            if key in pending:
                lines.append(f'{key} = {pending.pop(key)}')
        else:
            lines.append(line)
    lines.extend(f'{key} = {value}' for key, value in pending.items())
    return '\n' + '\n'.join(lines) + '\n\n'


def comparable(body):
    return [re.sub(r'\s*=\s*', '=', line.strip(), count=1) for line in body.splitlines() if line.strip()]


def replace_file(path, content):
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o600
    path.parent.mkdir(parents=True, exist_ok=True)
    mode_flag = 'wb' if isinstance(content, bytes) else 'w'
    with tempfile.NamedTemporaryFile(mode_flag, dir=path.parent, delete=False) as output:
        tmp = Path(output.name)
        try:
            output.write(content)
            output.close()
            tmp.chmod(mode)
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def load_document(content, kind):
    if kind == 'sections':
        return sections(content)
    if kind == 'whole':
        return {'content': content}
    if kind == 'yaml':
        import yaml
        return yaml.safe_load(content)
    return json.loads(content)


def dump_document(document, kind):
    if kind == 'sections':
        return section_content(document)
    if kind == 'whole':
        return document['content']
    if kind == 'yaml':
        import yaml
        return yaml.safe_dump(document, sort_keys=False, allow_unicode=True)
    return json.dumps(document, ensure_ascii=False, indent=2) + '\n'


def still_there(current, installed):
    """Everything that was written is still the same; an emulator may have added fields of its own to it."""
    if isinstance(installed, dict):
        return isinstance(current, dict) and all(key in current and still_there(current[key], value) for key, value in installed.items())
    if isinstance(installed, list):
        return isinstance(current, list) and len(current) == len(installed) and all(map(still_there, current, installed))
    return current == installed


def matches(current, installed, kind):
    if kind == 'sections':
        return comparable(current) == comparable(installed)
    return still_there(current, installed)


class ConfigLease:
    """Restore edited input fields after exit and recover an interrupted launch."""

    def __init__(self, journal):
        self.journal = journal
        self.entries = []

    def recover(self):
        if not self.journal.exists():
            return
        entries = json.loads(self.journal.read_text())
        for entry in reversed(entries):
            path = Path(entry['path'])
            kind = entry['kind']
            if kind == 'bytes':
                if path.is_file():
                    now = path.read_bytes()
                    start = entry['offset']
                    installed = bytes.fromhex(entry['installed'])
                    end = start + len(installed)
                    if now[start:end] == installed:
                        replace_file(path, now[:start] + bytes.fromhex(entry['original']) + now[end:])
                continue
            now = path.read_text() if path.is_file() else None
            if now is None and kind != 'whole':
                continue
            if kind == 'whole' or now == entry['installed']:
                if entry['original'] is None:
                    path.unlink(missing_ok=True)
                else:
                    replace_file(path, entry['original'])
                continue
            document = load_document(now, kind)
            original = load_document(entry['original'], kind) if entry['original'] is not None else {}
            installed = load_document(entry['installed'], kind)
            changed = False
            for key in entry['keys']:
                if key in document and matches(document[key], installed[key], kind):
                    if key in original:
                        document[key] = original[key]
                    else:
                        document.pop(key)
                    changed = True
            if changed:
                if not document and entry['original'] is None:
                    path.unlink()
                else:
                    replace_file(path, dump_document(document, kind))
        self.journal.unlink(missing_ok=True)
        self.entries = []

    def change(self, path, kind, fields):
        original = path.read_text() if path.exists() else None
        document = load_document(original, kind) if original is not None else {}
        document.update(fields)
        installed = dump_document(document, kind)
        if installed == original:
            return
        self.record({'path': str(path), 'original': original, 'installed': installed,
                     'kind': kind, 'keys': list(fields)})
        replace_file(path, installed)

    def record(self, entry):
        self.entries.append(entry)
        replace_file(self.journal, json.dumps(self.entries))

    def change_bytes(self, path, offset, replacement):
        data = path.read_bytes()
        end = offset + len(replacement)
        original = data[offset:end]
        if len(original) != len(replacement):
            raise ValueError('The emulator preferences changed format.')
        self.record({'path': str(path), 'kind': 'bytes', 'offset': offset,
                     'original': original.hex(), 'installed': replacement.hex()})
        replace_file(path, data[:offset] + replacement + data[end:])

    def replace(self, path, content):
        self.change(path, 'whole', {'content': content})
