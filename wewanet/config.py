"""Static data for the cascade, default factors and the scenario presets."""
import hashlib

# Six tanks in a branching cascade. Units: thousand cubic metres ('000 m3), hectares.
TANK_DEFS = [
    dict(id="T1", name="Ihalagama Wewa", cap=900, catchK=6.0, area=120, down=["T2", "T3"], spillTo="T3", depth=0),
    dict(id="T2", name="Kumbuk Wewa", cap=520, catchK=2.3, area=85, down=["T4"], spillTo="T4", depth=1),
    dict(id="T3", name="Maha Wewa", cap=1000, catchK=3.1, area=160, down=["T4", "T5"], spillTo="T4", depth=1),
    dict(id="T4", name="Medagama Wewa", cap=650, catchK=2.0, area=110, down=["T6"], spillTo="T6", depth=2),
    dict(id="T5", name="Kuda Wewa", cap=420, catchK=1.6, area=70, down=["T6"], spillTo="T6", depth=2),
    dict(id="T6", name="Pahalagama Wewa", cap=880, catchK=2.1, area=150, down=["RIVER"], spillTo="RIVER", depth=3),
]
TANKS = {t["id"]: t for t in TANK_DEFS}
ORDER = [t["id"] for t in TANK_DEFS]
LINKS = [f"{t['id']}>{d}" for t in TANK_DEFS for d in t["down"] if d != "RIVER"]
BUND_MARGIN = {"weak": 0.04, "normal": 0.08, "strong": 0.14}


def org_name(tank_id):
    return "FO-" + tank_id[1:]


DEFAULT_FACTORS = dict(
    season="maha", days=140,
    # weather and nature
    rainPct=100, onsetDelay=0, lpDay=42, lpDepth=70, evap=6, seepage=0.3, forest=60, extreme=1.0,
    # tanks, sluices and channels
    silt=15, stuckSluice="none", brokenLink="none", bund="normal", feed=0,
    # farmers
    paddyShare=100, variety="4", plantDelayTank="none", plantDelayDays=0, coop=90, tapTank="none",
    # officers and rules
    allocRule="equity", commDelay=0, negotiation=True, coordination=True,
    # prices and inputs
    diesel=350, paddyPrice=110, fert=100,
    # wildlife and pests
    elephants=2, pest=10,
)

DEFAULT_SEED = 11

SCENARIOS = [
    dict(id="E1", n="E1: Baseline season", f={},
         note="A normal Maha season with one low-pressure storm around mid-November. Watch the officer ask tanks to pre-release before the storm, and tanks negotiate where their surplus goes."),
    dict(id="E2", n="E2: Butterfly, storm 2% stronger", f={}, twin=True, pert=dict(type="lp", delta=2),
         note="Two runs with the same seed. Run B’s storm is just 2% stronger. Compare the maps and the gap chart, then look at the first point of divergence."),
    dict(id="E3", n="E3: Butterfly, storm 1% stronger", f={}, twin=True, pert=dict(type="lp", delta=1),
         note="The same test with a 1% change. Together with E2 this shows the outcome is not proportional to the cause; run the sensitivity sweep to see the jump."),
    dict(id="E4", n="E4: Broken channel, Ihalagama to Maha", f=dict(brokenLink="T1>T3"),
         note="The channel to Maha Wewa is broken. Maha Wewa answers calls for proposals with FAILURE, so Ihalagama must identify Kumbuk as the only lower-stream tank, and its spill has nowhere to go."),
    dict(id="E5", n="E5: Sluice stuck at Maha Wewa", f=dict(stuckSluice="T3"),
         note="Maha Wewa cannot release or irrigate and refuses the officer’s pre-release request. Coordination breaks at the junction of the cascade."),
    dict(id="E6", n="E6: Drought", f=dict(rainPct=60, onsetDelay=20, lpDepth=0),
         note="Rain 40% below normal and a late monsoon. Farmer organisations read the outlook at the kanna meeting and choose bethma or fallow; the officer rations water."),
    dict(id="E7", n="E7: Selfish upstream farmers", f=dict(tapTank="T1", coop=40),
         note="Water is tapped illegally below Ihalagama and many farmers ignore the rotation. The tail of the cascade loses out."),
    dict(id="E8", n="E8: Negotiation switched off", f=dict(negotiation=False),
         note="Tanks stop sending calls for proposals and always push surplus down their first channel. Compare with E1."),
    dict(id="E9", n="E9: Coordination switched off", f=dict(coordination=False),
         note="No pre-release before the storm, no rationing, and tanks act in any order. Compare floods and harvest with E1."),
    dict(id="E10", n="E10: Diesel price shock", f=dict(diesel=700),
         note="Like the oil price example from the lecture: fuel cost changes the kanna decisions, which changes water demand across the cascade."),
    dict(id="E11", n="E11: Yala season", f=dict(season="yala", lpDepth=0),
         note="The dry season. Tanks start fuller but get little rain, so the kanna meetings choose bethma and fallow."),
]

# Which essential MAS feature each message protocol belongs to (lecture framing).
PROTO_FEATURE = {
    "water-flow": "comm", "spill": "comm", "rainfall": "comm", "forecast": "comm", "outlook": "comm",
    "irrigation": "coord", "kanna": "coord", "pre-release": "coord", "level": "coord", "incident": "coord",
    "flood": "coord", "breach": "coord", "crop": "coord", "tick": "coord", "day-end": "coord", "start": "coord",
    "surplus": "neg",
}


def agent_seed(seed, name):
    """Deterministic per-agent seed, so twin runs draw identical random numbers."""
    h = hashlib.sha256(f"{seed}:{name}".encode()).hexdigest()
    return int(h[:12], 16)


def merge_factors(overrides):
    f = dict(DEFAULT_FACTORS)
    f.update(overrides or {})
    return f
