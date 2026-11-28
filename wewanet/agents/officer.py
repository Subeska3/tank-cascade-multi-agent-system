"""OfficerAgent: the irrigation / agrarian officer who coordinates the cascade.

- Queries every tank's level each day (QUERY-REF -> INFORM) and keeps a history,
  so an information delay can be modelled.
- On a low-pressure forecast, REQUESTs tanks to pre-release, tail first.
- Runs the kanna meetings, head to tail, passing each farmer organisation
  the tank level it knows and the seasonal outlook.
"""
from ..config import ORDER, TANKS, org_name
from ..messaging import WewaAgent, perf, proto, body


class OfficerAgent(WewaAgent):
    def __init__(self, run):
        super().__init__(run, "officer")
        self.levels = {t: [] for t in ORDER}
        self.outlook = 100
        self.forecast = None
        self.prerelease_agreed = []
        self.reports = []

    def kanna_day(self, tid):
        F, pert = self.F, self.run.pert
        kd = 6 + TANKS[tid]["depth"] * 4
        if F["plantDelayTank"] == tid:
            kd += int(F["plantDelayDays"])
        if pert and pert["type"] == "plant" and tid == "T2":
            kd += int(pert["delta"])
        return kd

    async def handle(self, msg):
        p, pr, b = perf(msg), proto(msg), body(msg)
        if pr == "start":
            await self.ask("weather", "SUBSCRIBE", "forecast", "low-pressure alerts")
            await self.reply(msg, "INFORM", "ready")
        elif pr == "outlook":
            self.outlook = b["rainPct"]
            await self.reply(msg, "CONFIRM", "noted")
        elif pr == "forecast":
            self.forecast = b
            await self.reply(msg, "CONFIRM", "noted")
        elif pr == "tick":
            await self.day(b["day"])
            await self.reply(msg, "INFORM", "done")
        else:  # flood, breach, crop failure reports
            self.reports.append((self.sender(msg), pr, b))

    async def day(self, d):
        F = self.F
        for t in ORDER:
            _, lv = await self.ask(t, "QUERY-REF", "level")
            self.levels[t].append(lv["storage"])
        # coordination: direct water out of the way before the storm
        if self.forecast and F["coordination"] and d < F["lpDay"] + 2 and not self.prerelease_agreed:
            for t in reversed(ORDER):
                p, _ = await self.ask(t, "REQUEST", "pre-release", dict(on=True, target=0.75))
                if p == "AGREE":
                    self.prerelease_agreed.append(t)
            self.forecast = None
        # kanna meetings, staggered head to tail
        k = F["commDelay"]
        for t in ORDER:
            if d == self.kanna_day(t):
                h = self.levels[t]
                known = h[-1 - k] if len(h) > k else h[-1]
                await self.ask(org_name(t), "REQUEST", "kanna", dict(day=d, level=known, outlook=self.outlook))
