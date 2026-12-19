# -*- coding: utf-8 -*-
"""Stažení PDF z nástroje get_report a příloh z get_attachment přes jednorázovou adresu (platí 15 minut)."""
import base64
import logging

from odoo import http
from odoo.http import content_disposition, request

from .common import MCP_PATH, NO_STORE

_logger = logging.getLogger(__name__)


class McpDownloadController(http.Controller):

    @http.route(MCP_PATH + "/download/<string:token>", type="http", auth="none", methods=["GET"],
                csrf=False, save_session=False, readonly=False, sitemap=False)
    def download(self, token, **_kwargs):
        download = request.env["mcp.download"].sudo()._find_valid(token)
        # HEAD (curl -I, kontrola odkazu) stažení nezapočítá, jen řekne, jestli odkaz ještě funguje
        head = request.httprequest.method == "HEAD"
        if not download or not (download._usable() if head else download._claim()):
            # jazyk podle prohlížeče (Accept-Language), jinak podle firmy
            message = request.env._("The link has expired, has already been used or does not exist. Ask the AI "
                                    "client for a new one.")
            return request.make_response(message,
                                         headers=[("Content-Type", "text/plain; charset=utf-8"), *NO_STORE], status=404)
        if not head:
            _logger.info("MCP: file %s downloaded (user %s, download %s)", download.filename, download.user_id.login,
                         download.download_count)
        if download.attachment_id:
            # get_attachment: soubor přímo z úložiště příloh, bez načtení do paměti. Routa je auth="none", takže
            # prostředí nemá uživatele; novější Odoo 20 v _to_http_stream volá env.user._is_public() a s prázdným
            # uživatelem spadne. Proto jako uživatel, který odkaz získal.
            stream = download.attachment_id.with_user(download.user_id).sudo()._to_http_stream()
            stream.download_name = download.filename
            stream.mimetype = download.mimetype
            response = stream.get_response(as_attachment=True)
            for name, value in NO_STORE:
                response.headers[name] = value
            return response
        return request.make_response(base64.b64decode(download.data or b""), headers=[
            ("Content-Type", download.mimetype or "application/octet-stream"),
            ("Content-Disposition", content_disposition(download.filename)),
            ("X-Content-Type-Options", "nosniff"),
            *NO_STORE,
        ])
