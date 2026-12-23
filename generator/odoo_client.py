"""Pembungkus tipis XML-RPC Odoo (stdlib saja, tanpa dependency)."""

from __future__ import annotations

import socket
import xmlrpc.client
from typing import Any, Iterable

# Order bisa ribuan; beri waktu longgar supaya tidak putus di tengah batch.
socket.setdefaulttimeout(1800)


class OdooError(RuntimeError):
    """Error Odoo yang sudah dirapikan agar enak dibaca di terminal."""


class OdooClient:
    def __init__(self, url: str, db: str, username: str, password: str) -> None:
        self.url = url.rstrip("/")
        self.db = db
        self.username = username
        self.password = password
        self.uid: int | None = None
        self._common = xmlrpc.client.ServerProxy(
            f"{self.url}/xmlrpc/2/common", allow_none=True
        )
        self._models = xmlrpc.client.ServerProxy(
            f"{self.url}/xmlrpc/2/object", allow_none=True
        )

    # ---------------------------------------------------------------- auth
    def login(self) -> int:
        try:
            uid = self._common.authenticate(self.db, self.username, self.password, {})
        except (OSError, xmlrpc.client.Fault) as exc:
            raise OdooError(
                f"Tidak bisa menghubungi Odoo di {self.url}. "
                f"Pastikan container jalan (docker compose up -d). Detail: {exc}"
            ) from exc
        if not uid:
            raise OdooError(
                f"Login ditolak untuk user '{self.username}' pada database '{self.db}'. "
                "Cek ODOO_DB / ODOO_USER / ODOO_PASSWORD di .env."
            )
        self.uid = uid
        return uid

    def version(self) -> dict:
        return self._common.version()

    # ------------------------------------------------------------- execute
    def execute(self, model: str, method: str, *args: Any, **kwargs: Any) -> Any:
        if self.uid is None:
            self.login()
        try:
            return self._models.execute_kw(
                self.db, self.uid, self.password, model, method, list(args), kwargs
            )
        except xmlrpc.client.Fault as exc:
            message = (exc.faultString or "").strip().splitlines()
            tail = message[-1] if message else str(exc)
            raise OdooError(f"{model}.{method} gagal: {tail}") from exc

    # ------------------------------------------------------------ shortcut
    def search(self, model: str, domain: list, **kwargs: Any) -> list:
        return self.execute(model, "search", domain, **kwargs)

    def search_read(self, model: str, domain: list, fields: list, **kwargs: Any) -> list:
        return self.execute(model, "search_read", domain, fields=fields, **kwargs)

    def read(self, model: str, ids: Iterable[int], fields: list) -> list:
        return self.execute(model, "read", list(ids), fields=fields)

    def create(self, model: str, vals: dict | list) -> Any:
        return self.execute(model, "create", vals)

    def write(self, model: str, ids: Iterable[int], vals: dict) -> bool:
        return self.execute(model, "write", list(ids), vals)

    def search_count(self, model: str, domain: list) -> int:
        return self.execute(model, "search_count", domain)

    def fields_of(self, model: str) -> dict:
        """Daftar field sebuah model — dipakai untuk deteksi beda versi Odoo."""
        return self.execute(model, "fields_get", [], attributes=["type", "string"])

    def has_field(self, model: str, field: str) -> bool:
        return field in self.fields_of(model)

    def ref(self, xmlid: str) -> int:
        """Resolve XML ID (mis. 'uom.product_uom_unit') menjadi database ID."""
        module, _, name = xmlid.partition(".")
        result = self.execute("ir.model.data", "check_object_reference", module, name)
        return result[1]

    # ------------------------------------------------------------- modules
    def installed_modules(self, names: list) -> dict:
        rows = self.search_read(
            "ir.module.module", [("name", "in", names)], ["name", "state"]
        )
        return {row["name"]: row["state"] for row in rows}

    def ensure_modules(self, names: list, log=print) -> None:
        """Pasang modul yang belum terinstall (butuh hak admin)."""
        states = self.installed_modules(names)
        missing = [n for n in names if states.get(n) != "installed"]
        unknown = [n for n in names if n not in states]
        if unknown:
            raise OdooError(f"Modul tidak dikenal di database ini: {unknown}")
        if not missing:
            log(f"  modul sudah lengkap: {', '.join(names)}")
            return
        log(f"  memasang modul: {', '.join(missing)} (bisa makan 1-3 menit)")
        ids = self.search("ir.module.module", [("name", "in", missing)])
        self.execute("ir.module.module", "button_immediate_install", ids)
        log("  instalasi modul selesai")

    # -------------------------------------------------------------- helper
    def company_currency(self) -> str:
        """Kode mata uang perusahaan utama, mis. 'IDR' atau 'USD'."""
        rows = self.search_read(
            "res.company", [], ["currency_id"], limit=1, order="id asc"
        )
        if not rows or not rows[0].get("currency_id"):
            return "USD"
        return rows[0]["currency_id"][1]
