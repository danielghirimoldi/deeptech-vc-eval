"""Deterministic Bill of Materials (BOM) CSV parser for hardware/energy startups.

Automatically detects common BOM spreadsheet column names (component/item, qty,
unit cost/price, supplier), computes exact total BOM cost, identifies the Top 3
cost-driver components, and flags BOM concentration / single-source risks.
"""

from __future__ import annotations

import csv
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass
class BOMComponent:
    name: str
    quantity: float
    unit_cost: float
    line_total: float
    share_pct: float
    supplier: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class BOMSummary:
    source_file: str
    line_items_count: int
    total_bom_cost: float
    top_drivers: List[BOMComponent] = field(default_factory=list)
    concentration_warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_file": self.source_file,
            "line_items_count": self.line_items_count,
            "total_bom_cost": self.total_bom_cost,
            "top_drivers": [c.to_dict() for c in self.top_drivers],
            "concentration_warnings": self.concentration_warnings,
        }


def _parse_float(raw: str) -> Optional[float]:
    cleaned = re.sub(r"[^0-9.\-]", "", (raw or "").replace(",", ""))
    if not cleaned:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _find_col(headers: List[str], candidates: List[str]) -> Optional[int]:
    lowered = [h.strip().lower() for h in headers]
    for cand in candidates:
        for idx, h in enumerate(lowered):
            if cand == h or cand in h:
                return idx
    return None


def parse_bom_csv(path: str) -> Optional[BOMSummary]:
    """Parse a CSV file if it looks like a hardware/energy Bill of Materials."""
    p = Path(path)
    if not p.exists() or p.suffix.lower() != ".csv":
        return None

    try:
        with p.open("r", encoding="utf-8", errors="ignore", newline="") as fh:
            reader = list(csv.reader(fh))
    except Exception:
        return None

    if len(reader) < 2:
        return None

    headers = reader[0]
    name_col = _find_col(headers, ["component", "part", "item", "material", "description", "name"])
    cost_col = _find_col(headers, ["unit_cost", "unit cost", "unit_price", "unit price", "cost", "price", "usd", "eur"])
    qty_col = _find_col(headers, ["qty", "quantity", "count", "units"])
    sup_col = _find_col(headers, ["supplier", "vendor", "manufacturer", "source"])

    if name_col is None or cost_col is None:
        return None

    raw_items: List[tuple] = []
    for row in reader[1:]:
        if len(row) <= max(name_col, cost_col):
            continue
        comp_name = row[name_col].strip()
        unit_cost = _parse_float(row[cost_col])
        if not comp_name or unit_cost is None or unit_cost <= 0:
            continue
        qty = 1.0
        if qty_col is not None and len(row) > qty_col:
            parsed_qty = _parse_float(row[qty_col])
            if parsed_qty is not None and parsed_qty > 0:
                qty = parsed_qty
        supplier = row[sup_col].strip() if (sup_col is not None and len(row) > sup_col) else ""
        raw_items.append((comp_name, qty, unit_cost, qty * unit_cost, supplier))

    if not raw_items:
        return None

    total = sum(item[3] for item in raw_items)
    if total <= 0:
        return None

    components = [
        BOMComponent(
            name=name,
            quantity=round(qty, 2),
            unit_cost=round(uc, 2),
            line_total=round(lt, 2),
            share_pct=round((lt / total) * 100.0, 1),
            supplier=sup,
        )
        for name, qty, uc, lt, sup in raw_items
    ]
    components.sort(key=lambda c: c.line_total, reverse=True)
    top_drivers = components[:3]

    warnings: List[str] = []
    for c in top_drivers:
        if c.share_pct >= 35.0:
            warnings.append(
                f"High BOM concentration: '{c.name}' accounts for {c.share_pct:.1f}% of total unit BOM "
                f"({c.line_total:.2f}) — probe supplier lock-in and commodity price sensitivity."
            )

    return BOMSummary(
        source_file=p.name,
        line_items_count=len(components),
        total_bom_cost=round(total, 2),
        top_drivers=top_drivers,
        concentration_warnings=warnings,
    )


def find_first_bom(document_paths: List[str]) -> Optional[BOMSummary]:
    """Scan uploaded document paths and parse the first valid BOM CSV found."""
    for path in document_paths:
        res = parse_bom_csv(path)
        if res is not None:
            return res
    return None
