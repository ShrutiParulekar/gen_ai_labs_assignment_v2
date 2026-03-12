"""Extract database schema information for LLM context."""

from __future__ import annotations

import sqlite3
from pathlib import Path


def get_table_schema(db_path: Path, table_name: str = "gaming_mental_health") -> dict:
    """Extract table schema information to provide context for SQL generation.
    
    Args:
        db_path: Path to SQLite database
        table_name: Name of the table to extract schema from
        
    Returns:
        Dictionary containing table schema information including:
        - table_name: Name of the table
        - columns: List of column definitions with name and type
        - column_names: List of column names for quick reference
        - sample_data: A few sample rows to show data format
    """
    conn = sqlite3.connect(db_path)
    try:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        # Get column information
        cursor.execute(f"PRAGMA table_info({table_name})")
        columns_info = cursor.fetchall()

        columns = []
        column_names = []
        for col in columns_info:
            columns.append({
                "name": col["name"],
                "type": col["type"],
                "nullable": not col["notnull"],
                "primary_key": bool(col["pk"])
            })
            column_names.append(col["name"])
        
        # Get a few sample rows to show data format
        cursor.execute(f"SELECT * FROM {table_name} LIMIT 3")
        sample_rows = []
        for row in cursor.fetchall():
            sample_rows.append(dict(row))
        
        # Get row count
        cursor.execute(f"SELECT COUNT(*) as count FROM {table_name}")
        row_count = cursor.fetchone()["count"]
        
        return {
            "table_name": table_name,
            "columns": columns,
            "column_names": column_names,
            "sample_data": sample_rows,
            "row_count": row_count,
        }
    finally:
        conn.close()


def format_schema_for_llm(schema: dict, compact: bool = True) -> str:
    """Format schema dictionary into a readable string for LLM prompts.
    
    Args:
        schema: Schema dictionary from get_table_schema()
        compact: If True, returns minimal schema (just column names)
        
    Returns:
        Formatted string describing the table schema
    """
    if compact:
        # Ultra-compact: just comma-separated column names (saves most tokens)
        return ', '.join(schema['column_names'])
    
    # Full format for debugging/documentation  
    row_count = schema.get('row_count', 0)
    lines = [
        f"Table: {schema['table_name']}",
        f"Total rows: {row_count if row_count is not None else 0}",
        "",
        "Columns:",
    ]
    
    for col in schema["columns"]:
        nullable = "NULL" if col["nullable"] else "NOT NULL"
        pk = " PRIMARY KEY" if col["primary_key"] else ""
        lines.append(f"  - {col['name']} ({col['type']}, {nullable}{pk})")
    
    if schema.get("sample_data"):
        lines.append("")
        lines.append("Sample data (first 3 rows):")
        for i, row in enumerate(schema["sample_data"], 1):
            lines.append(f"  Row {i}: {row}")
    
    return "\n".join(lines)

