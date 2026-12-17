"""Score an AI-tagged project against a hand-tagged one (the 'answer key').

    python3 score.py projects/demo_session.json projects/ai_gemini.json
"""
import json, sys


def overlap(a, b):
    lo, hi = max(a["in"], b["in"]), min(a["out"], b["out"])
    return max(0.0, hi - lo)


def main(truth_path, ai_path):
    truth = json.load(open(truth_path))["shots"]
    ai = json.load(open(ai_path))
    shots = ai["shots"]
    rows, role_ok, pos_err, found = [], 0, [], 0
    for t in truth:
        cands = [s for s in shots if s["clip"] == t["clip"] and overlap(s, t) > 0]
        if not cands:
            rows.append((t["role"], t["clip"][:30], f"{t['in']}-{t['out']}", "MISSED", "", ""))
            continue
        found += 1
        s = max(cands, key=lambda s: overlap(s, t))
        ok = s["role"] == t["role"]
        role_ok += ok
        err = ((s["cx"] - t["cx"]) ** 2 + (s["cy"] - t["cy"]) ** 2) ** 0.5
        pos_err.append(err)
        rows.append((t["role"], t["clip"][:30], f"{t['in']}-{t['out']}",
                     f"{s['role']} {s['in']}-{s['out']}", "ok" if ok else "WRONG", f"{err:.2f}"))
    print(f"{'truth role':<10} {'clip':<31} {'truth':<10} {'AI':<18} role  pos-err")
    for r in rows:
        print(f"{r[0]:<10} {r[1]:<31} {r[2]:<10} {r[3]:<18} {r[4]:<5} {r[5]}")
    n = len(truth)
    extra = [s for s in shots if not any(s["clip"] == t["clip"] and overlap(s, t) > 0 for t in truth)]
    print(f"\nfound {found}/{n} shots | role correct {role_ok}/{n} | "
          f"mean position error {sum(pos_err)/max(len(pos_err),1):.3f} (0..1 of frame) | "
          f"extra shots {len(extra)}")
    rv_t = next(t for t in truth if t["role"] == "reveal")
    rv_a = next((s for s in shots if s["role"] == "reveal"), None)
    if rv_a:
        print(f"reveal: truth {rv_t['clip']} {rv_t['in']}-{rv_t['out']} | "
              f"AI {rv_a['clip']} {rv_a['in']}-{rv_a['out']} best_frame {rv_a.get('best_frame')}")
    u = ai.get("ai", {})
    if u:
        print(f"model {u.get('model')} ({u.get('media')}) | template {u.get('template')} "
              f"style {u.get('style')} | cost ${u['usage'].get('cost')} | {u.get('seconds')}s")


if __name__ == "__main__":
    main(*sys.argv[1:3])
