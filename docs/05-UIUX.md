# 05 — UI/UX SIARMADA

Mengikuti skill `enterprise-ui` & `ui-ux-audit`: UI enterprise yang tenang,
padat, dapat diprediksi; data dan tugas adalah pusat layar.

- **Persona**: operasional (dispatch harian), mekanik (antrean servis),
  manajemen (KPI). Satu halaman: KPI → peringatan → surat jalan → armada →
  perawatan & BBM, sesuai urutan keputusan harian.
- **Hierarki**: 12 kartu KPI, pita peringatan dokumen/servis dengan badge
  merah (lewat) / kuning (≤30 hari), tabel dengan status badge konsisten
  (hijau siap/selesai, kuning servis/terjadwal, merah rusak/batal).
- **Aksi kontekstual**: tombol hanya muncul sesuai status & peran
  (Berangkat/Selesai/Batal; Mulai/Selesai servis) — server tetap memvalidasi.
- **Keadaan kosong & error**: pesan kosong per tabel, error server tampil
  apa adanya di area `role="alert"` (mis. alasan SIM ditolak).
- **Aksesibilitas**: label aria pada select form, focus-visible jelas,
  kontras teks utama tinggi, tidak mengandalkan warna saja (badge berteks).
- **Responsif**: grid KPI auto-fit, tabel mengecil di layar sempit.
