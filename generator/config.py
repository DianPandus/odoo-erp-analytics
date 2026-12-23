"""Konfigurasi generator data dummy Odoo.

Membaca .env di root project tanpa dependency eksternal, lalu menyediakan
parameter demand model yang bisa di-tuning lewat CLI atau environment.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env"


def load_env(path: Path = ENV_FILE) -> dict:
    """Parse file .env sederhana (KEY=VALUE, '#' sebagai komentar)."""
    data: dict = {}
    if not path.exists():
        return data
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        # buang kutip kalau ada
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        data[key.strip()] = value
    return data


@dataclass
class OdooConfig:
    url: str
    db: str
    username: str
    password: str

    @classmethod
    def from_env(cls) -> "OdooConfig":
        env = load_env()
        # environment asli menang atas .env, biar gampang override di CI
        get = lambda k, d: os.environ.get(k) or env.get(k) or d  # noqa: E731
        return cls(
            url=get("ODOO_URL", "http://localhost:8069").rstrip("/"),
            db=get("ODOO_DB", "odoo"),
            username=get("ODOO_USER", "admin"),
            password=get("ODOO_PASSWORD", "admin"),
        )


# --------------------------------------------------------------------------
# Parameter demand model
# --------------------------------------------------------------------------

# Perkiraan 1 Syawal (Idul Fitri) — dipakai untuk lonjakan permintaan Lebaran.
EID_AL_FITR = {
    2023: date(2023, 4, 22),
    2024: date(2024, 4, 10),
    2025: date(2025, 3, 31),
    2026: date(2026, 3, 20),
    2027: date(2027, 3, 9),
    2028: date(2028, 2, 26),
}

# Hari libur nasional tetap (tanggal, bulan) — toko distribusi praktis tutup.
FIXED_HOLIDAYS = {
    (1, 1),    # Tahun Baru
    (8, 17),   # Hari Kemerdekaan
    (12, 25),  # Natal
}

# Indeks musiman per bulan (1.0 = normal). Snack ramai menjelang Lebaran
# dan akhir tahun, lesu di awal tahun setelah belanja Desember.
MONTH_SEASONALITY = {
    1: 0.82,
    2: 0.88,
    3: 1.00,
    4: 1.05,
    5: 0.95,
    6: 1.08,   # liburan sekolah
    7: 1.02,
    8: 0.98,
    9: 0.94,
    10: 1.00,
    11: 1.12,  # persiapan akhir tahun
    12: 1.25,  # Natal + Tahun Baru
}

# Pola mingguan: distributor B2B paling aktif Senin-Jumat.
WEEKDAY_FACTOR = {
    0: 1.15,  # Senin
    1: 1.10,
    2: 1.05,
    3: 1.05,
    4: 1.00,  # Jumat
    5: 0.55,  # Sabtu
    6: 0.15,  # Minggu
}


@dataclass
class GeneratorConfig:
    """Semua knob yang menentukan bentuk data yang dihasilkan."""

    months: int = 24                  # panjang histori ke belakang
    end_date: date = field(default_factory=date.today)
    base_orders_per_day: float = 7.0  # rata-rata order di bulan pertama
    monthly_growth: float = 0.015      # pertumbuhan majemuk per bulan (1.5%)
    noise_sigma: float = 0.22          # volatilitas harian (lognormal)
    lebaran_peak: float = 2.6          # puncak pengali permintaan jelang Lebaran
    lebaran_window_days: int = 40      # berapa hari sebelum Idul Fitri mulai naik
    min_lines: int = 1                 # minimum baris per order
    max_lines: int = 6                 # maksimum baris per order
    invoice_ratio: float = 0.88        # porsi order terkonfirmasi yang difakturkan
    cancel_ratio: float = 0.04         # porsi order yang dibatalkan
    draft_ratio: float = 0.05          # porsi order yang dibiarkan quotation
    storable_products: bool = False    # True = aktifkan stok (lebih lambat, bikin picking)
    seed: int = 20251223               # seed RNG supaya hasil reproducible
    batch_size: int = 50               # jumlah record per panggilan RPC

    @property
    def start_date(self) -> date:
        """Tanggal awal histori, dihitung mundur dari end_date."""
        year = self.end_date.year
        month = self.end_date.month - self.months
        while month <= 0:
            month += 12
            year -= 1
        day = min(self.end_date.day, 28)
        return date(year, month, day)
