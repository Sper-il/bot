import sys
sys.path.insert(0, "src")
import db

c = db._sqlite()
tabs = sorted(r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'"))
print("tables:", tabs)
print("fk on:", c.execute("PRAGMA foreign_keys").fetchone()[0])
print("users cols:", [r[1] for r in c.execute("PRAGMA table_info(users)")])
print("users rows:", [tuple(r) for r in c.execute("SELECT id, google_sub, name FROM users")])
print("prefs cols:", [r[1] for r in c.execute("PRAGMA table_info(user_prefs)")])
print("prefs rows:", [tuple(r) for r in c.execute("SELECT * FROM user_prefs")])
print("sessions fk:", [tuple(r) for r in c.execute("PRAGMA foreign_key_list(user_sessions)")])
