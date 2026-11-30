"""Worksheet list entries share one immutable original; duplicate uploads restore removed entries only."""
import hashlib
import json
import re

from adapters import a_excel_report as xl


def init_db(db):
    db.executescript('''
    CREATE TABLE IF NOT EXISTS workbook_sources (
      file_id TEXT PRIMARY KEY, activity_id TEXT NOT NULL, content_hash TEXT NOT NULL, extension TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS workbook_content ON workbook_sources(activity_id,content_hash,extension);
    CREATE TABLE IF NOT EXISTS workbook_entries (
      file_id TEXT NOT NULL, sheet_name TEXT NOT NULL, position INTEGER NOT NULL,
      kind TEXT NOT NULL DEFAULT 'data', deleted_at TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
      restore_json TEXT NOT NULL DEFAULT '{}',
      PRIMARY KEY(file_id,sheet_name));
    ''')
    if 'restore_json' not in {row[1] for row in db.execute('PRAGMA table_info(workbook_entries)')}:
        db.execute("ALTER TABLE workbook_entries ADD COLUMN restore_json TEXT NOT NULL DEFAULT '{}'")


def register(db, api, file, sheets=None, questionnaire=False):
    path = api.DATA / 'uploads' / file['stored_name']
    if path.suffix.lower() not in ('.xlsx', '.csv'):
        return
    if db.execute('SELECT 1 FROM workbook_sources WHERE file_id=?', (file['id'],)).fetchone():
        return
    try:
        sheets = sheets if sheets is not None else xl.read_sheets(path)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
    except Exception:
        # Invalid/unsupported originals keep the existing file-error handling.
        return
    for position, name in enumerate(sheets):
        db.execute('INSERT OR IGNORE INTO workbook_entries(file_id,sheet_name,position,kind,deleted_at,created_at) VALUES (?,?,?,?,?,?)',
                   (file['id'], name, position, 'survey' if questionnaire else 'data', '', api.now()))
    db.execute('INSERT OR REPLACE INTO workbook_sources VALUES (?,?,?,?)',
               (file['id'], file['activity_id'], digest, path.suffix.lower()))


def backfill(db, api):
    for file in db.execute('SELECT * FROM files WHERE id NOT IN (SELECT file_id FROM workbook_sources)').fetchall():
        prep = db.execute('SELECT purpose FROM file_preparations WHERE file_id=?', (file['id'],)).fetchone()
        questionnaire = prep['purpose'] == 'survey' if prep else file['status'] == 'needs_setup'
        register(db, api, file, questionnaire=questionnaire)
        if prep and prep['purpose'] == 'excel' and file['stored_name'].lower().endswith(('.xlsx', '.csv')):
            try:
                result = xl.parse_excel(api.DATA / 'uploads' / file['stored_name'], {'activity_id': file['activity_id'],
                    'file_id': file['id'], 'file_name': file['name'], 'custom_fields': []})
                mark_surveys(db, file['id'], result.get('survey_sheets', []))
            except Exception:
                pass


def mark_surveys(db, fid, names):
    for name in names:
        db.execute("UPDATE workbook_entries SET kind='survey' WHERE file_id=? AND sheet_name=?", (fid, name))


def duplicate(db, api, aid, content, extension):
    if extension not in ('.xlsx', '.csv'):
        return None
    digest = hashlib.sha256(content).hexdigest()
    candidates = db.execute('SELECT f.* FROM workbook_sources w JOIN files f ON f.id=w.file_id '
                            'WHERE w.activity_id=? AND w.content_hash=? AND w.extension=? ORDER BY f.rowid DESC',
                            (aid, digest, extension)).fetchall()
    for file in candidates:
        path = api.DATA / 'uploads' / file['stored_name']
        if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            continue
        restored = [r[0] for r in db.execute("SELECT sheet_name FROM workbook_entries WHERE file_id=? AND deleted_at<>'' ORDER BY position", (file['id'],))]
        for name in restored:
            entry = db.execute('SELECT restore_json FROM workbook_entries WHERE file_id=? AND sheet_name=?', (file['id'], name)).fetchone()
            saved = json.loads(entry[0])
            existing = sheet_records(db, file['id'], name)
            if not existing:
                for record in saved.get('records', []):
                    rid = api.add_record(db, aid, {'category': record['category'], 'title': record['title'],
                        'fields': record['fields'], 'source': record['source']})
                    for other_fid in record.get('evidence_ids', []):
                        if db.execute('SELECT 1 FROM files WHERE id=? AND activity_id=?', (other_fid, aid)).fetchone():
                            db.execute('INSERT OR IGNORE INTO evidence_links VALUES (?,?)', (rid, other_fid))
                if saved.get('statistics') and not db.execute('SELECT 1 FROM survey_column_stats WHERE file_id=? AND sheet_name=?', (file['id'], name)).fetchone():
                    db.execute('INSERT INTO survey_column_stats VALUES (?,?,?,?)', (file['id'], name, saved['statistics'], api.now()))
        db.execute("UPDATE workbook_entries SET deleted_at='' WHERE file_id=? AND deleted_at<>''", (file['id'],))
        if restored:
            api.record_event(db, aid, file['id'], 'worksheet_restored', {'sheets': restored}, entity='file', label=file['name'])
        result = api.get_activity(db, aid)
        result['upload_result'] = {'file_id': file['id'], 'duplicate': True, 'restored_sheets': restored}
        return result
    return None


def attach(db, activity):
    for file in activity['files']:
        entries = [dict(row) for row in db.execute('SELECT * FROM workbook_entries WHERE file_id=? ORDER BY position', (file['id'],))]
        mappings = {r['sheet_name']: r['status'] for r in db.execute('SELECT sheet_name,status FROM sheet_mappings WHERE file_id=?', (file['id'],))}
        stats = {s['sheet_name'] for s in file.get('survey_stats', [])}
        for entry in entries:
            entry.pop('restore_json', None)
            records = [r for r in activity['records'] if r['source'].get('file_id') == file['id'] and r['source'].get('sheet_name') == entry['sheet_name']]
            status = mappings.get(entry['sheet_name'])
            if entry['sheet_name'] in stats:
                entry.update(kind='survey', status='imported')
            elif records:
                entry['status'] = 'confirmed' if all(r['review_status'] == 'confirmed' for r in records) else 'needs_review'
            elif status == 'pending':
                entry['status'] = 'needs_mapping'
            elif entry['kind'] == 'survey':
                entry['status'] = 'needs_setup'
            else:
                entry['status'] = 'saved'
            entry['mapping_status'] = status
            entry['record_count'] = len(records)
        file['worksheets'] = entries


def require_active(db, fid, name, api):
    entry = db.execute('SELECT deleted_at FROM workbook_entries WHERE file_id=? AND sheet_name=?', (fid, name)).fetchone()
    if entry and entry[0]:
        raise api.RequestError('worksheet.err.removed', 409)


def sheet_records(db, fid, name):
    records = []
    for row in db.execute('SELECT r.* FROM records r JOIN files f ON f.activity_id=r.activity_id WHERE f.id=?', (fid,)):
        source = json.loads(row['source_json'])
        if source.get('file_id') == fid and source.get('sheet_name') == name:
            record = dict(row);record['fields'] = json.loads(record.pop('fields_json'));record['source'] = source;record.pop('source_json')
            record['evidence_ids'] = [r[0] for r in db.execute('SELECT file_id FROM evidence_links WHERE record_id=?', (record['id'],))]
            records.append(record)
    return records


def removal_preview(db, fid, name, api):
    file = db.execute('SELECT * FROM files WHERE id=?', (fid,)).fetchone()
    entry = db.execute('SELECT * FROM workbook_entries WHERE file_id=? AND sheet_name=?', (fid, name)).fetchone() if isinstance(name, str) else None
    if not file or not entry or entry['deleted_at']:
        raise api.RequestError('worksheet.err.missing', 404)
    records = sheet_records(db, fid, name)
    ids = {r['id'] for r in records}
    drafts = []
    for row in db.execute('SELECT d.*,r.title,r.review_status AS record_status FROM impact_drafts d JOIN records r ON r.id=d.record_id WHERE r.activity_id=? ORDER BY r.id', (file['activity_id'],)):
        if row['record_id'] in ids:
            continue
        cited = any(rid in row['citations_json'] for rid in ids)
        for source in json.loads(row['citations_json']):
            column = (source.get('group') or {}).get('column', '')
            if source.get('file_id') == fid and (column in ('summary', 'sheet:' + name) or column.startswith(name + ':')):
                cited = True
        if cited:
            drafts.append(dict(row))
    stats = db.execute('SELECT stats_json FROM survey_column_stats WHERE file_id=? AND sheet_name=?', (fid, name)).fetchone()
    saved = {'records': records, 'statistics': stats[0] if stats else None}
    fingerprint = hashlib.sha256(json.dumps({'entry': dict(entry), 'saved': saved, 'drafts': drafts}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return file, saved, drafts, {'sheet_name': name, 'records': [{'id': r['id'], 'title': r['title'], 'category': r['category'], 'review_status': r['review_status']} for r in records],
                               'impact_drafts': [{'id': r['record_id'], 'title': r['title']} for r in drafts], 'fingerprint': fingerprint}


def dispatch(db, method, path, body, api):
    match = re.fullmatch(r'/api/files/(file_[a-f0-9]+)/worksheets/(removal-preview|remove)', path)
    if not match or method != 'POST':
        return None
    fid = match[1]
    name = body.get('sheet_name')
    if match[2] == 'remove' and not db.in_transaction:
        db.execute('BEGIN IMMEDIATE')
    file, saved, drafts, preview = removal_preview(db, fid, name, api)
    if match[2] == 'removal-preview':
        return preview
    if body.get('confirmed') is not True or body.get('fingerprint') != preview['fingerprint']:
        raise api.RequestError('worksheet.err.changed', 409)
    for record in saved['records']:
        rid = record['id']
        for table, column in (('records', 'id'), ('evidence_links', 'record_id'), ('review_decisions', 'record_id'), ('impact_drafts', 'record_id'), ('impact_ai_drafts', 'record_id')):
            db.execute(f'DELETE FROM {table} WHERE {column}=?', (rid,))
        api.record_event(db, file['activity_id'], rid, 'deleted', {'before': api.record_snapshot(record), 'sheet': name}, label=record['title'])
    db.execute('DELETE FROM survey_column_stats WHERE file_id=? AND sheet_name=?', (fid, name))
    for draft in drafts:
        db.execute("UPDATE records SET review_status='pending_review',updated_at=? WHERE id=?", (api.now(), draft['record_id']))
        api.record_event(db, file['activity_id'], draft['record_id'], 'evidence_updated', {'sheet': name, 'file': file['name'],
            'changes': [{'field': 'status', 'before': draft['record_status'], 'after': 'pending_review'}]}, label=draft['title'])
    db.execute('UPDATE workbook_entries SET deleted_at=?,restore_json=? WHERE file_id=? AND sheet_name=?', (api.now(), json.dumps(saved, ensure_ascii=False), fid, name))
    api.record_event(db, file['activity_id'], fid, 'worksheet_removed', {'sheet': name, 'records_deleted': len(saved['records'])}, entity='file', label=file['name'])
    return api.get_activity(db, file['activity_id'])
