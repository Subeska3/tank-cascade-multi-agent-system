"""Run: one population of agents plus an observer that records what they say.

The recorder never makes decisions for the agents. It only keeps the message
log (for the dashboard and the butterfly-effect comparison) and outcome tallies.
"""
import json

from .config import ORDER, TANKS, PROTO_FEATURE, merge_factors, org_name


def _slug(name):
    return name.lower().replace("-", "")


class Run:
    def __init__(self, prefix, factors, seed, pert=None, log=True, domain="localhost"):
        self.prefix = prefix
        self.F = merge_factors(factors)
        self.seed = int(seed)
        self.pert = pert or None
        self.log = log
        self.domain = domain
        self.day = 0
        self.done = False
        self.messages = []      # full message objects (only when log=True)
        self.sig = []           # compact signature of every message, in send order
        self.counts = {}        # per performative
        self.features = {"comm": 0, "coord": 0, "neg": 0}
        self.events = []
        self.flood_days = {t: 0 for t in ORDER}
        self.breaches = []
        self.river = 0.0
        self.lost = 0.0
        self.last_rain = None
        self.lp_active = False
        self.agents = {}        # name -> agent
        self._jid_to_name = {}

    # ---- naming -------------------------------------------------------
    def jid(self, name):
        j = f"{self.prefix}-{_slug(name)}@{self.domain}"
        self._jid_to_name[j] = name
        return j

    def name_of(self, jid):
        return self._jid_to_name.get(str(jid).split("/")[0], str(jid))

    # ---- observer -----------------------------------------------------
    def record(self, frm, to, perf, proto, body):
        self.counts[perf] = self.counts.get(perf, 0) + 1
        self.features[PROTO_FEATURE.get(proto, "coord")] += 1
        b = json.dumps(body, sort_keys=True) if isinstance(body, (dict, list)) else str(body)
        self.sig.append(f"{self.day}|{frm}|{to}|{perf}|{proto}|{b}")
        if self.log:
            self.messages.append(dict(day=self.day, frm=frm, to=to, perf=perf, proto=proto, body=body))

    def event(self, tank, text):
        self.events.append(dict(day=self.day, tank=tank, text=text))

    # ---- views ---------------------------------------------------------
    def tank(self, tid):
        return self.agents[tid]

    def org(self, tid):
        return self.agents[org_name(tid)]

    def summary(self):
        orgs = [self.org(t) for t in ORDER]
        harvest = sum(o.harvest or 0 for o in orgs)
        ha = sum(TANKS[t]["area"] * (self.org(t).frac or 0) for t in ORDER)

        def yph(ids):
            h = sum(self.org(t).harvest or 0 for t in ids)
            a = sum(TANKS[t]["area"] for t in ids)
            return h / a

        head, tail = yph(["T1"]), yph(["T5", "T6"])
        return dict(
            harvest=harvest, ha=ha, floodDays=sum(self.flood_days.values()), breaches=len(self.breaches),
            failures=sum(1 for o in orgs if o.failed), equity=(tail / head if head > 0 else 0),
            messages=len(self.sig), tailHarvest=sum(self.org(t).harvest or 0 for t in ["T5", "T6"]),
        )

    def snapshot(self, msg_limit=150):
        tanks = {}
        for t in ORDER:
            ta, o = self.tank(t), self.org(t)
            d = TANKS[t]
            tanks[t] = dict(
                id=t, name=d["name"], down=d["down"], spillTo=d["spillTo"], depth=d["depth"], area=d["area"],
                cap=ta.cap, storage=ta.storage, breached=ta.breached, surcharge=ta.surcharge,
                flowOut=ta.flow_out, spillOut=ta.spill_out, hist=[round(x, 2) for x in ta.hist],
                org=dict(id=o.aname, frac=o.frac, decision=o.decision, failed=o.failed, lastRatio=o.last_ratio,
                         harvest=o.harvest, start=o.crop_start, kannaDay=o.kanna_day),
            )
        last_day = self.messages[-1]["day"] if self.messages else 0
        todays = [m for m in self.messages if m["day"] == last_day][-msg_limit:]
        recent_neg = [m for m in self.messages if PROTO_FEATURE.get(m["proto"]) == "neg"][-80:]
        return dict(
            day=self.day, done=self.done, F=self.F, lastRain=self.last_rain, lpActive=self.lp_active,
            tanks=tanks, counts=self.counts, features=self.features, events=self.events[-30:],
            messages=todays, recentNeg=recent_neg, summary=self.summary(), sigLen=len(self.sig),
        )


def first_divergence(a, b):
    """Index of the first message where two runs differ, or -1."""
    n = min(len(a.sig), len(b.sig))
    for i in range(n):
        if a.sig[i] != b.sig[i]:
            return i
    return -1
