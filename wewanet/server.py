"""Dashboard web server (aiohttp), running in the same event loop as the agents.

The browser only displays what the SPADE agents are doing. It reads snapshots
of the runs and sends play / pause / step / restart commands to the Control.
"""
import asyncio
import itertools
import logging
import pathlib

from aiohttp import web

from .config import SCENARIOS, DEFAULT_FACTORS, DEFAULT_SEED, TANK_DEFS, LINKS, merge_factors
from .population import Control, start_population, stop_population, run_to_end
from .recorder import first_divergence

STATIC = pathlib.Path(__file__).resolve().parent.parent / "static"
log = logging.getLogger("wewanet")
_ids = itertools.count(1)


class Session:
    def __init__(self):
        self.control = None
        self.A = None
        self.B = None
        self.lock = asyncio.Lock()
        self.sweeping = False

    async def restart(self, factors, seed, twin, pert):
        async with self.lock:
            await self.shutdown()
            n = next(_ids)
            self.control = Control(paced=True)
            self.A = await start_population(f"s{n}a", factors, seed, None, self.control)
            self.B = await start_population(f"s{n}b", factors, seed, pert, self.control) if twin else None
            self.control.start_ticker()

    async def shutdown(self):
        if self.control:
            self.control.stop()
        for r in (self.A, self.B):
            if r:
                await stop_population(r)
        self.A = self.B = None

    def state(self):
        if not self.A:
            return dict(ready=False)
        out = dict(ready=True, playing=self.control.playing, speed=self.control.speed,
                   A=self.A.snapshot(), B=self.B.snapshot() if self.B else None, divergence=None)
        if self.B:
            i = first_divergence(self.A, self.B)
            if i >= 0:
                def msg(run):
                    s = run.sig[i].split("|", 5)
                    return dict(day=int(s[0]), frm=s[1], to=s[2], perf=s[3], proto=s[4], body=s[5])
                out["divergence"] = dict(index=i, a=msg(self.A), b=msg(self.B))
                def full(run, k):
                    m = run.messages[k]
                    return dict(day=m["day"], frm=m["frm"], to=m["to"], perf=m["perf"], proto=m["proto"], body=m["body"])
                lo, hi = max(0, i - 3), min(len(self.A.messages), len(self.B.messages), i + 12)
                out["divergence"]["context"] = [dict(n=k + 1, a=full(self.A, k), b=full(self.B, k)) for k in range(lo, hi)]                
            else:
                out["divergence"] = dict(index=-1, checked=min(len(self.A.sig), len(self.B.sig)))
        return out


session = Session()


async def index(request):
    return web.FileResponse(STATIC / "index.html")


async def meta(request):
    return web.json_response(dict(tanks=TANK_DEFS, links=LINKS, factors=DEFAULT_FACTORS,
                                  scenarios=SCENARIOS, seed=DEFAULT_SEED))


async def start(request):
    data = await request.json()
    factors = merge_factors(data.get("factors"))
    pert = data.get("pert") or dict(type="lp", delta=2, day=factors["lpDay"])
    await session.restart(factors, int(data.get("seed", DEFAULT_SEED)), bool(data.get("twin")), pert)
    session.control.speed = float(data.get("speed", 8))
    return web.json_response(session.state())


async def control(request):
    data = await request.json()
    c = session.control
    if not c:
        return web.json_response(dict(ok=False))
    action = data.get("action")
    if "speed" in data:
        c.speed = float(data["speed"])
    if action == "play":
        c.playing = True
    elif action == "pause":
        c.playing = False
    elif action == "step":
        c.playing = False
        await c.step()
    return web.json_response(dict(ok=True))


async def state(request):
    return web.json_response(session.state())


async def sweep(request):
    """Run many whole seasons in SPADE at full speed, each with a different tiny change."""
    data = await request.json()
    factors = merge_factors(data.get("factors"))
    seed = int(data.get("seed", DEFAULT_SEED))
    ptype, pday = data.get("ptype", "lp"), int(data.get("pday", factors["lpDay"]))
    sets = dict(lp=[-4, -3, -2, -1, -0.5, 0.5, 1, 1.5, 2, 3, 4], rain=[0.5, 1, 2, 3, 5, 8],
                inflow=[0.25, 0.5, 1, 2, 3, 5], plant=[1, 2, 3, 5, 7])
    if ptype == "delay":
        perts = [dict(type="delay", delta=0, day=factors["lpDay"] + k) for k in range(-3, 4)]
    else:
        perts = [dict(type=ptype, delta=v, day=pday) for v in sets.get(ptype, sets["lp"])]
    n = next(_ids)
    control = Control(paced=False)
    runs = []
    try:
        # run in small batches so the dashboard stays responsive
        base = await start_population(f"w{n}base", factors, seed, None, control, log=False)
        runs.append(base)
        for k in range(0, len(perts), 4):
            batch = [await start_population(f"w{n}p{k + j}", factors, seed, p, control, log=False)
                     for j, p in enumerate(perts[k:k + 4])]
            runs += batch
            await run_to_end(batch + [base])
        a = base.summary()
        rows = []
        for p, r in zip(perts, runs[1:]):
            s = r.summary()
            rows.append(dict(pert=p, dHarvest=s["harvest"] - a["harvest"], dTail=s["tailHarvest"] - a["tailHarvest"],
                             floodDays=s["floodDays"], breaches=[x["tank"] for x in r.breaches]))
        return web.json_response(dict(base=dict(summary=a, breaches=[x["tank"] for x in base.breaches]), rows=rows))
    finally:
        for r in runs:
            await stop_population(r)


async def start_server(host="127.0.0.1", port=8080):
    app = web.Application()
    app.router.add_get("/", index)
    app.router.add_get("/api/meta", meta)
    app.router.add_get("/api/state", state)
    app.router.add_post("/api/start", start)
    app.router.add_post("/api/control", control)
    app.router.add_post("/api/sweep", sweep)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, host, port).start()
    return runner
