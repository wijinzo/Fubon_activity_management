"""Local format readers. Original uploads are never rewritten."""
import json
import ctypes
import ctypes.util
import os
from pathlib import Path
import posixpath
import shutil
import subprocess
import tempfile
import zipfile
from xml.etree import ElementTree as ET

import env_config


def primary_image_index(path, tool):
    """Use libheif's primary ID and the same ID order as heif-convert's numbered outputs."""
    class Error(ctypes.Structure):
        _fields_ = [('code', ctypes.c_int), ('subcode', ctypes.c_int), ('message', ctypes.c_char_p)]
    directory = Path(tool).resolve().parent
    library = next((str(directory/name) for name in ('libheif.dll', 'heif.dll', 'libheif.so', 'libheif.dylib') if (directory/name).is_file()), None) or ctypes.util.find_library('heif')
    if not library: raise ValueError()
    handle = os.add_dll_directory(str(directory)) if os.name == 'nt' else None
    try:
        lib = ctypes.CDLL(library)
        lib.heif_context_alloc.restype = ctypes.c_void_p
        lib.heif_context_free.argtypes = [ctypes.c_void_p]
        lib.heif_context_read_from_memory_without_copy.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p]
        lib.heif_context_read_from_memory_without_copy.restype = Error
        lib.heif_context_get_primary_image_ID.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        lib.heif_context_get_primary_image_ID.restype = Error
        lib.heif_context_get_number_of_top_level_images.argtypes = [ctypes.c_void_p]
        lib.heif_context_get_list_of_top_level_image_IDs.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32), ctypes.c_int]
        context = lib.heif_context_alloc()
        if not context: raise ValueError()
        try:
            raw = path.read_bytes(); buffer = ctypes.create_string_buffer(raw)
            if lib.heif_context_read_from_memory_without_copy(context, buffer, len(raw), None).code: raise ValueError()
            count = lib.heif_context_get_number_of_top_level_images(context)
            if not 1 <= count <= 100: raise ValueError()
            ids = (ctypes.c_uint32*count)(); primary = ctypes.c_uint32()
            if lib.heif_context_get_primary_image_ID(context, ctypes.byref(primary)).code: raise ValueError()
            count = lib.heif_context_get_list_of_top_level_image_IDs(context, ids, count)
            return list(ids)[:count].index(primary.value)+1
        finally:
            lib.heif_context_free(context)
    finally:
        if handle: handle.close()


def presentation_pages(path, api):
    """Read presentation order, not ZIP/filename order; retain blank slide positions."""
    try:
        with zipfile.ZipFile(path) as archive:
            total = 0
            def xml(name):
                nonlocal total
                size = archive.getinfo(name).file_size
                total += size
                if size > 8*1024*1024 or total > 16*1024*1024:
                    raise ValueError()
                raw = archive.read(name)
                if b'<!DOCTYPE' in raw or b'<!ENTITY' in raw:
                    raise ValueError()
                return ET.fromstring(raw)
            root = xml('ppt/presentation.xml')
            relationships = xml('ppt/_rels/presentation.xml.rels')
            targets = {r.attrib['Id']: r.attrib['Target'] for r in relationships
                       if r.get('Type', '').endswith('/slide') and r.get('TargetMode') != 'External'}
            ns = {'p':'http://schemas.openxmlformats.org/presentationml/2006/main',
                  'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
            ids = root.findall('p:sldIdLst/p:sldId', ns)
            if not 1 <= len(ids) <= 10:
                raise api.RequestError('format.pptx_limit')
            pages = []
            for slide in ids:
                target = targets[slide.attrib['{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id']]
                name = posixpath.normpath(target.lstrip('/') if target.startswith('/') else 'ppt/'+target)
                if not name.startswith('ppt/slides/') or not name.endswith('.xml') or '\\' in name:
                    raise ValueError()
                content = xml(name)
                text = '\n'.join(''.join(p.itertext()) for p in content.findall('.//a:p', ns))
                pages.append(text.strip())
            if not any(pages) or sum(map(len, pages)) > 50000:
                raise ValueError()
            return pages
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, ET.ParseError):
        raise api.RequestError('proposal.err.read') from None


def image_content(path, api):
    suffix = path.suffix.lower()
    if suffix not in ('.heic', '.heif'):
        return path.read_bytes(), {'.jpg':'image/jpeg','.jpeg':'image/jpeg','.png':'image/png','.webp':'image/webp'}.get(suffix)
    tool = env_config.get('FIELDNOTE_HEIF_CONVERT') or shutil.which('heif-convert')
    if not tool:
        try:
            tool = json.loads((api.DATA/'tool_paths.json').read_text(encoding='utf-8-sig')).get('heif-convert')
        except (OSError, ValueError, AttributeError):
            pass
    if not tool or not Path(tool).is_file():
        raise api.RequestError('format.heic_tool', 503)
    try:
        with tempfile.TemporaryDirectory(prefix='heic-preview-', dir=path.parent) as directory:
            target = Path(directory)/'image.png'
            result = subprocess.run([str(tool), '--quiet', str(path), str(target)], stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, timeout=40,
                                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
            if not result.returncode and not target.is_file():
                target = target.with_name(f'image-{primary_image_index(path, tool)}.png')
            if result.returncode or not target.is_file() or target.stat().st_size > 50*1024*1024:
                raise ValueError()
            data = target.read_bytes()
            if not data.startswith(b'\x89PNG\r\n\x1a\n'):
                raise ValueError()
            return data, 'image/png'
    except (OSError, ValueError, AttributeError, subprocess.TimeoutExpired):
        raise api.RequestError('format.heic_read') from None
