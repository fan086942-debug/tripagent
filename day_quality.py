"""Compare complete feasible days without changing any stops or times."""
from collections import Counter

from scenic import distance


def evaluate(items, groups, weights, pace, themes):
    """Account for interactions that cannot be observed at a single stop."""
    visits = [i for i in items if i.get("score_detail") and i["period"] != "lunch"]
    if not visits:
        return {"adjustment": 0}
    anchors = []
    for item in visits:
        parts = item["score_detail"]
        signal = parts["prominence"]
        if (signal["normalized"] >= .88 and signal["evidence"]
                and parts["quality"]["normalized"] >= .5
                and parts["quality"]["raw"]["role"] in ("main", "independent")
                and (len(themes) != 1 or parts["interest"]["normalized"] > .5)):
            anchors.append(item["place"]["id"])

    # Only score excess time after subtracting the leg and a real rest buffer.
    # A long half-day visit or a slow itinerary may intentionally end early.
    buffer = 75 if pace == "慢游" else 45
    idle = sum(max(0,b["start"]-a["end"]-(b.get("leg") or {}).get("minutes",0)-buffer)
               for a,b in zip(items,items[1:]) if not a.get("flexible") and not b.get("flexible"))
    if pace != "慢游" and len(visits) >= 2:
        idle += max(0,1050-items[-1]["end"]-60)

    # Detect A -> B -> near A. Geographic proximity is evidence of shape only,
    # never a substitute for driving time or a claim that a road exists.
    returns = 0
    for a,b,c in zip(visits,visits[1:],visits[2:]):
        start,via,end = a["place"],b["place"],c["place"]
        if all(p.get("latitude") is not None and p.get("longitude") is not None
               for p in (start,via,end)):
            shorter = min(distance(start,via),distance(via,end))
            if shorter > 1.5 and distance(start,end) < .4*shorter:
                returns += 1
    counts = Counter(groups[i["place"]["id"]] for i in visits)
    repeats = len(visits)-len(counts)
    # Small, bounded tie-breakers. All contributions track their corresponding
    # ablation switch. The existing first-title bonus remains a slot signal.
    coverage = weights["prominence"] * (.32*bool(anchors) + .16*(len(anchors)>1))
    adjustment = (coverage - weights["route"]*.35*returns
                  - weights["timing"]*min(.6,idle/180)
                  - weights["diversity"]*repeats*(.2 if len(themes)==1 else .65))
    return dict(anchors=anchors, excess_idle_minutes=idle, geographic_returns=returns,
                repeated_types=repeats, adjustment=round(adjustment,4))


def rank(states, size, groups, weights, pace, themes):
    # The incoming beam is already bounded and includes all hard checks.
    # Add each day's adjustment only once, never rewrite a shared route prefix.
    ranked = []
    for score,route,used,low,high,walked in states:
        detail = evaluate(route[-size:],groups,weights,pace,themes)
        ranked.append((score+detail["adjustment"],route,used,low,high,walked))
    return sorted(ranked,key=lambda state:-state[0])
