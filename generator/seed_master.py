"""Pembuatan master data: kategori, produk, pelanggan, pemasok.

Semua fungsi bersifat idempoten — dijalankan dua kali tidak menggandakan
record, melainkan memakai ulang yang sudah ada (dicocokkan lewat SKU/nama).
"""

from __future__ import annotations

import unicodedata

from .catalog import CATEGORIES, CUSTOMERS, PRODUCTS, VENDORS
from .odoo_client import OdooClient, OdooError

SKU_PREFIX = {
    "Keripik": "KRP",
    "Kerupuk & Emping": "KRK",
    "Kacang Olahan": "KCG",
    "Kue Kering": "KUK",
    "Jajanan Tradisional": "JJT",
}


def slug_sku(spec, counter: dict) -> str:
    """SKU stabil berdasarkan kategori + nomor urut, mis. KRP-003."""
    prefix = SKU_PREFIX.get(spec.category, "GEN")
    counter[prefix] = counter.get(prefix, 0) + 1
    return f"{prefix}-{counter[prefix]:03d}"


def ascii_slug(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    keep = [c.lower() if c.isalnum() else "-" for c in normalized]
    slug = "".join(keep)
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug.strip("-")


# --------------------------------------------------------------------------
class MasterSeeder:
    def __init__(self, client: OdooClient, cfg, log=print) -> None:
        self.client = client
        self.cfg = cfg
        self.log = log
        self.price_scale = 1.0
        self.currency = "IDR"

    # ----------------------------------------------------------- currency
    def detect_currency(self) -> None:
        """Harga katalog dalam Rupiah; kalau perusahaan pakai mata uang lain,
        skalakan agar angkanya tetap masuk akal."""
        self.currency = self.client.company_currency()
        if self.currency == "IDR":
            self.price_scale = 1.0
        else:
            # asumsi kasar 1 USD ~ Rp 16.000 untuk database demo non-IDR
            self.price_scale = 1.0 / 16000.0
        self.log(f"  mata uang perusahaan: {self.currency} (skala harga x{self.price_scale:g})")

    def money(self, amount: float) -> float:
        value = amount * self.price_scale
        return round(value, 0 if self.currency == "IDR" else 2)

    # --------------------------------------------------------- referensi
    def country_id(self, code: str = "ID") -> int | None:
        rows = self.client.search_read("res.country", [("code", "=", code)], ["id"], limit=1)
        return rows[0]["id"] if rows else None

    # --------------------------------------------------------- kategori
    def ensure_categories(self) -> dict:
        root_rows = self.client.search_read(
            "product.category", [("parent_id", "=", False)], ["id", "name"], limit=1, order="id asc"
        )
        root_id = root_rows[0]["id"] if root_rows else None

        mapping: dict = {}
        existing = {
            row["name"]: row["id"]
            for row in self.client.search_read(
                "product.category", [("name", "in", CATEGORIES)], ["id", "name"]
            )
        }
        to_create = [name for name in CATEGORIES if name not in existing]
        if to_create:
            vals = [{"name": name, "parent_id": root_id} for name in to_create]
            new_ids = self.client.create("product.category", vals)
            if isinstance(new_ids, int):
                new_ids = [new_ids]
            existing.update(dict(zip(to_create, new_ids)))
        mapping.update(existing)
        self.log(f"  kategori produk siap: {len(mapping)} ({len(to_create)} baru)")
        return mapping

    # ----------------------------------------------------------- produk
    def ensure_products(self, categories: dict) -> dict:
        tmpl_fields = self.client.fields_of("product.template")
        has_storable = "is_storable" in tmpl_fields       # Odoo 18+
        has_invoice_policy = "invoice_policy" in tmpl_fields

        counter: dict = {}
        specs_with_sku = [(spec, slug_sku(spec, counter)) for spec in PRODUCTS]
        skus = [sku for _, sku in specs_with_sku]

        existing = {
            row["default_code"]: row["id"]
            for row in self.client.search_read(
                "product.product", [("default_code", "in", skus)], ["id", "default_code"]
            )
        }

        pending = [(spec, sku) for spec, sku in specs_with_sku if sku not in existing]
        if pending:
            vals = []
            for spec, sku in pending:
                item = {
                    "name": spec.name,
                    "default_code": sku,
                    "categ_id": categories[spec.category],
                    "type": "consu",
                    "list_price": self.money(spec.price),
                    "standard_price": self.money(spec.cost),
                    "weight": spec.weight,
                    "sale_ok": True,
                    "purchase_ok": True,
                    "description_sale": f"{spec.category} - {spec.name}",
                }
                if has_storable:
                    item["is_storable"] = bool(self.cfg.storable_products)
                if has_invoice_policy:
                    # 'order' supaya faktur bisa dibuat tanpa perlu validasi pengiriman
                    item["invoice_policy"] = "order"
                vals.append(item)

            new_ids = self.client.create("product.template", vals)
            if isinstance(new_ids, int):
                new_ids = [new_ids]
            variants = self.client.search_read(
                "product.product", [("product_tmpl_id", "in", new_ids)], ["id", "default_code"]
            )
            existing.update({row["default_code"]: row["id"] for row in variants})

        mapping = {}
        for spec, sku in specs_with_sku:
            if sku not in existing:
                raise OdooError(f"Produk {sku} ({spec.name}) gagal dibuat.")
            mapping[sku] = {"id": existing[sku], "spec": spec, "sku": sku}
        self.log(f"  produk siap: {len(mapping)} SKU ({len(pending)} baru)")
        return mapping

    # ------------------------------------------------------------- tags
    def ensure_partner_tags(self, names: list) -> dict:
        existing = {
            row["name"]: row["id"]
            for row in self.client.search_read(
                "res.partner.category", [("name", "in", names)], ["id", "name"]
            )
        }
        missing = [n for n in names if n not in existing]
        if missing:
            new_ids = self.client.create(
                "res.partner.category", [{"name": n} for n in missing]
            )
            if isinstance(new_ids, int):
                new_ids = [new_ids]
            existing.update(dict(zip(missing, new_ids)))
        return existing

    # -------------------------------------------------------- pelanggan
    def ensure_customers(self) -> list:
        country = self.country_id()
        channels = sorted({c.channel for c in CUSTOMERS})
        tags = self.ensure_partner_tags(channels)

        names = [c.name for c in CUSTOMERS]
        existing = {
            row["name"]: row["id"]
            for row in self.client.search_read(
                "res.partner", [("name", "in", names)], ["id", "name"]
            )
        }

        pending = [c for c in CUSTOMERS if c.name not in existing]
        if pending:
            vals = []
            for spec in pending:
                vals.append({
                    "name": spec.name,
                    "company_type": "company",
                    "city": spec.city,
                    "country_id": country,
                    "street": f"Jl. Industri Pangan No. {abs(hash(spec.name)) % 180 + 1}",
                    "email": f"order@{ascii_slug(spec.name)[:28]}.co.id",
                    "phone": f"+62 21 {abs(hash(spec.city)) % 9000 + 1000}-{abs(hash(spec.name)) % 9000 + 1000}",
                    "customer_rank": 1,
                    "category_id": [(6, 0, [tags[spec.channel]])],
                })
            new_ids = self.client.create("res.partner", vals)
            if isinstance(new_ids, int):
                new_ids = [new_ids]
            existing.update({c.name: i for c, i in zip(pending, new_ids)})

        result = [
            {"id": existing[spec.name], "spec": spec}
            for spec in CUSTOMERS if spec.name in existing
        ]
        self.log(f"  pelanggan siap: {len(result)} ({len(pending)} baru)")
        return result

    # ---------------------------------------------------------- pemasok
    def ensure_vendors(self) -> list:
        country = self.country_id()
        tags = self.ensure_partner_tags(sorted({kind for _, _, kind in VENDORS}))
        names = [name for name, _, _ in VENDORS]
        existing = {
            row["name"]: row["id"]
            for row in self.client.search_read(
                "res.partner", [("name", "in", names)], ["id", "name"]
            )
        }
        pending = [(n, c, k) for n, c, k in VENDORS if n not in existing]
        if pending:
            vals = [{
                "name": name,
                "company_type": "company",
                "city": city,
                "country_id": country,
                "email": f"sales@{ascii_slug(name)[:28]}.co.id",
                "supplier_rank": 1,
                "category_id": [(6, 0, [tags[kind]])],
            } for name, city, kind in pending]
            new_ids = self.client.create("res.partner", vals)
            if isinstance(new_ids, int):
                new_ids = [new_ids]
            existing.update({n: i for (n, _, _), i in zip(pending, new_ids)})
        self.log(f"  pemasok siap: {len(existing)} ({len(pending)} baru)")
        return [{"id": i, "name": n} for n, i in existing.items()]

    # ------------------------------------------------------------- main
    def run(self) -> dict:
        self.log("Master data:")
        self.detect_currency()
        categories = self.ensure_categories()
        products = self.ensure_products(categories)
        customers = self.ensure_customers()
        vendors = self.ensure_vendors()
        return {
            "categories": categories,
            "products": products,
            "customers": customers,
            "vendors": vendors,
            "price_scale": self.price_scale,
            "currency": self.currency,
        }
