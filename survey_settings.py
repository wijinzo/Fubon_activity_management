"""Recompute one worksheet in place; settings changes are not file deletion."""
import json


def identity(record):
    source=record.get('source',{}).get('survey',{})
    return (record['category'],source.get('column'),source.get('rule'),
            tuple(sorted(c['column'] for c in source.get('from_columns',[]))))


def legacy_config(stats):
    """Recover previously imported settings from stored column statistics where possible."""
    columns=[]
    for column in stats:
        item={'column':column['column'],'type':column['type']}
        if column['type']=='rating':
            item.update(scale=[str(v['value']) for v in column.get('distribution',[])],
                        positive=[str(v) for v in column.get('positive',{}).get('options',[])],confirmed=True)
        if column['type']=='multiple':item['separator']=column.get('separator') or ','
        columns.append(item)
    return {'columns':columns}


def recompute(db,file,sheet,records,version,api):
    existing=[]
    for row in db.execute('SELECT * FROM records WHERE activity_id=?',(file['activity_id'],)):
        record=api.unpack(row);source=record['source']
        if source.get('file_id')==file['id'] and source.get('sheet_name')==sheet and 'survey' in source:
            existing.append(record)
    used=set()
    for record in records:
        record['source']['survey']['settings_version']=version
        previous=next((r for r in existing if r['id'] not in used and identity(r)==identity(record)),None)
        if previous is None:
            api.add_record(db,file['activity_id'],record);continue
        rid=previous['id'];used.add(rid)
        # Preserve the use decision for this same category/question. Changed
        # values still return to review before they can be reported.
        if previous['source'].get('survey', {}).get('sroi_adopted') is True:
            record['source']['survey']['sroi_adopted'] = True
        fields={**{k:v for k,v in previous['fields'].items() if k.startswith('custom_')},**record['fields']}
        api.validate_record({**record,'fields':fields},api.activity_fields(db,file['activity_id']))
        db.execute('UPDATE records SET title=?,fields_json=?,source_json=?,review_status="pending_review",updated_at=? WHERE id=?',
            (record['title'],json.dumps(fields,ensure_ascii=False),json.dumps(record['source'],ensure_ascii=False),api.now(),rid))
        db.execute('DELETE FROM review_decisions WHERE record_id=?',(rid,))
        db.execute('UPDATE impact_drafts SET version=version+1 WHERE record_id=?',(rid,))
        api.record_event(db,file['activity_id'],rid,'survey_record_updated',{'before':api.record_snapshot(previous),'settings_version':version},label=record['title'])
    for previous in existing:
        if previous['id'] in used:continue
        source=previous['source'];source['survey']['superseded_settings_version']=version
        db.execute('UPDATE records SET review_status="excluded",source_json=?,updated_at=? WHERE id=?',
            (json.dumps(source,ensure_ascii=False),api.now(),previous['id']))
        api.record_event(db,file['activity_id'],previous['id'],'survey_record_superseded',{'settings_version':version},label=previous['title'])


def _norm(header):
    return ''.join(str(header or '').split()).lower()


def earlier_config(db, file, columns):
    """Settings from an earlier questionnaire whose questions match these columns, so a repeated questionnaire does not
    have to be set up again. Questions are matched by header text; a rating keeps its order and positive answers only
    when it offers the same answers as before. Prefers the same activity, then the same project, then the most recent."""
    wanted = {_norm(c['header']): c for c in columns if not c.get('identity') and _norm(c.get('header'))}
    if len(wanted) < 2:
        return None
    activity = db.execute('SELECT project_id FROM activities WHERE id=?', (file['activity_id'],)).fetchone()
    project = activity['project_id'] if activity else ''
    rows = db.execute('''SELECT s.file_id,s.sheet_name,s.config_json,f.name AS file_name,f.activity_id,f.created_at,
                                a.activity_name,a.project_id,st.stats_json
                         FROM survey_settings s JOIN files f ON f.id=s.file_id JOIN activities a ON a.id=f.activity_id
                         JOIN survey_column_stats st ON st.file_id=s.file_id AND st.sheet_name=s.sheet_name
                         WHERE s.file_id<>? AND a.deleted_at='' ''', (file['id'],)).fetchall()
    best = None
    for row in rows:
        headers = {c['column']: _norm(c.get('header')) for c in json.loads(row['stats_json'])}
        old = {headers[c['column']]: c for c in json.loads(row['config_json'])['columns'] if headers.get(c['column'])}
        matched = [key for key in wanted if key in old]
        rank = (len(matched), row['activity_id'] == file['activity_id'], bool(project) and row['project_id'] == project, row['created_at'])
        if len(matched) * 2 >= len(wanted) and (best is None or rank > best[0]):
            best = (rank, row, old, matched)
    if not best:
        return None
    _, row, old, matched = best
    result = []
    for key in matched:
        column, entry = wanted[key], old[key]
        item = {'column': column['column'], 'type': entry['type']}
        if entry['type'] == 'rating':
            same = sorted(entry.get('scale') or []) == sorted(str(v) for v in column.get('scale') or [])
            if same:
                item.update(scale=list(entry['scale']), positive=list(entry.get('positive') or []), confirmed=True)
        if entry['type'] == 'multiple':
            item['separator'] = entry.get('separator') or ','
        result.append(item)
    return {'file_name': row['file_name'], 'sheet_name': row['sheet_name'], 'activity_name': row['activity_name'],
            'matched': len(matched), 'questions': len(wanted), 'columns': result}
