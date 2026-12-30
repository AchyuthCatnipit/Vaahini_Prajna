"""Ask the AI again for the supplier choice of the last comparison and show its answer. Changes nothing in Odoo or the portal.

  python vaahini-po\\check_ai_choice.py
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
import compare_quotes as cq  # noqa: E402

if __name__ == "__main__":
    saved = json.loads((HERE / "output" / "supplier_comparison.json").read_text(encoding="utf-8"))
    print("Saved AI answer :", [(r.get("product_code"), r.get("recommended_vendor")) for r in saved["recommendations"]] or "nothing usable")
    comparison = saved["comparison"]
    result = cq.run_supplier_comparison_crew(comparison)
    print("New AI answer   :", [(r["product_code"], r["recommended_vendor"], r["rfq"]) for r in result["recommendations"]] or "nothing usable")
    for p in comparison:
        print(f"Choice by rules : {p['product_code']} -> {p['rule_based_choice']}")
    print("Warnings        :", *cq.check_recommendations(comparison, result)["warnings"] or ["none"], sep="\n  ")
