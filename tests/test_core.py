import json
from pathlib import Path

from PIL import Image
from fastapi.testclient import TestClient

from app.db import reset_conn_for_tests
from app.export.pptx import build_pptx
from app.kb import store
from app.learn.state import choice_correct, grade_question, new_status, next_interval, sync_course_learning
from app.pipeline.asr import parse_vtt
from app.pipeline.frames import dhash, hamming, select_timestamps
from app.pipeline.outline import needs_confirm, normalize_outline
from app.util import extract_json, rrf


def test_cached_course_and_written_part(tmp_path: Path):
    from app.courses import find_cached_course, write_json
    from app.pipeline.synthesize import run_synthesize

    course = tmp_path / "BV1cacheTest"
    course.mkdir()
    (course / "video.mp4").write_bytes(b"x" * 2048)
    write_json(course / "meta.json", {"bv": "BV1cacheTest", "title": "缓存", "duration": 30, "url": "https://www.bilibili.com/video/BV1cacheTest"})
    write_json(course / "outline.json", {"chapters": [{"t": 0, "title": "开场"}], "knowledge_points": [{"id": "kp-1", "title": "开场", "t": 0}], "slides": []})
    write_json(course / "transcript.json", [{"start": 0, "end": 2, "text": "你好"}])
    write_json(
        course / "study_parts" / "001.json",
        {"manuscript": [{"t": 0, "heading": "开场", "text": "已写过", "point_id": "kp-1"}], "slides": [], "quizzes": []},
    )

    class Boom:
        def complete(self, *_args, **_kwargs):
            raise AssertionError("不应该再次请求模型")

    import os
    from app import courses

    previous = os.environ.get("BILI_STUDY_DATA")
    os.environ["BILI_STUDY_DATA"] = str(tmp_path)
    try:
        assert find_cached_course("https://www.bilibili.com/video/BV1cacheTest").name == "BV1cacheTest"
        study = run_synthesize(course, Boom())
    finally:
        if previous is None:
            os.environ.pop("BILI_STUDY_DATA", None)
        else:
            os.environ["BILI_STUDY_DATA"] = previous
    assert study["manuscript"][0]["text"] == "已写过"


def test_frame_scan_line():
    from app.pipeline.frames import parse_scan_line

    assert parse_scan_line("frame:1 pts_time:12.5")[0] == 12.5
    assert parse_scan_line("lavfi.scene_score=0.420000")[1] == 0.42


def test_download_progress_line():
    from app.pipeline.download import describe_progress

    key, args, percent = describe_progress(
        "[download]  12.5% of  800.00MiB at  2.50MiB/s ETA 03:12"
    )
    assert percent == 12.5
    assert key == "status.downloading"
    assert args["percent"] == "12.5"
    assert args["eta"] == "03:12"
    assert describe_progress("[BiliBili] Extracting URL: https://www.bilibili.com/video/BV1")[0] == "status.connecting"


def test_parse_vtt_and_json():
    vtt = """WEBVTT

00:00:01.000 --> 00:00:03.500
你好 <c>同学</c>

00:01:02.000 --> 00:01:04.000
勾股定理
"""
    cues = parse_vtt(vtt)
    assert cues[0]["start"] == 1
    assert "你好" in cues[0]["text"]
    assert cues[1]["start"] == 62
    assert extract_json("```json\n{\"a\": 1}\n```")["a"] == 1


def test_outline_gate_and_rrf():
    assert needs_confirm(901) is True
    assert needs_confirm(900) is False
    assert needs_confirm(0) is True
    assert rrf([[1, 2], [2, 3]])[0] == 2
    outline = normalize_outline({"chapters": [{"t": 3, "title": "引入"}]})
    assert outline["knowledge_points"][0]["id"] == "kp-1"


def test_review_rules_and_hash():
    assert next_interval(1, True) == 3
    assert next_interval(7, True) == 7
    assert next_interval(3, False) == 1
    assert new_status("unknown", True) == "ok"
    assert new_status("ok", False) == "unstable"
    image = Path("tests") / "_tmp.png"
    other = Path("tests") / "_tmp2.png"
    left = Image.new("L", (32, 32))
    right = Image.new("L", (32, 32))
    for x in range(32):
        for y in range(32):
            left.putpixel((x, y), x * 8)
            right.putpixel((x, y), (31 - x) * 8)
    left.save(image)
    right.save(other)
    assert hamming(dhash(image), dhash(image)) == 0
    assert hamming(dhash(image), dhash(other)) > 6
    image.unlink()
    other.unlink()
    stamps = select_timestamps([1, 2, 30, 80], 100, limit=3)
    assert len(stamps) <= 3


def test_search_notes_grade_and_pptx(tmp_path):
    reset_conn_for_tests()
    store.add_chunk("BV1test", "manuscript", 12, "几何", "勾股定理说的是直角三角形")
    hits = store.search("勾股定理", bv="BV1test")
    assert hits and hits[0]["t"] == 12
    sync_course_learning(
        "BV1test",
        {
            "knowledge_points": [{"id": "kp-1", "title": "勾股定理", "t": 12, "summary": "直角"}],
            "quizzes": [
                {
                    "t": 12,
                    "type": "single",
                    "question": "直角三角形斜边如何计算？",
                    "options": ["相加", "平方和再开方", "相减", "相乘"],
                    "answer": "平方和再开方",
                    "explain": "a²+b²=c²",
                    "point_id": "kp-1",
                }
            ],
        },
    )
    from app.learn.state import list_questions

    question = list_questions("BV1test")[0]
    assert question["explain"] == ""
    assert choice_correct({"answer": "B", "options": ["相加", "平方和再开方"]}, "平方和再开方")
    result = grade_question(question["id"], "相加")
    assert result["correct"] is False
    result = grade_question(question["id"], "平方和再开方")
    assert result["correct"] is True
    from app.learn.state import list_mastery

    assert list_mastery("BV1test")[0]["status"] == "ok"
    dest = tmp_path / "deck.pptx"
    build_pptx(
        {"title": "几何", "summary": "直角", "slides": [{"t": 12, "title": "勾股", "bullets": ["平方和"], "notes": "回看"}]},
        "BV1test",
        "http://127.0.0.1:8765",
        dest,
    )
    assert dest.exists() and dest.stat().st_size > 1000


def test_http_pages_and_tutor(monkeypatch):
    reset_conn_for_tests()
    store.add_chunk("BV1test", "manuscript", 8, "几何", "勾股定理出现在第八秒")

    class Fake:
        def complete(self, messages, images=None):
            blob = messages[-1]["content"]
            if "判定" in blob:
                return json.dumps({"reply": "看平方和。", "cite": [1], "seek": 8}, ensure_ascii=False)
            if "这一轮要出题" in blob:
                return json.dumps(
                    {
                        "reply": "斜边怎么求？",
                        "cite": [1],
                        "seek": 8,
                        "quiz": {
                            "type": "single",
                            "question": "斜边怎么求？",
                            "options": ["加", "平方和再开方", "减", "乘"],
                            "answer": "平方和再开方",
                            "explain": "勾股定理",
                            "point_id": "kp-1",
                        },
                    },
                    ensure_ascii=False,
                )
            return json.dumps({"reply": "这一段在讲勾股定理。", "cite": [1], "seek": 8}, ensure_ascii=False)

    monkeypatch.setattr("app.api.get_llm", lambda purpose="text": Fake())
    from app.main import app

    client = TestClient(app)
    assert client.get("/").status_code == 200
    assert "DeepLecture" in client.get("/").text
    assert client.get("/kb").status_code == 200
    assert client.get("/study/BV1test").status_code == 200
    saved = client.post("/api/settings", json={"provider": "openai", "llm_model": "demo"}).json()
    assert saved["provider"] == "openai"
    assert "api_key" not in json.dumps(saved)
    note = client.post("/api/courses/BV1test/notes", json={"t": 3, "text": "自己的理解"}).json()
    assert note["t"] == 3
    found = client.post("/api/kb/search", json={"query": "勾股定理", "bv": "BV1test"}).json()
    assert any(hit["t"] == 8 for hit in found)
    bad = client.post("/api/jobs", json={"url": "not a url"})
    assert bad.status_code == 400
    session = client.post("/api/tutor/sessions", json={"scope": "course", "bv": "BV1test"}).json()
    reply = client.post(
        f"/api/tutor/sessions/{session['id']}/messages",
        json={"content": "这一段在说什么", "mode": "chat", "t": 8, "quote": {"t": 8, "text": "勾股定理", "source": "manuscript"}},
    ).json()
    assert "勾股定理" in reply["messages"][-1]["content"]
    assert reply["messages"][-1]["citations"][0]["t"] == 8
    quizzed = client.post(
        f"/api/tutor/sessions/{session['id']}/messages",
        json={"content": "", "mode": "quiz", "t": 8},
    ).json()
    assert quizzed["pending"]["question"] == "斜边怎么求？"
    assert "answer" not in quizzed["pending"]
    graded = client.post(
        f"/api/tutor/sessions/{session['id']}/messages",
        json={"content": "加", "mode": "chat"},
    ).json()
    assert graded["pending"] is None
    assert graded["messages"][-1]["correct"] is False
    home = client.get("/").text
    assert 'data-i18n="nav.start"' in home
    assert 'data-i18n="nav.kb"' in home
    assert "segment" in client.get("/study/BV1test").text


def test_course_detail_while_preparing():
    from app.courses import course_dir, write_json
    from app.jobs import create_job, update_job
    from app.main import app

    folder = course_dir("BV1prep")
    write_json(folder / "meta.json", {"bv": "BV1prep", "title": "准备中", "duration": 12})
    (folder / "video.mp4").write_bytes(b"x" * 2048)
    job = create_job("https://example.com/watch", "")
    update_job(
        job["id"],
        bv="BV1prep",
        stage="vision",
        message_key="status.vision_batch",
        message_args={"begin": 1, "end": 5, "total": 10},
        progress=40,
    )
    client = TestClient(app)
    missing = client.get("/api/courses/BV1missing")
    assert missing.status_code == 404
    data = client.get("/api/courses/BV1prep").json()
    assert data["ready"] is False
    assert data["title"] == "准备中"
    assert data["video_url"] == "/media/BV1prep/video"
    assert data["study"] is None
    assert data["job"]["stage"] == "vision"
    assert data["job"]["progress"] == 40
    assert "cookies_browser" not in data["job"]
