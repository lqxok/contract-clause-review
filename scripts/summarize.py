"""打印评测结果 json 的概要与逐类表格。用法：python scripts/summarize.py results.json"""
import json
import sys

d = json.load(open(sys.argv[1], encoding="utf-8"))
keys = ["docs", "llm_stats", "weighted_f1", "weighted_recall", "weighted_precision", "excluded_small"]
print({k: d[k] for k in keys})
for c, v in sorted(d["per_category"].items(), key=lambda x: -x[1]["support"]):
    print(f"{c[:34]:34} n={v['support']:3} P={v['precision']:.2f} R={v['recall']:.2f} "
          f"F1={v['f1']:.2f} miss={v['missed']} fp={v['false_positive']} {'' if v['counted'] else '(small)'}")
