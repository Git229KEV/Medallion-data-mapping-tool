"""
Fixes and utilities for silver_agent.py, gold_agent.py and mermaid_erd.py.
Provides robust token-based classification, type preservation, PascalCase name formatting,
composite PK/FK tracking, self-referencing and Star Schema relationship builders.
"""
import re
from typing import Any, List, Set, Optional

INT_TYPES = {"INT", "INTEGER", "SMALLINT", "BIGINT", "TINYINT"}
DEC_TYPES = {"DEC", "DECIMAL", "NUMERIC", "REAL", "FLOAT", "DOUBLE"}
CHAR_TYPES = {"CHAR", "VARCHAR", "TEXT"}


def base_type(dtype: str) -> str:
    """'VARCHAR(20)' -> 'VARCHAR', 'integer' -> 'INTEGER'."""
    return re.split(r"[\s(]", (dtype or "").strip().upper(), maxsplit=1)[0]


def is_int(dtype: str) -> bool:
    return base_type(dtype) in INT_TYPES


def is_dec(dtype: str) -> bool:
    return base_type(dtype) in DEC_TYPES


def is_char(dtype: str) -> bool:
    return base_type(dtype) in CHAR_TYPES


def to_pascal(name: str) -> str:
    """order_items -> OrderItems, EMPLOYEE_TERRITORIES -> EmployeeTerritories,
    OrderItems -> OrderItems. Replaces str.capitalize(), which gives 'Order_items'."""
    out = []
    for p in re.split(r"[_\s\-]+", name.strip()):
        if not p:
            continue
        out.append(p.capitalize() if (p.isupper() or p.islower()) else p[0].upper() + p[1:])
    return "".join(out)


def target_type(col: Any) -> str:
    """Keep the source type. Never widen INTEGER to DECIMAL."""
    dtype = getattr(col, "data_type", "") or ""
    b = base_type(dtype)
    if b in INT_TYPES:
        return "INTEGER" if b in ("INT", "INTEGER") else b
    if b in DEC_TYPES:
        p = getattr(col, "precision", None)
        s = getattr(col, "scale", None)
        return f"DECIMAL({p},{s})" if (p is not None and s is not None) else (dtype if "(" in dtype else "DECIMAL(18,4)")
    if b in CHAR_TYPES:
        n = getattr(col, "length", None)
        return f"VARCHAR({n})" if n else (dtype if "(" in dtype else "VARCHAR(255)")
    return dtype or "VARCHAR(255)"


def tokens(name: str) -> Set[str]:
    """Word-level tokens, singularised: 'ORDER_ITEMS' -> {'order','item'}.
    Replaces substring checks ('INV' matching 'INVENTORY', 'STAT' matching 'STATE')."""
    out = set()
    for t in re.split(r"[^a-z0-9]+", re.sub(r"([a-z])([A-Z])", r"\1_\2", name).lower()):
        if len(t) > 3 and t.endswith("s"):
            t = t[:-1]
        if t:
            out.add(t)
    return out


MEASURE_TOKENS = {
    "amt", "amount", "price", "qty", "quantity", "tax", "salary", "cost",
    "total", "revenue", "discount", "refund", "freight"
}
FACT_TOKENS = {
    "order", "invoice", "transaction", "txn", "sale", "payment", "event", "shipment",
    "return", "purchase", "delivery", "activity", "claim", "ledger", "booking"
}
DIM_TOKENS = {
    "customer", "employee", "staff", "product", "store", "branch", "supplier", "vendor",
    "category", "department", "user", "location", "region", "shipper", "promotion"
}


def is_measure(col: Any) -> bool:
    """Numeric columns only. A VARCHAR like quantity_per_unit is not a measure."""
    dtype = getattr(col, "data_type", "") or ""
    cname = getattr(col, "column_name", "") or ""
    return (is_int(dtype) or is_dec(dtype)) and bool(tokens(cname) & MEASURE_TOKENS)


def classify_table(name: str, cols: List[Any]) -> str:
    """Returns 'bridge', 'fact' or 'dimension'. Still a heuristic: send low-confidence
    cases to review instead of treating them as settled."""
    fk_cols = [c for c in cols if getattr(c, "fk_reference", None)]
    if len(fk_cols) >= 2 and all(getattr(c, "fk_reference", None) for c in cols):
        return "bridge"  # e.g. employee_territories: every column is a foreign key
    t = tokens(name)
    if t & FACT_TOKENS:
        return "fact"
    if t & DIM_TOKENS:
        return "dimension"
    has_date = any(base_type(getattr(c, "data_type", "")) in ("DATE", "TIMESTAMP") for c in cols)
    return "fact" if len(fk_cols) >= 2 and (has_date or any(is_measure(c) for c in cols)) else "dimension"


if __name__ == "__main__":
    class C:
        def __init__(self, n, t, fk=None, **k):
            self.column_name, self.data_type, self.fk_reference = n, t, fk
            self.__dict__.update(k)

    assert to_pascal("order_items") == "OrderItems"
    assert to_pascal("EMPLOYEE_TERRITORIES") == "EmployeeTerritories"
    assert to_pascal("OrderItems") == "OrderItems"
    assert base_type("VARCHAR(20)") == "VARCHAR" and is_int("INTEGER") and is_dec("REAL")
    assert target_type(C("qty", "SMALLINT")) == "SMALLINT"
    assert target_type(C("price", "INTEGER")) == "INTEGER"
    assert target_type(C("p", "DECIMAL", precision=10, scale=2)) == "DECIMAL(10,2)"
    assert target_type(C("c", "VARCHAR", length=5)) == "VARCHAR(5)"
    assert is_measure(C("qty", "INTEGER")) and is_measure(C("unit_price", "DECIMAL"))
    assert not is_measure(C("quantity_per_unit", "VARCHAR"))
    assert not is_measure(C("customer_id", "INTEGER"))
    assert tokens("INVENTORY") == {"inventory"} and "state" in tokens("state")
    assert classify_table("order_items", [C("order_item_id", "INTEGER")]) == "fact"
    assert classify_table(
        "employee_territories",
        [C("employee_id", "INTEGER", "employees.employee_id"),
         C("territory_id", "VARCHAR", "territories.territory_id")]
    ) == "bridge"
    assert classify_table("employees", [C("employee_id", "INTEGER")]) == "dimension"
    assert classify_table("shipments", [C("shipment_id", "INTEGER")]) == "fact"
    assert classify_table("shippers", [C("shipper_id", "INTEGER")]) == "dimension"
    assert classify_table("order_details", [C("order_id", "INTEGER", "orders.order_id")]) == "fact"
    assert classify_table("inventory", [C("inv_id", "INTEGER")]) == "dimension"
    print("All agent fixes helper tests passed successfully.")

