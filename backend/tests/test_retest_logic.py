"""Unit checks for bootstrap probabilities and slot assignment (no database)."""

from src.business.algorithm import analyze
from src.business.demo import demo_rows
from src.business.retest import assign, exceedance_probabilities, schedule, suggest_condition


def strip(sample_id, condition, booths, p_over):
    return {"sample_id": sample_id, "condition": condition, "booths": booths, "p_over": p_over}


def slot(slot_id, booth, starts="09:00"):
    return {"id": slot_id, "booth": booth, "starts": starts, "ends": "09:40"}


def test_probabilities_cover_all_candidates_and_are_deterministic():
    first = exceedance_probabilities(demo_rows(), 90)
    second = exceedance_probabilities(demo_rows(), 90)
    assert first == second
    assert len(first) == 8
    assert all(0.0 <= probability <= 1.0 for probability in first.values())


def test_probabilities_track_recommended_seconds():
    rows = demo_rows()
    result = analyze(rows, 90)
    probabilities = exceedance_probabilities(rows, 90)
    recommended = {row["sample_id"]: row["recommended_s"] for row in result["rows"]}
    highest = max(recommended, key=recommended.get)
    lowest = min(recommended, key=recommended.get)
    assert probabilities[highest] > probabilities[lowest]
    assert probabilities[lowest] == 0.0


def test_suggest_condition_buckets():
    assert suggest_condition((83, 27, 55, 1.25)) == "高湿·中墨"
    assert suggest_condition((43, 27, 76, 1.2)) == "低湿·高墨"
    assert suggest_condition((57, 29, 54, 1.53)) == "中湿·中墨"
    assert suggest_condition((45, 27, 35, 1.2)) == "中湿·中墨"
    assert suggest_condition((66, 27, 66, 1.2)) == "高湿·高墨"


def test_assign_maximizes_count():
    strips = [strip("A", "c1", {"T1"}, 0.5), strip("B", "c2", {"T1"}, 0.5), strip("C", "c3", {"T1"}, 0.5)]
    chosen = assign(strips, [slot("s1", "T1"), slot("s2", "T1", "10:20")])
    assert len(chosen) == 2


def test_assign_finds_global_maximum_not_greedy():
    strips = [strip("A", "c1", {"T1", "T2"}, 0.5), strip("B", "c2", {"T1"}, 0.5)]
    chosen = assign(strips, [slot("s1", "T1"), slot("s2", "T2")])
    assert set(chosen) == {"A", "B"}
    assert chosen["B"]["id"] == "s1"


def test_assign_one_per_condition_prefers_hardest_to_judge():
    strips = [strip("A", "c1", {"T1"}, 0.1), strip("B", "c1", {"T1"}, 0.5), strip("C", "c2", {"T1"}, 0.9)]
    chosen = assign(strips, [slot("s1", "T1"), slot("s2", "T1", "10:20")])
    assert set(chosen) == {"B", "C"}


def test_assign_respects_booth_eligibility():
    chosen = assign([strip("A", "c1", {"T2"}, 0.5)], [slot("s1", "T1"), slot("s2", "T2")])
    assert chosen["A"]["id"] == "s2"


def test_assign_deterministic():
    strips = [strip("A", "c1", {"T1", "T2"}, 0.4), strip("B", "c2", {"T1", "T2"}, 0.6)]
    slots = [slot("s1", "T1"), slot("s2", "T2")]
    assert assign(strips, slots) == assign(strips, slots)


def test_schedule_explains_every_rejection():
    strips = [
        strip("A", "c1", {"T1"}, 0.5),
        strip("B", "c1", {"T1"}, 0.2),
        strip("C", "c2", set(), 0.3),
        strip("D", "c3", {"T9"}, 0.4),
    ]
    items = schedule(strips, [slot("s1", "T1")])
    by_id = {item["sample_id"]: item for item in items}
    assert by_id["A"]["decision"] == "selected"
    assert by_id["A"]["starts"] == "09:00"
    assert "同工况已排 A" in by_id["B"]["reason"]
    assert by_id["C"]["reason"] == "未填写可去相亭"
    assert by_id["D"]["reason"] == "可去相亭均无剩余空档"


def test_schedule_reports_contention_reason():
    strips = [strip("A", "c1", {"T1"}, 0.9), strip("B", "c2", {"T1"}, 0.4)]
    items = schedule(strips, [slot("s1", "T1")])
    by_id = {item["sample_id"]: item for item in items}
    assert by_id["B"]["decision"] == "selected"  # 0.4 比 0.9 更接近 50%，更难判断
    assert by_id["A"]["reason"] == "剩余空档不足，让位给超时更难判断的试纸"
