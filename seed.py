"""Seed demo SIARMADA — tanggal relatif terhadap hari ini agar KPI armada selalu hidup."""
from datetime import date, timedelta
from app import (hash_password, create_category, create_vehicle, create_driver,
                 create_trip, depart_trip, complete_trip, schedule_maintenance,
                 start_maintenance, complete_maintenance, mark_vehicle_status,
                 add_fuel_log)

OPS = {"id": None, "role": "operasional"}
MEK = {"id": None, "role": "mekanik"}

def d(offset_days):
    return date.today() + timedelta(days=offset_days)

def seed(conn):
    if conn.execute("SELECT id FROM users LIMIT 1").fetchone():
        return
    cats = {}
    for code, name, desc in [
            ("TRUK", "Truk", "Angkutan barang berat, SIM B1/B2"),
            ("PICKUP", "Pickup", "Angkutan barang ringan, SIM A"),
            ("MINIBUS", "Minibus", "Angkutan penumpang, SIM A/B1"),
            ("SEDAN", "Mobil Penumpang", "Sedan/MPV operasional, SIM A"),
            ("MOTOR", "Sepeda Motor", "Kurir dan operasional ringan, SIM C")]:
        cats[code] = create_category(conn, {"code": code, "name": name,
                                            "description": desc})

    drivers = {}
    for code, name, lic, cls, exp, phone in [
            ("DRV-001", "Budi Santoso", "SIM-DEMO-001", "B1", 300, "0812-1000-0001"),
            ("DRV-002", "Agus Wijaya", "SIM-DEMO-002", "B2", 400, "0812-1000-0002"),
            ("DRV-003", "Rudi Hartono", "SIM-DEMO-003", "A", 25, "0812-1000-0003"),
            ("DRV-004", "Dedi Supriadi", "SIM-DEMO-004", "A", 500, "0812-1000-0004"),
            ("DRV-005", "Eko Prasetyo", "SIM-DEMO-005", "C", 200, "0812-1000-0005"),
            ("DRV-006", "Jajang Nurjaman", "SIM-DEMO-006", "B1", -10, "0812-1000-0006")]:
        drivers[code] = create_driver(conn, {
            "code": code, "full_name": name, "license_no": lic, "license_class": cls,
            "license_expiry": d(exp).isoformat(), "phone": phone})

    # (plat, merek, model, tahun, kategori, bbm, kapasitas, odometer awal,
    #  STNK +hari, KIR +hari)
    fleet = [
        ("F 8123 TA", "Hino", "Dutro 130 HD", 2019, "TRUK", "SOLAR", "8 ton", 142000, 200, 90),
        ("F 8456 TB", "Mitsubishi", "Canter FE74", 2020, "TRUK", "SOLAR", "5 ton", 91000, 18, 150),
        ("F 1234 SA", "Toyota", "Hilux Double Cabin", 2021, "PICKUP", "SOLAR", "1 ton", 76000, 240, 120),
        ("F 1567 SB", "Suzuki", "Carry Pick Up", 2018, "PICKUP", "PERTALITE", "800 kg", 110500, 160, -5),
        ("F 1789 SC", "Isuzu", "Traga", 2022, "PICKUP", "SOLAR", "1,2 ton", 52800, 300, 200),
        ("F 7012 MA", "Toyota", "Hiace Commuter", 2020, "MINIBUS", "SOLAR", "15 kursi", 87400, 210, 80),
        ("F 1345 SD", "Toyota", "Avanza 1.5 G", 2022, "SEDAN", "PERTALITE", "7 kursi", 65900, 280, None),
        ("F 1678 SE", "Honda", "Brio Satya", 2021, "SEDAN", "PERTALITE", "5 kursi", 42100, 190, None),
        ("F 3456 KA", "Honda", "Vario 160", 2023, "MOTOR", "PERTALITE", "kurir", 27900, 320, None),
        ("F 3789 KB", "Yamaha", "NMAX 155", 2022, "MOTOR", "PERTAMAX", "kurir", 19300, 150, None),
    ]
    vehicles = {}
    for plate, brand, model, year, cat, fuel, cap, odo, stnk, kir in fleet:
        vehicles[plate] = create_vehicle(conn, {
            "plate": plate, "brand": brand, "model": model, "year": year,
            "category_id": cats[cat], "fuel_type": fuel, "capacity": cap,
            "odometer_km": odo, "stnk_expiry": d(stnk).isoformat(),
            "kir_expiry": d(kir).isoformat() if kir is not None else None,
            "insurance_expiry": d(260).isoformat()})

    def maint_done(plate, days_ago, mtype, title, cost):
        m = schedule_maintenance(conn, {
            "vehicle_id": vehicles[plate], "maint_type": mtype, "title": title,
            "workshop": "Bengkel Resmi Sukabumi",
            "scheduled_date": d(-days_ago).isoformat()}, actor=MEK)
        start_maintenance(conn, m["id"], actor=MEK, now=d(-days_ago))
        complete_maintenance(conn, m["id"], cost=cost, actor=MEK, now=d(-days_ago))

    # Riwayat servis: Hino jatuh tempo tanggal sebentar lagi, Canter sudah lewat
    maint_done("F 8123 TA", 170, "SERVIS_BERKALA", "Servis berkala 140.000 km", 1850000)
    maint_done("F 8456 TB", 200, "SERVIS_BERKALA", "Servis berkala 90.000 km", 1650000)
    maint_done("F 1234 SA", 60, "GANTI_OLI", "Ganti oli mesin & filter", 650000)
    maint_done("F 1789 SC", 45, "SERVIS_BERKALA", "Servis berkala 50.000 km", 920000)
    maint_done("F 1345 SD", 30, "SERVIS_BERKALA", "Servis berkala 65.000 km", 780000)
    maint_done("F 3456 KA", 20, "GANTI_OLI", "Ganti oli & kampas rem", 185000)

    def trip_done(plate, driver, days_ago, dest, purpose, distance, toll):
        t = create_trip(conn, {
            "vehicle_id": vehicles[plate], "driver_id": drivers[driver],
            "origin": "Gudang Sukabumi", "destination": dest, "purpose": purpose,
            "depart_date": d(-days_ago).isoformat()}, actor=OPS)
        dep = depart_trip(conn, t["id"], actor=OPS, now=d(-days_ago))
        complete_trip(conn, t["id"], dep["odo_start"] + distance, actor=OPS,
                      now=d(-days_ago), toll_cost=toll)

    trip_done("F 8123 TA", "DRV-001", 26, "Jakarta Timur", "Kirim material proyek", 240, 145000)
    trip_done("F 8123 TA", "DRV-002", 19, "Bandung", "Kirim semen & besi", 230, 98000)
    trip_done("F 8123 TA", "DRV-001", 12, "Bogor", "Kirim material proyek", 210, 76000)
    trip_done("F 8123 TA", "DRV-001", 5, "Jakarta Utara", "Ambil muatan pelabuhan", 255, 152000)
    trip_done("F 8456 TB", "DRV-002", 24, "Cianjur", "Distribusi barang toko", 130, 0)
    trip_done("F 8456 TB", "DRV-001", 15, "Bogor", "Distribusi barang toko", 205, 76000)
    trip_done("F 8456 TB", "DRV-002", 7, "Pelabuhan Ratu", "Kirim bahan bangunan", 165, 0)
    trip_done("F 1234 SA", "DRV-004", 22, "Bogor", "Antar dokumen & sampel", 205, 76000)
    trip_done("F 1234 SA", "DRV-003", 9, "Cianjur", "Survei lokasi proyek", 130, 0)
    trip_done("F 1234 SA", "DRV-004", 3, "Jakarta Selatan", "Rapat klien", 225, 132000)
    trip_done("F 1567 SB", "DRV-003", 18, "Cibadak", "Kirim barang pelanggan", 45, 0)
    trip_done("F 1567 SB", "DRV-004", 6, "Cisaat", "Kirim barang pelanggan", 30, 0)
    trip_done("F 1789 SC", "DRV-003", 14, "Bogor", "Kirim logistik acara", 205, 76000)
    trip_done("F 1789 SC", "DRV-004", 4, "Bandung", "Kirim logistik acara", 230, 98000)
    trip_done("F 7012 MA", "DRV-004", 16, "Bogor", "Antar rombongan pelatihan", 205, 76000)
    trip_done("F 1345 SD", "DRV-003", 11, "Jakarta Pusat", "Rapat kantor pusat", 220, 132000)
    trip_done("F 1345 SD", "DRV-004", 2, "Cianjur", "Kunjungan cabang", 130, 0)
    trip_done("F 3456 KA", "DRV-005", 8, "Cisaat", "Kurir dokumen", 28, 0)
    trip_done("F 3456 KA", "DRV-005", 1, "Cibadak", "Kurir paket", 44, 0)
    trip_done("F 3789 KB", "DRV-005", 10, "Sukabumi Kota", "Kurir dokumen", 18, 0)

    # Sedang jalan hari ini + terjadwal besok
    t = create_trip(conn, {"vehicle_id": vehicles["F 8123 TA"],
                           "driver_id": drivers["DRV-001"],
                           "origin": "Gudang Sukabumi", "destination": "Jakarta Timur",
                           "purpose": "Kirim material proyek",
                           "depart_date": d(0).isoformat()}, actor=OPS)
    depart_trip(conn, t["id"], actor=OPS, now=d(0))
    t = create_trip(conn, {"vehicle_id": vehicles["F 1234 SA"],
                           "driver_id": drivers["DRV-004"],
                           "origin": "Gudang Sukabumi", "destination": "Bogor",
                           "purpose": "Antar teknisi & peralatan",
                           "depart_date": d(0).isoformat()}, actor=OPS)
    depart_trip(conn, t["id"], actor=OPS, now=d(0))
    create_trip(conn, {"vehicle_id": vehicles["F 1789 SC"],
                       "driver_id": drivers["DRV-003"],
                       "origin": "Gudang Sukabumi", "destination": "Cianjur",
                       "purpose": "Kirim logistik acara",
                       "depart_date": d(1).isoformat()}, actor=OPS)

    # Hiace di bengkel, Carry perawatan terlambat, Traga terjadwal, Brio rusak
    m = schedule_maintenance(conn, {
        "vehicle_id": vehicles["F 7012 MA"], "maint_type": "REM",
        "title": "Ganti kampas & cakram rem depan", "workshop": "Bengkel Resmi Sukabumi",
        "scheduled_date": d(-1).isoformat()}, actor=MEK)
    start_maintenance(conn, m["id"], actor=MEK, now=d(-1))
    schedule_maintenance(conn, {
        "vehicle_id": vehicles["F 1567 SB"], "maint_type": "GANTI_OLI",
        "title": "Ganti oli mesin (sudah lewat jadwal)",
        "workshop": "Bengkel Resmi Sukabumi",
        "scheduled_date": d(-3).isoformat()}, actor=MEK)
    schedule_maintenance(conn, {
        "vehicle_id": vehicles["F 1789 SC"], "maint_type": "BAN",
        "title": "Ganti 2 ban belakang", "workshop": "Bengkel Resmi Sukabumi",
        "scheduled_date": d(5).isoformat()}, actor=MEK)
    mark_vehicle_status(conn, vehicles["F 1678 SE"], "RUSAK", actor=MEK)

    # Catatan BBM: odometer naik, liter disesuaikan agar efisiensi masuk akal
    fuel = [
        ("F 8123 TA", "DRV-001", 25, 180, 6800, 142100),
        ("F 8123 TA", "DRV-001", 12, 80, 6800, 142600),
        ("F 8123 TA", "DRV-001", 4, 55, 6800, 142935),
        ("F 8456 TB", "DRV-002", 20, 150, 6800, 91100),
        ("F 8456 TB", "DRV-002", 6, 60, 6800, 91500),
        ("F 1234 SA", "DRV-004", 21, 60, 6800, 76100),
        ("F 1234 SA", "DRV-004", 8, 45, 6800, 76550),
        ("F 1789 SC", "DRV-003", 13, 50, 6800, 52900),
        ("F 1789 SC", "DRV-004", 3, 30, 6800, 53200),
        ("F 1345 SD", "DRV-003", 10, 35, 10000, 66000),
        ("F 1345 SD", "DRV-004", 1, 20, 10000, 66240),
        ("F 3456 KA", "DRV-005", 25, 5, 10000, 27905),
        ("F 3456 KA", "DRV-005", 0, 1.6, 10000, 27970),
    ]
    for plate, driver, days_ago, liters, price, odo in fuel:
        add_fuel_log(conn, {"vehicle_id": vehicles[plate],
                            "driver_id": drivers[driver],
                            "fill_date": d(-days_ago).isoformat(), "liters": liters,
                            "price_per_liter": price, "odometer_km": odo,
                            "station": "SPBU Sukabumi"}, actor=OPS)

    for username, pw, name, role in [
            ("admin", "admin123", "Admin Armada", "admin"),
            ("operasional", "operasional123", "Rina Operasional", "operasional"),
            ("mekanik", "mekanik123", "Ujang Mekanik", "mekanik"),
            ("viewer", "viewer123", "Viewer Manajemen", "viewer")]:
        conn.execute("INSERT INTO users(username,password_hash,full_name,role)"
                     " VALUES(?,?,?,?)", (username, hash_password(pw), name, role))
    conn.commit()
