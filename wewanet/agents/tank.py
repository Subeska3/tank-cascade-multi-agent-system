"""TankAgent: one wewa in the cascade.

- Communication (water): receives rain and upstream water as INFORM messages,
  and passes its own releases and spills downstream the same way.
- Coordination (directing water): follows the officer's pre-release request,
  rations irrigation in a shortage, and is called upstream-first by the clock.
- Negotiation (identifying lower-stream tanks): when it has surplus it sends a
  CFP to every tank below it, compares the PROPOSE replies, and sends
  ACCEPT-PROPOSAL to the best one and REJECT-PROPOSAL to the rest
  (FIPA Contract Net).
"""
from ..config import TANKS, BUND_MARGIN, org_name
from ..messaging import WewaAgent, perf, proto, body


class TankAgent(WewaAgent):
    def __init__(self, run, tank_id):
        super().__init__(run, tank_id)
        F = self.F
        d = TANKS[tank_id]
        self.tid = tank_id
        self.down = d["down"]
        self.spill_to = d["spillTo"]
        self.catchK = d["catchK"]
        self.cap = d["cap"] * (1 - F["silt"] / 100)
        self.storage = self.cap * (0.45 if F["season"] == "maha" else 0.7)
        self.hist = []
        self.breached = False
        self.surcharge = False
        self.bund_margin = BUND_MARGIN[F["bund"]]
        self.bund_damage_until = -1
        self.pre_release = False
        self.flow_out = {}
        self.spill_out = 0.0
        self.rain = 0.0
        self.incoming = {}   # day -> water that arrives that day
        self.org_need = 0.0  # what my farmer organisation needed on its last turn
        self.org = org_name(tank_id)

    # what other agents can know about me, given the information delay
    def known_storage(self):
        k = self.F["commDelay"]
        return self.hist[-1 - k] if len(self.hist) > k else self.storage

    def cap_now(self):
        return self.cap * 0.4 if self.breached else self.cap

    def channel_broken(self, a, b):
        return self.F["brokenLink"] == f"{a}>{b}"

    async def handle(self, msg):
        p, pr, b = perf(msg), proto(msg), body(msg)
        frm = self.sender(msg)
        if pr == "start":
            await self.ask("weather", "SUBSCRIBE", "rainfall", "daily rain")
            await self.reply(msg, "INFORM", "ready")
        elif pr == "rainfall":
            self.rain = float(b)
            await self.reply(msg, "CONFIRM", "received")
        elif pr == "incident":
            self.bund_damage_until = b["day"] + 12
            await self.reply(msg, "CONFIRM", "noted")
        elif pr == "level" and p == "QUERY-REF":
            await self.reply(msg, "INFORM", dict(storage=round(self.storage, 2), cap=round(self.cap, 2)))
        elif pr == "pre-release":
            if self.F["stuckSluice"] == self.tid:
                await self.reply(msg, "REFUSE", "sluice stuck")
            else:
                self.pre_release = bool(b["on"])
                await self.reply(msg, "AGREE", "releasing" if self.pre_release else "back to normal")
        elif pr == "surplus" and p == "CFP":
            await self.on_cfp(msg, frm)
        elif pr == "surplus":  # ACCEPT-PROPOSAL / REJECT-PROPOSAL: the water message follows
            pass
        elif pr in ("water-flow", "spill"):
            day = b["day"]
            self.incoming[day] = self.incoming.get(day, 0.0) + b["amount"]
            if b.get("breach"):
                await self.ask(self.org, "INFORM", "flood", dict(dmg=0.15, cause="breach upstream"))
            await self.reply(msg, "CONFIRM", "received")
        elif pr == "tick":
            await self.turn(b["day"])
            await self.reply(msg, "INFORM", "done")

    async def on_cfp(self, msg, frm):
        """A tank above me has surplus water. Answer with what I can take."""
        if self.channel_broken(frm, self.tid):
            await self.reply(msg, "FAILURE", "channel broken")
            return
        free = max(0.0, self.cap_now() * 0.97 - self.known_storage())
        if free < 1:
            await self.reply(msg, "REFUSE", "full")
            return
        await self.reply(msg, "PROPOSE", dict(free=round(free, 2), need=round(self.org_need, 2)))

    async def turn(self, d):
        F, run, pert = self.F, self.run, self.run.pert
        self.flow_out, self.spill_out, self.surcharge = {}, 0.0, False
        if F["lpDepth"] > 0 and d == F["lpDay"] + 3:
            self.pre_release = False
        # 1. water arriving: rain on the catchment plus upstream releases
        runoff = 0.25 + (1 - F["forest"] / 100) * 0.25
        inflow = self.rain * self.catchK * runoff
        if self.tid == "T1":
            inflow += F["feed"]
            if pert and pert["type"] == "inflow" and d == pert.get("day"):
                inflow += self.storage * pert["delta"] / 100
        arrived = sum(v for k, v in self.incoming.items() if k <= d)
        self.incoming = {k: v for k, v in self.incoming.items() if k > d}
        self.storage += inflow + arrived
        cap_now = self.cap_now()
        # 2. losses
        self.storage -= F["evap"] * (self.cap / 3000) * min(1, self.storage / self.cap) + F["seepage"] / 100 * self.storage
        self.storage = max(0.0, self.storage)
        # 3. irrigation for my farmer organisation (coordination: rationing)
        p, b = await self.ask(self.org, "QUERY-REF", "irrigation", dict(day=d, rain=round(self.rain, 2)))
        self.org_need = b.get("need", 0) if isinstance(b, dict) else 0
        if p == "REQUEST":
            ask_amt, need = b["ask"], b["need"]
            if F["stuckSluice"] == self.tid:
                await self.ask(self.org, "REFUSE", "irrigation", dict(amount=0, reason="sluice stuck"))
            else:
                avail = max(0.0, self.storage - 0.05 * self.cap)
                give = min(ask_amt, avail)
                if F["coordination"] and self.storage / self.cap < 0.35:
                    give = min(give, need * 0.75)
                self.storage -= give
                await self.ask(self.org, "AGREE", "irrigation", dict(amount=round(give, 2)))
        # 4. surplus: identify a lower-stream tank (negotiation) and direct water to it (coordination)
        downs = [x for x in self.down if x != "RIVER"]
        target = 0.75 if self.pre_release else 0.97
        if not self.pre_release and self.storage / self.cap > 0.7:
            for x in downs:
                t = run.tank(x)
                if t.known_storage() / t.cap < 0.3:
                    target = 0.7
        surplus = max(0.0, self.storage - target * cap_now)
        sluice_cap = (0.09 if self.pre_release else 0.06) * self.cap
        surplus = 0.0 if F["stuckSluice"] == self.tid else min(surplus, sluice_cap)
        if surplus > 0.5:
            if self.down[0] == "RIVER":
                self.storage -= surplus
                await self.to_river(surplus, "water-flow")
            elif F["negotiation"]:
                await self.negotiate(d, surplus, downs)
            else:
                x = downs[0]
                if not self.channel_broken(self.tid, x):
                    self.storage -= surplus
                    await self.deliver(d, x, surplus)
        # 5. spill over the spillway (physical, not negotiated)
        if self.storage > cap_now:
            excess = self.storage - cap_now
            spill_cap = 1e9 if self.breached else 0.12 * self.cap
            spill = min(excess, spill_cap)
            x = self.spill_to
            if x == "RIVER":
                self.storage -= spill
                self.spill_out = spill
                await self.to_river(spill, "spill")
            elif not self.channel_broken(self.tid, x):
                self.storage -= spill
                self.spill_out = spill
                await self.deliver(d, x, spill, spill=True)
            if self.storage > cap_now + 0.5:
                self.surcharge = True
                run.flood_days[self.tid] += 1
                await self.ask(self.org, "INFORM", "flood", dict(dmg=0.06, cause="tank overflowing"))
                await self.tell("officer", "INFORM", "flood", "command area flooded")
                margin = self.bund_margin * (0.5 if d <= self.bund_damage_until else 1)
                if not self.breached and self.storage > cap_now * (1 + margin):
                    await self.breach(d)
        self.hist.append(self.storage)

    async def negotiate(self, d, surplus, downs):
        """FIPA Contract Net: CFP -> PROPOSE/REFUSE/FAILURE -> ACCEPT/REJECT."""
        F = self.F
        props = []
        for x in downs:
            p, b = await self.ask(x, "CFP", "surplus", round(surplus, 2))
            if p == "PROPOSE":
                props.append(dict(x=x, free=b["free"], need=b["need"]))

        def score(pr):
            if F["allocRule"] == "equity":
                return pr["need"] * 3 + pr["free"] / self.run.tank(pr["x"]).cap * 10
            return (len(downs) - downs.index(pr["x"])) * 1000 + pr["free"]

        props.sort(key=lambda pr: (-score(pr), pr["x"]))
        left = surplus
        for i, pr in enumerate(props):
            amt = min(left, pr["free"])
            if amt > 0.5:
                await self.tell(pr["x"], "ACCEPT-PROPOSAL", "surplus", round(amt, 2))
                left -= amt
                await self.deliver(d, pr["x"], amt)
            else:
                await self.tell(pr["x"], "REJECT-PROPOSAL", "surplus", "not needed")
        self.storage -= surplus - left

    async def deliver(self, d, x, amount, spill=False, breach=False):
        """Water is the message: send it down a channel to tank x."""
        F, run, pert = self.F, self.run, self.run.pert
        a = amount
        if F["tapTank"] == self.tid:
            tap = a * 0.25
            a -= tap
            run.lost += tap
        self.flow_out[x] = self.flow_out.get(x, 0.0) + a
        late = (pert and pert["type"] == "delay" and self.tid == "T1" and d == pert.get("day")) or not F["coordination"]
        await self.ask(x, "INFORM", "spill" if spill else "water-flow",
                       dict(amount=round(a, 2), day=d + 1 if late else d, breach=breach))

    async def to_river(self, amount, kind):
        self.run.river += amount
        self.flow_out["RIVER"] = self.flow_out.get("RIVER", 0.0) + amount
        self.run.record(self.aname, "RIVER", "INFORM", kind, round(amount, 2))  # the river is not an agent

    async def breach(self, d):
        run = self.run
        self.breached = True
        rel = self.storage * 0.35
        self.storage -= rel
        run.breaches.append(dict(day=d, tank=self.tid))
        run.event(self.tid, f"{TANKS[self.tid]['name']} bund breached")
        await self.ask(self.org, "INFORM", "flood", dict(dmg=0.25, cause="bund breach"))
        await self.tell("officer", "FAILURE", "breach", "bund breached")
        x = self.spill_to
        if x == "RIVER":
            await self.to_river(rel, "spill")
        else:
            await self.deliver(d, x, rel, spill=True, breach=True)
