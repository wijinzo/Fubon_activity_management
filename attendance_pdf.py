"""Bounded PDF-to-page-image conversion using Poppler, with no Python dependencies."""
import os
import json
import re
import shutil
import subprocess
import tempfile
import threading

_pdf_lock = threading.Lock()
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


def name_cells(path, page, boxes, api):
    """Return only characters centered in the selected cells, in reading order."""
    if not isinstance(boxes,list) or not 1 <= len(boxes) <= 500 or any(
            not isinstance(b,list) or len(b)!=4 or
            any(type(v) not in (int,float) or not 0<=v<=1 for v in b) or
            b[0]>=b[2] or b[1]>=b[3] for b in boxes):
        raise api.RequestError('err.invalid_json')
    try:
        import pypdfium2
        with _pdf_lock, pypdfium2.PdfDocument(str(path)) as document:
            sheet = document[page-1]
            if sheet.get_rotation():
                return [''] * len(boxes)
            width, height = sheet.get_size()
            text = sheet.get_textpage()
            result = []
            for left,top,right,bottom in boxes:
                name = text.get_text_bounded(left*width, (1-bottom)*height,
                                             right*width, (1-top)*height).strip()
                result.append(name if len(name)<=80 and '�' not in name else '')
            return result
    except Exception:
        # An unavailable text layer still permits local image recognition.
        return [''] * len(boxes)
