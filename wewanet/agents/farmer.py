"""FarmerOrgAgent: the farmer organisation of one tank's command area.

At the kanna meeting it decides how much land to cultivate (full, bethma or
fallow) from the tank level, the seasonal outlook and prices. During the season
it REQUESTs irrigation from its tank and tracks crop stress, floods and failure.
"""
import random

from ..config import TANKS, agent_seed
from ..messaging import WewaAgent, perf, proto, body


class FarmerOrgAgent(WewaAgent):
    def __init__(self, run, tank_id):
        super().__init__(run, "FO-" + tank_id[1:])
        F = self.F
        d = TANKS[tank_id]
        self.tid = tank_id
        self.area = d["area"]
        self.depth = d["depth"]
        self.catchK = d["catchK"]
        self.rng = random.Random(agent_seed(run.seed, self.aname))
        self.frac = None
        self.decision = "waiting"
        self.crop_start = None
        self.kanna_day = 6 + self.depth * 4 + (int(F["plantDelayDays"]) if F["plantDelayTank"] == tank_id else 0)
        self.dur = 90 if F["variety"] == "3" else 105
        self.stress = 0
        self.flower_stress = 0
        self.failed = False
        self.flood_dmg = 0.0
        self.ele_loss = 0.0
        self.pest_hit = self.rng.random() < F["pest"] / 100
        self.harvest = None
        self.need = 0.0
        self.last_ratio = None

    async def handle(self, msg):
        p, pr, b = perf(msg), proto(msg), body(msg)
        if pr == "kanna":
            await self.kanna(msg, b)
        elif pr == "irrigation" and p == "QUERY-REF":
            await self.request_water(msg, b)
        elif pr == "irrigation" and p in ("AGREE", "REFUSE"):
            await self.received_water(b["amount"])
            await self.reply(msg, "CONFIRM", "received")
        elif pr == "flood":
            self.flood_dmg += b["dmg"]
            await self.reply(msg, "CONFIRM", "noted")
        elif pr == "incident":
            self.ele_loss += 0.1
            await self.reply(msg, "CONFIRM", "noted")
        elif pr == "day-end":
            d = b["day"]
            if self.crop_start is not None and self.harvest is None and d == self.crop_start + self.dur:
                self.harvest = self.harvest_now()
            if b.get("last") and self.harvest is None:
                self.harvest = self.harvest_now(partial_day=d + 1)
            await self.reply(msg, "INFORM", dict(harvest=None if self.harvest is None else round(self.harvest, 1)))

    async def kanna(self, msg, b):
        """Season plan from a water budget: what the tank holds plus expected inflow, against crop need."""
        F = self.F
        d = b["day"]
        self.kanna_day = d
        runoff = 0.25 + (1 - F["forest"] / 100) * 0.25
        up_k = sum(t["catchK"] for t in TANKS.values() if t["depth"] < self.depth) * 0.3
        outlook = (560 if F["season"] == "maha" else 190) * b["outlook"] / 100
        budget = (b["level"] + outlook * (self.catchK + up_k) * runoff * 0.6) / (self.area * (7 if F["season"] == "maha" else 11))
        econ = (F["paddyPrice"] / 110) * (0.6 + 0.4 * F["fert"] / 100) / (F["diesel"] / 350) ** 0.35
        self.frac = 1 if budget >= 1 / econ else 0.5 if budget >= 0.5 / econ else 0
        self.decision = {1: "full", 0.5: "bethma", 0: "fallow"}[self.frac]
        self.crop_start = d + 7
        await self.reply(msg, "INFORM", dict(plan=self.decision, ha=round(self.area * self.frac, 1)))

    def demand_per_ha(self, d, rain):
        F = self.F
        if not self.frac or self.failed:
            return 0.0
        age = d - self.crop_start
        if age < -7 or age >= self.dur:
            return 0.0
        if age < 0:
            base = 0.15
        else:
            f = age / self.dur
            base = 0.10 if f < 0.55 else 0.12 if f < 0.7 else 0.08 if f < 0.86 else 0.03
        share = F["paddyShare"] / 100
        base *= share + (1 - share) * 0.4
        return max(0.0, base - rain * 0.008)

    async def request_water(self, msg, b):
        d = b["day"]
        self._day = d
        need = self.demand_per_ha(d, b["rain"]) * self.area * (self.frac or 0)
        self.need = need
        if need <= 0:
            self.last_ratio = None
            await self.reply(msg, "INFORM", dict(need=0))
            return
        ask = need
        if self.rng.random() > self.F["coop"] / 100:  # out of turn: ask for extra
            ask *= 1.3
        await self.reply(msg, "REQUEST", dict(ask=round(ask, 2), need=round(need, 2)))

    async def received_water(self, got):
        d, need = self._day, self.need
        ratio = got / need if need > 0 else None
        self.last_ratio = ratio
        if self.crop_start is not None and d >= self.crop_start and ratio is not None:
            f = (d - self.crop_start) / self.dur
            if ratio < 0.6:
                self.stress += 1
                if 0.55 <= f < 0.7:
                    self.flower_stress += 1
            if self.flower_stress > 5 and not self.failed:
                self.failed = True
                self.run.event(self.tid, f"{self.aname} crop failed at flowering")
                await self.tell("officer", "FAILURE", "crop", "lost at flowering")

    def harvest_now(self, partial_day=None):
        F = self.F
        if not self.frac or self.failed:
            return 0.0
        share = F["paddyShare"] / 100
        y = self.area * self.frac * (share * 4.2 + (1 - share) * 3.0)
        y *= max(0, 1 - 0.012 * self.stress) * max(0, 1 - self.flood_dmg) * (0.7 if self.pest_hit else 1) * max(0, 1 - self.ele_loss)
        if partial_day is not None:
            y *= max(0, min(1, (partial_day - self.crop_start) / self.dur))
        return y
