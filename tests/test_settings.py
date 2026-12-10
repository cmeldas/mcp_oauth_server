# -*- coding: utf-8 -*-
from odoo.tests import TransactionCase, tagged

from .test_policy import make_admin

ACTIONS = (
    "action_mcp_company_instructions", "action_mcp_tool", "action_mcp_rule", "action_mcp_rule_proposed",
    "action_mcp_hidden_fields", "action_mcp_oauth_grant", "action_mcp_oauth_client", "action_mcp_audit_log",
)


@tagged("post_install", "-at_install")
class TestSettingsSection(TransactionCase):
    """Oddíl MCP v levém seznamu na stránce Nastavení (res.config.settings)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.admin = make_admin(cls.env, "mcp_settings")

    def arch(self, lang="en_US"):
        Settings = self.env["res.config.settings"].with_user(self.admin).with_context(lang=lang)
        return Settings.get_view(view_type="form")["arch"]

    def test_section_links_all_screens(self):
        arch = self.arch()
        self.assertIn('name="mcp_oauth_server"', arch)
        for xmlid in ACTIONS:
            action = self.env.ref(f"mcp_oauth_server.{xmlid}")
            self.assertIn(f'name="{action.id}"', arch, xmlid)
        for text in ("AI Instructions", "Write Rules", "AI Proposals", "Hidden Fields", "Connections", "Audit"):
            self.assertIn(text, arch)

    def test_no_top_menu(self):
        """Nabídka MCP v horní liště Nastavení už není, všechno je v oddílu vlevo."""
        self.assertFalse(self.env["ir.model.data"].search([
            ("module", "=", "mcp_oauth_server"), ("model", "=", "ir.ui.menu")]))

    def test_section_in_czech(self):
        self.env["res.lang"]._activate_lang("cs_CZ")
        self.env["ir.module.module"]._load_module_terms(["mcp_oauth_server"], ["cs_CZ"])
        arch = self.arch("cs_CZ")
        for text in ("Pokyny pro AI", "Pravidla zápisu", "Návrhy od AI", "Skrytá pole", "Přístup k datům",
                     "Připojení a audit", "Každé připojení jde odvolat."):
            self.assertIn(text, arch)
