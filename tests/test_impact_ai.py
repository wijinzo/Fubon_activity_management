"""AI-assisted Impact drafting and integration. Synthetic data; the OpenAI call is a mocked opener (no network)."""
import io
import json
import os
import re
import unittest
from unittest.mock import patch

import env_config
import impact_ai
import impact_workflow
import server
import test_survey

SECRET = "sk-test-NEVER-SHOWN-123"
HEADER = ["時間戳記", "姓名", "整體滿意度", "這次學到什麼？", "想和我們說的話"]
ROWS = [
    [46319.60, "王小明", "非常滿意", "學到很多拍攝鏡頭的方式，跟美麗一起來", "謝謝，聯絡 a@b.com"],
    [46319.61, "陳美麗", "滿意", "第一次認識影展，很有收穫", "電話 0912-345-678"],
    [46319.62, "林大華", "非常滿意", "知道怎麼看懂電影的觀點", "小明推薦我來"],
    [46319.63, "Person D", "普通", "認識不同國家的文化", "希望場次更多"],
]


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FakeOpenAI:
    """Records every request; answers with a draft built from the evidence it was sent."""

    def __init__(self, content=None):
        self.requests, self.content = [], content

    def __call__(self, request, timeout=None):
        body = json.loads(request.data)
        self.requests.append({"body": body, "headers": dict(request.headers)})
        content = self.content(body) if callable(self.content) else self.content
        if content is None:
            content = self.default(body)
        payload = {"model": "gpt-4o-mini-test", "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(content, ensure_ascii=False)}}],
                   "usage": {"prompt_tokens": 1000, "completion_tokens": 100, "total_tokens": 1100}}
        return FakeResponse(json.dumps(payload).encode())

    @staticmethod
    def answers(body):
        user = body["messages"][1]["content"]
        return re.findall(r"^\[(S\d+)\] R\d+（\w+）：(.+)$", user, re.M), user

    def default(self, body):
        answers, user = self.answers(body)
        stats = re.search(r"^\[(S\d+)\]（[^）]*整體滿意度[^）]*）", user, re.M) or re.search(r"^\[(S\d+)\]", user, re.M)
        label, answer = answers[0]
        sentences = [{"text": f"填答者表示「{answer[:8]}」，{answer[:12]}。", "evidence": [label], "basis": answer[:12]},
                     {"text": "整體滿意度以非常滿意為多數。", "evidence": [stats.group(1)], "basis": "非常滿意"}]
        if body["response_format"]["json_schema"]["name"] == "impact_final":
            return {"impacts": [{"heading": "青少年學習收穫", "sentences": sentences, "limitations": "活動當下自評。", "drafts": ["D1", "D2"]}]}
        return {"heading": "學會觀看電影的新方式", "sentences": sentences, "limitations": "自評，非長期改變。"}


class ImpactAITests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_survey.QuestionnaireUploadTests()
        self.fixture.setUp()
        self.call, self.aid = self.fixture.call, self.fixture.aid
        self.env = patch.dict(os.environ, {"FIELDNOTE_ENV_FILE": str(server.DATA / "missing.env"), "OPENAI_API_KEY": SECRET})
        self.env.start()
        env_config.reload()
        self.fake = FakeOpenAI()
        self.opener = patch.object(impact_ai, "OPENER", self.fake)
        self.opener.start()

    def tearDown(self):
        self.opener.stop()
        self.env.stop()
        env_config.reload()
        self.fixture.tearDown()

    def import_survey(self, confirm=True):
        activity = self.fixture.upload([HEADER] + ROWS, purpose="survey")[0]["json"]
        fid = activity["files"][0]["id"]
        sheet = self.call(f"/api/files/{fid}/survey")["json"]["sheets"][0]
        activity = self.call(f"/api/files/{fid}/survey", "POST", {"sheet_name": sheet["name"], **test_survey.confirmed_config(sheet)})["json"]
        if confirm:
            ids = [r["id"] for r in activity["records"]]
            activity = self.call(f"/api/activities/{self.aid}/confirm", "POST", {"record_ids": ids})["json"]
        return fid, activity

    def generate(self, name="學習收穫", **extra):
        return self.call(f"/api/activities/{self.aid}/impact-generate", "POST",
                         {"action": "draft", "confirmed": True, "topic": {"name": name}, **extra})

    def context(self, **kwargs):
        with server.connect() as db:
            activity = server.get_activity(db, self.aid)
            return impact_ai.build_context(db, server, activity, {"name": "學習收穫", "query": impact_ai.BUILTIN_TOPICS[0]["query"]}, **kwargs)

    # ---- masking
    def test_masker_masks_full_and_given_names_and_patterns(self):
        masker = impact_ai.Masker(["王小明", "Person D", "row3"])
        text = masker.mask("王小明和小明、Person D，mail a@b.com，電話 0912-345-678，https://x.y，@handle_1，A123456789，1234567")
        self.assertNotIn("小明", text)
        self.assertNotIn("Person D", text)
        for token in ("[姓名]", "[email]", "[電話]", "[網址]", "[帳號]", "[身分證]", "[號碼]"):
            self.assertIn(token, text)
        self.assertEqual(masker.counts["[姓名]"], 3)

    def test_names_from_identity_columns_are_masked_in_sent_payload(self):
        self.import_survey()
        preview = self.call(f"/api/activities/{self.aid}/impact-generate", "POST", {"action": "preview", "topics": [{"name": "學習收穫"}]})["json"]
        self.assertGreaterEqual(preview["masked"].get("[姓名]", 0), 2)  # 美麗 and 小明 inside answers
        self.assertEqual(preview["mode"], "whole")
        self.assertTrue(any(g["sheet"] == "表單回覆" for g in preview["groups"]))
        self.assertEqual(self.fake.requests, [])  # preview sends nothing
        self.assertEqual(self.generate()["status"], "200 OK")
        sent = json.dumps(self.fake.requests[0]["body"]["messages"], ensure_ascii=False)
        for raw in ("王小明", "小明", "陳美麗", "美麗", "林大華", "a@b.com", "0912-345-678"):
            self.assertNotIn(raw, sent)
        self.assertIn("[姓名]", sent)
        with server.connect() as db:
            stored = db.execute("SELECT masked_messages_json FROM impact_ai_runs").fetchone()[0]
            extras = db.execute("SELECT extras_json FROM impact_ai_drafts").fetchone()[0]
        self.assertEqual(json.loads(stored), self.fake.requests[0]["body"]["messages"])
        for raw in ("王小明", "小明", "陳美麗"):
            self.assertNotIn(raw, stored + extras)

    def test_missing_original_warns_that_names_cannot_be_masked(self):
        self.import_survey()
        for path in (server.DATA / "uploads").glob("*.xlsx"):
            path.unlink()
        preview = self.call(f"/api/activities/{self.aid}/impact-generate", "POST", {"action": "preview", "topics": [{"name": "學習收穫"}]})["json"]
        self.assertTrue(any("原始檔不存在" in w for w in preview["warnings"]))  # default zh-TW

    # ---- context selection
    def test_whole_and_retrieval_modes_and_summaries_always_included(self):
        self.import_survey()
        whole = self.context()
        self.assertEqual(whole["mode"], "whole")
        stats = {i["key"] for i in whole["labels"].values() if i["kind"] == "statistics"}
        self.assertTrue(stats)
        retrieved = self.context(budget=len(whole["evidence"]) - 40)
        self.assertEqual(retrieved["mode"], "retrieved")
        self.assertEqual(retrieved["retrieval"]["retriever"], "bm25-char-bigram")
        sent = {i["key"] for i in retrieved["labels"].values()}
        self.assertTrue(stats <= sent)
        self.assertLess(len(sent), len(whole["labels"]))
        self.assertTrue(retrieved["retrieval"]["top"])

    def test_questionnaire_sized_evidence_uses_default_retrieval_without_api(self):
        self.import_survey()
        ids = []
        for number in range(12):
            title = f"Synthetic learning observation {number}"
            activity = self.call(f"/api/activities/{self.aid}/records", "POST", {
                "category": "observations", "title": title,
                "fields": {"content_description": "學習電影與文化的不同觀點。" * 70},
                "source": {"kind": "manual", "label": "Synthetic retrieval trial"},
            })["json"]
            ids.append(next(r["id"] for r in activity["records"] if r["title"] == title))
        self.call(f"/api/activities/{self.aid}/confirm", "POST", {"record_ids": ids})
        whole = self.context(budget=60000)
        retrieved = self.context()
        self.assertGreater(len(whole["evidence"]), 10000)
        self.assertEqual(whole["mode"], "whole")
        self.assertEqual(retrieved["mode"], "retrieved")
        self.assertEqual(retrieved["retrieval"]["retriever"], "bm25-char-bigram")
        self.assertLess(len(retrieved["labels"]), len(whole["labels"]))
        fixed = {i["key"] for i in whole["labels"].values() if i["kind"] in impact_ai.FIXED_PURPOSES}
        self.assertTrue(fixed <= {i["key"] for i in retrieved["labels"].values()})
        self.assertEqual(self.fake.requests, [])

    def test_tree_exclusion_is_respected_but_statistics_are_kept(self):
        fid, _ = self.import_survey()
        sources = self.call(f"/api/activities/{self.aid}/impact-sources")["json"]["sources"]
        excluded = {s["key"] for s in sources if s["group"]["column_label"] == "想和我們說的話"}
        self.assertTrue(any(k.startswith("response:") for k in excluded))
        keep = [s["key"] for s in sources if s["key"] not in excluded]
        context = self.context(source_keys=keep)
        sent = {i["key"] for i in context["labels"].values()}
        self.assertFalse({k for k in excluded if k.startswith("response:")} & sent)
        self.assertIn(f"stats:{fid}:表單回覆:4", sent)  # numbers of the unchecked column are still sent
        self.assertNotIn("希望場次更多", context["evidence"])

    def test_unconfirmed_sources_are_not_sent_by_default(self):
        self.import_survey(confirm=False)
        self.assertEqual(self.context()["labels"], {})
        self.assertTrue(self.context(include_unconfirmed=True)["labels"])
        self.assertTrue(self.generate()["status"].startswith("400"))

    # ---- verification
    def labels(self):
        return {"S1": {"key": "response:f:s:D2", "text": "Question: 學到什麼\nAnswer: 學到很多拍攝鏡頭的方式"},
                "S2": {"key": "stats:f:s:2", "text": "整體滿意度\n非常滿意 2（50%）；滿意 1"}}

    def test_every_verification_flag(self):
        sentences = [
            {"text": "填答者學到很多拍攝鏡頭的方式。", "evidence": ["S1"], "basis": "學到很多拍攝鏡頭的方式"},
            {"text": "沒有引用的句子。", "evidence": [], "basis": ""},
            {"text": "只引用範例的句子。", "evidence": ["EX1"], "basis": ""},
            {"text": "非常滿意有 3 人（75%）。", "evidence": ["S2", "S9", "EX2"], "basis": "非常滿意 2（50%）"},
            {"text": "有人說「完全不同的話」。", "evidence": ["[S1]"], "basis": "根本不存在的段落"},
            {"text": "參與者的視野因此大幅拓展並改變人生。", "evidence": ["response:f:s:D2"], "basis": "學到很多拍攝鏡頭的方式"},
        ]
        kept, dropped = impact_ai.verify_sentences(sentences, self.labels())
        self.assertEqual(len(dropped), 2)
        self.assertEqual(dropped[1]["flags"], ["example_cited"])
        self.assertEqual(kept[0]["flags"], [])
        self.assertEqual(kept[0]["severity"], "ok")
        self.assertEqual(set(kept[1]["flags"]), {"example_cited", "unknown_labels", "unverified_numbers"})
        self.assertEqual(kept[1]["severity"], "error")
        self.assertEqual(kept[1]["keys"], ["stats:f:s:2"])
        self.assertIn("3", kept[1]["messages"][2])
        self.assertEqual(set(kept[2]["flags"]), {"unverified_quotes", "basis_not_found"})
        hinted, _ = impact_ai.verify_sentences([{"text": "滿意。", "evidence": ["S1"], "basis": "非常滿意 2（50%）"}], self.labels())
        self.assertIn("未引用", hinted[0]["messages"][-1])
        self.assertIn("not cited", impact_ai.flag_messages(hinted[0]["flags"], hinted[0]["flag_details"], hinted[0]["hint_location"], "en")[-1])
        self.assertEqual(kept[3]["flags"], ["large_rewrite"])
        self.assertEqual(kept[3]["keys"], ["response:f:s:D2"])  # full keys map back to labels
        text, order = impact_ai.compose(kept)
        self.assertEqual(order, ["response:f:s:D2", "stats:f:s:2"])
        self.assertTrue(text.startswith("填答者學到很多拍攝鏡頭的方式。[1]"))
        self.assertIn("（75%）。[2]", text)

    def test_inline_labels_and_quoted_basis_are_normalised(self):
        kept, _ = impact_ai.verify_sentences([
            {"text": "填答者學到很多拍攝鏡頭的方式（S1）。", "evidence": [], "basis": "「學到很多拍攝鏡頭的方式。」"},
            {"text": "非常滿意為多數 (S2, EX1)。", "evidence": ["S2"], "basis": "非常滿意 2（50%）"}], self.labels())
        self.assertEqual(kept[0]["text"], "填答者學到很多拍攝鏡頭的方式。")  # label inside the prose becomes a citation
        self.assertEqual((kept[0]["keys"], kept[0]["flags"]), (["response:f:s:D2"], []))
        self.assertEqual(kept[1]["text"], "非常滿意為多數。")
        self.assertEqual(kept[1]["flags"], ["example_cited"])  # an inline example label is still an error

    def test_style_examples_are_never_citable(self):
        self.import_survey()
        self.fake.content = lambda body: {"heading": "範例", "limitations": "", "sentences": [
            {"text": "從被動觀影到主動選擇和親近影展。", "evidence": ["EX1"], "basis": "主動選擇"}]}
        result = self.generate()["json"]
        self.assertFalse(result["saved"])
        self.assertEqual(result["dropped"][0]["flags"], ["example_cited"])
        user = self.fake.requests[0]["body"]["messages"][1]["content"]
        self.assertIn("[EX1]", user)
        self.assertIn("不可引用", user)
        examples = self.call("/api/impact-examples")["json"]["examples"]
        self.assertEqual(len(examples), len(impact_ai.SEED_EXAMPLES))  # seeded examples
        sources = self.call(f"/api/activities/{self.aid}/impact-sources")["json"]["sources"]
        self.assertFalse(any(e["explanation"] in s["text"] for e in examples for s in sources))

    # ---- saving
    def test_draft_saved_with_valid_citations_then_stale_after_source_change(self):
        self.import_survey()
        result = self.generate()
        self.assertEqual(result["status"], "200 OK")
        body = result["json"]
        self.assertTrue(body["saved"])
        self.assertNotIn(SECRET, json.dumps(body, ensure_ascii=False))
        record = next(r for r in body["activity"]["records"] if r["id"] == body["record_id"])
        self.assertEqual(record["review_status"], "pending_review")
        self.assertEqual(record["title"], "學會觀看電影的新方式")
        self.assertIn("[1]", record["fields"]["evaluation_notes"])
        self.assertIn("[2]", record["fields"]["evaluation_notes"])
        sources = {s["key"]: s for s in self.call(f"/api/activities/{self.aid}/impact-sources")["json"]["sources"]}
        self.assertEqual(len(record["citations"]), 2)
        for citation in record["citations"]:
            self.assertEqual(citation["fingerprint"], sources[citation["key"]]["fingerprint"])
        self.assertFalse(record["citations_stale"])
        ai = record["ai_draft"]
        self.assertEqual((ai["kind"], ai["topic"], ai["mode"], ai["status"]), ("topic", "學習收穫", "whole", "active"))
        self.assertEqual(ai["sentences"][0]["numbers"], [1])
        self.assertTrue(ai["payload_hash"] and ai["prompt_version"] and ai["run_id"])
        # Change the cited source record → the draft's citations become stale; confirmation is blocked.
        cited = record["citations"][0]
        source_record = next(r for r in body["activity"]["records"] if r["source"].get("responses")
                             and any(f"{x['cell']}" == cited["key"].split(":")[-1] for x in r["source"]["responses"]))
        self.call(f"/api/records/{source_record['id']}", "PATCH", {"title": source_record["title"] + " edited"})
        after = next(r for r in self.call(f"/api/activities/{self.aid}")["json"]["records"] if r["id"] == record["id"])
        self.assertTrue(after["citations_stale"])
        self.assertTrue(self.call(f"/api/records/{record['id']}/confirm", "POST")["status"].startswith("400"))

    def test_regeneration_into_open_draft_uses_draft_version(self):
        self.import_survey()
        first = self.generate()["json"]
        record = next(r for r in first["activity"]["records"] if r["id"] == first["record_id"])
        stale = self.generate(record_id=record["id"], version=record["draft_version"] - 1)
        self.assertEqual(stale["status"][:3], "409")
        again = self.generate(record_id=record["id"], version=record["draft_version"])["json"]
        self.assertNotEqual(again["record_id"], record["id"])
        versions={r["id"]:r for r in again["activity"]["records"]}
        self.assertEqual(versions[record["id"]]["fields"], record["fields"])
        self.assertEqual(versions[record["id"]]["draft_version"], record["draft_version"])
        self.assertEqual(versions[again["record_id"]]["review_status"], "pending_review")

    def test_one_request_per_topic(self):
        self.import_survey()
        ids = []
        for n, name in enumerate(("學習收穫", "興趣與好奇", "能力提升"), 1):
            body = self.generate(name)["json"]
            self.assertEqual(len(self.fake.requests), n)
            self.assertIn(f"主題：{name}", self.fake.requests[-1]["body"]["messages"][1]["content"])
            self.assertEqual(body["topic"], name)
            ids.append(body["record_id"])
        self.assertEqual(len(set(ids)), 3)
        verify = self.call(f"/api/activities/{self.aid}/impact-generate", "POST", {"action": "verify", "record_ids": ids})["json"]
        self.assertEqual([r["stale"] for r in verify["records"]], [False] * 3)

    def test_send_requires_confirmation(self):
        self.import_survey()
        response = self.call(f"/api/activities/{self.aid}/impact-generate", "POST", {"action": "draft", "topic": {"name": "學習收穫"}})
        self.assertTrue(response["status"].startswith("400"))
        self.assertEqual(self.fake.requests, [])

    # ---- integration
    def test_integration_creates_pending_finals_and_excludes_integrated_drafts_from_report(self):
        self.import_survey()
        a, b = self.generate("學習收穫")["json"]["record_id"], self.generate("能力提升")["json"]["record_id"]
        integrate = {"action": "integrate", "confirmed": True, "record_ids": [a, b]}
        self.assertTrue(self.call(f"/api/activities/{self.aid}/impact-generate", "POST", integrate)["status"].startswith("400"))  # not confirmed
        for rid in (a, b):
            self.assertEqual(self.call(f"/api/records/{rid}/confirm", "POST")["status"], "200 OK")
        before = self.call(f"/api/activities/{self.aid}")["json"]["summary"]["confirmed_count"]
        result = self.call(f"/api/activities/{self.aid}/impact-generate", "POST", integrate)
        self.assertEqual(result["status"], "200 OK")
        body = result["json"]
        self.assertEqual(len(body["saved"]), 1)
        records = {r["id"]: r for r in body["activity"]["records"]}
        final = records[body["saved"][0]]
        self.assertEqual(final["review_status"], "pending_review")
        self.assertEqual(final["ai_draft"]["kind"], "final")
        self.assertEqual(final["ai_draft"]["integrated_from"], [a, b])
        self.assertTrue(all(c["key"] in {s["key"] for s in impact_workflow.sources(body["activity"])} for c in final["citations"]))
        user = self.fake.requests[-1]["body"]["messages"][1]["content"]
        self.assertIn("[D1]", user)
        self.assertIn("# 原始證據", user)
        for rid in (a, b):
            self.assertEqual(records[rid]["review_status"], "integrated")
            self.assertEqual(records[rid]["ai_draft"]["integrated_into"], [final["id"]])
        self.assertEqual(body["activity"]["summary"]["confirmed_count"], before - 2)
        self.assertEqual(self.call(f"/api/records/{final['id']}/confirm", "POST")["status"], "200 OK")
        # The fixture's call() parses JSON only; render the report from the same activity data directly.
        with server.connect() as db:
            activity = server.get_activity(db, self.aid)
        html = server.a_excel_report.render_report(activity, activity["records"])
        self.assertIn("青少年學習收穫", html)
        self.assertNotIn("學會觀看電影的新方式", html)
        # Integrated drafts cannot be integrated again.
        again = self.call(f"/api/activities/{self.aid}/impact-generate", "POST", integrate)
        self.assertTrue(again["status"].startswith("400"))
        # Deleting the final impact releases the drafts.
        self.call(f"/api/activities/{self.aid}/delete-records", "POST", {"record_ids": [final["id"]]})
        after = {r["id"]: r for r in self.call(f"/api/activities/{self.aid}")["json"]["records"]}
        self.assertEqual(after[a]["review_status"], "confirmed")

    # ---- capability and key handling
    def test_ai_enabled_flag_without_leaking_key(self):
        self.import_survey()
        activity = self.call(f"/api/activities/{self.aid}")["json"]
        self.assertIs(activity["ai_enabled"], True)
        self.assertTrue(activity["ai_capabilities"]["generation"])
        for path in (f"/api/activities/{self.aid}", "/api/impact-topics", "/api/impact-examples"):
            self.assertNotIn(SECRET, json.dumps(self.call(path)["json"]))
        self.generate()
        self.assertEqual(self.fake.requests[0]["headers"]["Authorization"], f"Bearer {SECRET}")
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
            env_config.reload()
            self.assertIs(self.call(f"/api/activities/{self.aid}")["json"]["ai_enabled"], False)
            self.assertEqual(self.generate()["status"][:3], "503")
            preview = self.call(f"/api/activities/{self.aid}/impact-generate", "POST", {"action": "preview", "topics": [{"name": "學習收穫"}]})
            self.assertEqual(preview["status"], "200 OK")
            self.assertIs(preview["json"]["ai_enabled"], False)
        self.assertEqual(len(self.fake.requests), 1)

    def test_custom_topic_expansion_sends_only_the_topic(self):
        self.import_survey()
        self.fake.content = {"words": ["自信", "勇敢", "敢發言"]}
        result = self.call("/api/impact-topics/expand", "POST", {"name": "自信心"})["json"]
        self.assertEqual(result["query"], "自信 勇敢 敢發言")
        sent = self.fake.requests[0]["body"]["messages"]
        self.assertEqual(sent[1]["content"], "自信心")
        self.assertNotIn("學到", json.dumps(sent, ensure_ascii=False))

    def test_example_library_add_delete_and_add_confirmed_impact(self):
        self.import_survey()
        rid = self.generate()["json"]["record_id"]
        self.assertTrue(self.call("/api/impact-examples", "POST", {"record_id": rid})["status"].startswith("400"))  # not confirmed
        self.call(f"/api/records/{rid}/confirm", "POST")
        examples = self.call("/api/impact-examples", "POST", {"record_id": rid})["json"]["examples"]
        added = examples[-1]
        self.assertEqual(added["origin"], "confirmed_impact")
        self.assertNotRegex(added["explanation"], r"\[\d+\]")
        manual = self.call("/api/impact-examples", "POST", {"heading": "新標題", "explanation": "說明", "tags": "影展, 青少年"})["json"]["examples"][-1]
        self.assertEqual(manual["tags"], ["影展", "青少年"])
        left = self.call(f"/api/impact-examples/{manual['id']}", "DELETE")["json"]["examples"]
        self.assertEqual(len(left), len(impact_ai.SEED_EXAMPLES) + 1)  # seeds + the confirmed impact
        chosen = impact_ai.choose_examples(left, "能力提升 青少年")
        self.assertEqual(chosen[0]["heading"], "青少年能力提升")
        self.assertGreaterEqual(len(chosen), 2)


if __name__ == "__main__":
    unittest.main()


class ExampleSeedTest(unittest.TestCase):
    def test_new_seeds_reach_existing_databases_and_deleted_seeds_stay_deleted(self):
        import sqlite3
        import impact_ai
        headings = lambda db: {r[0] for r in db.execute("SELECT heading FROM impact_examples")}
        fresh = sqlite3.connect(":memory:")
        impact_ai.init_db(fresh)
        self.assertEqual(headings(fresh), {e["heading"] for e in impact_ai.SEED_EXAMPLES})
        impact_ai.init_db(fresh)
        self.assertEqual(fresh.execute("SELECT COUNT(*) FROM impact_examples").fetchone()[0], len(impact_ai.SEED_EXAMPLES))
        # A database from before seed tracking holds the first two seeds and no impact_example_seeds table.
        old = sqlite3.connect(":memory:")
        impact_ai.init_db(old)
        old.execute("DROP TABLE impact_example_seeds")
        old.execute("DELETE FROM impact_examples WHERE heading NOT IN (?, ?)", tuple(e["heading"] for e in impact_ai.SEED_EXAMPLES[:2]))
        first = impact_ai.SEED_EXAMPLES[0]["heading"]
        old.execute("DELETE FROM impact_examples WHERE heading=?", (first,))  # a person deleted a seed
        impact_ai.init_db(old)
        self.assertEqual(headings(old), {e["heading"] for e in impact_ai.SEED_EXAMPLES[1:]})
        impact_ai.init_db(old)
        self.assertNotIn(first, headings(old))
