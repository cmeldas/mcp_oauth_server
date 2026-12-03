# -*- coding: utf-8 -*-
from odoo import fields, models
from odoo.tools import SQL


class IrModelFields(models.Model):
    _inherit = "ir.model.fields"

    mcp_hidden = fields.Boolean(
        string="Hidden from MCP",
        help="The AI client does not see the field via MCP and cannot use it in a filter. Passwords, tokens and "
             "keys are always hidden.",
    )

    def write(self, vals):
        # Příznak jde zapnout i u polí ze standardních modulů. Odoo 19 u nich jinak dovolí měnit jen
        # překlady („Properties of base fields cannot be altered“), proto se zapíše mimo ORM.
        if "mcp_hidden" in vals:
            vals = dict(vals)
            self._mcp_set_hidden(bool(vals.pop("mcp_hidden")))
            if not vals:
                return True
        return super().write(vals)

    def _mcp_set_hidden(self, hidden: bool):
        if not self:
            return
        self.check_access("write")
        self.flush_recordset(["mcp_hidden"])
        self.env.cr.execute(SQL(
            "UPDATE ir_model_fields SET mcp_hidden = %s WHERE id IN %s", hidden, tuple(self.ids),
        ))
        self.invalidate_recordset(["mcp_hidden"])
