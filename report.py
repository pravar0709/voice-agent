import csv, math, statistics as st
every = list(csv.DictReader(open("results.csv")))
rows = [r for r in every if r["retries"] == "0"]  # compare clean runs only
print(f"excluded {len(every) - len(rows)} of {len(every)} runs that needed retries")
for mode in sorted({r["mode"] for r in rows}):
    g = [r for r in rows if r["mode"] == mode]
    print(f"{mode}: runs={len(g)} success={sum(r['success'].lower() == 'y' for r in g)}/{len(g)}")
    for key in ("first_action_ms", "total_ms", "request_sent_ms", "first_token_ms", "first_cmd_ms", "action_exec_ms"):
        v = sorted(round(float(r[key])) for r in g if r.get(key))
        if v:
            print(f"  {key}: median={st.median(v):.0f} p95={v[math.ceil(0.95 * len(v)) - 1]}")
