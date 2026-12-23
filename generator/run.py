"""CLI generator data dummy.

Contoh pemakaian:
    python -m generator.run --dry-run            # lihat pola permintaan saja
    python -m generator.run --check              # tes koneksi + modul
    python -m generator.run --master-only        # hanya produk & partner
    python -m generator.run --months 24          # histori penuh 24 bulan
"""

from __future__ import annotations

import argparse
import sys
import time
from collections import defaultdict
from datetime import date

from .config import GeneratorConfig, OdooConfig
from .demand import DemandModel, is_holiday
from .odoo_client import OdooClient, OdooError
from .seed_master import MasterSeeder
from .seed_sales import SalesSeeder

REQUIRED_MODULES = ["account", "sale_management", "stock", "purchase"]


def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="generator",
        description="Isi database Odoo dengan data penjualan dummy Nusantara Snack.",
    )
    p.add_argument("--months", type=int, default=24,
                   help="panjang histori ke belakang dalam bulan (default 24)")
    p.add_argument("--end-date", type=date.fromisoformat, default=date.today(),
                   help="tanggal akhir histori, format YYYY-MM-DD (default hari ini)")
    p.add_argument("--orders-per-day", type=float, default=7.0,
                   help="rata-rata order per hari di bulan pertama (default 7)")
    p.add_argument("--growth", type=float, default=0.015,
                   help="pertumbuhan majemuk per bulan, 0.015 = 1,5%% (default)")
    p.add_argument("--seed", type=int, default=20251223,
                   help="seed RNG supaya hasil bisa diulang")
    p.add_argument("--batch-size", type=int, default=50,
                   help="jumlah order per panggilan RPC (default 50)")
    p.add_argument("--storable", action="store_true",
                   help="jadikan produk storable (mengaktifkan stok, jauh lebih lambat)")
    p.add_argument("--no-payments", action="store_true",
                   help="jangan catat pembayaran faktur")
    p.add_argument("--master-only", action="store_true",
                   help="hanya buat master data, tanpa transaksi")
    p.add_argument("--dry-run", action="store_true",
                   help="tampilkan proyeksi permintaan tanpa menyentuh Odoo")
    p.add_argument("--check", action="store_true",
                   help="tes koneksi dan status modul lalu keluar")
    p.add_argument("--yes", action="store_true",
                   help="lewati konfirmasi interaktif")
    return p.parse_args(argv)


def build_config(args) -> GeneratorConfig:
    return GeneratorConfig(
        months=args.months,
        end_date=args.end_date,
        base_orders_per_day=args.orders_per_day,
        monthly_growth=args.growth,
        seed=args.seed,
        batch_size=args.batch_size,
        storable_products=args.storable,
    )


# --------------------------------------------------------------------- dry
def dry_run(cfg: GeneratorConfig) -> None:
    """Proyeksi jumlah order per bulan tanpa koneksi ke Odoo."""
    model = DemandModel(cfg)
    per_month: dict = defaultdict(int)
    holidays = 0
    total = 0
    for day in model.daterange():
        if is_holiday(day):
            holidays += 1
        n = model.orders_on(day)
        per_month[f"{day.year}-{day.month:02d}"] += n
        total += n

    avg_lines = (cfg.min_lines + cfg.max_lines) / 2.6
    print(f"Proyeksi permintaan {cfg.start_date} s/d {cfg.end_date}")
    print(f"  seed={cfg.seed}  base={cfg.base_orders_per_day}/hari  "
          f"growth={cfg.monthly_growth:.1%}/bulan  hari libur={holidays}")
    print()
    peak = max(per_month.values()) if per_month else 1
    for key in sorted(per_month):
        n = per_month[key]
        bar = "#" * max(1, round(n / peak * 44))
        print(f"  {key}  {n:5d}  {bar}")
    print()
    print(f"  total order      : {total:,}")
    print(f"  perkiraan baris  : {round(total * avg_lines):,}")
    print(f"  perkiraan faktur : {round(total * (1 - cfg.draft_ratio - cfg.cancel_ratio) * cfg.invoice_ratio):,}")
    print()
    print("  Lonjakan tajam = musim Ramadan/Lebaran, puncak kedua di November-Desember.")


# ------------------------------------------------------------------- utils
def connect(log=print) -> OdooClient:
    conf = OdooConfig.from_env()
    log(f"Menghubungi {conf.url} (database '{conf.db}') sebagai '{conf.username}'")
    client = OdooClient(conf.url, conf.db, conf.username, conf.password)
    client.login()
    info = client.version()
    log(f"  terhubung. Odoo {info.get('server_version', '?')}, uid={client.uid}")
    return client


def check_accounting(client: OdooClient, log=print) -> bool:
    """Pastikan bagan akun sudah terpasang, kalau tidak faktur akan gagal."""
    count = client.search_count("account.account", [])
    if count == 0:
        log("  ! bagan akun kosong — faktur tidak bisa dibuat. "
            "Pasang paket lokalisasi akuntansi dulu di Settings > Accounting.")
        return False
    log(f"  bagan akun: {count} akun terpasang")
    return True


def summarize(client: OdooClient, log=print) -> None:
    log("")
    log("Isi database sekarang:")
    for model, label, domain in [
        ("product.product", "produk", [("default_code", "!=", False)]),
        ("res.partner", "partner (customer)", [("customer_rank", ">", 0)]),
        ("res.partner", "partner (vendor)", [("supplier_rank", ">", 0)]),
        ("sale.order", "sales order", []),
        ("sale.order.line", "baris order", []),
        ("account.move", "faktur pelanggan", [("move_type", "=", "out_invoice")]),
        ("account.payment", "pembayaran", []),
    ]:
        try:
            log(f"  {label:<22}: {client.search_count(model, domain):,}")
        except OdooError as exc:
            log(f"  {label:<22}: (tidak tersedia - {exc})")


# -------------------------------------------------------------------- main
def main(argv=None) -> int:
    args = parse_args(argv)
    cfg = build_config(args)

    if args.dry_run:
        dry_run(cfg)
        return 0

    try:
        client = connect()
    except OdooError as exc:
        print(f"\nGAGAL: {exc}", file=sys.stderr)
        return 2

    print("Modul:")
    try:
        client.ensure_modules(REQUIRED_MODULES, log=print)
    except OdooError as exc:
        print(f"\nGAGAL memasang modul: {exc}", file=sys.stderr)
        return 3
    accounting_ok = check_accounting(client)

    if args.check:
        summarize(client)
        return 0

    if not args.yes and sys.stdin.isatty():
        target = "master data saja" if args.master_only else f"{cfg.months} bulan transaksi"
        answer = input(f"\nTulis {target} ke database '{client.db}'? [y/N] ").strip().lower()
        if answer not in ("y", "ya", "yes"):
            print("Dibatalkan.")
            return 1

    started = time.time()
    try:
        master = MasterSeeder(client, cfg).run()
        if not args.master_only:
            seeder = SalesSeeder(
                client, cfg, master,
                with_payments=not args.no_payments and accounting_ok,
            )
            stats = seeder.run()
            print("")
            print("Ringkasan transaksi:")
            for key in ("orders", "confirmed", "draft", "cancelled", "invoices",
                        "payments", "marshal_warnings", "invoice_errors",
                        "post_errors", "payment_errors"):
                if stats.get(key):
                    print(f"  {key:<16}: {stats[key]:,}")
    except OdooError as exc:
        print(f"\nGAGAL: {exc}", file=sys.stderr)
        return 4
    except KeyboardInterrupt:
        print("\nDihentikan pengguna. Data yang sudah masuk tetap tersimpan.")
        return 130

    summarize(client)
    print(f"\nSelesai dalam {time.time() - started:,.0f} detik.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
