import sqlite3
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
db_path = ROOT / "artifacts" / "recruitment_3db.sqlite"

conn = sqlite3.connect(str(db_path), timeout=30)
cur = conn.cursor()

# List tables
cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables = cur.fetchall()
print("Tables:", tables)

# If jobs table exists, query titles
if tables:
    # Find the main jobs table
    for t in tables:
        tname = t[0]
        print(f"\n--- Table: {tname} ---")
        # Get row count
        cur.execute(f"SELECT COUNT(*) FROM {tname}")
        count = cur.fetchone()[0]
        print(f"  Row count: {count}")
        
        # Get sample rows
        cur.execute(f"SELECT job_id, title, domain, location FROM {tname} LIMIT 15")
        rows = cur.fetchall()
        print("  Sample jobs:")
        for r in rows:
            print(f"    id={r[0]:12s} title={r[1]:50s} domain={r[2]:15s} location={r[3]}")
        
        # Get top job titles
        cur.execute(f"SELECT title, COUNT(*) as cnt FROM {tname} GROUP BY title ORDER BY cnt DESC LIMIT 15")
        title_rows = cur.fetchall()
        print("  Top job titles:")
        for r in title_rows:
            print(f"    {r[0]:60s} ({r[1]} jobs)")

conn.close()
