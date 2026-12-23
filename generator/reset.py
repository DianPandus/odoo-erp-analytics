"""Hapus data hasil generator supaya bisa di-generate ulang dari bersih.

Transaksi tidak idempoten, jadi utilitas ini perlu kalau mau mengulang
seeding tanpa membuat ulang database Odoo dari nol.

    python -m generator.reset --transactions --yes
    python -m generator.reset --all --yes        # transaksi + master data
"""

from __future__ import annotations

import argparse
import sys

from .odoo_client import OdooClient, OdooError
from .run import connect

CHUNK = 200


def chunked(items: list, size: int = CHUNK):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def drop_payments(client: OdooClient, log=print) -> int:
    ids = client.search("account.payment", [])
    if not ids:
        return 0
    log(f"  menghapus {len(ids):,} pembayaran")
    removed = 0
    for batch in chunked(ids):
        try:
            client.execute("account.payment", "action_draft", batch)
        except OdooError:
            pass  # sebagian mungkin sudah draft
        client.execute("account.payment", "unlink", batch)
        removed += len(batch)
    return removed


def drop_invoices(client: OdooClient, log=print) -> int:
    ids = client.search(
        "account.move", [("move_type", "in", ["out_invoice", "out_refund"])]
    )
    if not ids:
        return 0
    log(f"  menghapus {len(ids):,} faktur")
    removed = 0
    for batch in chunked(ids):
        try:
            client.execute("account.move", "button_draft", batch)
        except OdooError as exc:
            log(f"  ! gagal set draft: {exc}")
        client.execute("account.move", "unlink", batch)
        removed += len(batch)
    return removed


def drop_sale_orders(client: OdooClient, log=print) -> int:
    ids = client.search("sale.order", [])
    if not ids:
        return 0
    log(f"  menghapus {len(ids):,} sales order")
    removed = 0
    for batch in chunked(ids):
        try:
            # tanpa context ini Odoo 18 memunculkan wizard konfirmasi
            # dan order terkonfirmasi tidak benar-benar dibatalkan
            client.execute("sale.order", "action_cancel", batch,
                           context={"disable_cancel_warning": True})
        except OdooError as exc:
            log(f"  ! gagal membatalkan order: {exc}")
        client.execute("sale.order", "unlink", batch)
        removed += len(batch)
    return removed


def drop_pickings(client: OdooClient, log=print) -> int:
    ids = client.search("stock.picking", [])
    if not ids:
        return 0
    log(f"  menghapus {len(ids):,} transfer stok")
    for batch in chunked(ids):
        try:
            client.execute("stock.picking", "action_cancel", batch)
        except OdooError:
            pass
        try:
            client.execute("stock.picking", "unlink", batch)
        except OdooError as exc:
            log(f"  ! sebagian transfer tidak bisa dihapus: {exc}")
    return len(ids)


def drop_master(client: OdooClient, log=print) -> None:
    from .catalog import CATEGORIES, CUSTOMERS, VENDORS

    names = [c.name for c in CUSTOMERS] + [n for n, _, _ in VENDORS]
    partner_ids = client.search("res.partner", [("name", "in", names)])
    if partner_ids:
        log(f"  menghapus {len(partner_ids):,} partner")
        for batch in chunked(partner_ids):
            try:
                client.execute("res.partner", "unlink", batch)
            except OdooError as exc:
                log(f"  ! partner dipakai record lain, dinonaktifkan saja: {exc}")
                client.write("res.partner", batch, {"active": False})

    tmpl_ids = client.search(
        "product.template", [("default_code", "!=", False)]
    )
    if tmpl_ids:
        log(f"  menghapus {len(tmpl_ids):,} produk")
        for batch in chunked(tmpl_ids):
            try:
                client.execute("product.template", "unlink", batch)
            except OdooError as exc:
                log(f"  ! produk dipakai record lain, dinonaktifkan saja: {exc}")
                client.write("product.template", batch, {"active": False})

    categ_ids = client.search("product.category", [("name", "in", CATEGORIES)])
    if categ_ids:
        log(f"  menghapus {len(categ_ids):,} kategori")
        try:
            client.execute("product.category", "unlink", categ_ids)
        except OdooError as exc:
            log(f"  ! kategori tidak bisa dihapus: {exc}")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="generator.reset",
        description="Hapus data hasil generator dari database Odoo.",
    )
    p.add_argument("--transactions", action="store_true",
                   help="hapus pembayaran, faktur, sales order, transfer stok")
    p.add_argument("--all", action="store_true",
                   help="transaksi + master data (produk, partner, kategori)")
    p.add_argument("--yes", action="store_true", help="lewati konfirmasi")
    args = p.parse_args(argv)

    if not (args.transactions or args.all):
        p.error("pilih --transactions atau --all")

    try:
        client = connect()
    except OdooError as exc:
        print(f"\nGAGAL: {exc}", file=sys.stderr)
        return 2

    scope = "transaksi + master data" if args.all else "transaksi"
    counts = {
        "pembayaran": client.search_count("account.payment", []),
        "faktur": client.search_count(
            "account.move", [("move_type", "in", ["out_invoice", "out_refund"])]),
        "sales order": client.search_count("sale.order", []),
    }
    print(f"\nAkan menghapus {scope} dari database '{client.db}':")
    for label, n in counts.items():
        print(f"  {label:<14}: {n:,}")

    if not args.yes:
        answer = input("\nLanjutkan? Data ini tidak bisa dikembalikan. [y/N] ").strip().lower()
        if answer not in ("y", "ya", "yes"):
            print("Dibatalkan.")
            return 1

    print("\nMenghapus:")
    try:
        drop_payments(client)
        drop_invoices(client)
        drop_sale_orders(client)
        drop_pickings(client)
        if args.all:
            drop_master(client)
    except OdooError as exc:
        print(f"\nGAGAL: {exc}", file=sys.stderr)
        return 3

    print("\nSisa:")
    for model, label, domain in [
        ("account.payment", "pembayaran", []),
        ("account.move", "faktur", [("move_type", "in", ["out_invoice", "out_refund"])]),
        ("sale.order", "sales order", []),
        ("product.product", "produk", [("default_code", "!=", False)]),
    ]:
        print(f"  {label:<14}: {client.search_count(model, domain):,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
