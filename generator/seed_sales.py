"""Pembuatan transaksi penjualan: sales order, faktur, dan pembayaran.

Order dibuat per hari mengikuti DemandModel lalu dikirim ke Odoo dalam batch
agar jumlah panggilan RPC tetap wajar. Urutan kronologis dijaga supaya
penomoran faktur dan periode akuntansi tidak melompat mundur.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from .demand import DemandModel
from .odoo_client import OdooClient, OdooError


class SalesSeeder:
    def __init__(self, client: OdooClient, cfg, master: dict, log=print,
                 with_payments: bool = True) -> None:
        self.client = client
        self.cfg = cfg
        self.master = master
        self.log = log
        self.with_payments = with_payments
        self.demand = DemandModel(cfg)
        self.product_list = list(master["products"].values())
        self.product_id_by_name = {p["spec"].name: p["id"] for p in self.product_list}
        self.product_specs = [p["spec"] for p in self.product_list]
        self.customers = master["customers"]
        self.customer_weights = [c["spec"].weight for c in self.customers]
        self.payment_journal_id = None
        self.stats: dict = defaultdict(int)
        self.monthly: dict = defaultdict(int)

    # ------------------------------------------------------------ setup
    def resolve_payment_journal(self) -> None:
        if not self.with_payments:
            return
        rows = self.client.search_read(
            "account.journal",
            [("type", "in", ["bank", "cash"])],
            ["id", "name", "type"],
            limit=1,
            order="type asc, id asc",   # 'bank' sebelum 'cash'
        )
        if rows:
            self.payment_journal_id = rows[0]["id"]
            self.log(f"  jurnal pembayaran: {rows[0]['name']}")
        else:
            self.with_payments = False
            self.log("  lewati pembayaran: tidak ada jurnal bank/kas di database")

    # ------------------------------------------------------- bikin order
    def build_order(self, day: date) -> dict:
        customer = self.demand.weighted_choice(self.customers, self.customer_weights)
        spec = customer["spec"]
        picks = self.demand.pick_products(self.product_specs, day, self.demand.line_count())
        if not picks:
            return {}

        decimals = 0 if self.master["currency"] == "IDR" else 2
        lines = []
        for product_spec in picks:
            qty = self.demand.quantity(spec, product_spec, day)
            price = self.demand.unit_price(spec, product_spec) * self.master["price_scale"]
            lines.append((0, 0, {
                "product_id": self.product_id_by_name[product_spec.name],
                "product_uom_qty": qty,
                "price_unit": round(price, decimals),
            }))
            self.stats["lines"] += 1

        return {
            "partner_id": customer["id"],
            "date_order": self.demand.order_datetime(day),
            "order_line": lines,
        }

    # ---------------------------------------------------------- flushing
    def flush(self, buffer: list) -> None:
        """Kirim satu batch order ke Odoo lalu proses siklus hidupnya."""
        if not buffer:
            return
        ids = self.client.create("sale.order", [item["vals"] for item in buffer])
        if isinstance(ids, int):
            ids = [ids]
        for item, oid in zip(buffer, ids):
            item["id"] = oid
        self.stats["orders"] += len(ids)

        to_confirm = [i for i in buffer if i["status"] == "sale"]
        to_cancel = [i["id"] for i in buffer if i["status"] == "cancel"]
        self.stats["draft"] += sum(1 for i in buffer if i["status"] == "draft")

        if to_confirm:
            self.client.execute("sale.order", "action_confirm", [i["id"] for i in to_confirm])
            self.stats["confirmed"] += len(to_confirm)
            # Odoo mereset date_order ke waktu konfirmasi, jadi tulis ulang.
            # Dikelompokkan per timestamp supaya tidak satu RPC per order.
            by_stamp: dict = defaultdict(list)
            for item in to_confirm:
                by_stamp[item["vals"]["date_order"]].append(item["id"])
            for stamp, order_ids in by_stamp.items():
                self.client.write("sale.order", order_ids, {"date_order": stamp})

        if to_cancel:
            self.client.execute("sale.order", "action_cancel", to_cancel,
                                context={"disable_cancel_warning": True})
            self.stats["cancelled"] += len(to_cancel)

        to_invoice = [i for i in to_confirm if i["invoice"]]
        if to_invoice:
            self.make_invoices(to_invoice)

        buffer.clear()

    # ---------------------------------------------------------- invoices
    def make_invoices(self, items: list) -> None:
        """Buat faktur untuk order terkonfirmasi, satu faktur per order.

        Wizard Odoo menggabungkan order dari partner yang sama menjadi satu
        faktur. Supaya relasi tetap 1 SO : 1 faktur — dan jumlah faktur tidak
        bergantung pada --batch-size — batch dipecah dulu menjadi kelompok
        yang setiap partner-nya hanya muncul sekali.
        """
        groups: list = []
        for item in items:
            partner_id = item["vals"]["partner_id"]
            for group in groups:
                if partner_id not in group["partners"]:
                    group["partners"].add(partner_id)
                    group["items"].append(item)
                    break
            else:
                groups.append({"partners": {partner_id}, "items": [item]})

        for group in groups:
            self.invoice_group(group["items"])

    def invoice_group(self, items: list) -> None:
        order_ids = [i["id"] for i in items]
        ctx = {"active_model": "sale.order", "active_ids": order_ids,
               "active_id": order_ids[0]}
        try:
            wizard_id = self.client.execute(
                "sale.advance.payment.inv", "create",
                {"advance_payment_method": "delivered"}, context=ctx,
            )
            self.client.execute(
                "sale.advance.payment.inv", "create_invoices", [wizard_id], context=ctx,
            )
        except OdooError as exc:
            # Odoo mengembalikan action dict berisi None dari action_view_invoice,
            # dan XML-RPC gagal men-serialisasinya. Error ini terjadi SETELAH
            # transaksi di-commit, jadi fakturnya sebenarnya sudah jadi — cukup
            # lanjut membaca invoice_ids seperti biasa.
            if "cannot marshal none" in str(exc).lower():
                self.stats["marshal_warnings"] += 1
            else:
                self.stats["invoice_errors"] += 1
                if self.stats["invoice_errors"] <= 3:
                    self.log(f"  ! gagal membuat faktur: {exc}")
                return

        rows = self.client.read("sale.order", order_ids, ["invoice_ids"])
        date_by_order = {i["id"]: i["vals"]["date_order"][:10] for i in items}

        # satu move hanya boleh diproses sekali; kalau toh tergabung, pakai
        # tanggal order paling awal sebagai tanggal faktur
        date_by_move: dict = {}
        for row in rows:
            order_date = date_by_order[row["id"]]
            for move_id in row.get("invoice_ids", []):
                existing = date_by_move.get(move_id)
                if existing is None or order_date < existing:
                    date_by_move[move_id] = order_date
        if not date_by_move:
            return

        by_date: dict = defaultdict(list)
        for move_id, invoice_date in date_by_move.items():
            by_date[invoice_date].append(move_id)

        # backdate per tanggal (satu RPC per tanggal, bukan per faktur)
        ordered_dates = sorted(by_date)
        for invoice_date in ordered_dates:
            self.client.write("account.move", by_date[invoice_date],
                              {"invoice_date": invoice_date})

        move_ids = [mid for d in ordered_dates for mid in by_date[d]]
        try:
            self.client.execute("account.move", "action_post", move_ids)
            self.stats["invoices"] += len(move_ids)
        except OdooError as exc:
            self.stats["post_errors"] += 1
            if self.stats["post_errors"] <= 3:
                self.log(f"  ! gagal posting faktur: {exc}")
            return

        if self.with_payments:
            self.register_payments(by_date)

    # -------------------------------------------------------- pembayaran
    def register_payments(self, moves_by_date: dict) -> None:
        """Lunasi sebagian faktur dengan termin kredit acak, untuk AR aging.

        Faktur dikelompokkan per tanggal bayar lalu didaftarkan sekaligus
        dengan group_payment=False, sehingga tiap faktur tetap dapat satu
        pembayaran sendiri tanpa ribuan panggilan RPC.
        """
        rng = self.demand.rng
        schedule: dict = defaultdict(list)
        for invoice_date, move_ids in moves_by_date.items():
            for move_id in move_ids:
                if rng.random() >= 0.75:
                    continue  # 25% dibiarkan jadi piutang
                credit_days = rng.choice([7, 14, 14, 21, 30, 30, 45])
                pay_date = date.fromisoformat(invoice_date) + timedelta(days=credit_days)
                if pay_date > self.cfg.end_date:
                    continue  # jatuh tempo belum lewat
                schedule[pay_date.isoformat()].append(move_id)

        for pay_date in sorted(schedule):
            move_ids = schedule[pay_date]
            ctx = {"active_model": "account.move", "active_ids": move_ids,
                   "active_id": move_ids[0]}
            try:
                wizard_id = self.client.execute(
                    "account.payment.register", "create",
                    {"journal_id": self.payment_journal_id,
                     "payment_date": pay_date,
                     "group_payment": False},
                    context=ctx,
                )
                self.client.execute(
                    "account.payment.register", "action_create_payments",
                    [wizard_id], context=ctx,
                )
                self.stats["payments"] += len(move_ids)
            except OdooError as exc:
                self.stats["payment_errors"] += 1
                if self.stats["payment_errors"] <= 3:
                    self.log(f"  ! gagal catat pembayaran: {exc}")
                if self.stats["payment_errors"] > 15:
                    self.with_payments = False
                    self.log("  pembayaran dimatikan setelah terlalu banyak error")
                    return

    # ------------------------------------------------------------- main
    def run(self) -> dict:
        cfg = self.cfg
        self.log(f"Transaksi penjualan {cfg.start_date} s/d {cfg.end_date} "
                 f"({cfg.months} bulan):")
        self.resolve_payment_journal()

        buffer: list = []
        current_month = None
        for day in self.demand.daterange():
            month_key = f"{day.year}-{day.month:02d}"
            if month_key != current_month:
                if current_month is not None:
                    self.flush(buffer)  # tutup bulan sebelum pindah periode
                    self.report_month(current_month)
                current_month = month_key

            for _ in range(self.demand.orders_on(day)):
                vals = self.build_order(day)
                if not vals:
                    continue
                status = self.demand.order_status()
                buffer.append({
                    "vals": vals,
                    "status": status,
                    "invoice": status == "sale" and self.demand.should_invoice(),
                })
                self.monthly[month_key] += 1
                if len(buffer) >= cfg.batch_size:
                    self.flush(buffer)

        self.flush(buffer)
        if current_month:
            self.report_month(current_month)
        return dict(self.stats)

    def report_month(self, month_key: str) -> None:
        self.log(f"  {month_key}: {self.monthly[month_key]:>4} order  "
                 f"(kumulatif {self.stats['orders']:,} order / "
                 f"{self.stats['invoices']:,} faktur)")
