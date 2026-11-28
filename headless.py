"""Run a scenario without the dashboard and print the results.

    python headless.py --scenario E2
    python headless.py --scenario E1 --seed 7
    python headless.py --scenario E2 --sweep
"""
import argparse
import asyncio
import logging
import time

import spade

from wewanet.config import SCENARIOS, DEFAULT_SEED, merge_factors
from wewanet.population import Control, start_population, stop_population, run_to_end
from wewanet.recorder import first_divergence


def fmt(s):
    return (f"harvest {s['harvest']:7.0f} t | area {s['ha']:4.0f} ha | flood days {s['floodDays']:2d} | "
            f"breaches {s['breaches']} | failures {s['failures']} | tail/head {s['equity']:.2f} | messages {s['messages']}")


async def season(factors, seed, pert, prefix, log=True):
    control = Control(paced=False)
    run = await start_population(prefix, factors, seed, pert, control, log=log)
    await run_to_end([run])
    await stop_population(run)
    return run


async def main(args):
    sc = next(s for s in SCENARIOS if s["id"] == args.scenario)
    factors = merge_factors(sc["f"])
    pert = dict(sc.get("pert") or dict(type="lp", delta=2))
    pert.setdefault("day", factors["lpDay"])
    print(f"\n{sc['n']}  (seed {args.seed})\n")
    t0 = time.time()
    a = await season(factors, args.seed, None, "a")
    print("Run A (baseline):", fmt(a.summary()))
    print("  breaches:", [(b["day"], b["tank"]) for b in a.breaches] or "none")
    if sc.get("twin") or args.sweep:
        a2 = await season(factors, args.seed, None, "a2")
        same = a.sig == a2.sig
        print(f"Run A again, same seed: {'identical' if same else 'DIFFERENT'} ({len(a2.sig)} messages)")
        b = await season(factors, args.seed, pert, "b")
        print(f"Run B ({pert}):", fmt(b.summary()))
        print("  breaches:", [(x["day"], x["tank"]) for x in b.breaches] or "none")
        i = first_divergence(a, b)
        if i >= 0:
            print(f"First divergence at message {i + 1}:")
            print("  A:", a.sig[i])
            print("  B:", b.sig[i])
    if args.sweep:
        print("\nSensitivity sweep (storm strength):")
        base = a.summary()
        for k, dl in enumerate([-4, -3, -2, -1, -0.5, 0.5, 1, 1.5, 2, 3, 4]):
            r = await season(factors, args.seed, dict(type="lp", delta=dl), f"s{k}", log=False)
            s = r.summary()
            print(f"  {dl:+5}%  harvest {s['harvest'] - base['harvest']:+7.0f} t   breaches {[x['tank'] for x in r.breaches]}")
    print(f"\nDone in {time.time() - t0:.1f} s")


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    p = argparse.ArgumentParser()
    p.add_argument("--scenario", default="E1")
    p.add_argument("--seed", type=int, default=DEFAULT_SEED)
    p.add_argument("--sweep", action="store_true")
    spade.run(main(p.parse_args()), embedded_xmpp_server=True)
