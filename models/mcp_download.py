# -*- coding: utf-8 -*-
import base64
from datetime import timedelta

from odoo import api, fields, models
from odoo.tools import SQL

from ..lib import oauth

DOWNLOAD_TTL = timedelta(minutes=15)
# Kolikrát jde odkaz stáhnout; 0 = bez omezení během platnosti.
MAX_USES_PARAM = "mcp_oauth_server.download_max_uses"
DEFAULT_MAX_USES = 1


class McpDownload(models.Model):
    _name = "mcp.download"
    _description = "File Download via MCP"
    _order = "id desc"
    _rec_name = "filename"

    token_hash = fields.Char(required=True, index=True, readonly=True)
    user_id = fields.Many2one("res.users", string="User", required=True, ondelete="cascade", readonly=True)
    report_id = fields.Many2one("ir.actions.report", string="Report", ondelete="set null", readonly=True)
    # get_attachment: soubor se nekopíruje, stáhne se přímo z přílohy (smazaná příloha = neplatný odkaz)
    attachment_id = fields.Many2one("ir.attachment", string="Attachment", ondelete="cascade", readonly=True)
    filename = fields.Char(string="File", required=True, readonly=True)
    mimetype = fields.Char(readonly=True)
    data = fields.Binary(attachment=True, readonly=True)
    size = fields.Integer(string="Size (B)", readonly=True)
    expires = fields.Datetime(string="Valid Until", required=True, readonly=True)
    download_count = fields.Integer(string="Downloads", readonly=True)

    def _key(self) -> str:
        return self.env["ir.config_parameter"].sudo().get_param("database.secret")

    @api.model
    def _create_download(self, user, filename: str, content: bytes, mimetype: str, report=None) -> dict:
        return self._new_download(user, {
            "report_id": report.id if report else False,
            "filename": filename,
            "mimetype": mimetype,
            "data": base64.b64encode(content).decode(),
            "size": len(content),
        })

    @api.model
    def _create_attachment_download(self, user, attachment) -> dict:
        """Odkaz na přílohu, kterou uživatel smí číst (ověřuje volající nástroj)."""
        return self._new_download(user, {
            "attachment_id": attachment.id,
            "filename": attachment.name or f"attachment-{attachment.id}",
            "mimetype": attachment.mimetype or "application/octet-stream",
            "size": attachment.file_size,
        })

    @api.model
    def _new_download(self, user, values: dict) -> dict:
        token = oauth.new_token(oauth.DOWNLOAD_PREFIX)
        expires = fields.Datetime.now() + DOWNLOAD_TTL
        self.sudo().create({
            "token_hash": oauth.token_hash(self._key(), token),
            "user_id": user.id,
            "expires": expires,
            "download_count": 0,
            **values,
        })
        return {"token": token, "expires": expires}

    @api.model
    def _max_uses(self) -> int:
        value = self.env["ir.config_parameter"].sudo().get_param(MAX_USES_PARAM)
        try:
            return int(value) if value not in (None, False, "") else DEFAULT_MAX_USES
        except (TypeError, ValueError):
            return DEFAULT_MAX_USES

    @api.model
    def _find_valid(self, token: str):
        """Odkaz podle tokenu, jen dokud platí. Platnost se ověřuje v databázi při každém požadavku."""
        if not token or not token.startswith(oauth.DOWNLOAD_PREFIX):
            return self.browse()
        return self.sudo().search([
            ("token_hash", "=", oauth.token_hash(self._key(), token)),
            ("expires", ">", fields.Datetime.now()),
        ], limit=1)

    def _usable(self) -> bool:
        """Odkaz ještě nevyčerpal povolený počet stažení (nic nezapočítá)."""
        self.ensure_one()
        max_uses = self._max_uses()
        return max_uses <= 0 or self.download_count < max_uses

    def _claim(self) -> bool:
        """Započítá stažení. False, když je odkaz vyčerpaný.

        Jeden UPDATE s podmínkou: ze dvou souběžných požadavků projde jen jeden (druhý počká na zámek řádku
        a v REPEATABLE READ skončí chybou serializace, Odoo ho zopakuje a pak už vidí započtené stažení).
        Ověřeno 8 souběžnými požadavky: jednou 200, sedmkrát 404. Chybu serializace nelogovat jako ERROR,
        souběh je tu očekávaný a Odoo opakování zapíše samo.
        """
        self.ensure_one()
        max_uses = self._max_uses()
        self.env.cr.execute(SQL(
            """UPDATE mcp_download SET download_count = COALESCE(download_count, 0) + 1
               WHERE id = %s AND (%s <= 0 OR COALESCE(download_count, 0) < %s) RETURNING id""",
            self.id, max_uses, max_uses,
        ), log_exceptions=False)
        claimed = bool(self.env.cr.fetchone())
        self.invalidate_recordset(["download_count"])
        return claimed

    @api.autovacuum
    def _gc_expired(self):
        self.sudo().search([("expires", "<", fields.Datetime.now())]).unlink()
