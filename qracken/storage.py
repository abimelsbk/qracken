import csv
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def db_path(data_dir):
    p = Path(data_dir)
    p.mkdir(parents=True, exist_ok=True)
    return p / "qracken.sqlite3"

def connect(data_dir):
    con = sqlite3.connect(db_path(data_dir), timeout=10)
    con.row_factory = sqlite3.Row
    return con

def init_db(data_dir):
    with connect(data_dir) as con:
        con.execute("""CREATE TABLE IF NOT EXISTS campaigns (
            id INTEGER PRIMARY KEY AUTOINCREMENT, slug TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL, template TEXT NOT NULL, created_at TEXT NOT NULL)""")
        con.execute("""CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, campaign_slug TEXT NOT NULL,
            event_type TEXT NOT NULL, created_at TEXT NOT NULL,
            participant_name TEXT, participant_email TEXT, user_agent TEXT,
            os_family TEXT, browser_family TEXT, ip_address TEXT,
            latitude REAL, longitude REAL, consent_ip INTEGER NOT NULL DEFAULT 0,
            consent_location INTEGER NOT NULL DEFAULT 0, notes TEXT)""")
        con.commit()

def create_campaign(data_dir, template, name):
    init_db(data_dir)
    slug = f"{template}-{uuid.uuid4().hex[:8]}"
    with connect(data_dir) as con:
        con.execute("INSERT INTO campaigns(slug,name,template,created_at) VALUES(?,?,?,?)",
                    (slug, name, template, now()))
        con.commit()
    return {"slug": slug, "name": name, "template": template}

def campaign_list(data_dir):
    with connect(data_dir) as con:
        rows = con.execute("SELECT slug,name,template,created_at FROM campaigns ORDER BY id DESC").fetchall()
    return [dict(r) for r in rows]

def log_event(data_dir, campaign_slug, event_type, **kwargs):
    allowed = {"participant_name","participant_email","user_agent","os_family","browser_family",
               "ip_address","latitude","longitude","consent_ip","consent_location","notes"}
    payload = {k: v for k, v in kwargs.items() if k in allowed}
    cols = ["campaign_slug", "event_type", "created_at"] + list(payload.keys())
    vals = [campaign_slug, event_type, now()] + list(payload.values())
    sql = f"INSERT INTO events({','.join(cols)}) VALUES({','.join('?' for _ in cols)})"
    with connect(data_dir) as con:
        con.execute(sql, vals)
        con.commit()

def stats(data_dir):
    with connect(data_dir) as con:
        campaigns = con.execute("SELECT COUNT(*) n FROM campaigns").fetchone()["n"]
        scans = con.execute("SELECT COUNT(*) n FROM events WHERE event_type='scan'").fetchone()["n"]
        submissions = con.execute("SELECT COUNT(*) n FROM events WHERE event_type='submission'").fetchone()["n"]
        geo = con.execute("SELECT COUNT(*) n FROM events WHERE latitude IS NOT NULL AND longitude IS NOT NULL").fetchone()["n"]
    return {"campaigns": campaigns, "qr_scans": scans, "form_submissions": submissions, "location_shares": geo}

def export_events(data_dir, out_path, fmt="csv"):
    with connect(data_dir) as con:
        rows = con.execute("""SELECT campaign_slug,event_type,created_at,participant_name,participant_email,
            os_family,browser_family,ip_address,latitude,longitude,consent_ip,consent_location,notes
            FROM events ORDER BY id""").fetchall()
    keys = list(rows[0].keys()) if rows else ["campaign_slug","event_type","created_at","participant_name",
        "participant_email","os_family","browser_family","ip_address","latitude","longitude",
        "consent_ip","consent_location","notes"]
    out_path = Path(out_path)
    if fmt == "csv":
        with out_path.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            for r in rows: w.writerow(dict(r))
    else:
        with out_path.open("w", encoding="utf-8") as f:
            f.write("QRacken awareness simulation export\n" + "="*36 + "\n\n")
            for i, r in enumerate(rows, 1):
                f.write(f"Event {i}\n")
                for k, v in dict(r).items():
                    f.write(f"{k}: {v if v is not None else ''}\n")
                f.write("\n")
    return len(rows)

def delete_events(data_dir):
    with connect(data_dir) as con:
        n = con.execute("SELECT COUNT(*) n FROM events").fetchone()["n"]
        con.execute("DELETE FROM events")
        con.commit()
    return n
