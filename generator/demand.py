"""Model permintaan: tren + musiman + efek Lebaran + noise.

Dipisah dari kode penulisan Odoo supaya pola datanya bisa diuji sendiri
dan dipakai sebagai "ground truth" saat mengevaluasi model forecasting.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from datetime import date, timedelta

from .config import (
    EID_AL_FITR,
    FIXED_HOLIDAYS,
    MONTH_SEASONALITY,
    WEEKDAY_FACTOR,
    GeneratorConfig,
)
from .catalog import SEASON_PROFILES


def months_between(start: date, end: date) -> float:
    """Selisih bulan (pecahan) antara dua tanggal."""
    return (end.year - start.year) * 12 + (end.month - start.month) + (end.day - start.day) / 30.0


def eid_for_year(year: int) -> date | None:
    return EID_AL_FITR.get(year)


def lebaran_factor(day: date, peak: float, window: int) -> float:
    """Pengali permintaan akibat musim Ramadan-Lebaran.

    Naik perlahan sejak `window` hari sebelum Idul Fitri, memuncak sekitar
    satu minggu sebelum hari H, lalu anjlok begitu Lebaran lewat.
    """
    for year in (day.year, day.year - 1):
        eid = eid_for_year(year)
        if not eid:
            continue
        delta = (eid - day).days
        # pasca-Lebaran: pasar jenuh selama ~3 minggu
        if -21 <= delta < 0:
            return 0.55 + 0.45 * (abs(delta) / 21.0)
        if 0 <= delta <= window:
            # Puncak order pabrik ke distributor jatuh sekitar H-11, lebih awal
            # dari puncak konsumsi rumah tangga karena toko menimbun stok dulu,
            # lalu tetap tinggi sampai beberapa hari menjelang hari H.
            position = (window - delta) / float(window)       # 0 -> 1 mendekati hari H
            curve = math.sin(position * math.pi * 0.7) ** 1.4
            return 1.0 + (peak - 1.0) * curve
    return 1.0


def is_holiday(day: date) -> bool:
    """Hari tanpa aktivitas order: libur nasional tetap + 2 hari Idul Fitri."""
    if (day.month, day.day) in FIXED_HOLIDAYS:
        return True
    eid = eid_for_year(day.year)
    if eid and 0 <= (day - eid).days <= 1:
        return True
    return False


def product_season_factor(season: str, day: date, leb: float) -> float:
    """Pengali musiman spesifik produk di atas musiman global."""
    profile = SEASON_PROFILES.get(season, {})
    if not profile:
        return 1.0
    if season == "lebaran":
        # ikut kurva Lebaran, tapi jauh lebih ekstrem; di luar musim jadi lesu
        intensity = profile.get("lebaran_multiplier", 3.0)
        offseason = profile.get("offseason", 0.5)
        if leb > 1.05:
            return 1.0 + (intensity - 1.0) * ((leb - 1.0) / 1.6)
        return offseason
    return float(profile.get(day.month, 1.0))


@dataclass
class DemandModel:
    cfg: GeneratorConfig

    def __post_init__(self) -> None:
        self.rng = random.Random(self.cfg.seed)

    # ------------------------------------------------------------ harian
    def orders_on(self, day: date) -> int:
        """Berapa sales order yang dibuat pada tanggal tertentu."""
        if is_holiday(day):
            return 0
        cfg = self.cfg
        trend = (1.0 + cfg.monthly_growth) ** months_between(cfg.start_date, day)
        seasonal = MONTH_SEASONALITY.get(day.month, 1.0)
        weekday = WEEKDAY_FACTOR.get(day.weekday(), 1.0)
        leb = lebaran_factor(day, cfg.lebaran_peak, cfg.lebaran_window_days)
        noise = self.rng.lognormvariate(0.0, cfg.noise_sigma)

        expected = cfg.base_orders_per_day * trend * seasonal * weekday * leb * noise
        # pembulatan stokastik supaya rata-rata jangka panjang tetap akurat
        floor = math.floor(expected)
        return int(floor + (1 if self.rng.random() < (expected - floor) else 0))

    def lebaran_factor_on(self, day: date) -> float:
        return lebaran_factor(day, self.cfg.lebaran_peak, self.cfg.lebaran_window_days)

    # ----------------------------------------------------------- pilihan
    def weighted_choice(self, items: list, weights: list):
        return self.rng.choices(items, weights=weights, k=1)[0]

    def pick_products(self, specs: list, day: date, count: int) -> list:
        """Pilih `count` produk unik dengan bobot popularitas x musiman."""
        leb = self.lebaran_factor_on(day)
        weights = [
            max(spec.popularity * product_season_factor(spec.season, day, leb), 0.01)
            for spec in specs
        ]
        chosen: list = []
        pool = list(specs)
        pool_weights = list(weights)
        for _ in range(min(count, len(pool))):
            pick = self.rng.choices(range(len(pool)), weights=pool_weights, k=1)[0]
            chosen.append(pool.pop(pick))
            pool_weights.pop(pick)
        return chosen

    def line_count(self) -> int:
        cfg = self.cfg
        # distribusi miring ke kiri: kebanyakan order 2-3 baris
        span = cfg.max_lines - cfg.min_lines
        if span <= 0:
            return cfg.min_lines
        draw = min(self.rng.expovariate(0.75), span)
        return cfg.min_lines + int(round(draw))

    def quantity(self, customer, spec, day: date) -> int:
        """Kuantitas satu baris order, dipengaruhi kanal dan musim produk."""
        leb = self.lebaran_factor_on(day)
        season = product_season_factor(spec.season, day, leb)
        base = self.rng.triangular(customer.qty_min, customer.qty_max,
                                   customer.qty_min + (customer.qty_max - customer.qty_min) * 0.35)
        # produk mahal dipesan lebih sedikit
        price_damp = 1.0 if spec.price < 25000 else 0.55
        qty = base * min(season, 3.0) * price_damp
        return max(1, int(round(qty)))

    def unit_price(self, customer, spec) -> float:
        """Harga jual setelah diskon kanal + variasi negosiasi kecil."""
        jitter = self.rng.uniform(-0.025, 0.025)
        factor = 1.0 - customer.discount + jitter
        return round(spec.price * factor, 2)

    def order_status(self) -> str:
        """Tentukan nasib order: draft / cancel / sale (+faktur)."""
        roll = self.rng.random()
        cfg = self.cfg
        if roll < cfg.draft_ratio:
            return "draft"
        if roll < cfg.draft_ratio + cfg.cancel_ratio:
            return "cancel"
        return "sale"

    def should_invoice(self) -> bool:
        return self.rng.random() < self.cfg.invoice_ratio

    def order_datetime(self, day: date) -> str:
        """Timestamp order dalam format Odoo (UTC naive)."""
        hour = int(min(max(self.rng.gauss(10.5, 2.6), 7), 19))
        minute = self.rng.randrange(0, 60)
        return f"{day.isoformat()} {hour:02d}:{minute:02d}:00"

    def daterange(self):
        """Iterasi seluruh tanggal histori."""
        day = self.cfg.start_date
        while day <= self.cfg.end_date:
            yield day
            day += timedelta(days=1)
