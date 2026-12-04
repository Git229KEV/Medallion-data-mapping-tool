"""
Canonical Mapping Model - Section 8 of Technical Documentation.
Single JSON file holding all design decisions. Pydantic classes define its schema.
"""

from typing import Optional, List, Dict, Any, Literal
from pydantic import BaseModel, Field, field_validator


class TableDefinition(BaseModel):
    name: str = Field(..., description="Target table name (e.g. BrzBillTo, SlvBillTo, DimBillTo)")
    layer: Literal["Bronze", "Silver", "Gold"] = Field(..., description="Medallion layer")
    scd: Optional[int] = Field(default=None, description="SCD Type: 1, 2, or None for facts/bronze")
    source: Optional[str] = Field(default=None, description="Upstream source table name")
    grain: Optional[str] = Field(default=None, description="Grain description (mandatory for Gold facts)")
    needs: List[str] = Field(default_factory=list, description="IDs of consumption needs satisfied (e.g. N01)")
    subject_area: Optional[str] = Field(default=None, description="Business subject area grouping")


class MappingRow(BaseModel):
    row_id: str = Field(..., description="Unique mapping row identifier, e.g. M001")
    layer: Literal["Bronze", "Silver", "Gold"] = Field(..., description="Target medallion layer")
    source_layer: Literal["Source", "Bronze", "Silver", "Generated"] = Field(
        default="Source", description="Source layer for lineage tracking"
    )
    source_system: str = Field(default="", description="Originating source system name")
    source_table: str = Field(..., description="Originating source table name")
    source_column: str = Field(default="", description="Originating source column name (empty for audit columns)")
    source_type: Optional[str] = Field(default=None, description="Source column data type")
    
    target_table: str = Field(..., description="Target table name")
    target_column: str = Field(..., description="Target column name")
    target_type: str = Field(..., description="Target SQL data type")
    
    # Transformation / business logic
    rule: str = Field(..., description="Executable transformation rule in SQL or pseudo-SQL")
    business_rule: Optional[str] = Field(default=None, description="Rule explained in plain English")
    dq_rule: Optional[str] = Field(default=None, description="Data quality validation rule")
    
    # Semantic roles and flags
    role: str = Field(
        default="plain", 
        description="Semantic role: plain, key, fk, tracked, maintenance, measure, derived, audit, generated"
    )
    has_desc: bool = Field(default=True, description="False if source column was missing description")
    individual: bool = Field(default=False, description="True if column requires one-by-one human approval")
    is_pk: bool = Field(default=False, description="True if column is part of primary/business key")
    is_fk: bool = Field(default=False, description="True if column is a foreign key")
    references: Optional[str] = Field(default=None, description="Referenced table and column (e.g. DimShipTo.ship_to_key)")
    nullable: bool = Field(default=True, description="True if target column allows NULL")
    scd_type: Optional[int] = Field(default=None, description="SCD type applicable to this entity")
    
    # Review & governance
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, description="Confidence score from 0.0 to 1.0")
    status: Literal["proposed", "needs approval", "approved", "changed", "rejected"] = Field(
        default="proposed", description="Approval lifecycle status"
    )
    note: str = Field(default="", description="Reasoning, inferred warning, or reviewer note")
    lineage_ok: bool = Field(default=True, description="True if source lineage is verified")
    assumptions: List[str] = Field(default_factory=list, description="Assumptions made by agent or architect")


class Relationship(BaseModel):
    source_table: str
    source_column: str
    target_table: str
    target_column: str
    relation_type: str = Field(default="many-to-one", description="one-to-one, one-to-many, many-to-one")
    inferred: bool = Field(default=False, description="True if inferred rather than declared in source")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    reason: Optional[str] = Field(default=None, description="Justification if inferred")


class OpenQuestion(BaseModel):
    id: str = Field(..., description="Unique question ID, e.g. Q001")
    question: str = Field(..., description="Plain-language question for human reviewer")
    table: str = Field(..., description="Target or source table name")
    column: Optional[str] = Field(default=None, description="Target or source column name")
    asked_of: str = Field(default="importer", description="Target person: importer, architect, data_owner")
    status: Literal["open", "answered", "closed"] = Field(default="open")
    answer: Optional[str] = Field(default=None, description="Reviewer response")
    owner: Optional[str] = Field(default=None, description="Assigned human owner")


class ChangeLogEntry(BaseModel):
    date: str
    sheet: Optional[str] = None
    row_id: Optional[str] = None
    field: str
    old_value: Optional[str] = None
    new_value: Optional[str] = None
    by: str = "importer"
    reason: Optional[str] = None


class CanonicalMappingModel(BaseModel):
    version: int = Field(default=1, description="Model version number")
    frozen: bool = Field(default=False, description="True when approved and locked")
    system: str = Field(..., description="Source system identifier (e.g. AS400_DEMO)")
    tables: List[TableDefinition] = Field(default_factory=list)
    rows: List[MappingRow] = Field(default_factory=list)
    relationships: List[Relationship] = Field(default_factory=list)
    open_questions: List[OpenQuestion] = Field(default_factory=list)
    change_log: List[ChangeLogEntry] = Field(default_factory=list)

    def get_table(self, name: str) -> Optional[TableDefinition]:
        for t in self.tables:
            if t.name == name:
                return t
        return None

    def get_rows_for_table(self, table_name: str) -> List[MappingRow]:
        return [r for r in self.rows if r.target_table == table_name]

    def get_rows_by_layer(self, layer: str) -> List[MappingRow]:
        return [r for r in self.rows if r.layer == layer]

    def can_freeze(self) -> tuple[bool, str, Dict[str, int]]:
        """
        D6 Policy: Explicit Review Required.
        The model cannot freeze while any row is 'proposed' or 'needs approval'.
        All rows must be explicitly marked 'approved', 'changed', or 'rejected'.
        """
        counts = {"proposed": 0, "needs approval": 0, "approved": 0, "changed": 0, "rejected": 0}
        for r in self.rows:
            counts[r.status] = counts.get(r.status, 0) + 1

        unreviewed = counts.get("proposed", 0) + counts.get("needs approval", 0)
        if unreviewed > 0:
            return (
                False,
                f"Freeze blocked: {unreviewed} row(s) still unreviewed ({counts.get('proposed', 0)} proposed, {counts.get('needs approval', 0)} needs approval). D6 requires explicit approval or rejection for all rows.",
                counts
            )
        return True, "Ready to freeze. All rows explicitly reviewed.", counts

    @property
    def system_name(self) -> str:
        return self.system

    @property
    def is_frozen(self) -> bool:
        return self.frozen

    def get_status_counts(self) -> Dict[str, int]:
        counts = {"proposed": 0, "needs approval": 0, "approved": 0, "changed": 0, "rejected": 0}
        for r in self.rows:
            counts[r.status] = counts.get(r.status, 0) + 1
        return counts

    def freeze(self, version: Optional[int] = None) -> None:
        """Freezes the model if D6 explicit review condition is met."""
        can, msg, _ = self.can_freeze()
        if not can:
            raise ValueError(msg)
        self.frozen = True
        if version is not None:
            self.version = version

