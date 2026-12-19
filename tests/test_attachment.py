# -*- coding: utf-8 -*-
import base64
import json
from unittest.mock import patch

from odoo.tests import TransactionCase, tagged

from ..lib import tools
from .test_policy import make_admin, make_ctx

# nejmenší platné PNG (1 × 1 px)
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/iZk9HQAAAABJRU5ErkJggg==")


@tagged("post_install", "-at_install")
class TestGetAttachment(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = make_admin(cls.env, "mcp_attachment")
        cls.partner = cls.env["res.partner"].create({"name": "Doklad s přílohami"})
        Attachment = cls.env["ir.attachment"]
        cls.scan = Attachment.create({"name": "uctenka.pdf", "raw": b"%PDF-1.4 test", "mimetype": "application/pdf",
                                      "res_model": "res.partner", "res_id": cls.partner.id})
        cls.photo = Attachment.create({"name": "fotka.png", "raw": PNG,
                                       "res_model": "res.partner", "res_id": cls.partner.id})

    def call(self, **arguments):
        result, status, message = tools.call_tool(make_ctx(self.env, self.user, write=False), "get_attachment",
                                                  arguments)
        data = json.loads(result["content"][0]["text"]) if status == "ok" else None
        return result, status, message, data

    def test_record_attachments(self):
        """model + id: všechny přílohy záznamu s odkazy; obsah binárních polí (obrázek kontaktu) ne."""
        self.partner.image_1920 = base64.b64encode(PNG).decode()
        _result, status, message, data = self.call(model="res.partner", id=self.partner.id)
        self.assertEqual(status, "ok", message)
        self.assertEqual(data["record"]["id"], self.partner.id)
        self.assertEqual([a["id"] for a in data["attachments"]], [self.scan.id, self.photo.id])
        scan = data["attachments"][0]
        self.assertEqual((scan["name"], scan["mimetype"], scan["size_bytes"]), ("uctenka.pdf", "application/pdf", 13))
        self.assertTrue(scan["download_url"].startswith("http://odoo.test/api/mcp/download/mcpd_"))
        self.assertIn("expires_at", data)
        downloads = self.env["mcp.download"].search([("attachment_id", "in", (self.scan | self.photo).ids)])
        self.assertEqual(len(downloads), 2)
        self.assertEqual(downloads.user_id, self.user)
        self.assertFalse(downloads.filtered("data"), "obsah se nekopíruje, stahuje se z přílohy")

    def test_by_ids(self):
        _result, status, message, data = self.call(ids=[self.photo.id])
        self.assertEqual(status, "ok", message)
        self.assertEqual(data["attachments"][0]["record"],
                         {"model": "res.partner", "id": self.partner.id, "name": "Doklad s přílohami"})
        _result, status, message, _data = self.call(ids=[999999999])
        self.assertEqual(status, "denied")
        self.assertIn("do not exist", message)

    def test_record_must_be_readable(self):
        """Přílohu technického záznamu ani přílohu bez záznamu MCP nevydá, i když ji admin v Odoo čte."""
        view = self.env["ir.ui.view"].search([], limit=1)
        hidden = self.env["ir.attachment"].create({"name": "pohled.txt", "raw": b"x", "res_model": "ir.ui.view",
                                                   "res_id": view.id})
        loose = self.env["ir.attachment"].create({"name": "volna.txt", "raw": b"x"})
        for attachment, text in ((hidden, "ir.ui.view"), (loose, "does not belong to any record")):
            _result, status, message, _data = self.call(ids=[self.photo.id, attachment.id])
            self.assertEqual(status, "denied")
            self.assertIn(text, message)
        _result, status, message, _data = self.call(model="ir.ui.view", id=view.id)
        self.assertEqual(status, "denied")
        self.assertFalse(self.env["mcp.download"].search([("attachment_id", "in", (hidden | loose).ids)]))

    def test_field_attachment_follows_field_rules(self):
        self.partner.image_1920 = base64.b64encode(PNG).decode()
        image = self.env["ir.attachment"].search([("res_model", "=", "res.partner"), ("res_id", "=", self.partner.id),
                                                  ("res_field", "=", "image_1920")])
        _result, status, message, data = self.call(ids=image.ids)
        self.assertEqual(status, "ok", message)
        self.assertEqual(data["attachments"][0]["field"], "image_1920")
        self.env["ir.model.fields"]._get("res.partner", "image_1920").mcp_hidden = True
        _result, status, message, _data = self.call(ids=image.ids)
        self.assertEqual(status, "denied")
        self.assertIn("image_1920", message)

    def test_arguments(self):
        for arguments in ({}, {"ids": [self.scan.id], "model": "res.partner", "id": self.partner.id},
                          {"ids": []}):
            _result, status, _message, _data = self.call(**arguments)
            self.assertEqual(status, "denied", arguments)

    def test_include_images(self):
        result, status, message, data = self.call(model="res.partner", id=self.partner.id, include_images=True)
        self.assertEqual(status, "ok", message)
        images = [c for c in result["content"] if c["type"] == "image"]
        self.assertEqual(len(images), 1)
        self.assertEqual(images[0]["mimeType"], "image/png")
        self.assertEqual(base64.b64decode(images[0]["data"]), PNG)
        self.assertEqual({a["name"]: a.get("embedded") for a in data["attachments"]},
                         {"uctenka.pdf": None, "fotka.png": True})
        with patch.object(tools, "MAX_EMBEDDED_IMAGE_BYTES", 10):
            result, status, _message, data = self.call(ids=[self.photo.id], include_images=True)
        self.assertEqual(status, "ok")
        self.assertFalse([c for c in result["content"] if c["type"] == "image"])
        self.assertFalse(data["attachments"][0]["embedded"])
        self.assertIn("include_images", data)
        _result, _status, _message, data = self.call(ids=[self.photo.id])
        self.assertNotIn("embedded", data["attachments"][0], "bez include_images se obrázek nevkládá")

    def test_url_attachment_and_limit(self):
        link = self.env["ir.attachment"].create({"name": "odkaz", "type": "url", "url": "https://example.com/a.pdf",
                                                 "res_model": "res.partner", "res_id": self.partner.id})
        with patch.object(tools, "MAX_ATTACHMENTS", 2):
            _result, status, message, data = self.call(model="res.partner", id=self.partner.id)
            self.assertEqual(status, "ok", message)
            self.assertEqual((data["count"], data["total"]), (2, 3))
            self.assertIn("truncated", data)
            _result, status, _message, data = self.call(ids=[link.id])
        self.assertEqual(data["attachments"][0]["url"], "https://example.com/a.pdf")
        self.assertNotIn("download_url", data["attachments"][0])
        self.assertNotIn("expires_at", data)
