"""Perbaiki faktur yang tertinggal dalam status draft.

Odoo mengembalikan action dict berisi None dari `action_view_invoice`, yang
tidak bisa diserialisasi XML-RPC. Error itu muncul setelah transaksi
di-commit, jadi fakturnya sudah jadi tapi generator versi lama menganggapnya
gagal dan tidak sempat memundurkan tanggal lalu mem-posting-nya.

    python -m generator.repair --draft-invoices --yes
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict

from .odoo_client import OdooClient, OdooError
from .run import connect


def fix_draft_invoices(client: OdooClient, log=print, dry_run: bool = False) -> dict:
    stats: dict = defaultdict(int)
    move_ids = client.search(
        "account.move", [("move_type", "=", "out_invoice"), ("state", "=", "draft")]
    )
    if not move_ids:
        log("  tidak ada faktur draft — tidak ada yang perlu diperbaiki")
        return dict(stats)

    log(f"  ditemukan {len(move_ids):,} faktur draft")

    # petakan faktur -> tanggal sales order asalnya
    orders = client.search_read(
        "sale.order", [("invoice_ids", "in", move_ids)], ["date_order", "invoice_ids"]
    )
    date_by_move: dict = {}
    for order in orders:
        order_date = order["date_order"][:10]
        for move_id in order["invoice_ids"]:
            if move_id not in move_ids:
                continue
            existing = date_by_move.get(move_id)
            if existing is None or order_date < existing:
                date_by_move[move_id] = order_date

    orphan = [m for m in move_ids if m not in date_by_move]
    if orphan:
        log(f"  ! {len(orphan)} faktur tanpa sales order asal, dilewati: {orphan[:5]}")
        stats["tanpa_sumber"] = len(orphan)

    if not date_by_move:
        return dict(stats)

    by_date: dict = defaultdict(list)
    for move_id, invoice_date in date_by_move.items():
        by_date[invoice_date].append(move_id)

    log(f"  akan memundurkan tanggal dan posting {len(date_by_move):,} faktur "
        f"pada {len(by_date)} tanggal berbeda")
    if dry_run:
        for invoice_date in sorted(by_date)[:10]:
            log(f"    {invoice_date}: {len(by_date[invoice_date])} faktur")
        return dict(stats)

    # posting urut tanggal supaya penomoran faktur tidak melompat mundur
    for invoice_date in sorted(by_date):
        ids = by_date[invoice_date]
        try:
            client.write("account.move", ids, {"invoice_date": invoice_date})
            client.execute("account.move", "action_post", ids)
            stats["diperbaiki"] += len(ids)
        except OdooError as exc:
            stats["gagal"] += len(ids)
            log(f"  ! gagal memproses faktur tanggal {invoice_date}: {exc}")
    return dict(stats)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="generator.repair",
        description="Perbaiki faktur draft hasil generator: mundurkan tanggal lalu posting.",
    )
    p.add_argument("--draft-invoices", action="store_true",
                   help="perbaiki faktur pelanggan yang masih draft")
    p.add_argument("--dry-run", action="store_true",
                   help="tampilkan rencana tanpa mengubah apa pun")
    p.add_argument("--yes", action="store_true", help="lewati konfirmasi")
    args = p.parse_args(argv)

    if not args.draft_invoices:
        p.error("pilih --draft-invoices")

    try:
        client = connect()
    except OdooError as exc:
        print(f"\nGAGAL: {exc}", file=sys.stderr)
        return 2

    print("\nMemeriksa faktur draft:")
    if not args.dry_run and not args.yes:
        answer = input("Mundurkan tanggal lalu posting faktur draft? [y/N] ").strip().lower()
        if answer not in ("y", "ya", "yes"):
            print("Dibatalkan.")
            return 1

    try:
        stats = fix_draft_invoices(client, dry_run=args.dry_run)
    except OdooError as exc:
        print(f"\nGAGAL: {exc}", file=sys.stderr)
        return 3

    if stats:
        print("\nHasil:")
        for key, value in stats.items():
            print(f"  {key:<14}: {value:,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
