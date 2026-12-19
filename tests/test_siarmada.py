import sys, unittest
from datetime import date, timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app

TODAY = date(2026, 12, 19)
OPS = {"id": None, "role": "operasional"}
MEK = {"id": None, "role": "mekanik"}
VIEWER = {"id": None, "role": "viewer"}

class SiarmadaTest(unittest.TestCase):
    def setUp(self):
        self.conn = app.init_db(":memory:")
        self.truk = app.create_category(self.conn, {"code": "TRUK", "name": "Truk"})
        self.pickup = app.create_category(self.conn, {"code": "PICKUP", "name": "Pickup"})
        self.motor = app.create_category(self.conn, {"code": "MOTOR", "name": "Motor"})
        self.v_truk = app.create_vehicle(self.conn, {
            "plate": "F 8123 TA", "brand": "Hino", "model": "Dutro",
            "category_id": self.truk, "odometer_km": 100000,
            "stnk_expiry": "2027-06-01", "kir_expiry": "2027-03-01"})
        self.v_pickup = app.create_vehicle(self.conn, {
            "plate": "F 1234 SA", "brand": "Toyota", "model": "Hilux",
            "category_id": self.pickup, "odometer_km": 50000})
        self.d_b1 = app.create_driver(self.conn, {
            "code": "DRV-001", "full_name": "Budi", "license_class": "B1",
            "license_expiry": "2027-12-01"})
        self.d_a = app.create_driver(self.conn, {
            "code": "DRV-002", "full_name": "Dedi", "license_class": "A",
            "license_expiry": "2027-12-01"})
        self.d_expired = app.create_driver(self.conn, {
            "code": "DRV-003", "full_name": "Jajang", "license_class": "B1",
            "license_expiry": "2026-12-01"})

    def tearDown(self):
        self.conn.close()

    def trip(self, vehicle=None, driver=None, when=TODAY, dest="Bogor"):
        return app.create_trip(self.conn, {
            "vehicle_id": vehicle or self.v_pickup,
            "driver_id": driver or self.d_a,
            "origin": "Gudang Sukabumi", "destination": dest,
            "depart_date": when.isoformat()}, actor=OPS)

    def status(self, vehicle_id):
        return self.conn.execute("SELECT status,odometer_km FROM vehicles WHERE id=?",
                                 (vehicle_id,)).fetchone()

    def test_plate_unique_and_normalized(self):
        with self.assertRaises(ValueError):
            app.create_vehicle(self.conn, {"plate": " f  8123 ta ", "brand": "X",
                                           "category_id": self.truk})

    def test_truck_requires_b_license(self):
        with self.assertRaises(ValueError):
            self.trip(vehicle=self.v_truk, driver=self.d_a)
        t = self.trip(vehicle=self.v_truk, driver=self.d_b1)
        self.assertTrue(t["code"].startswith("SJ-"))

    def test_expired_license_rejected(self):
        with self.assertRaises(ValueError):
            self.trip(vehicle=self.v_truk, driver=self.d_expired)

    def test_vehicle_and_driver_clash_same_day(self):
        self.trip()
        with self.assertRaises(ValueError):   # kendaraan sama, hari sama
            self.trip(driver=self.d_b1)
        with self.assertRaises(ValueError):   # sopir sama, kendaraan lain
            self.trip(vehicle=self.v_truk, driver=self.d_a)
        # hari berikutnya boleh
        self.trip(when=TODAY + timedelta(days=1))

    def test_depart_complete_flow_updates_odometer(self):
        t = self.trip()
        dep = app.depart_trip(self.conn, t["id"], actor=OPS, now=TODAY)
        self.assertEqual(dep["odo_start"], 50000)
        self.assertEqual(self.status(self.v_pickup)["status"], "JALAN")
        done = app.complete_trip(self.conn, t["id"], 50210, actor=OPS, now=TODAY,
                                 toll_cost=76000)
        self.assertEqual(done["distance_km"], 210)
        row = self.status(self.v_pickup)
        self.assertEqual((row["status"], row["odometer_km"]), ("SIAP", 50210))

    def test_complete_odo_backward_rejected(self):
        t = self.trip()
        app.depart_trip(self.conn, t["id"], actor=OPS, now=TODAY)
        with self.assertRaises(ValueError):
            app.complete_trip(self.conn, t["id"], 49999, actor=OPS, now=TODAY)

    def test_depart_requires_siap_and_scheduled(self):
        t = self.trip()
        app.depart_trip(self.conn, t["id"], actor=OPS, now=TODAY)
        with self.assertRaises(ValueError):   # sudah berangkat
            app.depart_trip(self.conn, t["id"], actor=OPS, now=TODAY)
        t2 = self.trip(when=TODAY + timedelta(days=1))
        with self.assertRaises(ValueError):   # kendaraan masih JALAN
            app.depart_trip(self.conn, t2["id"], actor=OPS, now=TODAY)

    def test_cancel_departed_frees_vehicle(self):
        t = self.trip()
        app.depart_trip(self.conn, t["id"], actor=OPS, now=TODAY)
        app.cancel_trip(self.conn, t["id"], actor=OPS)
        self.assertEqual(self.status(self.v_pickup)["status"], "SIAP")
        with self.assertRaises(ValueError):
            app.cancel_trip(self.conn, t["id"], actor=OPS)

    def test_trip_blocked_when_vehicle_in_workshop_or_broken(self):
        app.mark_vehicle_status(self.conn, self.v_pickup, "RUSAK", actor=MEK)
        with self.assertRaises(ValueError):
            self.trip()
        app.mark_vehicle_status(self.conn, self.v_pickup, "SIAP", actor=MEK)
        self.trip()  # boleh lagi

    def test_maintenance_flow_and_next_service(self):
        m = app.schedule_maintenance(self.conn, {
            "vehicle_id": self.v_pickup, "maint_type": "SERVIS_BERKALA",
            "title": "Servis 50.000 km", "scheduled_date": TODAY.isoformat()},
            actor=MEK)
        app.start_maintenance(self.conn, m["id"], actor=MEK, now=TODAY)
        self.assertEqual(self.status(self.v_pickup)["status"], "SERVIS")
        with self.assertRaises(ValueError):   # tidak bisa dijadwalkan jalan
            self.trip()
        done = app.complete_maintenance(self.conn, m["id"], cost=850000,
                                        actor=MEK, now=TODAY)
        self.assertEqual(done["next_service_odo"], 50000 + app.SERVICE_INTERVAL_KM)
        self.assertEqual(done["next_service_date"],
                         (TODAY + timedelta(days=app.SERVICE_INTERVAL_DAYS)).isoformat())
        self.assertEqual(self.status(self.v_pickup)["status"], "SIAP")

    def test_maintenance_cannot_start_while_on_trip(self):
        t = self.trip()
        app.depart_trip(self.conn, t["id"], actor=OPS, now=TODAY)
        m = app.schedule_maintenance(self.conn, {
            "vehicle_id": self.v_pickup, "title": "Ganti oli",
            "scheduled_date": TODAY.isoformat()}, actor=MEK)
        with self.assertRaises(ValueError):
            app.start_maintenance(self.conn, m["id"], actor=MEK, now=TODAY)

    def test_service_due_by_odometer_and_date(self):
        m = app.schedule_maintenance(self.conn, {
            "vehicle_id": self.v_pickup, "title": "Servis berkala",
            "scheduled_date": (TODAY - timedelta(days=200)).isoformat()}, actor=MEK)
        app.start_maintenance(self.conn, m["id"], actor=MEK,
                              now=TODAY - timedelta(days=200))
        app.complete_maintenance(self.conn, m["id"], cost=1, actor=MEK,
                                 now=TODAY - timedelta(days=200))
        due = app.service_due(self.conn, TODAY)
        self.assertEqual([x["plate"] for x in due], ["F 1234 SA"])
        self.assertTrue(due[0]["lewat"])  # tanggal servis berikutnya sudah lewat

    def test_fuel_log_total_and_odometer_guard(self):
        r = app.add_fuel_log(self.conn, {
            "vehicle_id": self.v_pickup, "liters": 40, "price_per_liter": 6800,
            "odometer_km": 50100, "fill_date": TODAY.isoformat()}, actor=OPS)
        self.assertEqual(r["total_cost"], 272000)
        self.assertEqual(self.status(self.v_pickup)["odometer_km"], 50100)
        with self.assertRaises(ValueError):   # odometer mundur
            app.add_fuel_log(self.conn, {
                "vehicle_id": self.v_pickup, "liters": 10, "price_per_liter": 6800,
                "odometer_km": 50050, "fill_date": TODAY.isoformat()}, actor=OPS)
        with self.assertRaises(ValueError):   # liter nol
            app.add_fuel_log(self.conn, {
                "vehicle_id": self.v_pickup, "liters": 0, "price_per_liter": 6800,
                "odometer_km": 50200, "fill_date": TODAY.isoformat()}, actor=OPS)

    def test_fuel_efficiency_full_to_full(self):
        self.assertIsNone(app.fuel_efficiency(self.conn, self.v_pickup))
        for odo, liters in [(50000, 50), (50500, 50), (51000, 50)]:
            app.add_fuel_log(self.conn, {
                "vehicle_id": self.v_pickup, "liters": liters,
                "price_per_liter": 6800, "odometer_km": odo,
                "fill_date": TODAY.isoformat()}, actor=OPS)
        self.assertEqual(app.fuel_efficiency(self.conn, self.v_pickup), 10.0)

    def test_rbac_in_business_layer(self):
        with self.assertRaises(ValueError):   # mekanik tidak buat surat jalan
            app.create_trip(self.conn, {
                "vehicle_id": self.v_pickup, "driver_id": self.d_a,
                "origin": "A", "destination": "B",
                "depart_date": TODAY.isoformat()}, actor=MEK)
        with self.assertRaises(ValueError):   # viewer tidak catat BBM
            app.add_fuel_log(self.conn, {
                "vehicle_id": self.v_pickup, "liters": 10, "price_per_liter": 6800,
                "odometer_km": 50100}, actor=VIEWER)
        m = app.schedule_maintenance(self.conn, {
            "vehicle_id": self.v_pickup, "title": "Ganti oli",
            "scheduled_date": TODAY.isoformat()}, actor=MEK)
        with self.assertRaises(ValueError):   # operasional tidak kerjakan servis
            app.start_maintenance(self.conn, m["id"], actor=OPS, now=TODAY)

    def test_document_warnings(self):
        app.create_vehicle(self.conn, {
            "plate": "F 9999 ZZ", "brand": "Suzuki", "category_id": self.pickup,
            "stnk_expiry": (TODAY + timedelta(days=10)).isoformat(),
            "kir_expiry": (TODAY - timedelta(days=2)).isoformat()})
        warns = app.document_warnings(self.conn, TODAY)
        kinds = {(w["jenis"], w["subjek"]) for w in warns}
        self.assertIn(("STNK", "F 9999 ZZ"), kinds)
        self.assertIn(("KIR", "F 9999 ZZ"), kinds)
        self.assertIn(("SIM B1", "Jajang"), kinds)       # SIM kedaluwarsa
        kir = [w for w in warns if w["jenis"] == "KIR"][0]
        self.assertTrue(kir["lewat"])

    def test_dashboard_kpis(self):
        t = self.trip()
        app.depart_trip(self.conn, t["id"], actor=OPS, now=TODAY)
        app.complete_trip(self.conn, t["id"], 50200, actor=OPS, now=TODAY)
        app.add_fuel_log(self.conn, {
            "vehicle_id": self.v_pickup, "liters": 20, "price_per_liter": 10000,
            "odometer_km": 50200, "fill_date": TODAY.isoformat()}, actor=OPS)
        d = app.dashboard(self.conn, now=TODAY)
        self.assertEqual(d["total_armada"], 2)
        self.assertEqual(d["siap_jalan"], 2)
        self.assertEqual(d["kesiapan_persen"], 100.0)
        self.assertEqual(d["perjalanan_30_hari"], 1)
        self.assertEqual(d["km_30_hari"], 200)
        self.assertEqual(d["biaya_bbm_30_hari"], 200000)
        self.assertEqual(d["biaya_per_km_30_hari"], 1000)
        self.assertEqual(d["sopir_aktif"], 3)

    def test_password_hash_roundtrip(self):
        stored = app.hash_password("rahasia123")
        self.assertTrue(app.verify_password("rahasia123", stored))
        self.assertFalse(app.verify_password("salah", stored))

if __name__ == "__main__":
    unittest.main()
