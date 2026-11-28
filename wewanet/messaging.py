"""Base agent: FIPA-style messaging helpers on top of SPADE.

Every agent has one CyclicBehaviour (Inbox) that receives all messages.
- A reply to something this agent asked for completes the waiting `ask()`.
- Anything else is passed to `handle()` in its own task, so an agent can
  answer a call for proposals while it is busy with its own turn.
"""
import asyncio
import json
import logging
import uuid

from spade.agent import Agent
from spade.behaviour import CyclicBehaviour
from spade.message import Message

log = logging.getLogger("wewanet")


class WewaAgent(Agent):
    def __init__(self, run, name, password="wewanet"):
        super().__init__(run.jid(name), password)
        self.run = run
        self.aname = name
        self.F = run.F
        self._pending = {}
        self._inbox = None
        run.agents[name] = self

    class Inbox(CyclicBehaviour):
        async def run(self):
            msg = await self.receive(timeout=5)
            if msg is None:
                return
            ag = self.agent
            if msg.get_metadata("reply") == "1" and msg.thread in ag._pending:
                fut = ag._pending.pop(msg.thread)
                if not fut.done():
                    fut.set_result(msg)
            else:
                asyncio.ensure_future(ag._safe_handle(msg))

    async def setup(self):
        self._inbox = self.Inbox()
        self.add_behaviour(self._inbox)

    async def _safe_handle(self, msg):
        try:
            await self.handle(msg)
        except Exception:  # keep the agent alive and show what went wrong
            log.exception("%s failed handling %s", self.aname, msg.body)

    async def handle(self, msg):  # overridden by each agent
        pass

    # ---- message helpers ------------------------------------------------
    def _make(self, to, perf, proto, body, thread=None, reply=False):
        m = Message(to=self.run.jid(to))
        m.set_metadata("performative", perf.lower())
        m.set_metadata("protocol", proto)
        m.set_metadata("ontology", "wewanet-cascade")
        m.set_metadata("language", "json")
        if reply:
            m.set_metadata("reply", "1")
        m.thread = thread or uuid.uuid4().hex
        m.body = json.dumps(body)
        self.run.record(self.aname, to, perf, proto, body)
        return m

    async def tell(self, to, perf, proto, body=None):
        """Send and do not wait for an answer."""
        await self._inbox.send(self._make(to, perf, proto, body))

    async def ask(self, to, perf, proto, body=None, timeout=30):
        """Send and wait for the reply. Returns (performative, body)."""
        m = self._make(to, perf, proto, body)
        fut = asyncio.get_running_loop().create_future()
        self._pending[m.thread] = fut
        await self._inbox.send(m)
        rep = await asyncio.wait_for(fut, timeout)
        return rep.get_metadata("performative").upper(), json.loads(rep.body)

    async def reply(self, msg, perf, body=None):
        to = self.run.name_of(msg.sender)
        await self._inbox.send(self._make(to, perf, proto(msg), body, thread=msg.thread, reply=True))

    def sender(self, msg):
        return self.run.name_of(msg.sender)


def perf(msg):
    return (msg.get_metadata("performative") or "").upper()


def proto(msg):
    return msg.get_metadata("protocol") or ""


def body(msg):
    return json.loads(msg.body) if msg.body else None
