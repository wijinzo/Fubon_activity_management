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
