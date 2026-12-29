"""What was asked for on each RFQ line: required date, specification, warranty and payment terms.

Saved when the RFQs are created, so a comparison always uses the request that belongs to the RFQ
(purchase_requests.xlsx only holds the latest request)."""
import json
import re
from pathlib import Path

STORE = Path(__file__).resolve().parent / "output" / "requirements.json"
FIELDS = (("specification", "Specification"), ("warranty", "Warranty"), ("payment_terms", "Payment Terms"))


def clean(value, limit=250):
    text = re.sub(r"\s+", " ", str(value if value is not None else "")).strip()
    return "" if text.lower() in ("none", "-", "n/a", "na") else text[:limit]


def load():
    try:
        return json.loads(STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(entries):
    """entries: {line_id: {"required_by", "specification", "warranty", "payment_terms"}}"""
    data = load()
    data.update({str(k): v for k, v in entries.items()})
    STORE.parent.mkdir(parents=True, exist_ok=True)
    STORE.write_text(json.dumps(data, indent=1), encoding="utf-8")


def vendor_text(code, name, request):
    """RFQ line description that the vendor sees, or '' when nothing special was asked."""
    asked = [f"Required {label.lower()}: {request[key]}" for key, label in FIELDS if request.get(key)]
    return "\n".join([f"[{code}] {name}"] + asked) if asked else ""
