-- SIARMADA schema (SQLite, 3NF). Pola query dulu: lihat docs/03-ARSITEKTUR-DATABASE.md
CREATE TABLE IF NOT EXISTS vehicle_categories(
  id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '', is_active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS drivers(
  id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, full_name TEXT NOT NULL,
  license_no TEXT NOT NULL DEFAULT '',
  license_class TEXT NOT NULL CHECK(license_class IN ('A','B1','B2','C')),
  license_expiry TEXT NOT NULL, phone TEXT NOT NULL DEFAULT '',
  is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0,1)));
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
  full_name TEXT NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('admin','operasional','mekanik','viewer')),
  driver_id INTEGER REFERENCES drivers(id),
  is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0,1)));
CREATE TABLE IF NOT EXISTS vehicles(
  id INTEGER PRIMARY KEY, plate TEXT NOT NULL UNIQUE, brand TEXT NOT NULL,
  model TEXT NOT NULL DEFAULT '',
  year INTEGER CHECK(year BETWEEN 1980 AND 2100),
  category_id INTEGER NOT NULL REFERENCES vehicle_categories(id),
  fuel_type TEXT NOT NULL DEFAULT 'SOLAR'
    CHECK(fuel_type IN ('SOLAR','PERTALITE','PERTAMAX','LISTRIK')),
  capacity TEXT NOT NULL DEFAULT '',
  odometer_km INTEGER NOT NULL DEFAULT 0 CHECK(odometer_km>=0),
  status TEXT NOT NULL DEFAULT 'SIAP'
    CHECK(status IN ('SIAP','JALAN','SERVIS','RUSAK','NONAKTIF')),
  stnk_expiry TEXT, kir_expiry TEXT, insurance_expiry TEXT,
  notes TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS trips(
  id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
  vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
  driver_id INTEGER NOT NULL REFERENCES drivers(id),
  origin TEXT NOT NULL, destination TEXT NOT NULL, purpose TEXT NOT NULL DEFAULT '',
  depart_date TEXT NOT NULL, return_date TEXT,
  odo_start INTEGER CHECK(odo_start IS NULL OR odo_start>=0),
  odo_end INTEGER CHECK(odo_end IS NULL OR odo_end>=0),
  distance_km INTEGER CHECK(distance_km IS NULL OR distance_km>=0),
  fuel_cost INTEGER NOT NULL DEFAULT 0 CHECK(fuel_cost>=0),
  toll_cost INTEGER NOT NULL DEFAULT 0 CHECK(toll_cost>=0),
  other_cost INTEGER NOT NULL DEFAULT 0 CHECK(other_cost>=0),
  status TEXT NOT NULL DEFAULT 'DIJADWALKAN'
    CHECK(status IN ('DIJADWALKAN','BERANGKAT','SELESAI','BATAL')),
  created_by INTEGER REFERENCES users(id));
CREATE TABLE IF NOT EXISTS maintenance(
  id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
  vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
  maint_type TEXT NOT NULL
    CHECK(maint_type IN ('SERVIS_BERKALA','GANTI_OLI','PERBAIKAN','BAN','REM','AKI','LAINNYA')),
  title TEXT NOT NULL, workshop TEXT NOT NULL DEFAULT '',
  scheduled_date TEXT NOT NULL, started_date TEXT, completed_date TEXT,
  odo_at_service INTEGER CHECK(odo_at_service IS NULL OR odo_at_service>=0),
  cost INTEGER NOT NULL DEFAULT 0 CHECK(cost>=0),
  next_service_odo INTEGER CHECK(next_service_odo IS NULL OR next_service_odo>=0),
  next_service_date TEXT,
  status TEXT NOT NULL DEFAULT 'TERJADWAL'
    CHECK(status IN ('TERJADWAL','PROSES','SELESAI','BATAL')),
  notes TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS fuel_logs(
  id INTEGER PRIMARY KEY,
  vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
  driver_id INTEGER REFERENCES drivers(id),
  fill_date TEXT NOT NULL,
  liters REAL NOT NULL CHECK(liters>0),
  price_per_liter INTEGER NOT NULL CHECK(price_per_liter>0),
  total_cost INTEGER NOT NULL CHECK(total_cost>=0),
  odometer_km INTEGER NOT NULL CHECK(odometer_km>=0),
  station TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id), action TEXT NOT NULL,
  entity TEXT NOT NULL, entity_id INTEGER, detail TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')));
-- Index hanya untuk kolom WHERE/JOIN/ORDER BY nyata
CREATE INDEX IF NOT EXISTS idx_vehicles_category_status ON vehicles(category_id,status);
CREATE INDEX IF NOT EXISTS idx_vehicles_status ON vehicles(status);
CREATE INDEX IF NOT EXISTS idx_trips_vehicle_status ON trips(vehicle_id,status);
CREATE INDEX IF NOT EXISTS idx_trips_driver_status ON trips(driver_id,status);
CREATE INDEX IF NOT EXISTS idx_trips_status_depart ON trips(status,depart_date);
CREATE INDEX IF NOT EXISTS idx_trips_depart ON trips(depart_date);
CREATE INDEX IF NOT EXISTS idx_maint_vehicle_status ON maintenance(vehicle_id,status);
CREATE INDEX IF NOT EXISTS idx_maint_status_sched ON maintenance(status,scheduled_date);
CREATE INDEX IF NOT EXISTS idx_maint_completed ON maintenance(completed_date);
CREATE INDEX IF NOT EXISTS idx_fuel_vehicle_date ON fuel_logs(vehicle_id,fill_date);
CREATE INDEX IF NOT EXISTS idx_fuel_date ON fuel_logs(fill_date);
CREATE INDEX IF NOT EXISTS idx_drivers_active_expiry ON drivers(is_active,license_expiry);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_log(created_at);
