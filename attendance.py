import file_formats
"""Attendance evidence: flexible sessions, deterministic counts, explicit adoption. Stdlib only."""
import base64
import subprocess
import os
from pathlib import Path
import datetime
import json
import math
from collections import Counter

from localization import t

STATES = ('present', 'blank', 'unclear', 'not_applicable')


def read_names(body, api):
    pixels = body.get('pixels')
    if not isinstance(pixels, str) or len(pixels) > 2200000:
        raise api.RequestError('err.invalid_json')
    try:
        size = len(base64.b64decode(pixels, validate=True))
    except ValueError:
        raise api.RequestError('err.invalid_json') from None
    count, remainder = divmod(size, 400 * 80)
    if remainder or not 1 <= count <= 50:
        raise api.RequestError('err.invalid_json')
    try:
        if os.name != 'nt':
            raise OSError
        shell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
        script = Path(__file__).with_name('attendance_ocr.ps1').read_text(encoding='utf8')
        result = subprocess.run([str(shell), '-NoProfile', '-NonInteractive', '-Command', script],
            input=pixels.encode('ascii'), capture_output=True, timeout=30, check=True,
            creationflags=subprocess.CREATE_NO_WINDOW)
        names = json.loads(result.stdout.decode('utf-8-sig'))
        if not isinstance(names,list) or len(names)!=count or not all(isinstance(n,str) for n in names):
            raise ValueError
        return {'names': names}
    except (OSError, ValueError, subprocess.SubprocessError):
        raise api.RequestError('attendance.err.ocr', 503) from None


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
    basis = table.get('identity_basis', 'identifier')
    if basis not in ('row', 'identifier'):
        fail()
    result = {'sessions': [], 'rows': [], 'identity_basis': basis}
    for flag in ('columns_verified', 'identities_verified', 'estimate_unique'):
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
        entry = {'label': label, 'date': date}
        if 'count' in session:
            count = session['count']
            if type(count) is not int or not 0 <= count <= api.FIELD_MAX['participant_count']:
                fail('attendance.err.count')
            entry['count'] = count
        result['sessions'].append(entry)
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
    layout = table.get('page_layout', {})
    if not isinstance(layout, dict):
        fail()
    pages = {}
    for row in result['rows']:
        pages.setdefault(row_page(row), []).append(row)
    result['page_layout'] = {}
    for p, group in sorted(pages.items()):
        item = layout.get(str(p), {})
        if not isinstance(item,dict):
            fail()
        start, roster = item.get('start',0), item.get('roster',p)
        if (type(start) != int or not 0 <= start < len(sessions) or type(roster) != int
                or roster not in pages or roster > p or len(group) != len(pages[roster])):
            fail()
        if any(c['state'] != 'not_applicable' for row in group for c in row['cells'][:start]):
            fail()
        if roster != p:
            if result['page_layout'][str(roster)]['roster'] != roster:
                fail()
            for prior, settings in result['page_layout'].items():
                if settings['roster'] == roster and any(c['state'] != 'not_applicable'
                        for row in pages[int(prior)] for c in row['cells'][start:]):
                    fail()
        result['page_layout'][str(p)] = {'start':start, 'roster':roster}
    if result['identities_verified'] and basis == 'identifier':
        for i in range(len(sessions)):
            refs = [r['person_ref'] for r in result['rows'] if r['cells'][i]['state'] in ('present','unclear')]
            if not all(refs) or len(set(refs)) != len(refs):
                raise api.RequestError('attendance.err.identity')
    if 'total_count' in table:
        total = table['total_count']
        if type(total) is not int or not 0 <= total <= api.FIELD_MAX['participant_count']:
            fail('attendance.err.count')
        if total != summary(result)['participant_attendances']:
            result['total_count'] = total
    if 'unique_count' in table:
        unique = table['unique_count']
        stats = summary(result)
        minimum = 0 if 'total_count' in result else max(s['present'] for s in stats['sessions'])
        if (type(unique) is not int or not minimum
                <= unique <= min(stats['participant_attendances'], api.FIELD_MAX['unique_participant_count'])):
            fail('attendance.err.unique_count')
        result['unique_count'] = unique
    return result


def row_page(row):
    return next((c.get('page',1) for c in row['cells'] if c['state']!='not_applicable'),
                row['cells'][0].get('page',1))


def row_count(table):
    positions = Counter()
    seen = set()
    for row in table['rows']:
        page = row_page(row)
        roster = table.get('page_layout', {}).get(str(page), {}).get('roster',page)
        if any(c['state']=='present' for c in row['cells']):
            seen.add((roster,positions[page]))
        positions[page] += 1
    return len(seen)


def summary(table):
    sessions = []
    for i, session in enumerate(table['sessions']):
        counts = Counter(r['cells'][i]['state'] for r in table['rows'])
        groups = Counter((r['participant_group'], r['organization']) for r in table['rows'] if r['cells'][i]['state'] == 'present')
        present = session.get('count', counts['present'])
        if 'count' in session and (present != counts['present'] or counts['unclear']):
            # A revised total cannot be apportioned among different groups without row-level evidence.
            labels = {(r['participant_group'], r['organization']) for r in table['rows']
                      if r['cells'][i]['state'] != 'not_applicable'}
            groups = {next(iter(labels)) if len(labels)==1 else ('',''): present}
        sessions.append({**session, 'present': present, 'blank': counts['blank'],
                         'needs_review': 0 if 'count' in session else counts['unclear'],
                         'groups': [{'participant_group': g, 'organization': o, 'count': n} for (g, o), n in groups.items()]})
    unclear = sum(s['needs_review'] for s in sessions)
    present_rows = [r for r in table['rows'] if any(c['state'] == 'present' for c in r['cells'])]
    unique = None
    estimated = table.get('estimate_unique') and 'unique_count' not in table
    if ((table.get('identities_verified') and not unclear) or estimated) and present_rows and not any('count' in s for s in sessions):
        use_rows = table.get('identity_basis') == 'row' or any(not r['person_ref'] for r in present_rows)
        unique = (row_count(table) if use_rows
                  else len({r['person_ref'] for r in present_rows}))
    total = table.get('total_count', sum(s['present'] for s in sessions))
    if unique is not None and (unique > total or unique < max(s['present'] for s in sessions)):
        unique = None
    return {'sessions': sessions, 'participant_attendances': total, 'needs_review': unclear,
            'unique_participants': table.get('unique_count', unique),
            'unique_needs_review': bool(estimated and unique is not None and (unclear or not table.get('identities_verified')))}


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


def save_output(db, api, aid, item, previous):
    # Keep record IDs and linked evidence when updating the same session/group.
    source, fields = item['source'], item['fields']
    candidates = [(rid, old) for rid, old in previous.items()
                  if old['source'].get('session_index') == source.get('session_index')
                  and bool(old['source'].get('manual_total')) == bool(source.get('manual_total'))]
    def priority(pair):
        old = pair[1]
        same_group = all(old['fields'].get(k) == fields.get(k) for k in ('participant_group','organization_name'))
        return (same_group, old['review_status'] != 'excluded')
    if not candidates:
        return api.add_record(db, aid, item)
    rid, old = max(candidates, key=priority)
    del previous[rid]
    updated = {**old['fields'], **fields}
    if old['fields'].get('notes'):
        updated['notes'] = old['fields']['notes']
    if 'unique_participant_count' not in fields:
        updated.pop('unique_participant_count',None)
    title, updated, source = api.validate_record({**item,'fields':updated}, api.activity_fields(db,aid))
    db.execute('''UPDATE records SET title=?, fields_json=?, source_json=?, review_status='pending_review',
                  updated_at=? WHERE id=? AND activity_id=?''',
               (title,json.dumps(updated,ensure_ascii=False),json.dumps(source,ensure_ascii=False),api.now(),rid,aid))
    db.execute('DELETE FROM review_decisions WHERE record_id=?',(rid,))
    api.record_event(db,aid,rid,'edited',{'changes':api.field_changes(old['fields'],updated)},label=title)
    return rid


def export(db, file, prep, body, api, *, publish=False):
    if not prep or prep['purpose'] != 'attendance' or prep['review_status'] != 'confirmed':
        raise api.RequestError('attendance.err.confirm')
    if type(body.get('revision')) is not int or body['revision'] != prep['revision']:
        raise api.RequestError('prep.err.changed', 409)
    table = json.loads(prep['payload_json']).get('attendance_table')
    if not table or (not publish and not table.get('columns_verified')):
        raise api.RequestError('attendance.err.columns')
    stats = summary(table)
    if (stats['needs_review'] and not publish) or not (table['rows'] or 'total_count' in table or all('count' in s for s in table['sessions'])):
        raise api.RequestError('prep.err.attendance_uncertain')
    old = [r for r in api.get_activity(db, file['activity_id'])['records'] if r['source'].get('kind') == 'attendance' and r['source'].get('file_id') == file['id']]
    if old and not publish:
        raise api.RequestError('attendance.err.exported', 409)
    previous = {r['id']:r for r in old if r['category']=='outputs'}
    name = db.execute('SELECT activity_name FROM activities WHERE id=?', (file['activity_id'],)).fetchone()['activity_name']
    outputs = stats['sessions']
    aggregate = 'total_count' in table
    if aggregate:
        outputs = [{'label': str(t('attendance.manual_total')), 'date': '',
                    'groups': [{'participant_group':'', 'organization':'', 'count':stats['participant_attendances']}]}]
    for i, session in enumerate(outputs):
        for group in session['groups'] or [{'participant_group': '', 'organization': '', 'count': 0}]:
            item = {'category': 'outputs', 'title': f"{name[:80]} · {session['label'][:80]}",
                'fields': {'activity_name': name, 'activity_date': session['date'] or None,
                           'participant_group': group['participant_group'] or str(t('attendance.participants')),
                           'organization_name': group['organization'], 'participant_count': group['count'],
                           **({'unique_participant_count':stats['unique_participants']} if aggregate and stats['unique_participants'] is not None else {}),
                           'notes': str(t('attendance.output_note', session=session['label']))},
                'source': {'kind': 'attendance', 'file_id': file['id'], 'file_name': file['name'], 'label': session['label'],
                           'attendance_revision': prep['revision'], **({'manual_total': True} if aggregate else {'session_index': i})}}
            rid = save_output(db,api,file['activity_id'],item,previous)
            db.execute('INSERT OR IGNORE INTO evidence_links VALUES (?,?)', (rid, file['id']))
    # A switch between daily and aggregate reporting must not count both.
    for rid,record in previous.items():
        if record['review_status'] != 'excluded':
            db.execute("UPDATE records SET review_status='excluded',updated_at=? WHERE id=?", (api.now(),rid))
            api.record_event(db,file['activity_id'],rid,'excluded',{'reason':'attendance_updated'})
    api.record_event(db, file['activity_id'], file['id'], 'attendance_exported', {'revision': prep['revision'], 'attendances': stats['participant_attendances']}, entity='file', label=file['name'])
    return api.get_activity(db, file['activity_id'])


def pdf_preview(db, fid, page, api, names=None):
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
    if names is not None:
        return {'names': attendance_pdf.name_cells(path, page, names, api)}
    return attendance_pdf.render(path, page, api), 'image/png', []
