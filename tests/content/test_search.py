"""Spot checks: known questions land in the right lesson, at the right time or page."""

from tutor.content import search_course_content


def video_hit_near(results, seconds, tolerance=60):
    return any(
        r["source"]["type"] == "video" and abs(r["source"]["start_sec"] - seconds) <= tolerance
        for r in results
    )


def test_exact_lecture_sentence_points_to_its_moment():
    # Captions: 22:35 "Either the first K already had a match--" (6.006) and
    # 23:47 "And every time that neuron fires, you get a spike." (9.13)
    hits = search_course_content("mit-6006-s20", "either the first K already had a match", k=3)
    assert video_hit_near(hits, 1355)
    hits = search_course_content("mit-913-s19", "every time that neuron fires you get a spike", k=3)
    assert video_hit_near(hits, 1427)


def test_birthday_induction_proof():
    hits = search_course_content("mit-6006-s20", "birthday matching induction proof", k=5)
    assert all(r["lesson_id"] == "lec01" for r in hits)
    assert any(r["source"]["type"] == "pdf" and r["source"]["page"] == 2 for r in hits)
    assert video_hit_near(hits, 1355, tolerance=120)


def test_model_of_computation_in_notes():
    hits = search_course_content("mit-6006-s20", "word RAM model of computation", types=["pdf"])
    assert hits[0]["source"]["page"] == 3


def test_area_mt_in_speech_and_slides():
    hits = search_course_content("mit-913-s19", "area MT motion", k=5)
    types = {r["source"]["type"] for r in hits}
    assert {"video", "slide"} <= types


def test_cortical_area_criteria_slide():
    hits = search_course_content("mit-913-s19", "criteria for a cortical area", types=["slide"])
    # p.9 / p.14 define the criteria; p.17 summarises how MT meets them
    assert hits[0]["source"]["page"] in {9, 14, 17}
    assert {9, 14} & {h["source"]["page"] for h in hits[:3]}
