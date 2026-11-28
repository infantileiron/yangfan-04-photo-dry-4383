"""Date-grouped bootstrap exceedance probabilities and booth-slot assignment."""

import math

import numpy as np
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from src.business.algorithm import chosen_subset, fit_variants
from src.business.photo_recipe import (
    CYCLE_LIMIT_S, chronological_split, design, parse_trials, targets,
)

BOOTSTRAP_ROUNDS = 200
BOOTSTRAP_SEED = 20261125
SLOT_TEMPLATE = (("09:00", "09:40"), ("10:20", "11:00"), ("13:30", "14:10"), ("15:00", "15:40"))
BOOTH_CODES = tuple(f"JG-T{number:02d}" for number in range(1, 19))


def suggest_condition(features: tuple[float, ...]) -> str:
    humidity, _, ink_cover, _ = features
    wet = "低湿" if humidity < 45 else "中湿" if humidity <= 65 else "高湿"
    cover = "低墨" if ink_cover < 35 else "中墨" if ink_cover <= 65 else "高墨"
    return f"{wet}·{cover}"


def exceedance_probabilities(rows: list[dict], parameter: float,
                             rounds: int = BOOTSTRAP_ROUNDS) -> dict[str, float]:
    """Refit the selected recipe on date-grouped resamples of the training days.

    Each round resamples training dates with replacement (all trials of a picked
    date stay together), refits the ridge on the selected variables, recomputes
    the one-sided calibration margin on the untouched calibration days, and
    checks which candidates would land over the 35-second cycle limit.
    """
    history, candidates = parse_trials(rows)
    train, selection, calibration = chronological_split(history)
    kept = chosen_subset(fit_variants(train, selection))
    by_day = {day: [trial for trial in train if trial.day == day]
              for day in sorted({trial.day for trial in train})}
    days = list(by_day)
    calibration_design = design(calibration, kept)
    calibration_actual = targets(calibration)
    candidate_design = design(candidates, kept)
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    hits = np.zeros(len(candidates))
    for _ in range(rounds):
        picked = rng.integers(0, len(days), size=len(days))
        boot = [trial for index in picked for trial in by_day[days[index]]]
        model = make_pipeline(StandardScaler(), Ridge(alpha=2.0))
        model.fit(design(boot, kept), targets(boot))
        residuals = calibration_actual - model.predict(calibration_design)
        rank = min(len(residuals), math.ceil((len(residuals) + 1) * parameter / 100))
        margin = max(0.0, float(np.sort(residuals)[rank - 1]))
        hits += (model.predict(candidate_design) + margin > CYCLE_LIMIT_S)
    return {trial.sample_id: float(hits[index] / rounds) for index, trial in enumerate(candidates)}


def assign(strips: list[dict], slots: list[dict]) -> dict[str, dict]:
    """Max-count assignment, then hardest-to-judge first, one strip per condition.

    Min-cost max-flow on source -> condition (cap 1) -> strip (cap 1, cost =
    negative judgement hardness) -> eligible slot (cap 1) -> sink. Hardness is
    highest when the exceedance probability is closest to 50%.
    """
    strips = sorted(strips, key=lambda strip: strip["sample_id"])
    slots = sorted(slots, key=lambda slot: (slot["starts"], slot["booth"], slot["id"]))
    conditions = sorted({strip["condition"] for strip in strips})
    source = 0
    cond_node = {condition: 1 + index for index, condition in enumerate(conditions)}
    strip_offset = 1 + len(conditions)
    slot_offset = strip_offset + len(strips)
    sink = slot_offset + len(slots)
    graph = [[] for _ in range(sink + 1)]

    def link(tail, head, capacity, cost):
        graph[tail].append([head, capacity, cost, len(graph[head])])
        graph[head].append([tail, 0, -cost, len(graph[tail]) - 1])

    for condition in conditions:
        link(source, cond_node[condition], 1, 0)
    for index, strip in enumerate(strips):
        hardness = round(1000 * (1 - abs(2 * strip["p_over"] - 1)))
        link(cond_node[strip["condition"]], strip_offset + index, 1, -hardness)
    for index in range(len(slots)):
        link(slot_offset + index, sink, 1, 0)
    for index, strip in enumerate(strips):
        for slot_index, slot in enumerate(slots):
            if slot["booth"] in strip["booths"]:
                link(strip_offset + index, slot_offset + slot_index, 1, 0)

    while True:
        dist = [math.inf] * len(graph)
        dist[source] = 0
        prev = [None] * len(graph)
        for _ in range(len(graph) - 1):
            moved = False
            for tail in range(len(graph)):
                if dist[tail] == math.inf:
                    continue
                for edge_index, (head, capacity, cost, _) in enumerate(graph[tail]):
                    if capacity > 0 and dist[tail] + cost < dist[head]:
                        dist[head] = dist[tail] + cost
                        prev[head] = (tail, edge_index)
                        moved = True
            if not moved:
                break
        if prev[sink] is None:
            break
        node = sink
        while node != source:
            tail, edge_index = prev[node]
            edge = graph[tail][edge_index]
            edge[1] -= 1
            graph[node][edge[3]][1] += 1
            node = tail

    slot_nodes = {slot_offset + index: index for index in range(len(slots))}
    chosen = {}
    for index, strip in enumerate(strips):
        for head, capacity, _, _ in graph[strip_offset + index]:
            if head in slot_nodes and capacity == 0:
                chosen[strip["sample_id"]] = slots[slot_nodes[head]]
                break
    return chosen


def schedule(strips: list[dict], slots: list[dict]) -> list[dict]:
    """Pair strips with slots and explain every selected and rejected strip."""
    chosen = assign(strips, slots)
    by_condition = {}
    for strip in strips:
        by_condition.setdefault(strip["condition"], []).append(strip["sample_id"])
    items = []
    for strip in sorted(strips, key=lambda item: item["sample_id"]):
        sample_id = strip["sample_id"]
        percent = f"{strip['p_over']:.0%}"
        slot = chosen.get(sample_id)
        if slot is not None:
            contested = len(by_condition[strip["condition"]]) > 1
            reason = (f"超35秒概率 {percent}，同工况 {len(by_condition[strip['condition']])} 张中它最难判断，优先排入"
                      if contested else f"超35秒概率 {percent}，空档充足直接排入")
            items.append({
                "sample_id": sample_id, "condition": strip["condition"],
                "p_over": strip["p_over"], "decision": "selected",
                "booth": slot["booth"], "starts": slot["starts"], "ends": slot["ends"],
                "slot_id": slot["id"], "reason": reason,
            })
            continue
        if not strip["booths"]:
            reason = "未填写可去相亭"
        elif len(by_condition[strip["condition"]]) > 1 and any(
            mate in chosen for mate in by_condition[strip["condition"]]
        ):
            winner = next(mate for mate in sorted(by_condition[strip["condition"]]) if mate in chosen)
            reason = f"同工况已排 {winner}，每工况至多一张"
        elif not any(slot["booth"] in strip["booths"] for slot in slots):
            reason = "可去相亭均无剩余空档"
        else:
            reason = "剩余空档不足，让位给超时更难判断的试纸"
        items.append({
            "sample_id": sample_id, "condition": strip["condition"],
            "p_over": strip["p_over"], "decision": "rejected",
            "booth": None, "starts": None, "ends": None, "slot_id": None,
            "reason": reason,
        })
    return items
