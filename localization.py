"""English presentation labels. Storage keys and raw user data stay unchanged."""
FIELD_LABELS = {"stakeholders":"Stakeholders","inputs":"Inputs","outputs":"Outputs","impact":"Impact","observations":"Observations","personnel_type":"Personnel type","personnel_role":"Role","participant_group":"Participant group","organization_name":"Organization / school","contribution_stage":"Contribution stage","personnel_count":"Personnel count","working_hours":"Working hours","total_person_hours":"Total person-hours","resource_item":"Resource item","resource_quantity":"Resource quantity","resource_unit":"Unit","participant_count":"Participant count","activity_duration_hours":"Activity duration (hours)","evaluation_method":"Evaluation method","quantitative_results":"Quantitative results","evaluation_notes":"Evaluation notes","evidence_reference":"Evidence reference","content_description":"Description / transcript","activity_name":"Activity name","project_name":"Project name","activity_date":"Activity date","notes":"Notes","title":"Record title"}
VALUE_LABELS = {"internal":"Internal","external":"External","before":"Before","during":"During","after":"After","questionnaire":"Questionnaire","interview":"Interview","other":"Other"}
SOURCE_LABELS = {"Excel 已存於本機。A 的轉換功能尚未串接，尚未擷取資料。":"Excel saved locally. The parser is not connected; no data was extracted.","素材已存於本機。C 的辨識功能尚未串接，未呼叫 AI 服務。":"Media saved locally. The extractor is not connected; no AI service was called.","接口處理失敗。原始檔已保留，未匯入不完整的紀錄。":"Processing failed. The original file is saved; no partial records were imported.","模擬示範資料":"Synthetic sample data","手動輸入":"Manual entry","Synthetic demo fixture":"Synthetic sample data"}


def field_label(key):
    return FIELD_LABELS.get(key, key.replace("_", " ").title())


def display_text(value, is_demo=False, field=None):
    if value is None or value == "":
        return "Not provided"
    if field in ("personnel_type", "contribution_stage", "evaluation_method"):
        return VALUE_LABELS.get(value, str(value))
    return str(value)
