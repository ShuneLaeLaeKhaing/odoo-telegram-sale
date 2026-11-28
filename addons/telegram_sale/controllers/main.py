import hmac
import json
import logging
import os

from odoo import http
from odoo.exceptions import UserError
from odoo.http import request

_logger = logging.getLogger(__name__)


class TelegramSaleController(http.Controller):

    def _json(self, payload, status=200):
        return request.make_json_response(payload, status=status)

    def _api_key_ok(self):
        expected = request.env['ir.config_parameter'].sudo().get_param('telegram_sale.api_key') or ''
        provided = request.httprequest.headers.get('X-Api-Key') or ''
        if not expected or not provided:
            return False
        return hmac.compare_digest(provided, expected)

    def _telegram_request_ok(self):
        if self._api_key_ok():
            return True
        expected = os.environ.get('TELEGRAM_WEBHOOK_SECRET') or ''
        provided = request.httprequest.headers.get('X-Telegram-Bot-Api-Secret-Token') or ''
        if not expected or not provided:
            return False
        return hmac.compare_digest(provided, expected)

    def _read_json(self):
        raw = request.httprequest.get_data(as_text=True) or ''
        if not raw.strip():
            return {}
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as error:
            raise UserError('Request body must be JSON. %s' % error) from error
        if not isinstance(data, dict):
            raise UserError('JSON body must be an object.')
        return data

    @http.route('/telegram/webhook', type='http', auth='public', methods=['POST'], csrf=False)
    def telegram_webhook(self, **kwargs):
        if not self._telegram_request_ok():
            return self._json({'error': 'Invalid API key.'}, status=401)
        try:
            payload = self._read_json()
            order_model = request.env['sale.order'].sudo()
            payload = order_model.normalize_incoming_payload(payload)
            order = order_model.create_from_telegram(payload)
        except UserError as error:
            return self._json({'error': str(error)}, status=400)
        except Exception:
            _logger.exception('Telegram webhook failed')
            return self._json({'error': 'Could not create the quotation.'}, status=500)
        return self._json({
            'sale_order_id': order.id,
            'name': order.name,
            'state': order.state,
            'amount_total': order.amount_total,
        })

    def _order_total_response(self, order_id):
        if not self._api_key_ok():
            return self._json({'error': 'Invalid API key.'}, status=401)
        try:
            order_id = int(order_id)
        except (TypeError, ValueError):
            return self._json({'error': 'Sale order id must be an integer.'}, status=400)
        order = request.env['sale.order'].sudo().browse(order_id)
        if not order.exists():
            return self._json({'error': 'Sale order not found.'}, status=404)
        return self._json({
            'id': order.id,
            'amount_total': order.amount_total,
        })

    @http.route('/api/sale_order/<int:order_id>', type='http', auth='public', methods=['GET'], csrf=False)
    def sale_order_get(self, order_id, **kwargs):
        return self._order_total_response(order_id)

    @http.route('/api/sale_order', type='http', auth='public', methods=['POST'], csrf=False)
    def sale_order_post(self, **kwargs):
        if not self._api_key_ok():
            return self._json({'error': 'Invalid API key.'}, status=401)
        try:
            payload = self._read_json()
        except UserError as error:
            return self._json({'error': str(error)}, status=400)
        order_id = payload.get('sale_order_id', payload.get('id'))
        if order_id is None:
            return self._json({'error': 'sale_order_id is required.'}, status=400)
        return self._order_total_response(order_id)
