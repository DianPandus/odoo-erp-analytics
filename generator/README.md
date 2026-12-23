# Generator Data Dummy — Nusantara Snack

Mengisi database Odoo 18 dengan data penjualan fiktif sebuah produsen snack
Indonesia, dirancang supaya tahap ETL, forecasting, dan dashboard punya pola
yang memang bisa dipelajari (bukan angka acak datar).

Tanpa dependency eksternal — hanya `xmlrpc.client` dari standard library.

## Cara pakai

```bash
# 1. Nyalakan Odoo
docker compose up -d

# 2. Lihat dulu pola permintaan yang akan dihasilkan (tidak menyentuh Odoo)
python -m generator.run --dry-run

# 3. Tes koneksi, modul, dan bagan akun
python -m generator.run --check

# 4. Isi database (master data + 24 bulan transaksi)
python -m generator.run --months 24

# 5. Kalau perlu generate ulang dari bersih
python -m generator.reset --transactions --yes   # hapus transaksi saja
python -m generator.reset --all --yes            # transaksi + master data
```

Koneksi dibaca dari `.env` di root project:

```
ODOO_URL=http://localhost:8069
ODOO_DB=nusantara_snack
ODOO_USER=admin
ODOO_PASSWORD=admin123
```

## Opsi CLI

| Opsi | Default | Keterangan |
|---|---|---|
| `--months N` | 24 | Panjang histori ke belakang |
| `--end-date YYYY-MM-DD` | hari ini | Tanggal akhir histori |
| `--orders-per-day N` | 7.0 | Rata-rata order/hari di bulan pertama |
| `--growth N` | 0.015 | Pertumbuhan majemuk per bulan |
| `--seed N` | 20251223 | Seed RNG — hasil reproducible |
| `--batch-size N` | 50 | Order per panggilan RPC |
| `--storable` | off | Aktifkan stok (bikin picking, jauh lebih lambat) |
| `--no-payments` | off | Lewati pencatatan pembayaran |
| `--master-only` | off | Hanya produk & partner |
| `--dry-run` | off | Proyeksi permintaan, tanpa koneksi |
| `--check` | off | Tes koneksi lalu keluar |
| `--yes` | off | Lewati konfirmasi interaktif |

`python -m generator.reset` menerima `--transactions` (pembayaran, faktur, sales
order, transfer stok) atau `--all` (sekalian produk, partner, kategori), plus
`--yes`. Master data yang masih dipakai record lain akan dinonaktifkan, bukan
dihapus.

## Apa yang dibuat

**Master data** (idempoten — aman dijalankan ulang, dicocokkan lewat SKU/nama):

- 5 kategori produk, 35 SKU dengan HPP, harga jual, dan berat
- 22 pelanggan di 3 kanal: Distributor, Grosir, Ritel Modern — masing-masing
  punya rentang kuantitas dan diskon sendiri
- 7 pemasok bahan baku, kemasan, dan jasa logistik
- Tag partner per kanal, berguna untuk segmentasi di dashboard

**Transaksi** (tidak idempoten — menjalankan ulang menambah order baru):

- `sale.order` + baris, tersebar per hari mengikuti demand model
- ~91% dikonfirmasi, ~5% dibiarkan quotation, ~4% dibatalkan
- ~88% order terkonfirmasi difakturkan dan di-posting dengan tanggal mundur
- ~75% faktur dibayar dengan termin 7–45 hari, sisanya jadi piutang berjalan

## Demand model

Jumlah order harian = `base × tren × musiman bulanan × pola mingguan × efek Lebaran × noise`

- **Tren**: pertumbuhan majemuk 1,5%/bulan
- **Musiman bulanan**: puncak Desember (×1,25) dan November (×1,12), lesu
  Januari (×0,82)
- **Pola mingguan**: Senin tertinggi (×1,15), Minggu nyaris mati (×0,15) —
  khas distribusi B2B
- **Efek Lebaran**: naik sejak H-40, puncak ×2,6 di sekitar H-12, lalu anjlok
  ke ×0,55 selama tiga minggu pasca-Lebaran. Tanggal Idul Fitri 2023–2028
  ada di `config.EID_AL_FITR`
- **Hari libur**: tidak ada order saat Tahun Baru, 17 Agustus, Natal, dan dua
  hari Idul Fitri
- **Noise**: lognormal σ=0,22

Tiap produk juga punya profil musiman sendiri (`catalog.SEASON_PROFILES`):

| Profil | Perilaku | Contoh |
|---|---|---|
| `steady` | datar sepanjang tahun | Keripik Singkong Original |
| `lebaran` | ×4,5 saat musim, ×0,45 di luar musim | Nastar, Kastengel, Rempeyek |
| `yearend` | ×1,45 November, ×1,75 Desember | Kacang Mete, Kerupuk Udang |
| `school` | ×1,35 Juni, ×1,25 Juli | Keripik Pisang |

Karena seed-nya tetap, pola ini bisa dipakai sebagai *ground truth* untuk
menilai akurasi model forecasting nanti.

## Struktur

```
generator/
├── config.py        # .env, kalender Lebaran, indeks musiman, knob generator
├── odoo_client.py   # pembungkus XML-RPC + instalasi modul
├── catalog.py       # master data fiktif: produk, pelanggan, pemasok
├── demand.py        # model permintaan (bisa diuji tanpa Odoo)
├── seed_master.py   # buat kategori, produk, partner (idempoten)
├── seed_sales.py    # buat order, faktur, pembayaran (batch per 50)
├── reset.py         # hapus data hasil generator
├── repair.py        # perbaiki faktur yang tertinggal draft
└── run.py           # CLI
```

## Catatan teknis

- **Modul** `account`, `sale_management`, `stock`, `purchase` dipasang otomatis
  kalau belum ada. Instalasi pertama bisa makan 1–3 menit.
- **Bagan akun** harus sudah terpasang supaya faktur bisa dibuat. Kalau
  `--check` melaporkan bagan akun kosong, pasang paket lokalisasi akuntansi
  dulu lewat Settings → Accounting, baru jalankan generator.
- **Produk non-storable** secara default (`type='consu'`, `is_storable=False`)
  supaya konfirmasi order tidak membuat ribuan `stock.picking`. Pakai
  `--storable` kalau nanti butuh data inventori.
- **Invoicing policy** disetel `order`, sehingga faktur bisa dibuat tanpa perlu
  memvalidasi pengiriman lebih dulu.
- **Mata uang** dideteksi dari perusahaan utama. Harga katalog dalam Rupiah;
  kalau perusahaan memakai mata uang lain, harga diskalakan otomatis.
- **Tanggal mundur**: `date_order` ditulis ulang setelah konfirmasi karena Odoo
  meresetnya ke waktu konfirmasi. `invoice_date` disetel sebelum posting, dan
  order diproses kronologis supaya penomoran faktur tidak melompat mundur.
- **Pajak** tidak diisi manual. Field `tax_id` pada baris order adalah computed
  field, jadi Odoo mengisinya sendiri dari produk + posisi fiskal partner.

## Perilaku Odoo yang sempat menjebak

Tiga hal ini ditemukan saat uji coba dan sudah ditangani di kode — catat kalau
nanti mengubah bagian terkait:

1. **Wizard faktur menggabungkan order per partner.** `create_invoices` memakai
   `_create_invoices(grouped=False)` yang mengelompokkan faktur per partner,
   sehingga jumlah faktur ikut berubah mengikuti `--batch-size`. Method
   `_create_invoices` diawali garis bawah jadi tidak bisa dipanggil lewat
   XML-RPC. Solusinya: batch dipecah dulu jadi kelompok berisi partner unik,
   sehingga relasi tetap 1 SO : 1 faktur apa pun ukuran batch-nya.
2. **`action_cancel` butuh context khusus.** Pada order terkonfirmasi, Odoo 18
   mengembalikan action wizard alih-alih membatalkan. Tanpa
   `context={"disable_cancel_warning": True}` order tidak benar-benar batal dan
   `unlink` berikutnya gagal — tanpa pesan error kalau exception-nya ditelan.
3. **Produk non-storable tetap membuat transfer stok.** `type='consu'` dengan
   `is_storable=False` masih menghasilkan `stock.picking` saat order
   dikonfirmasi (±1 per order). Ini tidak dimatikan karena datanya berguna untuk
   analitik pemenuhan pesanan, tapi inilah penyumbang utama waktu eksekusi.
4. **`create_invoices` bisa melempar error padahal berhasil.** Nilai baliknya
   (`action_view_invoice`) kadang berisi `None`, dan XML-RPC gagal
   men-serialisasinya: `TypeError: cannot marshal None unless allow_none is
   enabled`. Error ini muncul **setelah** transaksi di-commit, jadi fakturnya
   sudah benar-benar dibuat. Memperlakukannya sebagai kegagalan akan
   meninggalkan faktur draft bertanggal hari ini. Kode sekarang mengenali pesan
   ini sebagai peringatan jinak (dihitung di `marshal_warnings`) lalu tetap
   membaca `invoice_ids` seperti biasa. Untuk database yang terlanjur kena,
   pakai `python -m generator.repair --draft-invoices`.
