"""
Metadata Ingestion Parser - Section 4 of Technical Documentation.
Converts tabular metadata into normalized SourceDataset and ColumnMetadata objects.
"""

import csv
import io
from pathlib import Path
from typing import List, Dict, Any, Union, Optional, Tuple
from src.models.metadata import ColumnMetadata, TableMetadata, SourceDataset
from src.models.validation import ValidationReport
from src.ingest.pre_checker import check_upload_rows
from src.utils.strix_validator import StrixValidator


HEADER_ALIASES = {
    "system": "system_name",
    "sys_name": "system_name",
    "source_system": "system_name",
    "schema": "schema_name",
    "table": "table_name",
    "tbl_name": "table_name",
    "source_table": "table_name",
    "column": "column_name",
    "col_name": "column_name",
    "source_column": "column_name",
    "field_name": "column_name",
    "type": "data_type",
    "dtype": "data_type",
    "datatype": "data_type",
    "is_nullable": "nullable",
    "null": "nullable",
    "allow_nulls": "nullable",
    "pk": "is_pk",
    "primary_key": "is_pk",
    "is_primary_key": "is_pk",
    "fk": "fk_reference",
    "foreign_key": "fk_reference",
    "desc": "description",
    "col_description": "column_description",
    "len, prec, scale": "length, precision, scale",
    "length_precision_scale": "length, precision, scale",
}


def _parse_bool(val: Any, default: bool = False) -> bool:
    if val is None:
        return default
    s = str(val).strip().upper()
    if s in ("Y", "YES", "TRUE", "1", "T"):
        return True
    if s in ("N", "NO", "FALSE", "0", "F"):
        return False
    return default


def _parse_int(val: Any) -> Optional[int]:
    if val is None or str(val).strip() == "":
        return None
    try:
        return int(float(str(val).strip()))
    except (ValueError, TypeError):
        return None


def _normalize_header_line(text: str) -> str:
    """Repairs unquoted 'length, precision, scale' in legacy CSV headers if present."""
    if not text:
        return text
    lines = text.splitlines(keepends=True)
    if not lines:
        return text
    first = lines[0]
    if "length, precision, scale" in first and '"length, precision, scale"' not in first:
        lines[0] = first.replace("length, precision, scale", '"length, precision, scale"')
        return "".join(lines)
    return text


def _normalize_row(raw_row: Dict[Any, Any]) -> Dict[str, Any]:
    """Cleans keys/values, strips BOM and whitespace, and normalizes header aliases."""
    clean: Dict[str, Any] = {}
    for k, v in raw_row.items():
        if k is None:
            continue
        key = str(k).lstrip("\ufeff").strip()
        key_lower = key.lower().replace("  ", " ")
        canonical_key = HEADER_ALIASES.get(key_lower, key_lower)
        val = str(v).strip() if v is not None else ""
        clean[canonical_key] = val
    return clean


class MetadataParser:
    """Parses raw metadata dictionary files or objects into normalized SourceDatasets."""

    @staticmethod
    def read_csv_content(csv_content: str) -> List[Dict[str, Any]]:
        """Parses CSV string content into normalized dictionary rows."""
        if not csv_content or not csv_content.strip():
            return []
        cleaned_text = _normalize_header_line(csv_content.lstrip("\ufeff"))
        rows: List[Dict[str, Any]] = []
        reader = csv.DictReader(io.StringIO(cleaned_text))
        for row in reader:
            norm = _normalize_row(row)
            # Skip completely empty trailing rows
            if any(str(v).strip() for v in norm.values()):
                rows.append(norm)
        return rows

    @staticmethod
    def read_excel_bytes(excel_bytes: bytes) -> List[Dict[str, Any]]:
        """Parses an uploaded .xlsx workbook (first non-empty sheet) into normalized rows."""
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(excel_bytes), data_only=True)
        ws = wb.active
        all_rows = list(ws.iter_rows(values_only=True))
        if not all_rows:
            return []
        headers = [str(h).strip() if h is not None else f"col_{i}" for i, h in enumerate(all_rows[0])]
        rows: List[Dict[str, Any]] = []
        for r_vals in all_rows[1:]:
            if not any(v is not None and str(v).strip() != "" for v in r_vals):
                continue
            raw_dict = {headers[i]: (r_vals[i] if i < len(r_vals) else "") for i in range(len(headers))}
            rows.append(_normalize_row(raw_dict))
        return rows

    @staticmethod
    def read_csv(file_path: Union[str, Path]) -> List[Dict[str, Any]]:
        path_obj = Path(file_path)
        if path_obj.suffix.lower() in (".xlsx", ".xls"):
            with open(path_obj, "rb") as f:
                return MetadataParser.read_excel_bytes(f.read())

        # Validate structural integrity via STRIX
        strix_res = StrixValidator.validate_and_read_csv(str(file_path))
        with open(file_path, "r", encoding="utf-8-sig", errors="replace") as f:
            content = f.read()
        return MetadataParser.read_csv_content(content)

    @classmethod
    def parse_rows(cls, rows: List[Dict[str, Any]], enforce_pre_check: bool = True) -> Tuple[SourceDataset, ValidationReport]:
        """
        Validates and parses raw dictionary rows into SourceDataset.
        If enforce_pre_check is True and blocking issues exist, ValueError is raised with the report.
        """
        issues = check_upload_rows(rows)
        report = ValidationReport(is_valid=not any(i.severity == "Blocking" for i in issues), issues=issues)

        if enforce_pre_check and not report.is_valid:
            blocking = [i.message for i in issues if i.severity == "Blocking"]
            raise ValueError(f"Cannot parse metadata due to blocking issues: {'; '.join(blocking)}")

        system_name = rows[0].get("system_name", "UNKNOWN_SOURCE") if rows else "UNKNOWN_SOURCE"
        dataset = SourceDataset(system_name=system_name)

        for r in rows:
            table_name = str(r.get("table_name", "")).strip()
            column_name = str(r.get("column_name", "")).strip()
            if not table_name or not column_name:
                continue

            raw_dtype = str(r.get("data_type") or "unknown").strip()
            length_val = _parse_int(r.get("length"))
            precision_val = _parse_int(r.get("precision"))
            scale_val = _parse_int(r.get("scale"))

            # Parse combined "length, precision, scale" column from Section 4 template if present
            lps = str(r.get("length, precision, scale") or "").strip().strip('"').strip("'")
            if lps:
                if "," in lps:
                    parts = [p.strip() for p in lps.split(",")]
                    if len(parts) == 2:
                        precision_val = precision_val if precision_val is not None else _parse_int(parts[0])
                        scale_val = scale_val if scale_val is not None else _parse_int(parts[1])
                    elif len(parts) >= 3:
                        length_val = length_val if length_val is not None else _parse_int(parts[0])
                        precision_val = precision_val if precision_val is not None else _parse_int(parts[1])
                        scale_val = scale_val if scale_val is not None else _parse_int(parts[2])
                else:
                    length_val = length_val if length_val is not None else _parse_int(lps)

                if "(" not in raw_dtype and raw_dtype.upper() in ("CHAR", "VARCHAR", "DECIMAL", "DEC", "NUMERIC"):
                    raw_dtype = f"{raw_dtype}({lps})"

            col = ColumnMetadata(
                system_name=r.get("system_name") or system_name,
                schema_name=r.get("schema_name") or None,
                table_name=table_name,
                column_name=column_name,
                data_type=raw_dtype,
                length=length_val,
                precision=precision_val,
                scale=scale_val,
                nullable=_parse_bool(r.get("nullable"), default=True),
                is_pk=_parse_bool(r.get("is_pk"), default=False),
                pk_position=_parse_int(r.get("pk_position")),
                fk_reference=r.get("fk_reference") or (f"{r['fk_table']}.{r['fk_column']}" if r.get("fk_table") and r.get("fk_column") else None),
                description=r.get("column_description") or r.get("description") or None,
                table_description=r.get("table_description") or None,
                table_alias=r.get("table_alias") or None,
                column_alias=r.get("column_alias") or None,
                allowed_values=r.get("allowed_values") or None,
                raw_ordinal=_parse_int(r.get("ordinal_position"))
            )
            dataset.add_column(col)

        return dataset, report

    @classmethod
    def parse_csv(cls, file_path: Union[str, Path], enforce_pre_check: bool = True) -> Tuple[SourceDataset, ValidationReport]:
        rows = cls.read_csv(file_path)
        return cls.parse_rows(rows, enforce_pre_check=enforce_pre_check)
