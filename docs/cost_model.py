"""Cost per reviewing office per day: Bedrock on-demand and self-hosted. Inputs only; no model calls."""

# Prices, USD per 1M tokens, us-east-1, Standard on-demand (AWS Price List, effective 2026-12-01, read 2026-12-08)
PRICES = {"gpt-oss-20b": (0.07, 0.30), "Qwen3 32B": (0.15, 0.60), "gpt-oss-120b": (0.15, 0.60)}

# Cases: low / central / high cost. M = measured or derived from measured, A = assumption.
CASES = {
    "low": dict(chunks=1.5, occ=8.1, M=5, K=10, dedup=0.5, overhead=1.05, window=30, team=8),
    "central": dict(chunks=1.93, occ=12.1, M=10, K=20, dedup=0.5, overhead=1.35, window=20, team=4),
    "high": dict(chunks=2.5, occ=18.0, M=20, K=50, dedup=1.0, overhead=2.5, window=10, team=2),
}
TEXT_TOK = 3281 / 4  # 98,437 chars / 30 comments (M), 4 chars per token (A)
E1_PROMPT = 3000  # tokens per E1 call besides the chunk (A, from plan 007 R1 allocation)
E1_OUT_PER_OCC = 414  # incl. reasoning (A, plan 007: 0.15 M out / 362 occ)
Q_IN, Q_OUT = 1667, 150  # per pairwise-equivalence call (A; input from plan 007: 3 M / 1,800)
P_IN, P_OUT = 2000, 250  # per P2 pair-labelling call (A)
GROUP_RATIO = 349 / 362  # groups per occurrence, dev30 (M, Claude annotations)
SIZES = [300, 1000, 5000]


def per_comment(c):
    e1_in = c["chunks"] * E1_PROMPT + TEXT_TOK
    e1_out = c["occ"] * E1_OUT_PER_OCC
    q_calls = c["occ"] * c["M"] * c["dedup"]
    p_calls = c["occ"] * GROUP_RATIO * c["K"] * c["dedup"]
    return {
        "E1": (e1_in, e1_out, c["chunks"]),
        "Q": (q_calls * Q_IN, q_calls * Q_OUT, q_calls),
        "P2": (p_calls * P_IN, p_calls * P_OUT, p_calls),
    }


def usd(tin, tout, model):
    pi, po = PRICES[model]
    return tin / 1e6 * pi + tout / 1e6 * po


# Self-hosted: (instance, $/h AWS us-east-1 on-demand Linux, input tok/s, output tok/s) all throughputs (A)
SELF = {
    "gpt-oss-20b": ("g6e.xlarge (1x L40S 48 GB)", 1.861, 10000, 1500),
    "Qwen3 32B": ("g6e.xlarge (1x L40S 48 GB), FP8", 1.861, 3000, 400),
    "gpt-oss-120b": ("p5.4xlarge (1x H100 80 GB)", 6.88, 15000, 2000),
}

if __name__ == "__main__":
    for name, c in CASES.items():
        pc = per_comment(c)
        tin = sum(v[0] for v in pc.values())
        tout = sum(v[1] for v in pc.values())
        calls = sum(v[2] for v in pc.values())
        print(f"\n## {name}: per comment, before overhead x{c['overhead']}")
        for s, (i, o, n) in pc.items():
            print(f"  {s:3} calls {n:7.1f}  in {i:9.0f}  out {o:8.0f}")
        print(f"  all calls {calls:7.1f}  in {tin:9.0f}  out {tout:8.0f}")
        for m in PRICES:
            per1k = 1000 * usd(tin, tout, m) * c["overhead"]
            stage = {s: 1000 * usd(i, o, m) * c["overhead"] for s, (i, o, _) in pc.items()}
            row = " ".join(f"{s} ${v:.2f}" for s, v in stage.items())
            print(f"  {m:13} per 1,000 comments ${per1k:8.2f}  ({row})")
            for n in SIZES:
                docket = per1k * n / 1000
                print(
                    f"      n={n:5}: docket ${docket:9.2f}  office-day ${docket / c['window']:8.2f}"
                    f"  reviewer-day ${docket / c['window'] / c['team']:7.2f}"
                )
        print("  self-hosted, GPU hours and cost per docket (processing only); always-on per day")
        for m, (inst, hr, rin, rout) in SELF.items():
            h1k = 1000 * (tin / rin + tout / rout) / 3600 * c["overhead"]
            for n in SIZES:
                h = h1k * n / 1000
                print(f"      {m:13} n={n:5}: {h:7.1f} GPU-h  ${h * hr:9.2f}  ({inst})")
            print(f"      {m:13} always-on ${hr * 24:.2f}/day, ${hr * 730:.0f}/month")
