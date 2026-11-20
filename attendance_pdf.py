"""Bounded PDF-to-page-image conversion using Poppler, with no Python dependencies."""
import os
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import env_config

MAX_PAGES = 10


def _tool(name, api):
    configured = env_config.get('FIELDNOTE_' + name.upper())
    tool = configured or shutil.which(name)
    # Desktop launches may not inherit Codex's bundled runtime PATH. Keep local
    # executable paths in ignored data, separate from credentials and shared code.
    if not tool:
        try:
            local = json.loads((api.DATA / 'tool_paths.json').read_text(encoding='utf-8-sig')).get(name)
            if isinstance(local, str) and Path(local).is_file():
                tool = local
        except (OSError, ValueError, AttributeError):
            pass
    if not tool:
        raise api.RequestError('attendance.err.pdf_tools', 503)
    return str(tool)


def _run(args, api):
    try:
        result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=40,
                                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    except (OSError, subprocess.TimeoutExpired):
        raise api.RequestError('attendance.err.pdf_read') from None
    if result.returncode:
        raise api.RequestError('attendance.err.pdf_read')
    return result.stdout


def page_count(path, api):
    info = _run([_tool('pdfinfo', api), str(path)], api).decode('utf-8', errors='replace')
    found = re.search(r'^Pages:\s+(\d+)\s*$', info, re.M)
    if not found or re.search(r'^Encrypted:\s+yes', info, re.M):
        raise api.RequestError('attendance.err.pdf_read')
    count = int(found.group(1))
    if not 1 <= count <= MAX_PAGES:
        raise api.RequestError('attendance.err.pdf_limit', limit=MAX_PAGES)
    return count


def render(path, page, api):
    # Callers validate the page number against page_count before invoking this function.
    with tempfile.TemporaryDirectory(prefix='attendance-page-', dir=path.parent) as directory:
        prefix = Path(directory) / 'page'
        _run([_tool('pdftoppm', api), '-f', str(page), '-l', str(page), '-singlefile',
              '-scale-to', '1800', '-png', str(path), str(prefix)], api)
        try:
            return prefix.with_suffix('.png').read_bytes()
        except OSError:
            raise api.RequestError('attendance.err.pdf_read') from None
