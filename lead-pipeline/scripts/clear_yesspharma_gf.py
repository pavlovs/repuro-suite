"""One-off 24.09: clear agent commentary stored as gf_name for yesspharma.de (GF unconfirmed). Usage: python clear_yesspharma_gf.py <db>"""

import sqlite3
import sys

con = sqlite3.connect(sys.argv[1])
old = con.execute(
    "SELECT gf_name FROM company_records WHERE domain='yesspharma.de'"
).fetchone()
if old and old[0]:
    con.execute("UPDATE company_records SET gf_name=NULL WHERE domain='yesspharma.de'")
    con.execute(
        "INSERT INTO activity_log (domain, actor, field, old_value, new_value) VALUES (?,?,?,?,?)",
        ("yesspharma.de", "roman", "gf_name", old[0], None),
    )
    con.commit()
print("cleared" if old and old[0] else "nothing to clear")
