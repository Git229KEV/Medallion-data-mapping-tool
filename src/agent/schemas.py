"""
Agent Output Schemas for Structured JSON Generation.
Matches Section 7 & Section 8 of the Technical Documentation.
"""

from typing import List, Optional, Literal, Dict, Any
from pydantic import BaseModel, Field


# -------------------------------------------------------------
# Stage 3: Classification Schemas
# -------------------------------------------------------------
class ColumnClassification(BaseModel):
    column_name: str
    semantic_type: Literal["identifier", "date", "amount", "status_code", "pii", "audit", "text", "metric"]
    is_business_key_candidate: bool = False
    is_foreign_key_candidate: bool = False
    inferred_target_entity: Optional[str] = None
    suggested_snake_name: str
    confidence: float = Field(default=0.9, ge=0.0, le=1.0)
    reasoning: Optional[str] = None


class TableClassification(BaseModel):
    table_name: str
    subject_area: str
    entity_type: Literal["dimension", "fact", "bridge", "lookup"]
    business_keys: List[str]
    columns: List[ColumnClassification]


class ClassificationOutput(BaseModel):
    tables: List[TableClassification]


# -------------------------------------------------------------
# Stage 5: Silver Layer Design Schemas
# -------------------------------------------------------------
class SilverColumnMapping(BaseModel):
    source_column: str
    target_column: str
    target_type: str
    rule: str
    role: Literal["key", "fk", "tracked", "measure", "plain", "derived", "maintenance", "generated"]
    scd_tracked: bool = False
    confidence: float = Field(default=0.95, ge=0.0, le=1.0)
    note: str = ""
    is_pk: bool = False
    is_fk: bool = False
    references: Optional[str] = None
    nullable: bool = True
    individual_review_required: bool = False


class SilverTableDesign(BaseModel):
    source_table: str
    target_table: str
    scd_type: Literal[1, 2] = 1
    grain: str = "one row per source key"
    business_keys: List[str]
    surrogate_key: Optional[str] = None
    columns: List[SilverColumnMapping]


class SilverDesignOutput(BaseModel):
    tables: List[SilverTableDesign]


# -------------------------------------------------------------
# Stage 6 & 7: Gold Layer Design Schemas
# -------------------------------------------------------------
class GoldColumnMapping(BaseModel):
    source_table: str
    source_column: str
    target_column: str
    target_type: str
    rule: str
    role: Literal["key", "fk", "measure", "plain", "derived"]
    confidence: float = Field(default=0.95, ge=0.0, le=1.0)
    note: str = ""
    references: Optional[str] = None
    nullable: bool = True


class GoldTableDesign(BaseModel):
    target_table: str
    table_type: Literal["dimension", "fact", "aggregate"]
    source_silver_tables: List[str]
    grain: str
    needs: List[str] = Field(default_factory=list)
    scd_type: Optional[int] = None
    columns: List[GoldColumnMapping]


class GoldDesignOutput(BaseModel):
    tables: List[GoldTableDesign]


# -------------------------------------------------------------
# Stage 8: Repair Loop Schemas
# -------------------------------------------------------------
class RuleRepairFix(BaseModel):
    rule_id: str
    table: str
    column: Optional[str] = None
    corrected_rule: Optional[str] = None
    corrected_name: Optional[str] = None
    corrected_scd: Optional[int] = None
    corrected_grain: Optional[str] = None
    note: str
    fixed: bool = True


class RepairBatchOutput(BaseModel):
    fixes: List[RuleRepairFix]
