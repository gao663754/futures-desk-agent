# -*- coding: utf-8 -*-
"""生成观点抽取金标准（人工标注，用于评估规则抽取器 / LLM 抽取器）。"""
import json
from pathlib import Path

G = {
    "华期期货研究所": {
        "MA": ("偏多", 2360, 2550), "L": ("偏多", 7750, 8200), "PP": ("偏空", 7480, 7000),
        "V": ("中性", None, None), "EB": ("偏多", 7100, 7600), "UR": ("偏多", 1770, 1950),
    },
    "东岚期货能化组": {
        "MA": ("偏多", 2350, 2560), "L": ("中性", None, None), "PP": ("偏空", 7460, 7050),
        "V": ("偏空", 5350, 4950), "EB": ("偏多", 7150, 7550), "UR": ("中性", None, None),
        "TA": ("偏多", 4780, 5100), "EG": ("偏空", 4400, 4100),
    },
    "中衍投研": {
        "MA": ("偏多", 2350, 2550), "L": ("偏空", 8250, 7700), "PP": ("偏空", 7450, 6950),
        "V": ("中性", None, None), "EB": ("偏多", 7150, 7650), "UR": ("偏空", 1940, 1760),
        "TA": ("中性", None, None), "EG": ("偏多", 4120, 4400),
    },
    "南岭期货研究所": {
        "MA": ("偏空", 2540, 2320), "L": ("偏多", 7780, 8300), "PP": ("偏多", 7050, 7500),
        "V": ("偏多", 5030, 5400), "EB": ("中性", None, None), "UR": ("偏多", 1780, 1980),
    },
    "磐石资管商品组": {
        "MA": ("中性", None, None), "L": ("中性", None, None), "PP": ("偏空", 7470, 7000),
        "V": ("偏空", 5380, 5000), "EB": ("偏多", 7200, 7600), "UR": ("偏空", 1930, 1780),
    },
}
views = []
for inst, d in G.items():
    for prod, (direction, stop, target) in d.items():
        views.append({"institution": inst, "product": prod, "direction": direction, "stop": stop, "target": target})
out = Path(__file__).resolve().parent.parent / "data" / "eval" / "golden_views.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps({"n": len(views), "views": views}, ensure_ascii=False, indent=2), encoding="utf-8")
print("golden views:", len(views), "->", out)
