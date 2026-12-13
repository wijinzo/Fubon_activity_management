"""Questionnaire verification and adoption are independent; reuse existing record IDs.

The optional source.survey.sroi_adopted flag is an explicit use decision for that
record's category. Missing flags, including legacy imports, mean not adopted.
Changing use does not change source content/review/revision or invalidate citations.
"""
import json
import re

CATEGORIES = ('stakeholders', 'inputs', 'outputs', 'impact')


def is_survey(record):
    return isinstance(record.get('source', {}).get('survey'), dict)


def adopted(record):
    return is_survey(record) and record['source']['survey'].get('sroi_adopted') is True


def reportable(record):
    return not is_survey(record) or adopted(record)


def key(record):
    source = record.get('source', {})
    return source.get('file_id', ''), source.get('sheet_name', '')


def output_ratings(activity):
    """Ratings used by an adopted Outputs item from this exact worksheet."""
    keys = {key(r) for r in activity['records'] if r['category'] == 'outputs' and adopted(r)
            and r['review_status'] == 'confirmed' and not r.get('report_blocked')
            and (r.get('fields', {}).get('data_nature') or 'actual') == 'actual'}
    return [r for r in activity['records'] if is_survey(r) and key(r) in keys
            and r['source']['survey'].get('rule') == 'rating_distribution'
            and r['review_status'] == 'confirmed' and not r.get('report_blocked')
            and (r.get('fields', {}).get('data_nature') or 'actual') == 'actual']


def dispatch(db, method, path, body, api):
    match = re.fullmatch(r'/api/activities/(act_[a-f0-9]+)/survey-usage', path)
    if not match:
        return None
    if method != 'POST':
        raise api.RequestError('err.method_not_supported', 405)
    enabled = body.get('adopted')
    if type(enabled) is not bool:
        raise api.RequestError('survey_usage.err.request')
    aid = match[1]
    activity = api.get_activity(db, aid)
    ids, _ = api.validate_record_selection(db, aid, body)
    wanted = set(ids)
    rows = [r for r in activity['records'] if r['id'] in wanted]
    # Validate the entire selection before writing anything.
    if any(not is_survey(r) or r['category'] not in CATEGORIES for r in rows):
        raise api.RequestError('survey_usage.err.category')
    if enabled and any(r['review_status'] != 'confirmed' or r.get('report_blocked') for r in rows):
        raise api.RequestError('survey_usage.err.review')
    for record in rows:
        if adopted(record) == enabled:
            continue
        source = record['source']
        source['survey']['sroi_adopted'] = enabled
        db.execute('UPDATE records SET source_json=? WHERE id=?',
                   (json.dumps(source, ensure_ascii=False), record['id']))
        api.record_event(db, aid, record['id'], 'survey_adopted' if enabled else 'survey_unadopted',
                         {'category': record['category'], 'adopted': enabled}, label=record['title'])
    return api.get_activity(db, aid)
