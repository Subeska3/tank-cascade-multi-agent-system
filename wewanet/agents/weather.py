"""WeatherAgent: rain, the low-pressure forecast, the seasonal outlook and wildlife incidents.

Communication (water): rain is the first message in the chain. Tanks and the
officer SUBSCRIBE; the agent INFORMs subscribers every day.
"""
import math
import random

from ..config import ORDER, agent_seed, org_name
from ..messaging import WewaAgent, perf, proto, body


class WeatherAgent(WewaAgent):
    def __init__(self, run):
        super().__init__(run, "weather")
        F = self.F
        self.rng = random.Random(agent_seed(run.seed, "weather"))
        eco = random.Random(agent_seed(run.seed, "wildlife"))
        self.subscribers = {"rainfall": set(), "forecast": set()}
        # wildlife incidents are drawn once per season, identical in twin runs
        self.incidents = []
        for _ in range(int(F["elephants"])):
            self.incidents.append(dict(
                day=10 + int(eco.random() * (F["days"] - 20)),
                tank=ORDER[int(eco.random() * 6)],
                kind="bund" if eco.random() < 0.5 else "crop",
            ))

    async def handle(self, msg):
        p, pr, b = perf(msg), proto(msg), body(msg)
        if p == "SUBSCRIBE":
            self.subscribers.setdefault(pr, set()).add(self.sender(msg))
            await self.reply(msg, "AGREE", "subscribed")
        elif p == "REQUEST" and pr == "tick":
            await self.day(b["day"])
            await self.reply(msg, "INFORM", "done")

    def rain_today(self, d):
        F, pert, rng = self.F, self.run.pert, self.rng
        maha = F["season"] == "maha"
        wet = (0.5 if d < 80 else 0.22) if maha else 0.16
        mean = (13 if maha else 9) * F["rainPct"] / 100
        p = wet * (0.2 if d < F["onsetDelay"] else 1)
        u, v = rng.random(), rng.random()
        base = 0.0
        if u < p:
            base = mean * (-math.log(max(v, 1e-9))) ** F["extreme"] / (1 + 0.72 * (F["extreme"] - 1))
        lp, k = 0.0, d - F["lpDay"]
        if F["lpDepth"] > 0 and 0 <= k < 3:
            lp = [0.5, 1, 0.6][k] * F["lpDepth"] / 100 * 170
            if pert and pert["type"] == "lp":
                lp *= 1 + pert["delta"] / 100
        per = {}
        for t in ORDER:
            s = 0.85 + 0.3 * rng.random()
            per[t] = base * s + lp * (1.2 if t == "T1" else 1) * s
        if pert and pert["type"] == "rain" and d == pert.get("day"):
            per["T1"] += pert["delta"]
        return per

    async def day(self, d):
        F, run = self.F, self.run
        rain = self.rain_today(d)
        run.last_rain = rain
        run.lp_active = F["lpDepth"] > 0 and F["lpDay"] <= d < F["lpDay"] + 3
        if d == 0:
            await self.ask("officer", "INFORM", "outlook", dict(rainPct=F["rainPct"]))
        # forecast of the low-pressure system, delayed by the information delay factor
        if F["lpDepth"] > 0 and d == F["lpDay"] - 2 + F["commDelay"] and "officer" in self.subscribers["forecast"]:
            await self.ask("officer", "INFORM", "forecast", dict(inDays=F["lpDay"] - d, depth=F["lpDepth"]))
        for e in [e for e in self.incidents if e["day"] == d]:
            if e["kind"] == "bund":
                await self.ask(e["tank"], "INFORM", "incident", dict(kind="bund", day=d))
                run.event(e["tank"], "Elephants damaged the bund")
            else:
                await self.ask(org_name(e["tank"]), "INFORM", "incident", dict(kind="crop", day=d))
                run.event(e["tank"], "Elephants raided the paddy")
        for t in ORDER:  # fixed order keeps the run reproducible
            if t in self.subscribers["rainfall"]:
                await self.ask(t, "INFORM", "rainfall", round(rain[t], 2))
