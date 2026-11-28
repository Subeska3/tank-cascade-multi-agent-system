"""ClockAgent: drives the simulation one day at a time with an FSMBehaviour.

Each day is a fixed sequence of states, so the run is reproducible: the same
seed always produces exactly the same messages. That is what makes the
butterfly-effect comparison fair.

    START -> WAIT -> WEATHER -> OFFICER -> TANKS -> CLOSE -> WAIT ... -> FINISHED

TANKS calls the tanks upstream first (coordination). With coordination
switched off they are called in reverse, so water arrives a day late.
"""
from spade.behaviour import FSMBehaviour, State

from ..config import ORDER, org_name
from ..messaging import WewaAgent

START, WAIT, WEATHER, OFFICER, TANKS, CLOSE, FINISHED = (
    "START", "WAIT", "WEATHER", "OFFICER", "TANKS", "CLOSE", "FINISHED")


class ClockAgent(WewaAgent):
    def __init__(self, run, control):
        super().__init__(run, "clock")
        self.control = control

    class Start(State):
        async def run(self):
            ag = self.agent
            for t in ORDER:
                await ag.ask(t, "REQUEST", "start", "subscribe to weather")
            await ag.ask("officer", "REQUEST", "start", "subscribe to forecasts")
            self.set_next_state(WAIT)

    class Wait(State):
        async def run(self):
            ag = self.agent
            if ag.run.day >= ag.F["days"]:
                self.set_next_state(FINISHED)
                return
            await ag.control.wait_turn(ag.run)
            self.set_next_state(WEATHER)

    class Weather(State):
        async def run(self):
            await self.agent.ask("weather", "REQUEST", "tick", dict(day=self.agent.run.day))
            self.set_next_state(OFFICER)

    class Officer(State):
        async def run(self):
            await self.agent.ask("officer", "REQUEST", "tick", dict(day=self.agent.run.day))
            self.set_next_state(TANKS)

    class Tanks(State):
        async def run(self):
            ag = self.agent
            order = ORDER if ag.F["coordination"] else list(reversed(ORDER))
            for t in order:
                await ag.ask(t, "REQUEST", "tick", dict(day=ag.run.day))
            self.set_next_state(CLOSE)

    class Close(State):
        async def run(self):
            ag = self.agent
            d = ag.run.day
            last = d + 1 >= ag.F["days"]
            for t in ORDER:
                await ag.ask(org_name(t), "REQUEST", "day-end", dict(day=d, last=last))
            ag.run.day += 1
            self.set_next_state(WAIT)

    class Finished(State):
        async def run(self):
            self.agent.run.done = True
            self.agent.control.notify()

    async def setup(self):
        await super().setup()
        fsm = FSMBehaviour()
        fsm.add_state(name=START, state=self.Start(), initial=True)
        fsm.add_state(name=WAIT, state=self.Wait())
        fsm.add_state(name=WEATHER, state=self.Weather())
        fsm.add_state(name=OFFICER, state=self.Officer())
        fsm.add_state(name=TANKS, state=self.Tanks())
        fsm.add_state(name=CLOSE, state=self.Close())
        fsm.add_state(name=FINISHED, state=self.Finished())
        for a, b in [(START, WAIT), (WAIT, WEATHER), (WAIT, FINISHED), (WEATHER, OFFICER),
                     (OFFICER, TANKS), (TANKS, CLOSE), (CLOSE, WAIT)]:
            fsm.add_transition(source=a, dest=b)
        self.add_behaviour(fsm)
