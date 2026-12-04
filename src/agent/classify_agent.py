"""
Classification Agent - Stage 3.
Classifies legacy source metadata into semantic categories and identifies candidate keys.
Uses Azure OpenAI / Ollama with deterministic heuristic fallback.
"""

import json
from typing import Optional, List, Dict, Any
from src.models.metadata import SourceDataset, TableMetadata, ColumnMetadata
from src.agent.schemas import ClassificationOutput, TableClassification, ColumnClassification
from src.agent.prompts import CLASSIFY_SYSTEM_PROMPT
from src.providers.router import ProviderRouter


def to_snake_case(s: str) -> str:
    """Converts a column or table name to snake_case."""
    import re
    s = s.strip()
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", s)
    s = re.sub(r"([a-z\d])([A-Z])", r"\1_\2", s)
    s = re.sub(r"[-\s]+", "_", s)
    return s.lower()


class ClassifyAgent:
    """Performs Stage 3 Semantic Classification on ingested metadata."""

    def __init__(self, router: Optional[ProviderRouter] = None):
        self.router = router or ProviderRouter()

    def classify_heuristic(self, dataset: SourceDataset) -> ClassificationOutput:
        """Deterministic heuristic classifier for offline/fast mode."""
        table_classifications: List[TableClassification] = []

        for tbl_name, tbl_meta in dataset.tables.items():
            t_upper = tbl_name.upper()
            t_desc = (tbl_meta.table_description or "").upper()
            if "BILLTO" in t_upper or "CUST" in t_upper:
                subject_area = "Customer"
                entity_type = "dimension"
            elif "SHIPTO" in t_upper or "SHIP" in t_upper:
                subject_area = "Shipping"
                entity_type = "dimension"
            elif any(k in t_upper for k in ("INV", "LINE", "ORDER", "SALE", "TXN", "TRANSACTION", "PAYMENT", "FACT", "EVENT", "BOOKING")):
                subject_area = "Sales & Orders" if "ORDER" in t_upper or "SALE" in t_upper else "Invoice"
                entity_type = "fact"
            elif "EMP" in t_upper or "STAFF" in t_upper:
                subject_area = "Human Resources"
                entity_type = "dimension"
            elif "PROD" in t_upper or "ITEM" in t_upper:
                subject_area = "Product"
                entity_type = "dimension"
            elif "STORE" in t_upper or "BRANCH" in t_upper or "LOC" in t_upper:
                subject_area = "Store / Location"
                entity_type = "dimension"
            elif "SUPP" in t_upper or "VEND" in t_upper:
                subject_area = "Supplier"
                entity_type = "dimension"
            else:
                subject_area = "General"
                entity_type = "fact" if ("EACH " in t_desc and ("ORDER" in t_desc or "TRANSACTION" in t_desc or "LINE" in t_desc)) else "dimension"

            col_classifications: List[ColumnClassification] = []
            business_keys: List[str] = []

            for col in tbl_meta.columns:
                c_upper = col.column_name.upper()
                dtype = col.data_type.upper()
                snake_name = to_snake_case(col.column_alias or col.column_name)

                is_bk = False
                is_fk = False
                inferred_target = None
                conf = 0.95

                if col.is_pk or ("ID" in c_upper and ("BT" in c_upper or "ST" in c_upper or "CUST" in c_upper) and not col.fk_reference and c_upper == tbl_meta.columns[0].column_name.upper()):
                    semantic_type = "identifier"
                    is_bk = True
                    if not snake_name.endswith("_id") and not snake_name.endswith("_key"):
                        snake_name += "_id"
                    business_keys.append(snake_name)
                    reasoning = "Primary or natural business key identifier."
                elif col.fk_reference:
                    semantic_type = "identifier"
                    is_fk = True
                    ref_tbl = col.fk_reference.split(".", 1)[0].strip()
                    inferred_target = f"Dim{ref_tbl.capitalize()}"
                    conf = 0.98
                    reasoning = f"Declared foreign key referencing {col.fk_reference}."
                elif "DATE" in c_upper or "TIME" in c_upper or "DT" in c_upper:
                    semantic_type = "date"
                    reasoning = "Temporal date or timestamp field."
                elif any(k in c_upper for k in ("AMT", "AMOUNT", "USD", "PRICE", "PRC", "LIMIT", "TAX", "SALARY", "COST", "REVENUE", "TOTAL", "DISCOUNT")):
                    semantic_type = "amount"
                    reasoning = "Financial monetary or numeric amount."
                elif "QTY" in c_upper or "QUANTITY" in c_upper or "COUNT" in c_upper:
                    semantic_type = "metric"
                    reasoning = "Additive operational metric or quantity."
                elif "STAT" in c_upper or "STS" in c_upper or "CODE" in c_upper or len(col.data_type) <= 2:
                    semantic_type = "status_code"
                    reasoning = "Discrete status flag or operational code."
                elif "NAME" in c_upper or "ADDR" in c_upper or "EMAIL" in c_upper or "PHONE" in c_upper:
                    semantic_type = "pii"
                    reasoning = "Personally identifiable information (name or address)."
                elif "SRC" in c_upper or "AUDIT" in c_upper or "UPD" in c_upper or "INS" in c_upper:
                    semantic_type = "audit"
                    reasoning = "System lineage and audit metadata."
                elif "BT" in c_upper and "ST" in t_upper and "CUST" in c_upper:
                    semantic_type = "identifier"
                    is_fk = True
                    inferred_target = "DimBillTo"
                    conf = 0.74
                    reasoning = "Inferred link to parent bill-to account."
                elif c_upper.endswith("_ID") and not col.is_pk:
                    semantic_type = "identifier"
                    reasoning = col.description or "Degenerate or reference identifier."
                else:
                    semantic_type = "text"
                    reasoning = f"Descriptive text (Allowed: {col.allowed_values})." if col.allowed_values else "Descriptive alphanumeric text."

                col_classifications.append(
                    ColumnClassification(
                        column_name=col.column_name,
                        semantic_type=semantic_type,
                        is_business_key_candidate=is_bk,
                        is_foreign_key_candidate=is_fk,
                        inferred_target_entity=inferred_target,
                        suggested_snake_name=snake_name,
                        confidence=conf,
                        reasoning=reasoning
                    )
                )

            table_classifications.append(
                TableClassification(
                    table_name=tbl_name,
                    subject_area=subject_area,
                    entity_type=entity_type,
                    business_keys=business_keys or [col_classifications[0].suggested_snake_name],
                    columns=col_classifications
                )
            )

        return ClassificationOutput(tables=table_classifications)

    def classify_via_llm(self, dataset: SourceDataset) -> Optional[ClassificationOutput]:
        """Classifies metadata using the configured remote or local LLM (Azure OpenAI / Ollama)."""
        summary = {
            "system_name": dataset.system_name,
            "tables": [
                {
                    "name": t.table_name,
                    "description": t.table_description,
                    "columns": [
                        {
                            "name": c.column_name,
                            "type": c.data_type,
                            "is_pk": c.is_pk,
                            "description": c.description
                        }
                        for c in t.columns
                    ]
                }
                for t in dataset.tables.values()
            ]
        }
        prompt = (
            f"Classify the following source dataset metadata into semantic categories, subject areas, and keys:\n"
            f"```json\n{json.dumps(summary, indent=2)}\n```\n\n"
            "Return valid JSON strictly matching the ClassificationOutput schema."
        )

        try:
            return self.router.generate_structured(
                prompt=prompt,
                response_model=ClassificationOutput,
                system_prompt=CLASSIFY_SYSTEM_PROMPT,
                task_type="classify"
            )
        except Exception:
            return None

    def classify(self, dataset: SourceDataset) -> ClassificationOutput:
        """Executes Stage 3 Classification, favoring LLM when available."""
        if self.router.remote_provider.is_configured() or self.router.local_provider.is_available():
            llm_result = self.classify_via_llm(dataset)
            if llm_result and llm_result.tables:
                return llm_result
        return self.classify_heuristic(dataset)

