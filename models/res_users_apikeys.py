# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.tools import SQL

from odoo.addons.base.models.res_users import INDEX_SIZE, KEY_CRYPT_CONTEXT

# Scope API klíčů pro přímý přístup z Claude Code (bez OAuth): Předvolby → Zabezpečení účtu →
# Nový API klíč. Klíč s jiným scope (běžné RPC) do MCP nepustí.
APIKEY_SCOPE_READ = "mcp"
APIKEY_SCOPE_WRITE = "mcp_write"
APIKEY_SCOPES = (APIKEY_SCOPE_READ, APIKEY_SCOPE_WRITE)


class ResUsersApikeysDescription(models.TransientModel):
    """Odoo 19 průvodce scope nemá (klíč bez scope platí pro všechno): MCP si ho přidává.

    Prázdné pole = běžný API klíč Odoo (RPC a ostatní integrace), do MCP nepustí.
    """
    _inherit = "res.users.apikeys.description"

    scope = fields.Selection(
        [(APIKEY_SCOPE_READ, "MCP – read only"), (APIKEY_SCOPE_WRITE, "MCP – read and write")],
        string="Scope",
        help="Empty: a normal Odoo API key (RPC and other integrations), not accepted by MCP. "
             "An MCP key works only for MCP.",
    )

    def make_key(self):
        if self.scope in APIKEY_SCOPES:
            return super(ResUsersApikeysDescription, self.with_context(mcp_apikey_scope=self.scope)).make_key()
        return super().make_key()


class ResUsersApikeys(models.Model):
    _inherit = "res.users.apikeys"

    def _generate(self, scope, name, expiration_date):
        context_scope = self.env.context.get("mcp_apikey_scope")
        if scope is None and context_scope in APIKEY_SCOPES:
            scope = context_scope
        return super()._generate(scope, name, expiration_date)

    @api.model
    def _mcp_check_credentials(self, key: str):
        """Uživatel a scope klíče, jen pro klíč se scope MCP; jinak `(None, None)`.

        Na `_check_credentials` spolehnout nejde: v Odoo 19 klíč bez scope projde u každého scope.
        """
        if not key:
            return None, None
        self.env.cr.execute(SQL(
            """SELECT k.user_id, k.key, k.scope
                 FROM res_users_apikeys k JOIN res_users u ON u.id = k.user_id
                WHERE u.active AND k.index = %s AND k.scope IN %s
                  AND (k.expiration_date IS NULL OR k.expiration_date >= now() at time zone 'utc')""",
            key[:INDEX_SIZE], APIKEY_SCOPES,
        ))
        for user_id, hashed, scope in self.env.cr.fetchall():
            if KEY_CRYPT_CONTEXT.verify(key, hashed):
                return user_id, scope
        return None, None
