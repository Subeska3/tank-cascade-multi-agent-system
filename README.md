# WewaNet: a tank cascade multi-agent system (SPADE)

A dry-zone tank cascade (*ellangawa*) modelled as a multi-agent system in
[SPADE](https://spadeagents.eu), with a live dashboard. Built to show the
essential features of a MAS (communication, coordination, negotiation) and
how emergent behaviour and the butterfly effect come out of them.

## Run it

Python 3.10 or newer.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

Open http://127.0.0.1:8080. `run.py` starts SPADE's embedded XMPP server,
the agents and the dashboard in one process; nothing else needs installing.

Without the dashboard:

```bash
python headless.py --scenario E1
python headless.py --scenario E2            # twin run, butterfly effect
python headless.py --scenario E2 --sweep    # plus the sensitivity sweep
```

## The agents

| Agent | Count | Role |
|---|---|---|
| `TankAgent` | 6 | One wewa. Stores water, irrigates its tract, negotiates surplus, spills, can breach. |
| `FarmerOrgAgent` | 6 | Farmer organisation of each tank. Decides full / bethma / fallow at the kanna meeting, requests water, tracks crop stress. |
| `WeatherAgent` | 1 | Rain, the low-pressure forecast, the seasonal outlook, elephant incidents. |
| `OfficerAgent` | 1 | Irrigation officer. Queries tank levels, orders pre-release before storms, runs the kanna meetings. |
| `ClockAgent` | 1 | Drives each day with an `FSMBehaviour`: WAIT, WEATHER, OFFICER, TANKS, CLOSE. |

Cascade: Ihalagama (T1) branches to Kumbuk (T2) and Maha (T3); both feed
Medagama (T4); Maha also feeds Kuda (T5); T4 and T5 feed Pahalagama (T6),
which drains to the river.

## The three essential features

**Communication = water.** Every movement of water is a FIPA `INFORM`
message (`water-flow`, `spill`, `rainfall`). Tanks and the officer
`SUBSCRIBE` to the weather agent. A change at the head tank can only reach
the other tanks through these messages.

**Coordination = directing water.** The clock calls tanks upstream first,
so water arrives the same day. The officer `QUERY-REF`s tank levels, sends a
`REQUEST` to pre-release before a forecast storm (tail first), and holds the
kanna meetings head to tail. Tanks ration irrigation when they are low.

**Negotiation = identifying lower-stream tanks.** A tank with surplus runs
the FIPA Contract Net protocol: `CFP` to each tank below it, answered by
`PROPOSE` (free capacity and need), `REFUSE` (full) or `FAILURE` (channel
broken); then `ACCEPT-PROPOSAL` to the best and `REJECT-PROPOSAL` to the
rest; then the water follows as an `INFORM`.

## Butterfly effect

The clock runs every day as a fixed sequence of messages and every agent has
its own seeded random generator, so the same seed always gives exactly the
same messages (`headless.py` checks this). Run B differs from run A only by
one tiny change, so any difference is caused by that change.

With the default seed (11), a storm 2% stronger tips Ihalagama past its bund
margin. The breach pulse travels down as water messages and Maha, Medagama
and Pahalagama breach too: about 1,000 t less paddy. At +1% almost nothing
changes. The sensitivity sweep shows the jump: the outcome is not
proportional to the cause.

It amplifies because of thresholds and feedback: the spill level, the bund
margin, the kanna decision rule (full / bethma / fallow), crop failure after
too many dry days at flowering, and the Contract Net winner flipping when two
proposals are close.

## Project layout

```
run.py                     embedded XMPP server + agents + dashboard
headless.py                run scenarios from the terminal
static/index.html          dashboard (reads the agents' state, sends play/pause/step)
wewanet/config.py          tanks, default factors, scenarios
wewanet/messaging.py       base agent: Inbox behaviour, ask / tell / reply helpers
wewanet/recorder.py        Run: message log, outcome tallies, first divergence
wewanet/population.py      starts and stops one set of agents; Control paces clocks
wewanet/server.py          aiohttp routes for the dashboard
wewanet/agents/            weather.py, tank.py, farmer.py, officer.py, clock.py
```

## Scenarios

E1 baseline; E2 and E3 butterfly tests (+2% and +1% storm); E4 broken
channel; E5 stuck sluice; E6 drought; E7 selfish upstream farmers;
E8 negotiation off; E9 coordination off; E10 diesel price shock; E11 Yala
season. Every factor in the left panel can also be changed by hand.

## Notes

- Units are thousand cubic metres for water and hectares for land. The
  numbers are calibrated to behave plausibly, not measured from a real cascade.
- Agents in the same process exchange messages through SPADE's container
  without going over the network; they still register with the XMPP server.
- If port 5222 is already in use (another XMPP server), stop it first.
