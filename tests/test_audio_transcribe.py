"""Audio transcription (Groq Whisper) for Evidence preparation. Synthetic audio bytes, mocked HTTP; no network."""
import base64
import io
import json
import os
from pathlib import Path
import unittest
from unittest import mock
import urllib.error

import env_config
import test_survey
from adapters import audio_transcribe as at

FAKE_KEY = "test-key-not-real-0123456789"
SEGMENTS = [
    {"id": 0, "start": 0.0, "end": 4.2, "text": " 大家好,今天我們討論影展的安排."},
    {"id": 1, "start": 4.2, "end": 9.8, "text": "先確認場地,再確認講師"},
    {"id": 2, "start": 9.8, "end": 15.0, "text": "版本 3.5 已經更新了"},
]


class FakeResponse:
    def __init__(self, payload):
        self.raw = json.dumps(payload).encode() if not isinstance(payload, bytes) else payload

    def read(self):
        return self.raw

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeOpener:
    def __init__(self, payload=None, error=None):
        self.payload = payload if payload is not None else {"duration": 15.0, "segments": SEGMENTS, "x_groq": {"id": "req_1"}}
        self.error, self.requests = error, []

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        if self.error:
            raise self.error
        return FakeResponse(self.payload)


class HelperTests(unittest.TestCase):
    def test_multipart_body_has_fields_and_file(self):
        body, content_type = at.multipart_body([("model", "m"), ("language", "zh"), ("prompt", "這是「活動」。")],
                                               "file", "audio.m4a", "audio/mp4", b"\x00\x01AUDIO", boundary="BOUND")
        self.assertEqual(content_type, "multipart/form-data; boundary=BOUND")
        text = body.decode("utf-8", "replace")
        self.assertIn('--BOUND\r\nContent-Disposition: form-data; name="model"\r\n\r\nm\r\n', text)
        self.assertIn('name="prompt"\r\n\r\n這是「活動」。\r\n', text)
        self.assertIn('name="file"; filename="audio.m4a"\r\nContent-Type: audio/mp4\r\n\r\n', text)
        self.assertIn(b"\x00\x01AUDIO\r\n--BOUND--\r\n", body)
        self.assertTrue(body.endswith(b"--BOUND--\r\n"))

    def test_punctuation_normalisation_only_between_cjk(self):
        self.assertEqual(at.normalise_text(" 大家好,今天討論影展. "), "大家好，今天討論影展。")
        self.assertEqual(at.normalise_text("好嗎?可以!注意:一;二"), "好嗎？可以！注意：一；二")
        self.assertEqual(at.normalise_text("版本 3.5 已更新"), "版本 3.5 已更新")
        self.assertEqual(at.normalise_text("Hello, world."), "Hello, world.")
        self.assertEqual(at.normalise_text("我們 , 一起"), "我們，一起")
        self.assertEqual(at.simplified_hint_count("这是我們说的"), 2)

    def test_prompt_contains_proper_nouns_and_stays_short(self):
        activity = {"activity_name": "影迷新世代", "project_name": "電影學校", "organization_name": "示範基金會",
                    "files": [{"survey_stats": [{"columns": [{"header": "您對林大明老師的課程滿意度"}, {"header": "對講師的建議"}]}]}],
                    "records": [{"title": "觀賞《測試電影》", "fields": {"organization_name": "合作高中"}, "source": {"activity_name": "影展座談"}}]}
        prompt = at.build_prompt(activity, ["導演甲"])
        self.assertTrue(prompt.startswith("這是「影迷新世代」活動"))
        for term in ("電影學校", "示範基金會", "林大明老師", "測試電影", "合作高中", "影展座談", "導演甲"):
            self.assertIn(term, prompt)
        self.assertNotIn("對講師", prompt)
        self.assertTrue(prompt.endswith("。"))
        self.assertNotIn(",", prompt)
        many = dict(activity, records=[{"title": f"「名稱{i:02d}號」", "fields": {}, "source": {}} for i in range(60)])
        self.assertLessEqual(len(at.build_prompt(many)), at.PROMPT_MAX_CHARS)

    def test_transcribe_request_and_errors(self):
        path = Path(self.id().replace(".", "_") + ".m4a")
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": FAKE_KEY, "GROQ_MODEL": ""}), mock.patch.object(Path, "read_bytes", return_value=b"AUDIO"):
            opener = FakeOpener()
            result = at.transcribe(path, "這是「活動」。", opener=opener)
            request = opener.requests[0]
            self.assertEqual(request.full_url, at.ENDPOINT)
            self.assertEqual(request.get_header("Authorization"), f"Bearer {FAKE_KEY}")
            body = request.data.decode("utf-8", "replace")
            for field, value in (("model", "whisper-large-v3-turbo"), ("language", "zh"), ("response_format", "verbose_json"), ("temperature", "0")):
                self.assertIn(f'name="{field}"\r\n\r\n{value}\r\n', body)
            self.assertNotIn(FAKE_KEY, body)
            self.assertEqual(result["segments"][0], {"start": 0.0, "end": 4.2, "text": "大家好，今天我們討論影展的安排。"})
            self.assertEqual(result["segments"][2]["text"], "版本 3.5 已經更新了")
            self.assertEqual(result["request_id"], "req_1")

            error = urllib.error.HTTPError(at.ENDPOINT, 413, "Too large", {}, io.BytesIO(json.dumps({"error": {"message": f"file too large {FAKE_KEY}"}}).encode()))
            with self.assertRaises(at.TranscriptionError) as caught:
                at.transcribe(path, "p", opener=FakeOpener(error=error))
            self.assertIn("413", str(caught.exception))
            self.assertIn("file too large", str(caught.exception))
            self.assertNotIn(FAKE_KEY, str(caught.exception))
            with self.assertRaises(at.TranscriptionError):
                at.transcribe(path, "p", opener=FakeOpener(error=urllib.error.URLError(TimeoutError())))
            with self.assertRaises(at.TranscriptionError):
                at.transcribe(path, "p", opener=FakeOpener(payload=b"not json"))
            with self.assertRaises(at.TranscriptionError):
                at.transcribe(path, "p", opener=FakeOpener(payload={"text": "no segments"}))

    def test_source_units_join_consecutive_segments_up_to_limit(self):
        file = {"id": "file_ab", "name": "rec.m4a"}
        segments = [{"start": i * 10.0, "end": i * 10.0 + 9.5, "text": "字" * 120} for i in range(5)]
        units = at.source_units(file, {"payload": {"transcript_segments": segments}})
        self.assertEqual([u["key"] for u in units], ["audio:file_ab:0.00-19.50", "audio:file_ab:20.00-39.50", "audio:file_ab:40.00-49.50"])
        self.assertEqual(units[0]["location"], "rec.m4a › 00:00–00:19")
        self.assertEqual(len(units[0]["text"]), 240)
        self.assertEqual((units[2]["start"], units[2]["end"]), (40.0, 49.5))


class AudioWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_survey.QuestionnaireUploadTests()
        self.fixture.setUp()
        self.call, self.aid = self.fixture.call, self.fixture.aid
        self.env = mock.patch.dict(os.environ, {"GROQ_API_KEY": FAKE_KEY, "GROQ_MODEL": ""})
        self.env.start()
        self.opener = FakeOpener()
        self.http = mock.patch("urllib.request.urlopen", self.opener)
        self.http.start()

    def tearDown(self):
        self.http.stop()
        self.env.stop()
        env_config.reload()
        self.fixture.tearDown()

    def upload_audio(self, purpose="audio", name="staff.m4a"):
        body = {"name": name, "content": base64.b64encode(f"synthetic-audio {name}".encode()).decode(), "purpose": purpose}
        return next(f for f in self.call(f"/api/activities/{self.aid}/files", "POST", body)["json"]["files"] if f["name"] == name)

    def process(self, fid, **body):
        return self.call(f"/api/files/{fid}/process", "POST", body)

    def test_without_key_route_keeps_unavailable_response(self):
        file = self.upload_audio()
        missing = Path(self.fixture.tmp.name) / "no.env"
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": "", "FIELDNOTE_ENV_FILE": str(missing)}):
            env_config.reload()
            result = self.process(file["id"], revision=1)
        self.assertEqual(result["json"]["available"], False)
        self.assertEqual(result["json"]["status"], "not_connected")
        self.assertEqual(self.opener.requests, [])
        other = self.upload_audio(purpose="evidence", name="other.m4a")
        self.assertEqual(self.process(other["id"], revision=1)["json"]["available"], False)  # only purpose audio

    def test_transcription_saved_for_review_with_segments_and_provenance(self):
        file = self.upload_audio()
        result = self.process(file["id"], revision=1, terms="導演甲、示範基金會")
        self.assertTrue(result["status"].startswith("200"), result)
        self.assertTrue(result["json"]["available"])
        prep = next(f for f in result["json"]["activity"]["files"] if f["id"] == file["id"])["preparation"]
        self.assertEqual(prep["review_status"], "pending_review")
        self.assertEqual(prep["revision"], 2)
        self.assertEqual(prep["processing_status"], "transcribed")
        payload = prep["payload"]
        self.assertEqual(len(payload["transcript_segments"]), 3)
        self.assertEqual(payload["text"].split("\n")[1], "先確認場地，再確認講師")
        t = payload["transcription"]
        self.assertEqual((t["service"], t["model"], t["language"], t["temperature"], t["segment_count"]), ("groq", "whisper-large-v3-turbo", "zh", 0, 3))
        self.assertIn("導演甲", t["prompt"])
        self.assertIn("Synthetic survey", t["prompt"])
        self.assertNotIn(FAKE_KEY, json.dumps(result["json"], ensure_ascii=False))

        # Re-running requires explicit overwrite and the current revision.
        self.assertEqual(self.process(file["id"], revision=2)["status"][:3], "409")
        self.assertEqual(self.process(file["id"], revision=1, overwrite=True)["status"][:3], "409")
        self.assertTrue(self.process(file["id"], revision=2, overwrite=True)["status"].startswith("200"))

    def test_service_error_is_readable_and_changes_nothing(self):
        file = self.upload_audio()
        self.opener.error = urllib.error.HTTPError(at.ENDPOINT, 401, "Unauthorized", {}, io.BytesIO(b'{"error":{"message":"Invalid API Key"}}'))
        result = self.process(file["id"], revision=1)
        self.assertEqual(result["status"][:3], "502")
        self.assertIn("Invalid API Key", result["json"]["error"])
        prep = self.call(f"/api/files/{file['id']}/preparation")["json"]["preparation"]
        self.assertEqual((prep["revision"], prep["payload"]["text"]), (1, ""))

    def test_segment_validation_in_preparation_patch(self):
        file = self.upload_audio()
        self.process(file["id"], revision=1)
        url = f"/api/files/{file['id']}/preparation"

        def patch(segments, purpose="audio", revision=2, status="pending_review"):
            return self.call(url, "PATCH", {"purpose": purpose, "revision": revision, "review_status": status,
                                            "payload": {"text": "ignored", "location": "Staff meeting", "transcript_segments": segments,
                                                        "transcription": {"model": "forged"}}})
        for bad in ([{"start": 5, "end": 1, "text": "x"}], [{"start": "0", "end": 1, "text": "x"}], [{"start": 0, "end": 1, "text": "x", "extra": 1}],
                    [{"start": 3, "end": 4, "text": "a"}, {"start": 1, "end": 2, "text": "b"}], [{"start": 0, "end": 1, "text": "x" * 2001}],
                    [{"start": 0, "end": 1, "text": "x"}] * (at.MAX_SEGMENTS + 1)):
            self.assertEqual(patch(bad)["status"][:3], "400", bad[:1])
        self.assertEqual(patch([{"start": 0, "end": 1, "text": "x"}], purpose="evidence")["status"][:3], "400")
        result = patch([{"start": 0, "end": 4.2, "text": "大家好,今天開會"}, {"start": 4.2, "end": 9, "text": "改過的文字"}], status="confirmed")
        self.assertTrue(result["status"].startswith("200"), result)
        prep = next(f for f in result["json"]["files"] if f["id"] == file["id"])["preparation"]
        self.assertEqual(prep["review_status"], "confirmed")
        self.assertEqual(prep["payload"]["text"], "大家好，今天開會\n改過的文字")  # derived from segments
        self.assertEqual(prep["payload"]["transcription"]["model"], "whisper-large-v3-turbo")  # client cannot forge provenance

    def test_segment_sources_and_stale_citations_after_retranscription(self):
        file = self.upload_audio()
        self.process(file["id"], revision=1)
        prep = self.call(f"/api/files/{file['id']}/preparation")["json"]["preparation"]
        self.call(f"/api/files/{file['id']}/preparation", "PATCH", {"purpose": "audio", "revision": 2, "review_status": "confirmed",
                  "payload": {"text": "", "location": "", "transcript_segments": prep["payload"]["transcript_segments"]}})
        sources = [s for s in self.call(f"/api/activities/{self.aid}/impact-sources")["json"]["sources"] if s["file_id"] == file["id"]]
        self.assertEqual(len(sources), 1)  # three short segments join into one unit (≤ 300 characters)
        source = sources[0]
        self.assertEqual(source["key"], f"audio:{file['id']}:0.00-15.00")
        self.assertEqual(source["location"], "staff.m4a › 00:00–00:15")
        self.assertEqual((source["purpose"], source["review_status"], source["start"], source["end"]), ("audio", "confirmed", 0.0, 15.0))
        self.assertEqual({k: source["group"][k] for k in ("file_id", "file_name", "category", "column")},
                         {"file_id": file["id"], "file_name": "staff.m4a", "category": "observations", "column": "transcript"})
        self.assertFalse(any(s["key"].startswith("file:") for s in sources))
        draft = self.call(f"/api/activities/{self.aid}/impact-drafts", "POST", {"title": "Staff view", "fields": {"evaluation_notes": "Draft [1]"},
                          "selected_sources": [{"key": source["key"], "fingerprint": source["fingerprint"]}], "version": 0})["json"]["record_id"]
        self.assertTrue(self.call(f"/api/records/{draft}/confirm", "POST")["status"].startswith("200"))

        result = self.process(file["id"], revision=3, overwrite=True)
        self.assertTrue(result["status"].startswith("200"))
        record = next(r for r in result["json"]["activity"]["records"] if r["id"] == draft)
        self.assertTrue(record["citations_stale"])
        self.assertEqual(record["review_status"], "pending_review")
        self.assertEqual(record["citations"][0]["text"], source["text"])  # snapshot kept
        self.assertFalse(self.call(f"/api/records/{draft}/confirm", "POST")["status"].startswith("200"))


if __name__ == "__main__":
    unittest.main()
