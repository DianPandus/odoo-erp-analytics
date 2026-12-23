"""Master data fiktif untuk Nusantara Snack.

Semua nama perusahaan, produk dan kontak di sini sengaja dikarang supaya
tidak menyerupai entitas nyata. Harga dalam Rupiah per karton/pack jual.
"""

from __future__ import annotations

from dataclasses import dataclass

# --------------------------------------------------------------------------
# Kategori produk
# --------------------------------------------------------------------------
CATEGORIES = [
    "Keripik",
    "Kerupuk & Emping",
    "Kacang Olahan",
    "Kue Kering",
    "Jajanan Tradisional",
]


@dataclass(frozen=True)
class ProductSpec:
    name: str
    category: str
    cost: int          # HPP per unit jual (IDR)
    price: int         # harga jual distributor (IDR)
    weight: float      # kg per unit jual
    popularity: float  # bobot relatif seberapa sering muncul di order
    season: str        # profil musiman: steady | lebaran | yearend | school


# Profil musiman per produk: pengali tambahan di bulan tertentu.
SEASON_PROFILES = {
    "steady": {},
    # kue kering meledak jelang Lebaran, nyaris mati di luar musim
    "lebaran": {"lebaran_multiplier": 4.5, "offseason": 0.45},
    # hampers & parsel akhir tahun
    "yearend": {11: 1.45, 12: 1.75},
    # jajanan anak naik saat libur sekolah
    "school": {6: 1.35, 7: 1.25, 12: 1.20},
}

PRODUCTS = [
    # --- Keripik ---------------------------------------------------------
    ProductSpec("Keripik Singkong Original 200g", "Keripik", 8500, 13500, 0.21, 10.0, "steady"),
    ProductSpec("Keripik Singkong Balado 200g", "Keripik", 9000, 14500, 0.21, 9.5, "steady"),
    ProductSpec("Keripik Singkong Pedas Daun Jeruk 200g", "Keripik", 9500, 15500, 0.21, 7.0, "steady"),
    ProductSpec("Keripik Pisang Manis 180g", "Keripik", 9800, 15000, 0.19, 6.5, "school"),
    ProductSpec("Keripik Pisang Coklat 180g", "Keripik", 11500, 18000, 0.19, 5.0, "school"),
    ProductSpec("Keripik Tempe Renyah 150g", "Keripik", 10500, 16500, 0.16, 5.5, "steady"),
    ProductSpec("Keripik Talas Gurih 150g", "Keripik", 11000, 17500, 0.16, 4.0, "steady"),
    ProductSpec("Keripik Kentang Balado 170g", "Keripik", 12500, 19500, 0.18, 4.5, "steady"),
    ProductSpec("Keripik Usus Pedas 100g", "Keripik", 13000, 20000, 0.11, 3.0, "steady"),
    ProductSpec("Keripik Bayam Krispi 120g", "Keripik", 11800, 18500, 0.13, 2.2, "steady"),

    # --- Kerupuk & Emping -------------------------------------------------
    ProductSpec("Kerupuk Udang Premium 250g", "Kerupuk & Emping", 14500, 22500, 0.26, 7.5, "yearend"),
    ProductSpec("Kerupuk Ikan Tenggiri 250g", "Kerupuk & Emping", 15500, 24000, 0.26, 5.0, "yearend"),
    ProductSpec("Emping Melinjo Original 200g", "Kerupuk & Emping", 18000, 27500, 0.21, 4.0, "lebaran"),
    ProductSpec("Emping Melinjo Pedas Manis 200g", "Kerupuk & Emping", 19000, 29000, 0.21, 3.2, "lebaran"),
    ProductSpec("Rempeyek Kacang 180g", "Kerupuk & Emping", 12500, 19000, 0.19, 4.8, "lebaran"),
    ProductSpec("Rempeyek Teri Medan 180g", "Kerupuk & Emping", 16500, 25500, 0.19, 3.0, "lebaran"),
    ProductSpec("Kerupuk Kulit Sapi 150g", "Kerupuk & Emping", 21000, 32000, 0.16, 2.5, "steady"),

    # --- Kacang Olahan ----------------------------------------------------
    ProductSpec("Kacang Atom Gurih 200g", "Kacang Olahan", 9500, 15000, 0.21, 8.0, "steady"),
    ProductSpec("Kacang Telur Renyah 200g", "Kacang Olahan", 10000, 16000, 0.21, 7.0, "lebaran"),
    ProductSpec("Kacang Bawang Spesial 200g", "Kacang Olahan", 10500, 16500, 0.21, 6.8, "lebaran"),
    ProductSpec("Kacang Mete Panggang 150g", "Kacang Olahan", 42000, 62000, 0.16, 2.8, "yearend"),
    ProductSpec("Kacang Disco Pedas 180g", "Kacang Olahan", 11000, 17500, 0.19, 4.2, "steady"),
    ProductSpec("Kacang Koro Asin 200g", "Kacang Olahan", 8800, 14000, 0.21, 3.5, "steady"),

    # --- Kue Kering (musiman berat) ---------------------------------------
    ProductSpec("Nastar Keju Toples 400g", "Kue Kering", 38000, 58000, 0.45, 6.0, "lebaran"),
    ProductSpec("Kastengel Premium Toples 400g", "Kue Kering", 45000, 68000, 0.45, 5.0, "lebaran"),
    ProductSpec("Putri Salju Toples 350g", "Kue Kering", 32000, 49000, 0.40, 4.5, "lebaran"),
    ProductSpec("Lidah Kucing Toples 300g", "Kue Kering", 26000, 40000, 0.34, 3.5, "lebaran"),
    ProductSpec("Semprit Coklat Toples 300g", "Kue Kering", 24000, 37000, 0.34, 3.0, "lebaran"),
    ProductSpec("Kue Sagu Keju Toples 300g", "Kue Kering", 27000, 42000, 0.34, 2.5, "lebaran"),

    # --- Jajanan Tradisional ---------------------------------------------
    ProductSpec("Rengginang Terasi 250g", "Jajanan Tradisional", 13500, 21000, 0.26, 4.5, "lebaran"),
    ProductSpec("Opak Singkong Bakar 200g", "Jajanan Tradisional", 11000, 17000, 0.21, 3.0, "steady"),
    ProductSpec("Dodol Garut Aneka Rasa 300g", "Jajanan Tradisional", 19000, 29500, 0.32, 3.8, "yearend"),
    ProductSpec("Wajik Ketan Gula Aren 250g", "Jajanan Tradisional", 15000, 23000, 0.26, 2.6, "lebaran"),
    ProductSpec("Jenang Kudus Original 250g", "Jajanan Tradisional", 16500, 25500, 0.26, 2.4, "yearend"),
    ProductSpec("Gethuk Pisang Kering 200g", "Jajanan Tradisional", 12000, 18500, 0.21, 2.0, "steady"),
]


# --------------------------------------------------------------------------
# Pelanggan — tiga kanal penjualan dengan karakter order berbeda
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class CustomerSpec:
    name: str
    city: str
    channel: str       # Distributor | Grosir | Ritel Modern
    weight: float      # bobot kemunculan
    qty_min: int       # rentang kuantitas per baris order
    qty_max: int
    discount: float    # diskon rata-rata dari harga list


CHANNEL_PROFILE = {
    "Distributor": dict(qty_min=40, qty_max=240, discount=0.12),
    "Grosir": dict(qty_min=12, qty_max=70, discount=0.06),
    "Ritel Modern": dict(qty_min=20, qty_max=120, discount=0.09),
}

_CUSTOMERS_RAW = [
    # (nama, kota, kanal, bobot)
    ("PT Boga Nusantara Distribusi", "Jakarta", "Distributor", 10.0),
    ("PT Sinar Rasa Makmur", "Surabaya", "Distributor", 9.0),
    ("PT Citra Pangan Sejahtera", "Bandung", "Distributor", 8.0),
    ("PT Andalas Niaga Pangan", "Medan", "Distributor", 6.5),
    ("PT Mitra Boga Timur", "Makassar", "Distributor", 5.5),
    ("PT Khatulistiwa Food Supply", "Balikpapan", "Distributor", 4.5),
    ("CV Berkah Jaya Snack", "Semarang", "Grosir", 7.0),
    ("CV Sumber Rezeki Pangan", "Yogyakarta", "Grosir", 6.5),
    ("CV Tiga Saudara Niaga", "Malang", "Grosir", 5.5),
    ("CV Harum Manis Trading", "Solo", "Grosir", 5.0),
    ("CV Palembang Jaya Snack", "Palembang", "Grosir", 4.5),
    ("CV Bali Dwipa Boga", "Denpasar", "Grosir", 4.0),
    ("CV Riau Sentosa Pangan", "Pekanbaru", "Grosir", 3.5),
    ("CV Minang Saiyo Snack", "Padang", "Grosir", 3.2),
    ("CV Borneo Rasa Mandiri", "Banjarmasin", "Grosir", 2.8),
    ("CV Kawanua Food Niaga", "Manado", "Grosir", 2.4),
    ("Swalayan Sejahtera Group", "Jakarta", "Ritel Modern", 6.0),
    ("Toko Serba Ada Mandiri", "Bekasi", "Ritel Modern", 5.0),
    ("Minimarket Cahaya Keluarga", "Tangerang", "Ritel Modern", 4.5),
    ("Pasar Swalayan Bogor Raya", "Bogor", "Ritel Modern", 4.0),
    ("Grosir Modern Samarinda", "Samarinda", "Ritel Modern", 3.0),
    ("Swalayan Hijau Lestari", "Surabaya", "Ritel Modern", 3.5),
]

CUSTOMERS = [
    CustomerSpec(
        name=name,
        city=city,
        channel=channel,
        weight=weight,
        **CHANNEL_PROFILE[channel],
    )
    for name, city, channel, weight in _CUSTOMERS_RAW
]


# --------------------------------------------------------------------------
# Pemasok bahan baku & kemasan
# --------------------------------------------------------------------------
VENDORS = [
    ("CV Tani Makmur Singkong", "Lampung", "Bahan Baku"),
    ("UD Pisang Nusantara", "Lumajang", "Bahan Baku"),
    ("PT Minyak Kelapa Prima", "Surabaya", "Bahan Baku"),
    ("PT Kemasan Prima Indah", "Tangerang", "Kemasan"),
    ("CV Bumbu Rasa Sejati", "Sidoarjo", "Bahan Baku"),
    ("UD Kacang Tanah Jaya", "Tuban", "Bahan Baku"),
    ("PT Logistik Antar Pulau", "Jakarta", "Jasa"),
]


def products_by_category() -> dict:
    """Kelompokkan spec produk per kategori."""
    grouped: dict = {}
    for spec in PRODUCTS:
        grouped.setdefault(spec.category, []).append(spec)
    return grouped
