import file_formats
"""Attendance evidence: flexible sessions, deterministic counts, explicit adoption. Stdlib only."""
import datetime
import json
import math
from collections import Counter

from localization import t

STATES = ('present', 'blank', 'unclear', 'not_applicable')


def validate(table, api):
    def fail(code='attendance.err.table',**params):
        raise api.RequestError(code,**params)
    if not isinstance(table, dict):
        fail()
    sessions, rows = table.get('sessions'), table.get('rows')
    if not isinstance(sessions,list) or not 1<=len(sessions)<=20:
        fail('attendance.err.session_count')
    if not isinstance(rows,list) or len(rows)>500:
        fail('attendance.err.row_count')
    result = {'sessions': [], 'rows': []}
    for flag in ('columns_verified', 'identities_verified'):
        if type(table.get(flag, False)) is not bool:
            fail()
        result[flag] = table.get(flag, False)
    for session_index, session in enumerate(sessions,1):
        if not isinstance(session, dict):
            fail()
        label = api.clean_text(session.get('label', ''), 'session_label', 160, True)
        date = api.clean_text(session.get('date', ''), 'session_date', 10)
        if date:
            try:
                if datetime.date.fromisoformat(date).isoformat() != date:
                    fail('attendance.err.date',session=session_index)
            except ValueError:
                fail('attendance.err.date',session=session_index)
        result['sessions'].append({'label': label, 'date': date})
    for row_index,row in enumerate(rows,1):
        if not isinstance(row,dict) or not isinstance(row.get('cells'),list):
            fail('attendance.err.row_cells',row=row_index,expected=len(sessions))
        if len(row['cells'])!=len(sessions):
            fail('attendance.err.row_cells',row=row_index,expected=len(sessions))
        item = {key: api.clean_text(row.get(key, ''), key, 160) for key in
                ('name', 'person_ref', 'participant_group', 'organization')}
        if type(row.get('name_unclear', False)) is not bool:
            fail()
        item['name_unclear'] = row.get('name_unclear', False)
        item['cells'] = []
        for cell_index,cell in enumerate(row['cells'],1):
            if not isinstance(cell,dict) or cell.get('state') not in STATES:
                fail('attendance.err.cell_state',row=row_index,session=cell_index)
            box = cell.get('bbox', [])
            if not isinstance(box,list) or len(box) not in (0,4):
                fail('attendance.err.cell_box',row=row_index,session=cell_index)
            if box and (any(type(n) not in (int, float) or not math.isfinite(n) or not 0 <= n <= 1 for n in box)
                        or box[0] >= box[2] or box[1] >= box[3]):
                fail('attendance.err.cell_box',row=row_index,session=cell_index)
            page = cell.get('page', 1)
            if type(page) is not int or not 1<=page<=10:
                fail('attendance.err.cell_page',row=row_index,session=cell_index)
            item['cells'].append({'state': cell['state'], 'bbox': box, 'page': page})
        result['rows'].append(item)
    active = [r for r in result['rows'] if any(c['state'] in ('present', 'unclear') for c in r['cells'])]
    if result['identities_verified'] and (any(not r['person_ref'] for r in active)
                                         or len({r['person_ref'] for r in active}) != len(active)):
        raise api.RequestError('attendance.err.identity')
    return result


def summary(table):
    sessions = []
    for i, session in enumerate(table['sessions']):
        counts = Counter(r['cells'][i]['state'] for r in table['rows'])
        groups = Counter((r['participant_group'], r['organization']) for r in table['rows'] if r['cells'][i]['state'] == 'present')
        sessions.append({**session, 'present': counts['present'], 'blank': counts['blank'], 'needs_review': counts['unclear'],
                         'groups': [{'participant_group': g, 'organization': o, 'count': n} for (g, o), n in groups.items()]})
    unclear = sum(s['needs_review'] for s in sessions)
    return {'sessions': sessions, 'participant_attendances': sum(s['present'] for s in sessions), 'needs_review': unclear,
            'unique_participants': len({r['person_ref'] for r in table['rows'] if any(c['state'] == 'present' for c in r['cells'])})
            if table.get('identities_verified') and not unclear else None}


def legacy_table(rows):
    return {'sessions': [{'label': str(t('attendance.session')), 'date': ''}], 'columns_verified': False,
            'identities_verified': False, 'rows': [dict(name=r['name'], name_unclear=r['name_unclear'], person_ref='',
            participant_group='', organization='', cells=[{'state': r['signature'], 'bbox': []}]) for r in rows]}


def process(db, file, existing, body, api):
    """Sign-in sheets are never sent to an AI service: signatures are handwritten names. The editor judges each
    sign-in cell in the browser (ink in the cell, see static/attendance.js) and saves the table like a manual edit."""
    if not existing or existing['purpose'] != 'attendance':
        return None
    return {'available': False, 'message': t('attendance.local_only')}


def invalidate(db, fid, api):
    for row in db.execute('SELECT id, source_json FROM records WHERE review_status="confirmed"'):
        source = json.loads(row['source_json'])
        if source.get('kind') == 'attendance' and source.get('file_id') == fid:
            db.execute('UPDATE records SET review_status="pending_review",updated_at=? WHERE id=?', (api.now(), row['id']))


def export(db, file, prep, body, api):
    if not prep or prep['purpose'] != 'attendance' or prep['review_status'] != 'confirmed':
        raise api.RequestError('attendance.err.confirm')
    if type(body.get('revision')) is not int or body['revision'] != prep['revision']:
        raise api.RequestError('prep.err.changed', 409)
    table = json.loads(prep['payload_json']).get('attendance_table')
    if not table or not table.get('columns_verified'):
        raise api.RequestError('attendance.err.columns')
    stats = summary(table)
    if stats['needs_review'] or not table['rows']:
        raise api.RequestError('prep.err.attendance_uncertain')
    old = [r for r in api.get_activity(db, file['activity_id'])['records'] if r['source'].get('kind') == 'attendance' and r['source'].get('file_id') == file['id']]
    if old:
        raise api.RequestError('attendance.err.exported', 409)
    name = db.execute('SELECT activity_name FROM activities WHERE id=?', (file['activity_id'],)).fetchone()['activity_name']
    for i, session in enumerate(stats['sessions']):
        for group in session['groups'] or [{'participant_group': '', 'organization': '', 'count': 0}]:
            rid = api.add_record(db, file['activity_id'], {'category': 'outputs', 'title': f"{name[:80]} · {session['label'][:80]}",
                'fields': {'activity_name': name, 'activity_date': session['date'] or None,
                           'participant_group': group['participant_group'] or str(t('attendance.participants')),
                           'organization_name': group['organization'], 'participant_count': group['count'],
                           'notes': str(t('attendance.output_note', session=session['label']))},
                'source': {'kind': 'attendance', 'file_id': file['id'], 'file_name': file['name'], 'label': session['label'],
                           'attendance_revision': prep['revision'], 'session_index': i}})
            db.execute('INSERT OR IGNORE INTO evidence_links VALUES (?,?)', (rid, file['id']))
    api.record_event(db, file['activity_id'], file['id'], 'attendance_exported', {'revision': prep['revision'], 'attendances': stats['participant_attendances']}, entity='file', label=file['name'])
    return api.get_activity(db, file['activity_id'])


def pdf_preview(db, fid, page, api):
    import attendance_pdf
    file = db.execute('SELECT * FROM files WHERE id=?', (fid,)).fetchone()
    prep = db.execute('SELECT purpose FROM file_preparations WHERE file_id=?', (fid,)).fetchone()
    if not file or not prep or prep['purpose'] != 'attendance' or api.Path(file['name']).suffix.lower() != '.pdf':
        raise api.RequestError('err.file_not_found', 404)
    path = api.DATA / 'uploads' / file['stored_name']
    count = attendance_pdf.page_count(path, api)
    if page is None:
        return {'page_count': count}
    if not 1 <= page <= count:
        raise api.RequestError('attendance.err.pdf_page')
    return attendance_pdf.render(path, page, api), 'image/png', []
