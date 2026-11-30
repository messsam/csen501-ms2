import os
import pyodbc
from dotenv import load_dotenv

load_dotenv()


def get_connection():
    driver = os.getenv("DB_DRIVER", "ODBC Driver 17 for SQL Server")
    server = os.getenv("DB_SERVER", r"(localdb)\ProjectModels")
    database = os.getenv("DB_NAME", "LocalDeliveryMarketplace_Team_28")
    user = os.getenv("DB_USER", "").strip()
    password = os.getenv("DB_PASSWORD", "").strip()

    if user:
        conn_str = (
            f"DRIVER={{{driver}}};"
            f"SERVER={server};"
            f"DATABASE={database};"
            f"UID={user};PWD={password};"
            "TrustServerCertificate=yes;"
        )
    else:
        conn_str = (
            f"DRIVER={{{driver}}};"
            f"SERVER={server};"
            f"DATABASE={database};"
            "Trusted_Connection=yes;"
            "TrustServerCertificate=yes;"
        )
    return pyodbc.connect(conn_str)


def query_all(sql: str, params: tuple = ()) -> list[dict]:
    """Run a SELECT (table, view, or table-valued function) and return a list of dicts."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(sql, params)
        columns = [col[0] for col in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]


def query_one(sql: str, params: tuple = ()) -> dict | None:
    """Run a SELECT and return the first row as a dict, or None."""
    rows = query_all(sql, params)
    return rows[0] if rows else None


def query_scalar(sql: str, params: tuple = ()):
    """Run a scalar function or single-value SELECT and return the value."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(sql, params)
        row = cursor.fetchone()
        return row[0] if row else None


def call_proc(proc_name: str, params: tuple = ()) -> int:
    """
    Call a Milestone 2 stored procedure and return its integer return code (0 to -9).
    Prepends SET NOCOUNT ON so intermediate row counts do not break pyodbc.
    """
    placeholders = ", ".join(["?"] * len(params))
    exec_clause = f"EXEC @rc = dbo.{proc_name} {placeholders};" if params else f"EXEC @rc = dbo.{proc_name};"
    sql = f"SET NOCOUNT ON; DECLARE @rc INT; {exec_clause} SELECT @rc AS rc;"

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(sql, params)
        row = cursor.fetchone()
        conn.commit()
        return int(row[0]) if row and row[0] is not None else -1