"""One shared occupancy policy for outings, beam states and optional additions."""
from collections import defaultdict

from revision_intent import Clarification


class Sites:
    def __init__(self, relations):
        self.relations = relations
        self.roots = {pid:r["root"] for pid,r in relations.items()}
        self.independent = {pid for pid,r in relations.items() if r["role"] == "independent"}
        self.members = defaultdict(set)
        for pid, root in self.roots.items():
            self.members[root].add(pid)
        self.folded = {pid for pid,root in self.roots.items() if pid != root and pid not in self.independent}

    def root(self, pid):
        return self.roots.get(pid,pid)

    def conflicts(self, ids, today=()):
        """Block a third stop and allow a second only for distinct content."""
        taken = defaultdict(set)
        for pid in ids:
            if pid in self.roots:
                taken[self.root(pid)].add(pid)
        blocked = set()
        for root, members in taken.items():
            if len(members) >= 2:
                blocked.update(self.members[root])
            elif members - self.independent:
                blocked.update(self.members[root] - self.independent)
        for pid in today:
            blocked.update(self.members.get(self.root(pid), ()))
        return blocked

    def check(self, ids, same_day=False):
        seen = defaultdict(set)
        for pid in ids:
            if pid in self.roots:
                seen[self.root(pid)].add(pid)
        if any(len(group)>2 or len(group-self.independent)>1 or (same_day and len(group)>1)
               for group in seen.values()):
            raise Clarification("指定或锁定的地点属于同一景区。可以合为一站游览，或分日参观独立展馆。请确认要保留的地点。")

    def extras(self, days, pool, must):
        if not self.relations:
            return pool
        names = {i["walk_stop"]["name"] for day in days for i in day["items"] if i.get("walk_stop")}
        taken = {self.root(i["place"]["id"]) for day in days for i in day["items"]}
        taken.update(self.root(p.id) for p in pool if p.name in names)
        taken.update(self.root(d["evening"]["place"]["id"]) for d in days if d.get("evening",{}).get("place"))
        taken.update(self.root(pid) for pid in must)
        result = []
        for p in pool:
            if p.id in must or (p.id not in self.folded and self.root(p.id) not in taken):
                result.append(p)
                taken.add(self.root(p.id))
        return result

    def annotate(self, day, lookup):
        for item in day["items"]:
            pid = item["place"]["id"]
            children = [lookup[k].name for k,r in self.relations.items()
                        if r["root"]==pid and k in lookup and r["role"]=="child" and k!=pid]
            if children and item.get("activity") and not item.get("flexible"):
                item["activity"] += " 园内可留意" + "、".join(children[:2]) + "。"
