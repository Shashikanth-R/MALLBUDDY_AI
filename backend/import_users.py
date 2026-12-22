"""Import users from an Excel/CSV file into the MallBuddy users table.

Usage (from backend/):
    python import_users.py [path/to/file.xlsx] [--update-existing]

Default file: ../MallBuddy_40_Contacts.xlsx (project root)

For each row:
  - Normalizes name (strip) and email (strip + lowercase).
  - Validates non-empty name, valid email format, non-empty password.
  - Skips existing emails by default (case-insensitive) so existing
    accounts/passwords are not overwritten. Pass --update-existing to
    overwrite password_hash for duplicate emails.
  - Hashes the password with werkzeug.security.generate_password_hash.
  - Inserts with is_active=True and created_at=datetime.utcnow().

Prints a summary: inserted, skipped (duplicate), invalid rows (row + reason).
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import sys
from typing import Optional

import pandas as pd
from werkzeug.security import generate_password_hash

# Allow running both as `python backend/import_users.py` and `python import_users.py`
BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(BACKEND_DIR, os.pardir))
sys.path.insert(0, BACKEND_DIR)

from app import create_app, db  # noqa: E402
from app.models import User  # noqa: E402

EMAIL_RE = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")

# Flexible header aliases (case-insensitive, whitespace-insensitive)
NAME_ALIASES = {"name", "first name", "firstname", "full name", "customer name"}
EMAIL_ALIASES = {"email", "email address", "generated email", "email id", "mail"}
PASSWORD_ALIASES = {"password", "default password", "pwd", "pass", "passcode"}


def _norm_header(value) -> str:
    return re.sub(r"\s+", " ", str(value).strip()).lower()


def _find_column(df: pd.DataFrame, aliases: set[str]) -> Optional[str]:
    for col in df.columns:
        if _norm_header(col) in aliases:
            return col
    return None


def _is_valid_email(email: str) -> bool:
    return bool(EMAIL_RE.match(email or ""))


def import_users(file_path: str, update_existing: bool = False) -> dict:
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File not found: {file_path}")

    # Read excel (header row located by scanning first 10 rows for a name col)
    raw = pd.read_excel(file_path, header=None, engine="openpyxl")

    header_row = None
    for idx in range(min(10, len(raw))):
        row_vals = [str(v).strip().lower() for v in raw.iloc[idx].tolist() if pd.notna(v)]
        if any(v in NAME_ALIASES for v in row_vals) and any(v in EMAIL_ALIASES for v in row_vals):
            header_row = idx
            break

    if header_row is None:
        # Fallback: assume first row is header
        df = pd.read_excel(file_path, engine="openpyxl")
    else:
        df = pd.read_excel(file_path, header=header_row, engine="openpyxl")

    df = df.dropna(how="all")

    name_col = _find_column(df, NAME_ALIASES)
    email_col = _find_column(df, EMAIL_ALIASES)
    pwd_col = _find_column(df, PASSWORD_ALIASES)

    missing = []
    if name_col is None:
        missing.append("name")
    if email_col is None:
        missing.append("email")
    if pwd_col is None:
        missing.append("password")
    if missing:
        raise ValueError(f"Could not locate required column(s): {', '.join(missing)}. Found: {list(df.columns)}")

    app = create_app()
    summary = {
        "inserted": 0,
        "skipped_duplicate": 0,
        "invalid": [],
        "total_rows": 0,
    }

    with app.app_context():
        existing_emails = {
            row[0].lower()
            for row in db.session.query(User.email).all()
        }

        for i, row in df.iterrows():
            summary["total_rows"] += 1
            excel_row = int(i) + header_row + 2  # 1-based row number in file (header=1)

            name = str(row[name_col]).strip() if pd.notna(row[name_col]) else ""
            email = str(row[email_col]).strip().lower() if pd.notna(row[email_col]) else ""
            password = str(row[pwd_col]).strip() if pd.notna(row[pwd_col]) else ""

            # Validation
            if not name:
                summary["invalid"].append({"row": excel_row, "reason": "empty name"})
                continue
            if not _is_valid_email(email):
                summary["invalid"].append({"row": excel_row, "reason": f"invalid email: {email}"})
                continue
            if not password:
                summary["invalid"].append({"row": excel_row, "reason": "empty password"})
                continue

            # Duplicate check
            if email in existing_emails:
                if update_existing:
                    user = User.query.filter(db.func.lower(User.email) == email).first()
                    if user:
                        user.password_hash = generate_password_hash(password)
                        db.session.commit()
                        summary["inserted"] += 1
                        existing_emails.add(email)
                    else:
                        summary["skipped_duplicate"] += 1
                else:
                    summary["skipped_duplicate"] += 1
                continue

            try:
                user = User(
                    name=name,
                    email=email,
                    password_hash=generate_password_hash(password),
                    created_at=dt.datetime.utcnow(),
                    is_active=True,
                )
                db.session.add(user)
                db.session.flush()
                existing_emails.add(email)
                summary["inserted"] += 1
            except Exception as exc:  # noqa: BLE001
                db.session.rollback()
                summary["invalid"].append({"row": excel_row, "reason": f"db error: {exc}"})

        try:
            db.session.commit()
        except Exception as exc:  # noqa: BLE001
            db.session.rollback()
            raise

    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Import users from Excel/CSV into MallBuddy DB")
    parser.add_argument("file", nargs="?", default=os.path.join(PROJECT_ROOT, "MallBuddy_40_Contacts.xlsx"),
                        help="Path to .xlsx/.xls/.csv file (default: ../MallBuddy_40_Contacts.xlsx)")
    parser.add_argument("--update-existing", action="store_true",
                        help="Overwrite password_hash for duplicate emails instead of skipping")
    args = parser.parse_args()

    result = import_users(args.file, update_existing=args.update_existing)

    print("\n=== Import Summary ===")
    print(f"Total rows read : {result['total_rows']}")
    print(f"Inserted        : {result['inserted']}")
    print(f"Skipped (dup)   : {result['skipped_duplicate']}")
    print(f"Invalid rows    : {len(result['invalid'])}")
    for inv in result["invalid"]:
        print(f"  - row {inv['row']}: {inv['reason']}")
    print("======================\n")


if __name__ == "__main__":
    main()
