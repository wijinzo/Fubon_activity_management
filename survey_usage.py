"""Which questionnaire content goes into the report. Chosen on the 報告 tab, under the slide cell it changes.

Questionnaire records are checked (confirmed) on the Data tab like any record; this is a separate, report-only choice
stored as source.survey.sroi_adopted on the record. It does not change the record's content, review status or citations.

- Stakeholders, Inputs and Outputs records inferred from a questionnaire go in unless they are turned off (False).
- Rating results are written as one line each in the Outputs cell ("課後問卷（…）：…正向回饋"). Without a choice for a
  worksheet, its representative questions are used (overall / satisfaction / recommendation, at most two), so a long
  questionnaire does not flood Outputs. Once any rating of a worksheet has a choice, only the chosen (True) ones go in.
- Rating results are never listed in the Impact cell: they are evidence for impact drafts, cited on the Impact page.
"""
import json
import re

CELLS = ('stakeholders', 'inputs', 'outputs')
REPRESENTATIVE = re.compile(r'整體|總體|滿意|推薦|overall|satisf|recommend', re.I)
MAX_DEFAULT = 2
_POSITIVE = re.compile(r'正向（[^）]*）([\d.]+%)（n=(\d+)）')


def is_survey(record):
    return isinstance(record.get('source', {}).get('survey'), dict)


def is_rating(record):
    return is_survey(record) and record['source']['survey'].get('rule') == 'rating_distribution'


def choice(record):
    value = record['source']['survey'].get('sroi_adopted') if is_survey(record) else None
    return value if type(value) is bool else None


def reportable(record):
    """Whether a record counts as report data (statistics, appendix, exports). Ratings always count as data; whether
    they are written into the Outputs cell is output_ratings()."""
    return not is_survey(record) or is_rating(record) or choice(record) is not False


def key(record):
    source = record.get('source', {})
    return source.get('file_id', ''), source.get('sheet_name', '')


def usable(record):
    return (record['review_status'] == 'confirmed' and not record.get('report_blocked')
            and (record.get('fields', {}).get('data_nature') or 'actual') == 'actual')


def question(record):
    text = str(record['source']['survey'].get('question') or record.get('title') or '')
    topic = re.search(r'\[(.+?)\]', text)
    return topic.group(1).split('─')[0] if topic else text


def rating_line(record):
    """The Outputs line of one rating result, or '' when it has no positive share."""
    match = _POSITIVE.search(str(record.get('fields', {}).get('quantitative_results') or ''))
    return f'- 課後問卷（{question(record)}）：{match.group(1)}正向回饋（n={match.group(2)}）。' if match else ''


def _default_ratings(ratings):
    """Representative questions of one worksheet when nothing was chosen for it."""
    return [r for r in ratings if REPRESENTATIVE.search(question(r))][:MAX_DEFAULT]


def output_ratings(activity):
    """Rating results written into the Outputs cell, in questionnaire order."""
    sheets = {}
    for record in activity['records']:
        if is_rating(record) and usable(record) and rating_line(record):
            sheets.setdefault(key(record), []).append(record)
    chosen = []
    for ratings in sheets.values():
        if any(choice(r) is not None for r in ratings):
            chosen += [r for r in ratings if choice(r) is True]
        else:
            chosen += _default_ratings(ratings)
    return chosen


def choices(activity, cell):
    """The questionnaire items that can be switched on or off for one slide cell, with the text each one adds."""
    if cell not in CELLS:
        return []
    used = {r['id'] for r in output_ratings(activity)} if cell == 'outputs' else set()
    items = []
    for record in activity['records']:
        if not is_survey(record) or record['review_status'] == 'excluded':
            continue
        source = record['source']
        base = {'id': record['id'], 'file_name': source.get('file_name') or '', 'sheet_name': source.get('sheet_name') or '',
                'ready': usable(record)}
        if cell == 'outputs' and is_rating(record) and rating_line(record):
            items.append({**base, 'kind': 'rating', 'text': rating_line(record)[2:], 'selected': record['id'] in used})
        elif record['category'] == cell and not is_rating(record):
            fields = record.get('fields', {})
            if cell == 'outputs' and all(fields.get(k) is None for k in ('participant_count', 'activity_duration_hours')):
                continue  # writes nothing into Outputs until a count or duration is filled in
            title = str(record.get('title') or '')
            name = str(source.get('activity_name') or '')
            if name and title.startswith(name + ' - '):
                title = title[len(name) + 3:]
            items.append({**base, 'kind': 'record', 'text': title, 'selected': choice(record) is not False})
    return items


def dispatch(db, method, path, body, api):
    """POST /api/activities/{id}/survey-usage  {"record_ids": [...], "adopted": bool}"""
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
    if any(not is_survey(r) or not (is_rating(r) or r['category'] in CELLS) for r in rows):
        raise api.RequestError('survey_usage.err.category')
    if enabled and any(not usable(r) for r in rows):
        raise api.RequestError('survey_usage.err.review')
    for record in rows:
        if choice(record) is enabled:
            continue
        source = record['source']
        source['survey']['sroi_adopted'] = enabled
        db.execute('UPDATE records SET source_json=? WHERE id=?',
                   (json.dumps(source, ensure_ascii=False), record['id']))
        api.record_event(db, aid, record['id'], 'survey_adopted' if enabled else 'survey_unadopted',
                         {'category': record['category'], 'adopted': enabled}, label=record['title'])
    return api.get_activity(db, aid)
