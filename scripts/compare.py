"""对比两次评测结果（如 v1 vs v2 提示词）。用法：python scripts/compare.py v1.json v2.json"""
import json
import sys

a = json.load(open(sys.argv[1], encoding="utf-8"))
b = json.load(open(sys.argv[2], encoding="utf-8"))
print(f"Docs: {a['docs']} vs {b['docs']}")
for k in ("weighted_f1", "weighted_precision", "weighted_recall"):
    va, vb = a[k], b[k]
    print(f"{k:20}: {va:.4f} -> {vb:.4f} ({vb - va:+.4f})")

focus = [
    "Volume Restriction",
    "Post-Termination Services",
    "Third Party Beneficiary",
    "Uncapped Liability",
    "Minimum Commitment",
    "Rofr/Rofo/Rofn",
    "Cap On Liability",
]
print("\nWeak-category focus:")
for c in focus:
    pa = a["per_category"].get(c)
    pb = b["per_category"].get(c)
    if pa and pb:
        print(f"  {c[:30]:30} F1: {pa['f1']:.2f} -> {pb['f1']:.2f} (P {pa['precision']:.2f}->{pb['precision']:.2f}, R {pa['recall']:.2f}->{pb['recall']:.2f})")
