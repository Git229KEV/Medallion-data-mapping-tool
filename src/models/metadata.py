"""
Source Metadata Models - Section 4 of Technical Documentation.
Normalized format for metadata ingested from CSV, DDL, JSON Schema, or catalogs.
"""

from typing import Optional, Dict, Any
from pydantic import BaseModel, Field


class ColumnMetadata(BaseModel):
    system_name: str = Field(..., description="Name of the source system, e.g. AS400_DEMO")
    schema_name: Optional[str] = Field(default=None, description="Schema or library name")
    table_name: str = Field(..., description="Name of the table or file")
    column_name: str = Field(..., description="Name of the column")
    data_type: str = Field(default="unknown", description="Source data type")
    length: Optional[int] = Field(default=None, description="Length of data type if applicable")
    precision: Optional[int] = Field(default=None, description="Numeric precision")
    scale: Optional[int] = Field(default=None, description="Numeric scale")
    nullable: bool = Field(default=True, description="True if column can be NULL")
    is_pk: bool = Field(default=False, description="True if column is in primary key")
    pk_position: Optional[int] = Field(default=None, description="Position in compound primary key")
    fk_reference: Optional[str] = Field(default=None, description="Target table and column if declared FK (Table.Column)")
    description: Optional[str] = Field(default=None, description="Column description or business gloss")
    table_description: Optional[str] = Field(default=None, description="Table description if available")
    table_alias: Optional[str] = Field(default=None, description="Human-friendly table name")
    column_alias: Optional[str] = Field(default=None, description="Human-friendly column name")
    allowed_values: Optional[str] = Field(default=None, description="Pipe-delimited allowed domain values")
    profile: Optional[Dict[str, Any]] = Field(default=None, description="Profiling statistics (distinct count, null %, etc.)")
    raw_ordinal: Optional[int] = Field(default=None, description="Ordinal position in source")


class TableMetadata(BaseModel):
    system_name: str
    schema_name: Optional[str] = None
    table_name: str
    table_description: Optional[str] = None
    table_alias: Optional[str] = None
    columns: list[ColumnMetadata] = Field(default_factory=list)


class SourceDataset(BaseModel):
    system_name: str
    tables: Dict[str, TableMetadata] = Field(default_factory=dict)

    def add_column(self, col: ColumnMetadata) -> None:
        if col.table_name not in self.tables:
            self.tables[col.table_name] = TableMetadata(
                system_name=col.system_name,
                schema_name=col.schema_name,
                table_name=col.table_name,
                table_description=col.table_description,
                table_alias=col.table_alias
            )
        self.tables[col.table_name].columns.append(col)
