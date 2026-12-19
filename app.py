#!/usr/bin/env python3
"""SIARMADA — Armada & Perawatan Kendaraan. Python 3.12 stdlib + SQLite."""
import csv, hashlib, hmac, io, json, os, re, secrets, sqlite3
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

BASE = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("SIARMADA_DB", BASE / "siarmada.db"))
SESSIONS = {}
OPS = {"admin", "operasional"}          # dispatch & master data
WORKSHOP = {"admin", "mekanik"}         # perawatan
# Kelas SIM minimum per kategori kendaraan
LICENSE_FOR = {"TRUK": {"B1", "B2"}, "MINIBUS": {"A", "B1", "B2"},
               "PICKUP": {"A", "B1", "B2"}, "SEDAN": {"A", "B1", "B2"},
               "MOTOR": {"C"}}
SERVICE_INTERVAL_KM = 5000
SERVICE_INTERVAL_DAYS = 180
DOC_WARN_DAYS = 30

def hash_password(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200_000)
    return f"{salt}${dk.hex()}"

def verify_password(pw, stored):
    try:
        salt, _ = stored.split("$", 1)
        return hmac.compare_digest(hash_password(pw, salt), stored)
    except Exception:
        return False

def connect(db_path=None):
    conn = sqlite3.connect(db_path or DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

def init_db(db_path=None):
    conn = connect(db_path)
    conn.executescript((BASE / "schema.sql").read_text(encoding="utf-8"))
    conn.commit(); return conn

def audit(conn, user_id, action, entity, entity_id=None, detail=""):
    conn.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,detail) VALUES(?,?,?,?,?)",
                 (user_id, action, entity, entity_id, detail))

def _day(value=None):
    if value is None: return date.today()
    if isinstance(value, datetime): return value.date()
    if isinstance(value, date): return value
    return date.fromisoformat(str(value)[:10])

def _vehicle(conn, vehicle_id):
    r = conn.execute(
        "SELECT v.id,v.plate,v.brand,v.model,v.year,v.category_id,v.fuel_type,v.capacity,"
        "v.odometer_km,v.status,v.stnk_expiry,v.kir_expiry,v.insurance_expiry,c.code AS cat_code"
        " FROM vehicles v JOIN vehicle_categories c ON c.id=v.category_id WHERE v.id=?",
        (int(vehicle_id),)).fetchone()
    if not r: raise ValueError("Kendaraan tidak ditemukan")
    return r

def _driver(conn, driver_id):
    r = conn.execute("SELECT id,code,full_name,license_no,license_class,license_expiry,"
                     "phone,is_active FROM drivers WHERE id=?", (int(driver_id),)).fetchone()
    if not r: raise ValueError("Sopir tidak ditemukan")
    return r

def _trip(conn, trip_id):
    r = conn.execute("SELECT id,code,vehicle_id,driver_id,origin,destination,purpose,"
                     "depart_date,return_date,odo_start,odo_end,distance_km,fuel_cost,"
                     "toll_cost,other_cost,status FROM trips WHERE id=?",
                     (int(trip_id),)).fetchone()
    if not r: raise ValueError("Perjalanan tidak ditemukan")
    return r

def _maint(conn, maint_id):
    r = conn.execute("SELECT id,code,vehicle_id,maint_type,title,workshop,scheduled_date,"
                     "started_date,completed_date,odo_at_service,cost,next_service_odo,"
                     "next_service_date,status,notes FROM maintenance WHERE id=?",
                     (int(maint_id),)).fetchone()
    if not r: raise ValueError("Perawatan tidak ditemukan")
    return r

def create_category(conn, data, user_id=None):
    code = str(data.get("code", "")).strip().upper()
    name = str(data.get("name", "")).strip()
    if not code or not name: raise ValueError("Kode dan nama kategori wajib diisi")
    if conn.execute("SELECT id FROM vehicle_categories WHERE code=?", (code,)).fetchone():
        raise ValueError("Kode kategori sudah dipakai")
    cur = conn.execute("INSERT INTO vehicle_categories(code,name,description) VALUES(?,?,?)",
                       (code, name, str(data.get("description", ""))))
    audit(conn, user_id, "CREATE", "vehicle_categories", cur.lastrowid, code); conn.commit()
    return cur.lastrowid

def _norm_plate(plate):
    return re.sub(r"\s+", " ", str(plate).strip().upper())

def create_vehicle(conn, data, user_id=None):
    plate = _norm_plate(data.get("plate", ""))
    brand = str(data.get("brand", "")).strip()
    if not plate or not brand: raise ValueError("Plat nomor dan merek wajib diisi")
    if conn.execute("SELECT id FROM vehicles WHERE plate=?", (plate,)).fetchone():
        raise ValueError("Plat nomor sudah terdaftar")
    cat = conn.execute("SELECT id FROM vehicle_categories WHERE id=? AND is_active=1",
                       (int(data["category_id"]),)).fetchone()
    if not cat: raise ValueError("Kategori kendaraan tidak ditemukan / tidak aktif")
    fuel = str(data.get("fuel_type") or "SOLAR").upper()
    if fuel not in ("SOLAR", "PERTALITE", "PERTAMAX", "LISTRIK"):
        raise ValueError("Jenis bahan bakar tidak valid")
    odo = int(data.get("odometer_km") or 0)
    if odo < 0: raise ValueError("Odometer tidak boleh negatif")
    year = data.get("year")
    def _d(key):
        v = data.get(key)
        return _day(v).isoformat() if v else None
    cur = conn.execute(
        "INSERT INTO vehicles(plate,brand,model,year,category_id,fuel_type,capacity,"
        "odometer_km,stnk_expiry,kir_expiry,insurance_expiry,notes)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (plate, brand, str(data.get("model", "")), int(year) if year else None,
         cat["id"], fuel, str(data.get("capacity", "")), odo,
         _d("stnk_expiry"), _d("kir_expiry"), _d("insurance_expiry"),
         str(data.get("notes", ""))))
    audit(conn, user_id, "CREATE", "vehicles", cur.lastrowid, plate); conn.commit()
    return cur.lastrowid

def create_driver(conn, data, user_id=None):
    code = str(data.get("code", "")).strip().upper()
    name = str(data.get("full_name", "")).strip()
    lic_class = str(data.get("license_class") or "A").upper()
    if not code or not name: raise ValueError("Kode dan nama sopir wajib diisi")
    if lic_class not in ("A", "B1", "B2", "C"):
        raise ValueError("Kelas SIM tidak valid (A/B1/B2/C)")
    if not data.get("license_expiry"):
        raise ValueError("Tanggal kedaluwarsa SIM wajib diisi")
    if conn.execute("SELECT id FROM drivers WHERE code=?", (code,)).fetchone():
        raise ValueError("Kode sopir sudah dipakai")
    cur = conn.execute(
        "INSERT INTO drivers(code,full_name,license_no,license_class,license_expiry,phone)"
        " VALUES(?,?,?,?,?,?)",
        (code, name, str(data.get("license_no", "")), lic_class,
         _day(data["license_expiry"]).isoformat(), str(data.get("phone", ""))))
    audit(conn, user_id, "CREATE", "drivers", cur.lastrowid, code); conn.commit()
    return cur.lastrowid

def _check_driver_can_drive(vehicle, driver, on_date):
    if not driver["is_active"]:
        raise ValueError("Sopir tidak aktif")
    if _day(driver["license_expiry"]) < on_date:
        raise ValueError(f"SIM {driver['full_name']} kedaluwarsa "
                         f"{driver['license_expiry']}; perpanjang dulu")
    allowed = LICENSE_FOR.get(vehicle["cat_code"])
    if allowed and driver["license_class"] not in allowed:
        raise ValueError(f"Kendaraan {vehicle['cat_code']} butuh SIM "
                         f"{'/'.join(sorted(allowed))}; sopir ber-SIM "
                         f"{driver['license_class']}")

def create_trip(conn, data, actor=None, now=None, code=None):
    """Buat surat jalan (DIJADWALKAN). Semua aturan dicek di server."""
    if actor and actor["role"] not in OPS:
        raise ValueError("Surat jalan hanya dibuat operasional/admin")
    depart = _day(data.get("depart_date") or now)
    v = _vehicle(conn, data["vehicle_id"])
    d = _driver(conn, data["driver_id"])
    origin = str(data.get("origin", "")).strip()
    dest = str(data.get("destination", "")).strip()
    if not origin or not dest: raise ValueError("Asal dan tujuan wajib diisi")
    if v["status"] in ("SERVIS", "RUSAK", "NONAKTIF"):
        raise ValueError(f"Kendaraan {v['plate']} berstatus {v['status']}, "
                         "tidak bisa dijadwalkan")
    _check_driver_can_drive(v, d, depart)
    clash_v = conn.execute(
        "SELECT code FROM trips WHERE vehicle_id=? AND depart_date=?"
        " AND status IN ('DIJADWALKAN','BERANGKAT') LIMIT 1",
        (v["id"], depart.isoformat())).fetchone()
    if clash_v:
        raise ValueError(f"Kendaraan sudah punya surat jalan {clash_v['code']} "
                         "pada tanggal itu")
    clash_d = conn.execute(
        "SELECT code FROM trips WHERE driver_id=? AND depart_date=?"
        " AND status IN ('DIJADWALKAN','BERANGKAT') LIMIT 1",
        (d["id"], depart.isoformat())).fetchone()
    if clash_d:
        raise ValueError(f"Sopir sudah punya surat jalan {clash_d['code']} "
                         "pada tanggal itu")
    code = str(code or data.get("code") or "").strip().upper() or \
        "SJ-" + depart.strftime("%y%m%d") + "-" + secrets.token_hex(2).upper()
    if conn.execute("SELECT id FROM trips WHERE code=?", (code,)).fetchone():
        raise ValueError("Kode surat jalan sudah dipakai")
    cur = conn.execute(
        "INSERT INTO trips(code,vehicle_id,driver_id,origin,destination,purpose,"
        "depart_date,created_by) VALUES(?,?,?,?,?,?,?,?)",
        (code, v["id"], d["id"], origin, dest, str(data.get("purpose", "")),
         depart.isoformat(), actor["id"] if actor else None))
    audit(conn, actor["id"] if actor else None, "CREATE_TRIP", "trips",
          cur.lastrowid, f"{code} {v['plate']} {origin}->{dest}")
    conn.commit()
    return {"id": cur.lastrowid, "code": code}

def depart_trip(conn, trip_id, actor=None, now=None, odo_start=None):
    if actor and actor["role"] not in OPS:
        raise ValueError("Keberangkatan hanya dicatat operasional/admin")
    today = _day(now)
    t = _trip(conn, trip_id)
    if t["status"] != "DIJADWALKAN":
        raise ValueError(f"Perjalanan berstatus {t['status']}, tidak bisa diberangkatkan")
    v = _vehicle(conn, t["vehicle_id"]); d = _driver(conn, t["driver_id"])
    if v["status"] != "SIAP":
        raise ValueError(f"Kendaraan {v['plate']} berstatus {v['status']}, tidak siap jalan")
    _check_driver_can_drive(v, d, today)
    odo = int(odo_start) if odo_start is not None else v["odometer_km"]
    if odo < v["odometer_km"]:
        raise ValueError("Odometer berangkat tidak boleh mundur dari odometer kendaraan")
    conn.execute("UPDATE trips SET status='BERANGKAT',odo_start=?,depart_date=? WHERE id=?",
                 (odo, today.isoformat(), t["id"]))
    conn.execute("UPDATE vehicles SET status='JALAN',odometer_km=? WHERE id=?",
                 (odo, v["id"]))
    audit(conn, actor["id"] if actor else None, "DEPART", "trips", t["id"],
          f"{t['code']} odo {odo}")
    conn.commit()
    return {"status": "BERANGKAT", "odo_start": odo}

def complete_trip(conn, trip_id, odo_end, actor=None, now=None,
                  fuel_cost=0, toll_cost=0, other_cost=0):
    if actor and actor["role"] not in OPS:
        raise ValueError("Penyelesaian perjalanan hanya dicatat operasional/admin")
    today = _day(now)
    t = _trip(conn, trip_id)
    if t["status"] != "BERANGKAT":
        raise ValueError(f"Perjalanan berstatus {t['status']}, tidak bisa diselesaikan")
    odo_end = int(odo_end)
    if odo_end < t["odo_start"]:
        raise ValueError("Odometer pulang tidak boleh lebih kecil dari odometer berangkat")
    costs = [int(fuel_cost or 0), int(toll_cost or 0), int(other_cost or 0)]
    if min(costs) < 0: raise ValueError("Biaya tidak boleh negatif")
    distance = odo_end - t["odo_start"]
    conn.execute(
        "UPDATE trips SET status='SELESAI',return_date=?,odo_end=?,distance_km=?,"
        "fuel_cost=?,toll_cost=?,other_cost=? WHERE id=?",
        (today.isoformat(), odo_end, distance, costs[0], costs[1], costs[2], t["id"]))
    conn.execute("UPDATE vehicles SET status='SIAP',odometer_km=MAX(odometer_km,?)"
                 " WHERE id=?", (odo_end, t["vehicle_id"]))
    audit(conn, actor["id"] if actor else None, "COMPLETE_TRIP", "trips", t["id"],
          f"{t['code']} {distance} km")
    conn.commit()
    return {"distance_km": distance, "total_cost": sum(costs)}

def cancel_trip(conn, trip_id, actor=None):
    if actor and actor["role"] not in OPS:
        raise ValueError("Pembatalan hanya oleh operasional/admin")
    t = _trip(conn, trip_id)
    if t["status"] not in ("DIJADWALKAN", "BERANGKAT"):
        raise ValueError(f"Perjalanan {t['status']} tidak bisa dibatalkan")
    conn.execute("UPDATE trips SET status='BATAL' WHERE id=?", (t["id"],))
    if t["status"] == "BERANGKAT":
        conn.execute("UPDATE vehicles SET status='SIAP' WHERE id=? AND status='JALAN'",
                     (t["vehicle_id"],))
    audit(conn, actor["id"] if actor else None, "CANCEL_TRIP", "trips", t["id"], t["code"])
    conn.commit()
    return {"status": "BATAL"}

def schedule_maintenance(conn, data, actor=None, now=None, code=None):
    if actor and actor["role"] not in WORKSHOP | OPS:
        raise ValueError("Perawatan hanya dijadwalkan mekanik/operasional/admin")
    v = _vehicle(conn, data["vehicle_id"])
    mtype = str(data.get("maint_type") or "SERVIS_BERKALA").upper()
    if mtype not in ("SERVIS_BERKALA", "GANTI_OLI", "PERBAIKAN", "BAN", "REM", "AKI",
                     "LAINNYA"):
        raise ValueError("Jenis perawatan tidak valid")
    title = str(data.get("title", "")).strip()
    if not title: raise ValueError("Judul perawatan wajib diisi")
    sched = _day(data.get("scheduled_date") or now)
    code = str(code or data.get("code") or "").strip().upper() or \
        "SRV-" + sched.strftime("%y%m%d") + "-" + secrets.token_hex(2).upper()
    if conn.execute("SELECT id FROM maintenance WHERE code=?", (code,)).fetchone():
        raise ValueError("Kode perawatan sudah dipakai")
    cur = conn.execute(
        "INSERT INTO maintenance(code,vehicle_id,maint_type,title,workshop,scheduled_date,notes)"
        " VALUES(?,?,?,?,?,?,?)",
        (code, v["id"], mtype, title, str(data.get("workshop", "")),
         sched.isoformat(), str(data.get("notes", ""))))
    audit(conn, actor["id"] if actor else None, "SCHEDULE_MAINT", "maintenance",
          cur.lastrowid, f"{code} {v['plate']} {title}")
    conn.commit()
    return {"id": cur.lastrowid, "code": code}

def start_maintenance(conn, maint_id, actor=None, now=None):
    if actor and actor["role"] not in WORKSHOP:
        raise ValueError("Pengerjaan perawatan hanya dicatat mekanik/admin")
    m = _maint(conn, maint_id)
    if m["status"] != "TERJADWAL":
        raise ValueError(f"Perawatan berstatus {m['status']}, tidak bisa dimulai")
    v = _vehicle(conn, m["vehicle_id"])
    if v["status"] == "JALAN":
        raise ValueError(f"Kendaraan {v['plate']} sedang jalan; tunggu pulang dulu")
    if v["status"] == "SERVIS":
        raise ValueError(f"Kendaraan {v['plate']} sudah di bengkel untuk perawatan lain")
    conn.execute("UPDATE maintenance SET status='PROSES',started_date=? WHERE id=?",
                 (_day(now).isoformat(), m["id"]))
    conn.execute("UPDATE vehicles SET status='SERVIS' WHERE id=?", (v["id"],))
    audit(conn, actor["id"] if actor else None, "START_MAINT", "maintenance", m["id"],
          m["code"])
    conn.commit()
    return {"status": "PROSES"}

def complete_maintenance(conn, maint_id, cost=0, actor=None, now=None, odo_at_service=None):
    if actor and actor["role"] not in WORKSHOP:
        raise ValueError("Penyelesaian perawatan hanya dicatat mekanik/admin")
    today = _day(now)
    m = _maint(conn, maint_id)
    if m["status"] != "PROSES":
        raise ValueError(f"Perawatan berstatus {m['status']}, tidak bisa diselesaikan")
    cost = int(cost or 0)
    if cost < 0: raise ValueError("Biaya perawatan tidak boleh negatif")
    v = _vehicle(conn, m["vehicle_id"])
    odo = int(odo_at_service) if odo_at_service is not None else v["odometer_km"]
    if odo < v["odometer_km"]:
        raise ValueError("Odometer servis tidak boleh mundur dari odometer kendaraan")
    next_odo = odo + SERVICE_INTERVAL_KM
    next_date = today + timedelta(days=SERVICE_INTERVAL_DAYS)
    conn.execute(
        "UPDATE maintenance SET status='SELESAI',completed_date=?,odo_at_service=?,cost=?,"
        "next_service_odo=?,next_service_date=? WHERE id=?",
        (today.isoformat(), odo, cost, next_odo, next_date.isoformat(), m["id"]))
    conn.execute("UPDATE vehicles SET status='SIAP',odometer_km=MAX(odometer_km,?)"
                 " WHERE id=?", (odo, v["id"]))
    audit(conn, actor["id"] if actor else None, "COMPLETE_MAINT", "maintenance", m["id"],
          f"{m['code']} Rp{cost}")
    conn.commit()
    return {"next_service_odo": next_odo, "next_service_date": next_date.isoformat()}

def cancel_maintenance(conn, maint_id, actor=None):
    if actor and actor["role"] not in WORKSHOP | OPS:
        raise ValueError("Pembatalan perawatan hanya oleh mekanik/operasional/admin")
    m = _maint(conn, maint_id)
    if m["status"] != "TERJADWAL":
        raise ValueError(f"Perawatan {m['status']} tidak bisa dibatalkan")
    conn.execute("UPDATE maintenance SET status='BATAL' WHERE id=?", (m["id"],))
    audit(conn, actor["id"] if actor else None, "CANCEL_MAINT", "maintenance", m["id"],
          m["code"])
    conn.commit()
    return {"status": "BATAL"}

def mark_vehicle_status(conn, vehicle_id, status, actor=None):
    """Tandai RUSAK/NONAKTIF, atau kembalikan ke SIAP setelah perbaikan di luar jadwal."""
    if actor and actor["role"] not in OPS | WORKSHOP:
        raise ValueError("Hanya operasional/mekanik/admin yang mengubah status kendaraan")
    if status not in ("RUSAK", "NONAKTIF", "SIAP"):
        raise ValueError("Status kendaraan tidak valid untuk aksi ini")
    v = _vehicle(conn, vehicle_id)
    if v["status"] == "JALAN":
        raise ValueError("Kendaraan sedang jalan; selesaikan perjalanannya dulu")
    if status == "SIAP" and v["status"] not in ("RUSAK", "NONAKTIF"):
        raise ValueError(f"Kendaraan {v['status']} tidak perlu dikembalikan ke SIAP")
    conn.execute("UPDATE vehicles SET status=? WHERE id=?", (status, v["id"]))
    audit(conn, actor["id"] if actor else None, "VEHICLE_" + status, "vehicles",
          v["id"], v["plate"])
    conn.commit()
    return {"status": status}

def add_fuel_log(conn, data, actor=None, now=None):
    if actor and actor["role"] not in OPS:
        raise ValueError("Catatan BBM hanya diisi operasional/admin")
    v = _vehicle(conn, data["vehicle_id"])
    liters = float(data.get("liters") or 0)
    price = int(data.get("price_per_liter") or 0)
    odo = int(data.get("odometer_km") or 0)
    if liters <= 0: raise ValueError("Liter BBM harus lebih dari nol")
    if price <= 0: raise ValueError("Harga per liter harus lebih dari nol")
    if odo < 0: raise ValueError("Odometer tidak boleh negatif")
    last = conn.execute(
        "SELECT odometer_km FROM fuel_logs WHERE vehicle_id=?"
        " ORDER BY fill_date DESC,id DESC LIMIT 1", (v["id"],)).fetchone()
    if last and odo < last["odometer_km"]:
        raise ValueError("Odometer BBM tidak boleh mundur dari catatan BBM terakhir "
                         f"({last['odometer_km']:,} km)".replace(",", "."))
    fill_date = _day(data.get("fill_date") or now)
    total = round(liters * price)
    cur = conn.execute(
        "INSERT INTO fuel_logs(vehicle_id,driver_id,fill_date,liters,price_per_liter,"
        "total_cost,odometer_km,station) VALUES(?,?,?,?,?,?,?,?)",
        (v["id"], int(data["driver_id"]) if data.get("driver_id") else None,
         fill_date.isoformat(), liters, price, total, odo,
         str(data.get("station", ""))))
    conn.execute("UPDATE vehicles SET odometer_km=MAX(odometer_km,?) WHERE id=?",
                 (odo, v["id"]))
    audit(conn, actor["id"] if actor else None, "FUEL", "fuel_logs", cur.lastrowid,
          f"{v['plate']} {liters} L Rp{total}")
    conn.commit()
    return {"id": cur.lastrowid, "total_cost": total}

def fuel_efficiency(conn, vehicle_id):
    """Km per liter full-to-full: jarak antar pengisian pertama-terakhir dibagi
    liter pengisian setelah yang pertama. None bila data belum cukup."""
    rows = conn.execute(
        "SELECT liters,odometer_km FROM fuel_logs WHERE vehicle_id=?"
        " ORDER BY fill_date,id LIMIT 500", (int(vehicle_id),)).fetchall()
    if len(rows) < 2: return None
    distance = rows[-1]["odometer_km"] - rows[0]["odometer_km"]
    liters = sum(r["liters"] for r in rows[1:])
    if distance <= 0 or liters <= 0: return None
    return round(distance / liters, 2)

def service_due(conn, today):
    """Kendaraan yang servis berkala berikutnya sudah/akan jatuh tempo (≤14 hari
    atau odometer melewati target), dari perawatan SELESAI terakhir per kendaraan."""
    rows = conn.execute(
        "SELECT v.id,v.plate,v.odometer_km,m.next_service_odo,m.next_service_date"
        " FROM vehicles v JOIN maintenance m ON m.vehicle_id=v.id AND m.status='SELESAI'"
        " WHERE v.status<>'NONAKTIF' AND m.id=(SELECT m2.id FROM maintenance m2"
        "   WHERE m2.vehicle_id=v.id AND m2.status='SELESAI'"
        "   ORDER BY m2.completed_date DESC,m2.id DESC LIMIT 1)"
        " ORDER BY v.plate LIMIT 100").fetchall()
    soon = (today + timedelta(days=14)).isoformat()
    due = []
    for r in rows:
        by_odo = r["next_service_odo"] is not None and \
            r["odometer_km"] >= r["next_service_odo"] - 500
        by_date = r["next_service_date"] is not None and r["next_service_date"] <= soon
        if by_odo or by_date:
            due.append({"vehicle_id": r["id"], "plate": r["plate"],
                        "odometer_km": r["odometer_km"],
                        "next_service_odo": r["next_service_odo"],
                        "next_service_date": r["next_service_date"],
                        "lewat": bool((r["next_service_odo"] is not None
                                       and r["odometer_km"] >= r["next_service_odo"])
                                      or (r["next_service_date"] is not None
                                          and r["next_service_date"] < today.isoformat()))})
    return due

def document_warnings(conn, today):
    limit = (today + timedelta(days=DOC_WARN_DAYS)).isoformat()
    out = []
    for r in conn.execute(
            "SELECT plate,stnk_expiry,kir_expiry,insurance_expiry FROM vehicles"
            " WHERE status<>'NONAKTIF' ORDER BY plate LIMIT 200"):
        for label, key in (("STNK", "stnk_expiry"), ("KIR", "kir_expiry"),
                           ("Asuransi", "insurance_expiry")):
            if r[key] and r[key] <= limit:
                out.append({"jenis": label, "subjek": r["plate"], "kedaluwarsa": r[key],
                            "lewat": r[key] < today.isoformat()})
    for r in conn.execute(
            "SELECT full_name,license_class,license_expiry FROM drivers"
            " WHERE is_active=1 AND license_expiry<=? ORDER BY license_expiry LIMIT 100",
            (limit,)):
        out.append({"jenis": f"SIM {r['license_class']}", "subjek": r["full_name"],
                    "kedaluwarsa": r["license_expiry"],
                    "lewat": r["license_expiry"] < today.isoformat()})
    return sorted(out, key=lambda x: x["kedaluwarsa"])

def dashboard(conn, now=None):
    today = _day(now); t = today.isoformat()
    week = (today - timedelta(days=7)).isoformat()
    month = (today - timedelta(days=30)).isoformat()
    one = lambda sql, p=(): conn.execute(sql, p).fetchone()["n"]
    total = one("SELECT COUNT(*) n FROM vehicles WHERE status<>'NONAKTIF'")
    siap = one("SELECT COUNT(*) n FROM vehicles WHERE status='SIAP'")
    km30 = one("SELECT COALESCE(SUM(distance_km),0) n FROM trips"
               " WHERE status='SELESAI' AND return_date>=?", (month,))
    fuel30 = one("SELECT COALESCE(SUM(total_cost),0) n FROM fuel_logs WHERE fill_date>=?",
                 (month,))
    maint30 = one("SELECT COALESCE(SUM(cost),0) n FROM maintenance"
                  " WHERE status='SELESAI' AND completed_date>=?", (month,))
    trip_cost30 = one("SELECT COALESCE(SUM(fuel_cost+toll_cost+other_cost),0) n FROM trips"
                      " WHERE status='SELESAI' AND return_date>=?", (month,))
    effs = []
    for r in conn.execute("SELECT id,plate FROM vehicles WHERE status<>'NONAKTIF'"
                          " ORDER BY plate LIMIT 100"):
        e = fuel_efficiency(conn, r["id"])
        if e: effs.append({"plate": r["plate"], "km_per_liter": e})
    due = service_due(conn, today)
    docs = document_warnings(conn, today)
    return {
        "tanggal": t,
        "total_armada": total,
        "siap_jalan": siap,
        "kesiapan_persen": round(100 * siap / total, 1) if total else None,
        "sedang_jalan": one("SELECT COUNT(*) n FROM vehicles WHERE status='JALAN'"),
        "di_bengkel": one("SELECT COUNT(*) n FROM vehicles WHERE status='SERVIS'"),
        "rusak": one("SELECT COUNT(*) n FROM vehicles WHERE status='RUSAK'"),
        "sopir_aktif": one("SELECT COUNT(*) n FROM drivers WHERE is_active=1"),
        "perjalanan_7_hari": one("SELECT COUNT(*) n FROM trips WHERE status='SELESAI'"
                                 " AND return_date>=?", (week,)),
        "perjalanan_30_hari": one("SELECT COUNT(*) n FROM trips WHERE status='SELESAI'"
                                  " AND return_date>=?", (month,)),
        "terjadwal": one("SELECT COUNT(*) n FROM trips WHERE status='DIJADWALKAN'"),
        "km_30_hari": km30,
        "biaya_bbm_30_hari": fuel30,
        "biaya_perawatan_30_hari": maint30,
        "biaya_perjalanan_30_hari": trip_cost30,
        "biaya_per_km_30_hari": round((fuel30 + maint30) / km30) if km30 else None,
        "efisiensi_rata_rata": round(sum(e["km_per_liter"] for e in effs) / len(effs), 2)
                               if effs else None,
        "perawatan_terjadwal": one("SELECT COUNT(*) n FROM maintenance"
                                   " WHERE status='TERJADWAL'"),
        "perawatan_terlambat": one("SELECT COUNT(*) n FROM maintenance"
                                   " WHERE status='TERJADWAL' AND scheduled_date<?", (t,)),
        "servis_jatuh_tempo": due,
        "dokumen_peringatan": docs,
        "per_kategori": [dict(r) for r in conn.execute(
            "SELECT c.name,COUNT(v.id) kendaraan,"
            " COALESCE(SUM(v.status='SIAP'),0) siap,"
            " COALESCE(SUM(v.status='JALAN'),0) jalan,"
            " COALESCE(SUM(v.status='SERVIS'),0) servis"
            " FROM vehicle_categories c LEFT JOIN vehicles v ON v.category_id=c.id"
            " AND v.status<>'NONAKTIF' GROUP BY c.id ORDER BY kendaraan DESC LIMIT 10")],
        "kendaraan_tersibuk": [dict(r) for r in conn.execute(
            "SELECT v.plate,v.brand,v.model,COUNT(t.id) perjalanan,"
            " COALESCE(SUM(t.distance_km),0) km FROM vehicles v"
            " JOIN trips t ON t.vehicle_id=v.id AND t.status='SELESAI'"
            " WHERE t.return_date>=? GROUP BY v.id ORDER BY km DESC LIMIT 5", (month,))],
        "efisiensi_per_kendaraan": sorted(effs, key=lambda x: -x["km_per_liter"])[:5],
    }

HTML = r"""<!doctype html><html lang="id"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>SIARMADA — Armada &amp; Perawatan Kendaraan</title>
<style>
:root{--bg:#f4f6f8;--card:#fff;--ink:#17202a;--mut:#5d6d7e;--acc:#0e7490;--line:#dbe2ea;--bad:#b42318;--ok:#067647;--warn:#b54708}
*{box-sizing:border-box}body{margin:0;font-family:system-ui,Segoe UI,Arial,sans-serif;background:var(--bg);color:var(--ink)}
header{background:#164e63;color:#fff;padding:14px 20px;display:flex;justify-content:space-between;align-items:center}
main{max-width:1180px;margin:20px auto;padding:0 16px 40px}.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin:14px 0}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}.kpi b{font-size:26px;display:block}.kpi span{color:var(--mut);font-size:13px}
table{width:100%;border-collapse:collapse;font-size:14px}th,td{border-bottom:1px solid var(--line);padding:8px;text-align:left;vertical-align:top}th{color:var(--mut)}
input,select{padding:9px;border:1px solid var(--line);border-radius:7px;margin:4px 4px 4px 0;font:inherit}
button{background:var(--acc);color:#fff;border:0;border-radius:7px;padding:8px 13px;cursor:pointer;font:inherit}
button.ghost{background:#e0f2fe;color:var(--ink)}.err{color:var(--bad)}.mut{color:var(--mut)}.row{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.badge{display:inline-block;padding:2px 8px;border-radius:99px;background:#e0f2fe;font-size:12px}
.badge.bad{background:#fde8e5;color:var(--bad);font-weight:700}.badge.ok{background:#e6f4ea;color:var(--ok)}
.badge.warn{background:#fef3e2;color:var(--warn);font-weight:700}
:focus-visible{outline:3px solid #67e8f9;outline-offset:2px}@media(max-width:640px){table{font-size:12px}}
</style></head><body>
<header><strong>SIARMADA — Armada Logistik Sukabumi</strong><span id="who"></span></header>
<main>
<section class="card" id="loginBox"><h2>Masuk</h2>
<p class="mut">Demo: admin/admin123 · operasional/operasional123 · mekanik/mekanik123 · viewer/viewer123</p>
<div class="row"><input id="u" placeholder="Username" autocomplete="username"><input id="p" type="password" placeholder="Password" autocomplete="current-password">
<button onclick="login()">Masuk</button></div><p class="err" id="loginErr" role="alert"></p></section>
<div id="app" hidden>
<section class="grid" id="kpis" aria-live="polite"></section>
<section class="card"><h2>Peringatan Dokumen &amp; Servis</h2><p id="warnings" class="mut"></p></section>
<section class="card" id="tripsCard"><h2>Perjalanan — Surat Jalan</h2>
<div class="row"><label>Filter <select id="fStatus" onchange="loadTrips()">
<option value="">Semua</option><option value="BERANGKAT" selected>Sedang jalan</option>
<option value="DIJADWALKAN">Terjadwal</option><option value="SELESAI">Selesai</option>
<option value="BATAL">Batal</option></select></label>
<button class="ghost" onclick="loadAll()">Muat ulang</button>
<a href="/api/export/trips.csv"><button class="ghost" type="button">Ekspor CSV perjalanan</button></a>
<a href="/api/export/vehicles.csv"><button class="ghost" type="button">Ekspor CSV armada</button></a></div>
<table><thead><tr><th>Kode</th><th>Kendaraan</th><th>Sopir</th><th>Rute</th><th>Tanggal</th><th>Odometer</th><th>Jarak / Biaya</th><th>Status</th><th>Aksi</th></tr></thead>
<tbody id="trips"></tbody></table><p class="mut" id="tripsEmpty"></p>
<h3>Surat jalan baru</h3>
<div class="row"><select id="tripVehicle" aria-label="Kendaraan"></select>
<select id="tripDriver" aria-label="Sopir"></select>
<input id="tripOrigin" placeholder="Asal, mis. Gudang Sukabumi" value="Gudang Sukabumi">
<input id="tripDest" placeholder="Tujuan">
<input id="tripPurpose" placeholder="Keperluan">
<input id="tripDate" type="date" aria-label="Tanggal berangkat">
<button onclick="submitTrip()">Buat surat jalan</button></div></section>
<section class="card" id="fleetCard"><h2>Armada</h2>
<table><thead><tr><th>Plat</th><th>Kendaraan</th><th>Kategori</th><th>Odometer</th><th>BBM</th><th>Efisiensi</th><th>Dokumen</th><th>Status</th></tr></thead>
<tbody id="vehicles"></tbody></table><p class="mut" id="vehiclesEmpty"></p></section>
<section class="card" id="maintCard"><h2>Perawatan &amp; Servis</h2>
<table><thead><tr><th>Kode</th><th>Kendaraan</th><th>Pekerjaan</th><th>Bengkel</th><th>Jadwal</th><th>Biaya</th><th>Servis berikutnya</th><th>Status</th><th>Aksi</th></tr></thead>
<tbody id="maintenance"></tbody></table><p class="mut" id="maintEmpty"></p>
<h3>Catat BBM</h3>
<div class="row"><select id="fuelVehicle" aria-label="Kendaraan BBM"></select>
<input id="fuelLiters" type="number" step="0.1" min="0" placeholder="Liter" style="width:110px">
<input id="fuelPrice" type="number" min="0" placeholder="Harga/liter" style="width:140px">
<input id="fuelOdo" type="number" min="0" placeholder="Odometer km" style="width:150px">
<input id="fuelStation" placeholder="SPBU">
<button onclick="submitFuel()">Simpan BBM</button></div>
<table><thead><tr><th>Tanggal</th><th>Kendaraan</th><th>Liter</th><th>Harga/L</th><th>Total</th><th>Odometer</th><th>SPBU</th></tr></thead>
<tbody id="fuelLogs"></tbody></table></section>
<p class="err" id="err" role="alert"></p>
</div></main>
<script>
const $=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const rp=n=>'Rp'+Number(n||0).toLocaleString('id-ID');
const km=n=>Number(n||0).toLocaleString('id-ID')+' km';
let me=null;
async function api(path,opt={}){const r=await fetch(path,{headers:{'Content-Type':'application/json'},...opt});
 const d=await r.json().catch(()=>({})); if(!r.ok) throw new Error(d.error||('HTTP '+r.status)); return d;}
async function login(){try{me=await api('/api/login',{method:'POST',body:JSON.stringify({username:$('u').value,password:$('p').value})});
 $('who').textContent=me.full_name+' ('+me.role+')';$('loginBox').hidden=true;$('app').hidden=false;loadAll();}
 catch(e){$('loginErr').textContent=e.message}}
async function loadAll(){try{$('err').textContent='';const d=await api('/api/dashboard');
 const k=[['Total armada',d.total_armada],
 ['Siap jalan',d.siap_jalan+' ('+(d.kesiapan_persen??'-')+'%)'],
 ['Sedang jalan',d.sedang_jalan],['Di bengkel',d.di_bengkel],['Rusak',d.rusak],
 ['Sopir aktif',d.sopir_aktif],['Perjalanan 30 hari',d.perjalanan_30_hari],
 ['Jarak 30 hari',km(d.km_30_hari)],['Biaya BBM 30 hari',rp(d.biaya_bbm_30_hari)],
 ['Biaya perawatan 30 hari',rp(d.biaya_perawatan_30_hari)],
 ['Biaya per km',d.biaya_per_km_30_hari?rp(d.biaya_per_km_30_hari):'-'],
 ['Efisiensi rata-rata',d.efisiensi_rata_rata?d.efisiensi_rata_rata+' km/L':'-']];
 $('kpis').innerHTML=k.map(x=>`<div class="card kpi"><b>${esc(x[1])}</b><span>${esc(x[0])}</span></div>`).join('');
 const w=[];
 d.dokumen_peringatan.forEach(x=>w.push(`<span class="badge ${x.lewat?'bad':'warn'}">${esc(x.jenis)} ${esc(x.subjek)} ${x.lewat?'LEWAT':'s.d.'} ${esc(x.kedaluwarsa)}</span>`));
 d.servis_jatuh_tempo.forEach(x=>w.push(`<span class="badge ${x.lewat?'bad':'warn'}">Servis ${esc(x.plate)} target ${x.next_service_odo?km(x.next_service_odo):''} ${esc(x.next_service_date||'')}</span>`));
 if(d.perawatan_terlambat)w.push(`<span class="badge bad">${d.perawatan_terlambat} perawatan terjadwal terlambat</span>`);
 $('warnings').innerHTML=w.length?w.join(' '):'Tidak ada peringatan dokumen atau servis.';
 const [vs,ds]=await Promise.all([api('/api/vehicles?limit=100'),api('/api/drivers?limit=100')]);
 const vopt=vs.items.map(v=>`<option value="${v.id}">${esc(v.plate)} — ${esc(v.brand)} ${esc(v.model)} (${esc(v.status)})</option>`).join('');
 $('tripVehicle').innerHTML=vopt;$('fuelVehicle').innerHTML=vopt;
 $('tripDriver').innerHTML=ds.items.map(x=>`<option value="${x.id}">${esc(x.full_name)} (SIM ${esc(x.license_class)} s.d. ${esc(x.license_expiry)})</option>`).join('');
 renderVehicles(vs.items);
 await Promise.all([loadTrips(),loadMaintenance(),loadFuel()]);
 }catch(e){$('err').textContent=e.message}}
function statusBadge(s){const cls=s==='SIAP'||s==='SELESAI'?'ok':(s==='RUSAK'||s==='BATAL'?'bad':(s==='SERVIS'||s==='TERJADWAL'?'warn':''));
 return `<span class="badge ${cls}">${esc(s)}</span>`}
async function loadTrips(){const s=$('fStatus').value;
 const t=await api('/api/trips?limit=100'+(s?'&status='+s:''));
 $('trips').innerHTML=t.items.map(x=>`<tr><td>${esc(x.code)}</td>
 <td><b>${esc(x.plate)}</b><br><span class="mut">${esc(x.brand)} ${esc(x.model)}</span></td>
 <td>${esc(x.driver_name)}<br><span class="mut">SIM ${esc(x.license_class)}</span></td>
 <td>${esc(x.origin)} → <b>${esc(x.destination)}</b><br><span class="mut">${esc(x.purpose)}</span></td>
 <td>${esc(x.depart_date)}${x.return_date?'<br>s.d. '+esc(x.return_date):''}</td>
 <td>${x.odo_start!=null?km(x.odo_start):'-'}${x.odo_end!=null?' → '+km(x.odo_end):''}</td>
 <td>${x.distance_km!=null?km(x.distance_km):'-'}<br><span class="mut">${rp(x.fuel_cost+x.toll_cost+x.other_cost)}</span></td>
 <td>${statusBadge(x.status)}</td><td>${tripActions(x)}</td></tr>`).join('');
 $('tripsEmpty').textContent=t.items.length?'':'Tidak ada perjalanan pada filter ini.';}
function tripActions(x){const ops=me.role==='admin'||me.role==='operasional';let a='';
 if(!ops)return '-';
 if(x.status==='DIJADWALKAN')a+=`<button onclick="depart(${x.id})">Berangkat</button> `;
 if(x.status==='BERANGKAT')a+=`<button onclick="completeTrip(${x.id})">Selesai</button> `;
 if(['DIJADWALKAN','BERANGKAT'].includes(x.status))a+=`<button class="ghost" onclick="cancelTrip(${x.id})">Batal</button>`;
 return a||'-'}
function renderVehicles(items){
 $('vehicles').innerHTML=items.map(v=>`<tr><td><b>${esc(v.plate)}</b></td>
 <td>${esc(v.brand)} ${esc(v.model)}<br><span class="mut">${v.year||''} · ${esc(v.capacity)}</span></td>
 <td>${esc(v.category_name)}</td><td>${km(v.odometer_km)}</td><td>${esc(v.fuel_type)}</td>
 <td>${v.efisiensi_km_per_liter?v.efisiensi_km_per_liter+' km/L':'-'}</td>
 <td><span class="mut">STNK ${esc(v.stnk_expiry)||'-'}<br>KIR ${esc(v.kir_expiry)||'-'}</span></td>
 <td>${statusBadge(v.status)}</td></tr>`).join('');
 $('vehiclesEmpty').textContent=items.length?'':'Belum ada kendaraan.';}
async function loadMaintenance(){const t=await api('/api/maintenance?limit=100');
 $('maintenance').innerHTML=t.items.map(x=>`<tr><td>${esc(x.code)}</td>
 <td><b>${esc(x.plate)}</b></td>
 <td><b>${esc(x.title)}</b><br><span class="mut">${esc(x.maint_type)}</span></td>
 <td>${esc(x.workshop)||'-'}</td>
 <td>${esc(x.scheduled_date)}${x.completed_date?'<br>selesai '+esc(x.completed_date):''}</td>
 <td>${x.cost?rp(x.cost):'-'}</td>
 <td>${x.next_service_odo?km(x.next_service_odo):'-'}<br><span class="mut">${esc(x.next_service_date)||''}</span></td>
 <td>${statusBadge(x.status)}</td><td>${maintActions(x)}</td></tr>`).join('');
 $('maintEmpty').textContent=t.items.length?'':'Belum ada perawatan.';}
function maintActions(x){const ws=me.role==='admin'||me.role==='mekanik';let a='';
 if(x.status==='TERJADWAL'&&ws)a+=`<button onclick="startMaint(${x.id})">Mulai</button> `;
 if(x.status==='PROSES'&&ws)a+=`<button onclick="completeMaint(${x.id})">Selesai</button> `;
 if(x.status==='TERJADWAL'&&me.role!=='viewer')a+=`<button class="ghost" onclick="cancelMaint(${x.id})">Batal</button>`;
 return a||'-'}
async function loadFuel(){const t=await api('/api/fuel-logs?limit=20');
 $('fuelLogs').innerHTML=t.items.map(x=>`<tr><td>${esc(x.fill_date)}</td>
 <td><b>${esc(x.plate)}</b></td><td>${esc(x.liters)} L</td><td>${rp(x.price_per_liter)}</td>
 <td>${rp(x.total_cost)}</td><td>${km(x.odometer_km)}</td><td>${esc(x.station)||'-'}</td></tr>`).join('');}
async function act(fn){try{await fn();await loadAll()}catch(e){$('err').textContent=e.message}}
const submitTrip=()=>act(()=>api('/api/trips',{method:'POST',body:JSON.stringify(
 {vehicle_id:+$('tripVehicle').value,driver_id:+$('tripDriver').value,
  origin:$('tripOrigin').value,destination:$('tripDest').value,
  purpose:$('tripPurpose').value,depart_date:$('tripDate').value||undefined})}));
const depart=id=>act(()=>api(`/api/trips/${id}/depart`,{method:'POST',body:'{}'}));
const completeTrip=id=>{const odo=prompt('Odometer pulang (km):');if(odo===null)return;
 const toll=prompt('Biaya tol (Rp, kosong = 0):','0');if(toll===null)return;
 act(()=>api(`/api/trips/${id}/complete`,{method:'POST',body:JSON.stringify(
  {odo_end:+odo,toll_cost:+toll||0})}))};
const cancelTrip=id=>act(()=>api(`/api/trips/${id}/cancel`,{method:'POST',body:'{}'}));
const startMaint=id=>act(()=>api(`/api/maintenance/${id}/start`,{method:'POST',body:'{}'}));
const completeMaint=id=>{const cost=prompt('Biaya perawatan (Rp):','0');if(cost===null)return;
 act(()=>api(`/api/maintenance/${id}/complete`,{method:'POST',body:JSON.stringify({cost:+cost||0})}))};
const cancelMaint=id=>act(()=>api(`/api/maintenance/${id}/cancel`,{method:'POST',body:'{}'}));
const submitFuel=()=>act(()=>api('/api/fuel-logs',{method:'POST',body:JSON.stringify(
 {vehicle_id:+$('fuelVehicle').value,liters:+$('fuelLiters').value,
  price_per_liter:+$('fuelPrice').value,odometer_km:+$('fuelOdo').value,
  station:$('fuelStation').value})}));
</script></body></html>"""

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send_json(self, obj, code=200, headers=None):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)
    def body_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}
    def current_user(self):
        m = re.search(r"session=([A-Za-z0-9_-]+)", self.headers.get("Cookie", ""))
        return SESSIONS.get(m.group(1)) if m else None
    def require(self, roles=None):
        u = self.current_user()
        if not u: self.send_json({"error": "Belum login"}, 401); return None
        if roles and u["role"] not in roles:
            self.send_json({"error": "Peran Anda tidak berhak melakukan aksi ini"}, 403); return None
        return u
    def do_GET(self):
        parsed = urlparse(self.path); path = parsed.path; qs = parse_qs(parsed.query)
        if path == "/":
            body = HTML.encode(); self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body); return
        if path == "/health": return self.send_json({"status": "ok", "app": "SIARMADA"})
        u = self.require()
        if not u: return
        conn = connect()
        try:
            limit = min(max(int(qs.get("limit", ["50"])[0]), 1), 200)
            offset = max(int(qs.get("offset", ["0"])[0]), 0)
            if path == "/api/me": return self.send_json(u)
            if path == "/api/dashboard": return self.send_json(dashboard(conn))
            if path == "/api/categories":
                rows = conn.execute("SELECT id,code,name,description FROM vehicle_categories"
                                    " WHERE is_active=1 ORDER BY name LIMIT ? OFFSET ?",
                                    (limit, offset)).fetchall()
                return self.send_json({"items": [dict(r) for r in rows]})
            if path == "/api/drivers":
                rows = conn.execute(
                    "SELECT id,code,full_name,license_no,license_class,license_expiry,"
                    "phone,is_active FROM drivers ORDER BY full_name LIMIT ? OFFSET ?",
                    (limit, offset)).fetchall()
                return self.send_json({"items": [dict(r) for r in rows]})
            if path == "/api/vehicles":
                status = qs.get("status", [""])[0]
                rows = conn.execute(
                    "SELECT v.id,v.plate,v.brand,v.model,v.year,v.fuel_type,v.capacity,"
                    "v.odometer_km,v.status,v.stnk_expiry,v.kir_expiry,v.insurance_expiry,"
                    "c.code AS category_code,c.name AS category_name"
                    " FROM vehicles v JOIN vehicle_categories c ON c.id=v.category_id"
                    " WHERE (?='' OR v.status=?) ORDER BY v.plate LIMIT ? OFFSET ?",
                    (status, status, limit, offset)).fetchall()
                items = []
                for r in rows:
                    item = dict(r)
                    item["efisiensi_km_per_liter"] = fuel_efficiency(conn, r["id"])
                    items.append(item)
                return self.send_json({"items": items})
            if path == "/api/trips":
                status = qs.get("status", [""])[0]
                rows = conn.execute(
                    "SELECT t.id,t.code,t.origin,t.destination,t.purpose,t.depart_date,"
                    "t.return_date,t.odo_start,t.odo_end,t.distance_km,t.fuel_cost,"
                    "t.toll_cost,t.other_cost,t.status,v.plate,v.brand,v.model,"
                    "d.full_name AS driver_name,d.license_class"
                    " FROM trips t JOIN vehicles v ON v.id=t.vehicle_id"
                    " JOIN drivers d ON d.id=t.driver_id"
                    " WHERE (?='' OR t.status=?)"
                    " ORDER BY t.status='BERANGKAT' DESC,t.depart_date DESC,t.id DESC"
                    " LIMIT ? OFFSET ?", (status, status, limit, offset)).fetchall()
                return self.send_json({"items": [dict(r) for r in rows]})
            if path == "/api/maintenance":
                status = qs.get("status", [""])[0]
                rows = conn.execute(
                    "SELECT m.id,m.code,m.maint_type,m.title,m.workshop,m.scheduled_date,"
                    "m.started_date,m.completed_date,m.odo_at_service,m.cost,"
                    "m.next_service_odo,m.next_service_date,m.status,m.notes,v.plate"
                    " FROM maintenance m JOIN vehicles v ON v.id=m.vehicle_id"
                    " WHERE (?='' OR m.status=?)"
                    " ORDER BY m.status IN ('PROSES','TERJADWAL') DESC,m.scheduled_date,m.id"
                    " LIMIT ? OFFSET ?", (status, status, limit, offset)).fetchall()
                return self.send_json({"items": [dict(r) for r in rows]})
            if path == "/api/fuel-logs":
                rows = conn.execute(
                    "SELECT f.id,f.fill_date,f.liters,f.price_per_liter,f.total_cost,"
                    "f.odometer_km,f.station,v.plate,d.full_name AS driver_name"
                    " FROM fuel_logs f JOIN vehicles v ON v.id=f.vehicle_id"
                    " LEFT JOIN drivers d ON d.id=f.driver_id"
                    " ORDER BY f.fill_date DESC,f.id DESC LIMIT ? OFFSET ?",
                    (limit, offset)).fetchall()
                return self.send_json({"items": [dict(r) for r in rows]})
            if path == "/api/audit":
                if u["role"] != "admin": return self.send_json({"error": "Khusus admin"}, 403)
                rows = conn.execute("SELECT a.id,a.action,a.entity,a.entity_id,a.detail,"
                    "a.created_at,usr.username FROM audit_log a"
                    " LEFT JOIN users usr ON usr.id=a.user_id"
                    " ORDER BY a.id DESC LIMIT ? OFFSET ?", (limit, offset)).fetchall()
                return self.send_json({"items": [dict(r) for r in rows]})
            if path in ("/api/export/trips.csv", "/api/export/vehicles.csv"):
                out = io.StringIO(); w = csv.writer(out)
                if path.endswith("trips.csv"):
                    w.writerow(["kode", "plat", "sopir", "asal", "tujuan", "keperluan",
                                "berangkat", "pulang", "odo_awal", "odo_akhir", "jarak_km",
                                "biaya_bbm", "biaya_tol", "biaya_lain", "status"])
                    rows = conn.execute(
                        "SELECT t.code,v.plate,d.full_name,t.origin,t.destination,"
                        "t.purpose,t.depart_date,COALESCE(t.return_date,''),"
                        "COALESCE(t.odo_start,''),COALESCE(t.odo_end,''),"
                        "COALESCE(t.distance_km,''),t.fuel_cost,t.toll_cost,t.other_cost,"
                        "t.status FROM trips t JOIN vehicles v ON v.id=t.vehicle_id"
                        " JOIN drivers d ON d.id=t.driver_id ORDER BY t.id LIMIT 5000").fetchall()
                    fname = "perjalanan-siarmada.csv"
                else:
                    w.writerow(["plat", "merek", "model", "tahun", "kategori", "bbm",
                                "kapasitas", "odometer_km", "status", "stnk", "kir",
                                "asuransi"])
                    rows = conn.execute(
                        "SELECT v.plate,v.brand,v.model,COALESCE(v.year,''),c.name,"
                        "v.fuel_type,v.capacity,v.odometer_km,v.status,"
                        "COALESCE(v.stnk_expiry,''),COALESCE(v.kir_expiry,''),"
                        "COALESCE(v.insurance_expiry,'')"
                        " FROM vehicles v JOIN vehicle_categories c ON c.id=v.category_id"
                        " ORDER BY v.plate LIMIT 5000").fetchall()
                    fname = "armada-siarmada.csv"
                w.writerows([tuple(r) for r in rows])
                body = out.getvalue().encode()
                self.send_response(200); self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", f"attachment; filename={fname}")
                self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body); return
            return self.send_json({"error": "Endpoint tidak ditemukan"}, 404)
        except ValueError as e:
            return self.send_json({"error": str(e)}, 400)
        finally: conn.close()
    def do_POST(self):
        path = urlparse(self.path).path
        try: data = self.body_json()
        except Exception: return self.send_json({"error": "JSON tidak valid"}, 400)
        conn = connect()
        try:
            if path == "/api/login":
                row = conn.execute(
                    "SELECT id,username,password_hash,full_name,role,driver_id FROM users"
                    " WHERE username=? AND is_active=1",
                    (str(data.get("username", "")),)).fetchone()
                if not row or not verify_password(str(data.get("password", "")), row["password_hash"]):
                    return self.send_json({"error": "Username atau password salah"}, 401)
                token = secrets.token_urlsafe(32)
                user = {"id": row["id"], "username": row["username"],
                        "full_name": row["full_name"], "role": row["role"],
                        "driver_id": row["driver_id"]}
                SESSIONS[token] = user
                return self.send_json(user, headers={
                    "Set-Cookie": f"session={token}; HttpOnly; Path=/; SameSite=Lax"})
            u = self.require()
            if not u: return
            if path == "/api/logout":
                m = re.search(r"session=([A-Za-z0-9_-]+)", self.headers.get("Cookie", ""))
                if m: SESSIONS.pop(m.group(1), None)
                return self.send_json({"ok": True})
            if u["role"] == "viewer":
                return self.send_json({"error": "Viewer hanya bisa membaca"}, 403)
            if path in ("/api/categories", "/api/vehicles", "/api/drivers", "/api/trips",
                        "/api/fuel-logs") and u["role"] not in OPS:
                return self.send_json(
                    {"error": "Hanya operasional/admin yang mengelola armada & surat jalan"}, 403)
            if path == "/api/categories":
                return self.send_json({"id": create_category(conn, data, u["id"])}, 201)
            if path == "/api/vehicles":
                return self.send_json({"id": create_vehicle(conn, data, u["id"])}, 201)
            if path == "/api/drivers":
                return self.send_json({"id": create_driver(conn, data, u["id"])}, 201)
            if path == "/api/trips":
                return self.send_json(create_trip(conn, data, actor=u), 201)
            if path == "/api/fuel-logs":
                return self.send_json(add_fuel_log(conn, data, actor=u), 201)
            if path == "/api/maintenance":
                return self.send_json(schedule_maintenance(conn, data, actor=u), 201)
            m = re.fullmatch(r"/api/trips/(\d+)/(depart|complete|cancel)", path)
            if m:
                if u["role"] not in OPS:
                    return self.send_json(
                        {"error": "Hanya operasional/admin yang mengelola surat jalan"}, 403)
                tid, action = int(m.group(1)), m.group(2)
                if action == "depart":
                    return self.send_json(depart_trip(
                        conn, tid, actor=u, odo_start=data.get("odo_start")))
                if action == "complete":
                    return self.send_json(complete_trip(
                        conn, tid, data["odo_end"], actor=u,
                        fuel_cost=data.get("fuel_cost", 0),
                        toll_cost=data.get("toll_cost", 0),
                        other_cost=data.get("other_cost", 0)))
                return self.send_json(cancel_trip(conn, tid, actor=u))
            m = re.fullmatch(r"/api/maintenance/(\d+)/(start|complete|cancel)", path)
            if m:
                if m.group(2) in ("start", "complete") and u["role"] not in WORKSHOP:
                    return self.send_json(
                        {"error": "Hanya mekanik/admin yang mengerjakan perawatan"}, 403)
                mid, action = int(m.group(1)), m.group(2)
                if action == "start":
                    return self.send_json(start_maintenance(conn, mid, actor=u))
                if action == "complete":
                    return self.send_json(complete_maintenance(
                        conn, mid, cost=data.get("cost", 0), actor=u,
                        odo_at_service=data.get("odo_at_service")))
                return self.send_json(cancel_maintenance(conn, mid, actor=u))
            m = re.fullmatch(r"/api/vehicles/(\d+)/status", path)
            if m:
                return self.send_json(mark_vehicle_status(
                    conn, int(m.group(1)), str(data.get("status", "")).upper(), actor=u))
            return self.send_json({"error": "Endpoint tidak ditemukan"}, 404)
        except (ValueError, KeyError, TypeError) as e:
            conn.rollback(); return self.send_json({"error": str(e)}, 400)
        except sqlite3.IntegrityError as e:
            conn.rollback(); return self.send_json({"error": f"Data melanggar aturan database: {e}"}, 400)
        finally: conn.close()

def main():
    from seed import seed
    conn = init_db(); seed(conn); conn.close()
    port = int(os.environ.get("PORT", "8012"))
    print(f"SIARMADA berjalan di http://127.0.0.1:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()

if __name__ == "__main__":
    main()
