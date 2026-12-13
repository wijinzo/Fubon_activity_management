"""Document facts for report records. No model calls, implicit adoption or implicit confirmation."""
import hashlib
import json
import re

from localization import field_label, t

CATEGORY_FIELDS = {
    'stakeholders': ('organization_name', 'participant_group', 'audience', 'personnel_role', 'content_description'),
    'inputs': ('personnel_type', 'personnel_role', 'personnel_count', 'working_hours', 'total_person_hours',
               'resource_item', 'resource_quantity', 'resource_unit', 'financial_amount', 'currency', 'content_description'),
    'outputs': ('participant_group', 'organization_name', 'participant_count', 'unique_participant_count',
                'registration_count', 'response_count', 'activity_duration_hours', 'session_count',
                'output_item', 'output_quantity', 'output_unit', 'content_description'),
}
INTEGER_FIELDS = {'personnel_count', 'participant_count', 'unique_participant_count', 'registration_count', 'response_count', 'session_count'}
NUMBER_FIELDS = INTEGER_FIELDS | {'working_hours', 'total_person_hours', 'resource_quantity', 'financial_amount', 'activity_duration_hours', 'output_quantity'}
SCOPE_FIELDS = ('activity_name', 'activity_date', 'reporting_period', 'subject', 'measure', 'coverage')
NATURES = ('actual', 'planned', 'unclear')


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def item_key(item):
    return digest({k: item[k] for k in ('category', 'title', 'nature', 'fields', 'scope', 'quote', 'page')})


def extraction_schema():
    fields = {key: {'type': ['integer' if key in INTEGER_FIELDS else 'number' if key in NUMBER_FIELDS else 'string', 'null']}
              for key in dict.fromkeys(k for values in CATEGORY_FIELDS.values() for k in values)}
    return {'type': 'array', 'items': {'type': 'object', 'additionalProperties': False,
        'required': ['category', 'title', 'nature', 'fields', 'scope', 'quote'], 'properties': {
            'category': {'type': 'string', 'enum': list(CATEGORY_FIELDS)}, 'title': {'type': 'string'},
            'nature': {'type': 'string', 'enum': list(NATURES)},
            'fields': {'type': 'object', 'additionalProperties': False, 'required': list(fields), 'properties': fields},
            'scope': {'type': 'object', 'additionalProperties': False, 'required': list(SCOPE_FIELDS),
                      'properties': {k: {'type': ['string', 'null']} for k in SCOPE_FIELDS}},
            'quote': {'type': 'string'}}}}


def validate_items(items, api, skipped=None):
    """Checked report items. With a `skipped` list (model output), an item that fails is left out and its reason
    appended there, so one bad item never fails a whole scan; an amount without a currency is kept as a description."""
    if not isinstance(items, list) or len(items) > 100:
        raise api.RequestError('document_report.err.items')
    result = []
    for raw in items:
        if skipped is None:
            result.append(_validate_item(raw, api, False))
            continue
        try:
            result.append(_validate_item(raw, api, True))
        except api.RequestError as error:
            skipped.append(str(error))
    return result


def _validate_item(raw, api, lenient):
    if not isinstance(raw, dict) or raw.get('category') not in CATEGORY_FIELDS or raw.get('nature') not in NATURES:
        raise api.RequestError('document_report.err.items')
    category = raw['category']; fields = raw.get('fields'); scope = raw.get('scope', {})
    if not isinstance(fields, dict) or not isinstance(scope, dict) or set(scope) - set(SCOPE_FIELDS):
        raise api.RequestError('document_report.err.items')
    all_fields = {k for values in CATEGORY_FIELDS.values() for k in values}
    if set(fields) - all_fields or any(v is not None and k not in CATEGORY_FIELDS[category] for k, v in fields.items()):
        raise api.RequestError('document_report.err.items')
    fields = {k: v for k, v in fields.items() if v is not None and v != ''}
    title = api.clean_text(raw.get('title', ''), 'title', 180, True)
    quote = api.clean_text(raw.get('quote', ''), 'quote', 1500, True)
    page = raw.get('page', 1)
    if type(page) is not int or not 1 <= page <= 10:
        raise api.RequestError('document_report.err.items')
    if fields.get('financial_amount') is not None and not fields.get('currency'):
        if not lenient:
            raise api.RequestError('document_report.err.currency')
        # 元 alone does not say which currency: keep the amount as text for a person to complete.
        amount = fields.pop('financial_amount')
        note = str(t('document_report.amount_no_currency', amount=f'{amount:,}' if isinstance(amount, (int, float)) else str(amount)))
        fields['content_description'] = f"{fields['content_description']}；{note}" if fields.get('content_description') else note
    api.validate_record({'category': category, 'title': title, 'fields': fields})
    for key, value in fields.items():
        if key not in NUMBER_FIELDS and not isinstance(value, str):
            raise api.RequestError('document_report.err.items')
        if key in NUMBER_FIELDS:
            if type(value) not in (int, float) or value < 0 or key in INTEGER_FIELDS and type(value) is not int:
                raise api.RequestError('document_report.err.items')
            # Every extracted number needs explicit numeric support. No invented totals or conversions.
            tokens = re.findall(r'(?<![\d.])\d+(?:\.\d+)?(?![\d.])', quote.replace(',', ''))
            if value not in [float(n) for n in tokens]:
                raise api.RequestError('proposal.err.quote')
    scope = {k: api.clean_text(v or '', k, 160) for k, v in scope.items()}
    if scope.get('activity_date'):
        api.activity_values({'activity_name': title, 'activity_date': scope['activity_date']})
    if fields.get('participant_count') is not None and scope.get('measure') not in ('attendances', 'online_attendances'):
        raise api.RequestError('document_report.err.measure')
    return dict(category=category, title=title, nature=raw['nature'], fields=fields, scope=scope, quote=quote, page=page)


def as_text(items):
    return '\n\n'.join(f"{field_label(i['category'])} · {field_label(i['nature'])} · {i['title']}\n"
                       + '\n'.join(f"{field_label(k)}: {v}" for k, v in i['fields'].items())
                       + f"\n{t('proposal.quote')}: {i['quote']} ({t('proposal.page', n=i['page'])})" for i in items)


def links(record):
    return record.get('source', {}).get('document_links', [])


def candidates(activity):
    out = []
    for file in activity.get('files', []):
        prep = file.get('preparation')
        if not prep or prep['purpose'] != 'document':
            continue
        for index, item in enumerate(prep['payload'].get('report_items', [])):
            key = item_key(item)
            adopted = [r['id'] for r in activity['records'] if r['review_status'] != 'excluded'
                       and any(s['file_id'] == file['id'] and s['key'] == key for s in links(r))]
            out.append({**item, 'key': key, 'file_id': file['id'], 'file_name': file['name'], 'index': index,
                        'revision': prep['revision'], 'review_status': prep['review_status'], 'record_ids': adopted})
    return out


def stale(record, activity):
    if not links(record):
        return False
    current = {(i['file_id'], i['key']): i for i in (activity['document_candidates'] if 'document_candidates' in activity else candidates(activity))}
    return any((s['file_id'], s['key']) not in current or current[s['file_id'], s['key']]['review_status'] != 'confirmed'
               for s in links(record))


def invalidate(db, file_id, api):
    file = db.execute('SELECT activity_id FROM files WHERE id=?', (file_id,)).fetchone()
    if not file:
        return
    # Any source edit reopens only records citing that source, even if its quotation stays the same.
    for row in db.execute('SELECT * FROM records WHERE activity_id=? AND review_status="confirmed"', (file['activity_id'],)):
        record = api.unpack(row)
        if any(s['file_id'] == file_id for s in links(record)):
            db.execute('UPDATE records SET review_status="pending_review",updated_at=? WHERE id=?', (api.now(), row['id']))
            api.record_event(db, file['activity_id'], row['id'], 'reopened', {'source_file_id': file_id})


def _scope(item, activity):
    scope = dict(item.get('scope') or {})
    fields = item['fields']
    if not scope.get('activity_name'):
        scope['activity_name'] = activity['activity_name']
    if not scope.get('subject'):
        scope['subject'] = fields.get('audience') or fields.get('participant_group') or fields.get('resource_item') or fields.get('output_item') or fields.get('personnel_role') or ''
    return {k: str(v or '').strip() for k, v in scope.items()}


def comparisons(activity):
    """Use the existing conflict-card contract, including original quotes and stable content identities."""
    docs = activity['document_candidates'] if 'document_candidates' in activity else candidates(activity); entries = []
    records = {r['id']: r for r in activity['records']}
    def consistent_ids(item):
        def matches(rid):
            source_only = any(s['file_id'] == item['file_id'] and s['key'] == item['key'] and s.get('mode') == 'link' for s in links(records[rid]))
            return all(records[rid]['fields'].get(k) == v or source_only and records[rid]['fields'].get(k) in (None, '') for k, v in item['fields'].items())
        return [rid for rid in item['record_ids'] if matches(rid)
                and (records[rid]['fields'].get('data_nature') or 'actual') == item['nature']]
    adopted_ids = {rid for item in docs for rid in consistent_ids(item)}
    for item in docs:
        entries.append({**item, 'record_ids': consistent_ids(item), '_document': True, 'scope': _scope(item, activity)})
    for record in activity['records']:
        if record['review_status'] == 'excluded' or record['category'] not in CATEGORY_FIELDS or record['id'] in adopted_ids:
            continue
        source = record.get('source') or {}; fields = record['fields']
        entries.append({'category': record['category'], 'nature': (fields.get('data_nature') or 'actual'), 'fields': fields,
                        'scope': _scope({'scope': {k: source.get(k) or fields.get(k) for k in SCOPE_FIELDS}, 'fields': fields}, activity),
                        'record_ids': [record['id']], 'title': record['title'], 'file_id': source.get('file_id'),
                        'quote': '', 'page': None, 'key': record['id'], '_document': False})
    out = []
    for pos, a in enumerate(entries):
        for b in entries[pos+1:]:
            if not (a['_document'] or b['_document']) or a['category'] != b['category'] or a['nature'] != b['nature']:
                continue
            if set(a['record_ids']) & set(b['record_ids']):
                continue
            sa, sb = a['scope'], b['scope']
            if any(sa.get(k) and sb.get(k) and sa[k] != sb[k] for k in SCOPE_FIELDS):
                continue
            # Different materials, roles, currencies, schools, or delivered items are independent rows.
            identity = ('resource_item', 'resource_unit', 'currency', 'output_item', 'output_unit', 'personnel_type')
            if any(a['fields'].get(k) and b['fields'].get(k) and a['fields'][k] != b['fields'][k] for k in identity):
                continue
            shared = {k for k in a['fields'].keys() & b['fields'].keys() if k not in ('content_description', 'data_nature')
                      and a['fields'][k] not in (None, '') and b['fields'][k] not in (None, '')}
            descriptions = [i['fields'].get('content_description') for i in (a, b)]
            if all(descriptions) and (descriptions[0] == descriptions[1] or not shared and sa.get('subject') and sa.get('subject') == sb.get('subject')):
                shared.add('content_description')
            differing = sorted(k for k in shared if a['fields'][k] != b['fields'][k])
            meaningful = shared - {'currency', 'resource_unit', 'output_unit', 'personnel_type'}
            duplicate = bool(meaningful) and not differing
            if not differing and not duplicate:
                continue
            certain = bool(sa.get('activity_name') and sa.get('activity_name') == sb.get('activity_name')
                           and ((sa.get('activity_date') and sa.get('activity_date') == sb.get('activity_date'))
                                or (sa.get('reporting_period') and sa.get('reporting_period') == sb.get('reporting_period')))
                           and sa.get('subject') and sa.get('subject') == sb.get('subject'))
            if any(k in NUMBER_FIELDS for k in shared):
                certain = certain and bool(sa.get('coverage') and sa.get('coverage') == sb.get('coverage'))
            if 'participant_count' in shared:
                certain = certain and bool(sa.get('measure') and sa.get('measure') == sb.get('measure'))
            if any(k in ('organization_name', 'personnel_role', 'participant_group', 'audience', 'content_description') for k in differing):
                certain = False  # Multiple organizations/roles may coexist; ask about scope rather than reject one.
            fields = differing or sorted(shared)
            def display(item):
                ref = {'document_key': item['key'], 'file_id': item['file_id']} if item['_document'] else {'record_id': item['record_ids'][0]}
                if item['_document'] and item['record_ids']:
                    ref['record_id'] = item['record_ids'][0]
                measures = {'attendances':'count_unit.attended.each','online_attendances':'count_unit.online.each','people':'count_unit.attended.once','registrations':'count_unit.registered.each','responses':'count_unit.responses.each'}
                scope_text = ' · '.join(dict.fromkeys(str(t(measures[v])) if k == 'measure' and v in measures else v for k, v in item['scope'].items() if v))
                return {'ref': ref, 'value': ' · '.join(f"{field_label(k)}: {item['fields'][k]}" for k in fields if k in item['fields']),
                        'title': item['title'], 'file_id': item['file_id'], 'quote': item['quote'],
                        'location': ' · '.join(x for x in (item.get('file_name'), str(t('proposal.page', n=item['page'])) if item['page'] else '', scope_text) if x),
                        'nature': item['nature'], 'record_ids': item['record_ids']}
            rule = 'document_duplicate' if duplicate else 'document_value' if certain else 'document_scope'
            out.append({'kind': 'row' if duplicate or not certain else 'value', 'rule': rule, 'document_report': True,
                        'field': fields[0], 'fields': fields, 'category': a['category'],
                        'message': str(t('document_report.'+rule)), 'items': [display(a), display(b)],
                        'source_reviewed': any(i.get('_document') and i.get('review_status') == 'confirmed' for i in (a, b))})
    return out


def set_eligibility(activity):
    for record in activity['records']:
        record['document_sources_stale'] = stale(record, activity)
        record['report_blocked'] = bool(record['document_sources_stale'])
    by_id = {r['id']: r for r in activity['records']}
    for conflict in activity.get('conflicts', []):
        if not conflict.get('document_report') or not conflict.get('source_reviewed'):
            continue
        decision = conflict.get('decision')
        for index, item in enumerate(conflict['items']):
            blocked = conflict['open'] or decision and decision['decision'] == 'adopt' and index != decision['choice']
            if blocked:
                for rid in item.get('record_ids', []):
                    if rid in by_id:
                        by_id[rid]['report_blocked'] = True


def report_actual(record):
    import survey_usage
    return survey_usage.reportable(record) and not record.get('report_blocked') and (record.get('fields', {}).get('data_nature') or 'actual') == 'actual'


def check_confirmation(record, activity, api):
    if record['fields'].get('data_nature') == 'unclear' or any(s['nature'] != (record['fields'].get('data_nature') or 'actual') for s in links(record)):
        raise api.RequestError('document_report.err.nature')
    if record.get('document_sources_stale'):
        raise api.RequestError('document_report.err.stale', 409)
    if record.get('report_blocked'):
        raise api.RequestError('document_report.err.conflicts', 409)


def adopt(db, file_id, body, api):
    file = db.execute('SELECT * FROM files WHERE id=?', (file_id,)).fetchone()
    if not file:
        raise api.RequestError('err.file_not_found', 404)
    activity = api.get_activity(db, file['activity_id'])
    item = next((i for i in activity['document_candidates'] if i['file_id'] == file_id and i['key'] == body.get('key')), None)
    if not item or type(body.get('revision')) is not int or body['revision'] != item['revision']:
        raise api.RequestError('prep.err.changed', 409)
    if item['review_status'] != 'confirmed':
        raise api.RequestError('proposal.err.confirm_first')
    kind = body.get('target'); rid = body.get('record_id')
    record = next((r for r in activity['records'] if r['id'] == rid), None) if rid else None
    if kind not in ('new', 'link', 'update') or kind != 'new' and (not record or record['category'] != item['category'] or record['review_status'] == 'excluded'):
        raise api.RequestError('document_report.err.target')
    if item['record_ids'] and (kind == 'new' or rid not in item['record_ids']):
        raise api.RequestError('document_report.err.duplicate', 409)
    related = [c for c in activity['conflicts'] if c.get('document_report') and any(
        x['ref'].get('document_key') == item['key'] and x['file_id'] == file_id for x in c['items'])]
    for conflict in related:
        if conflict['open']:
            raise api.RequestError('document_report.err.conflicts', 409)
        decision = conflict.get('decision')
        if decision and decision['decision'] == 'adopt':
            chosen = conflict['items'][decision['choice']]
            chose_this = chosen['ref'].get('document_key') == item['key'] and chosen['file_id'] == file_id
            corroborates_chosen_record = kind == 'link' and chosen['ref'].get('record_id') == rid and conflict['rule'] == 'document_duplicate'
            if not chose_this and not corroborates_chosen_record:
                raise api.RequestError('document_report.err.conflicts', 409)
    if item['nature'] == 'unclear':
        raise api.RequestError('document_report.err.nature')
    if record and record['fields'].get('data_nature', 'actual') != item['nature']:
        raise api.RequestError('document_report.err.nature')
    before = record['fields'] if record else {}
    fields = {**before, **item['fields'], 'data_nature': item['nature']} if kind != 'link' else before
    changes = api.field_changes(before, fields)
    state = {'item': item, 'target': kind, 'record': {k:record[k] for k in ('id', 'fields', 'source', 'review_status', 'updated_at')} if record else None,
             'decisions': [{k:c.get(k) for k in ('key', 'decision')} for c in related]}
    fingerprint = digest(state)
    previous_links = links(record) if record else []
    current_keys = {i['key'] for i in activity['document_candidates'] if i['file_id'] == file_id}
    replaced_sources = [s for s in previous_links if kind == 'update' and s['file_id'] == file_id and
                        (s['scope'] == item['scope'] or s['key'] not in current_keys)]
    if body.get('confirmed') is not True:
        return {'fingerprint': fingerprint, 'title': item['title'], 'category': item['category'], 'nature': item['nature'],
                'changes': changes, 'quote': item['quote'], 'page': item['page'], 'file_name': file['name'], 'target': kind,
                'target_title': record['title'] if record else item['title'], 'scope': item['scope'], 'replaced_sources': replaced_sources}
    if body.get('fingerprint') != fingerprint:
        raise api.RequestError('prep.err.changed', 409)
    snapshot = {k: item[k] for k in ('key', 'file_id', 'file_name', 'revision', 'index', 'category', 'nature', 'fields', 'scope', 'quote', 'page')}
    snapshot['mode'] = kind
    source = dict(record['source']) if record else {'kind': 'document_report', 'file_id': file_id, 'label': file['name'], **item['scope']}
    # Updating explicitly replaces older quotations of this document and scope; history keeps the old snapshot.
    if kind == 'update' and source.get('kind') == 'document_report':
        source.update({k:item['scope'].get(k, '') for k in SCOPE_FIELDS})
    source['document_links'] = [s for s in previous_links if s not in replaced_sources and not (s['file_id'] == file_id and s['key'] == item['key'])] + [snapshot]
    if record:
        api.validate_record({'category': record['category'], 'title': record['title'], 'fields': fields, 'source': source}, activity['custom_fields'])
        db.execute('UPDATE records SET fields_json=?,source_json=?,review_status="pending_review",updated_at=? WHERE id=?',
                   (json.dumps(fields, ensure_ascii=False), json.dumps(source, ensure_ascii=False), api.now(), rid))
        api.record_event(db, activity['id'], rid, 'edited', {'changes': changes, 'document_source': snapshot, 'previous_document_sources': previous_links})
    else:
        rid = api.add_record(db, activity['id'], {'category': item['category'], 'title': item['title'], 'fields': fields, 'source': source})
    db.execute('INSERT OR IGNORE INTO evidence_links(record_id,file_id) VALUES (?,?)', (rid, file_id))
    return {'activity': api.get_activity(db, activity['id']), 'record_id': rid}


def dispatch(db, method, path, body, api):
    remove = re.fullmatch(r'/api/records/(rec_[a-f0-9]+)/document-source-remove', path)
    if remove:
        if method != 'POST': raise api.RequestError('err.method_not_supported', 405)
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT * FROM records WHERE id=?', (remove[1],)).fetchone()
        if not row: raise api.RequestError('err.record_not_found', 404)
        record = api.unpack(row)
        selected = next((s for s in links(record) if s['file_id'] == body.get('file_id') and s['key'] == body.get('key')), None)
        if not selected: raise api.RequestError('document_report.err.target')
        fingerprint = digest({'record': dict(row), 'source': selected})
        if body.get('confirmed') is not True:
            return {'fingerprint': fingerprint, 'source': selected, 'title': record['title']}
        if body.get('fingerprint') != fingerprint: raise api.RequestError('prep.err.changed', 409)
        source = dict(record['source']); source['document_links'] = [s for s in links(record) if s != selected]
        if not source['document_links'] and source.get('kind') == 'document_report':
            source.update(kind='manual', label=str(t('source.manual', 'en')))
        db.execute('UPDATE records SET source_json=?,review_status="pending_review",updated_at=? WHERE id=?',
                   (json.dumps(source, ensure_ascii=False), api.now(), row['id']))
        api.record_event(db, row['activity_id'], row['id'], 'edited', {'removed_document_source': selected})
        return api.get_activity(db, row['activity_id'])
    match = re.fullmatch(r'/api/files/(file_[a-f0-9]+)/report-adopt', path)
    if not match:
        return None
    if method != 'POST':
        raise api.RequestError('err.method_not_supported', 405)
    db.execute('BEGIN IMMEDIATE')
    if 'selections' in body:
        selections = body['selections']
        if not isinstance(selections, list) or not 1 <= len(selections) <= 100 or any(not isinstance(s, dict) for s in selections):
            raise api.RequestError('document_report.err.items')
        if len({s.get('key') for s in selections}) != len(selections):
            raise api.RequestError('document_report.err.duplicate')
        previews = [adopt(db, match[1], {**s, 'confirmed': False}, api) for s in selections]
        fingerprint = digest(previews)
        if body.get('confirmed') is not True:
            return {'fingerprint': fingerprint, 'previews': previews}
        if body.get('fingerprint') != fingerprint:
            raise api.RequestError('prep.err.changed', 409)
        ids = []
        for selection in selections:
            # Recheck after earlier items; a failure rolls back the complete batch.
            preview = adopt(db, match[1], {**selection, 'confirmed': False}, api)
            result = adopt(db, match[1], {**selection, 'confirmed': True, 'fingerprint': preview['fingerprint']}, api)
            ids.append(result['record_id'])
        return {'activity': result['activity'], 'record_ids': ids}
    return adopt(db, match[1], body, api)
