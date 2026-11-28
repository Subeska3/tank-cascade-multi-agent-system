"""Build, start and stop one population of agents, and pace the clocks."""
import asyncio

from .agents import WeatherAgent, TankAgent, FarmerOrgAgent, OfficerAgent, ClockAgent
from .config import ORDER
from .recorder import Run


class Control:
    """Lets the dashboard play, pause and step every clock in lockstep.

    With paced=False (headless runs and the sweep) clocks run at full speed.
    """

    def __init__(self, paced=True, speed=8):
        self.paced = paced
        self.playing = False
        self.speed = speed
        self.allowed = 0          # clocks may start any day < allowed
        self.runs = []
        self._cond = asyncio.Condition()
        self._ticker = None

    async def wait_turn(self, run):
        if not self.paced:
            await asyncio.sleep(0)
            return
        async with self._cond:
            await self._cond.wait_for(lambda: self.allowed > run.day)

    def notify(self):
        asyncio.ensure_future(self._notify())

    async def _notify(self):
        async with self._cond:
            self._cond.notify_all()

    def caught_up(self):
        return all(r.done or r.day >= self.allowed for r in self.runs)

    async def grant(self):
        async with self._cond:
            self.allowed += 1
            self._cond.notify_all()

    async def step(self):
        if self.caught_up():
            await self.grant()

    def start_ticker(self):
        if self._ticker is None:
            self._ticker = asyncio.ensure_future(self._tick_loop())

    async def _tick_loop(self):
        while True:
            if self.playing and self.caught_up() and not all(r.done for r in self.runs):
                await self.grant()
                await asyncio.sleep(1 / max(0.5, self.speed))
            else:
                await asyncio.sleep(0.02)

    def stop(self):
        if self._ticker:
            self._ticker.cancel()
            self._ticker = None


async def start_population(prefix, factors, seed, pert, control, log=True):
    run = Run(prefix, factors, seed, pert, log=log)
    agents = [WeatherAgent(run), OfficerAgent(run)]
    agents += [TankAgent(run, t) for t in ORDER]
    agents += [FarmerOrgAgent(run, t) for t in ORDER]
    await asyncio.gather(*[a.start(auto_register=True) for a in agents])
    clock = ClockAgent(run, control)   # started last, once everyone is listening
    await clock.start(auto_register=True)
    control.runs.append(run)
    return run


async def stop_population(run):
    await asyncio.gather(*[a.stop() for a in run.agents.values() if a.is_alive()], return_exceptions=True)


async def run_to_end(runs, timeout=600):
    loop = asyncio.get_running_loop()
    t0 = loop.time()
    while not all(r.done for r in runs):
        if loop.time() - t0 > timeout:
            raise TimeoutError("season did not finish")
        await asyncio.sleep(0.05)
