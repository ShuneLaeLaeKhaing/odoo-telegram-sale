from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    _ORDER_TEXT_LABELS = {
        'customer name': 'customer_name',
        'customer_name': 'customer_name',
        'customer': 'customer_name',
        'product name': 'product_name',
        'product_name': 'product_name',
        'product': 'product_name',
        'qty': 'quantity',
        'quantity': 'quantity',
        'unit price': 'unit_price',
        'unit_price': 'unit_price',
        'price': 'unit_price',
        'note': 'note',
    }

    telegram_created = fields.Boolean(
        string='Created from Telegram',
        copy=False,
        readonly=True,
    )

    def _telegram_pick(self, payload, keys):
        lowered = {str(key).strip().lower(): value for key, value in payload.items()}
        for key in keys:
            value = lowered.get(key.lower())
            if value not in (None, ''):
                return value
        return None

    def _telegram_float(self, value, label):
        if isinstance(value, bool) or value is None:
            raise UserError(_('%s must be a number.', label))
        try:
            return float(value)
        except (TypeError, ValueError):
            raise UserError(_('%s must be a number.', label)) from None

    @api.model
    def normalize_incoming_payload(self, payload):
        """Turn a Telegram Update or the existing order JSON into one shape.

        The quotation method always receives customer_name, product_name,
        quantity, unit_price, and note. Telegram user and chat details are
        added only when the body is a native Update.
        """
        if not isinstance(payload, dict):
            raise UserError(_('Order data must be a JSON object.'))
        message = payload.get('message') or payload.get('edited_message')
        if 'update_id' in payload or isinstance(message, dict):
            return self._payload_from_telegram_update(payload, message)
        return payload

    @api.model
    def parse_order_text(self, text):
        """Read labeled lines such as 'QTY: 2' into order fields."""
        values = {}
        for raw_line in (text or '').splitlines():
            line = raw_line.strip()
            if not line or ':' not in line:
                continue
            label, value = line.split(':', 1)
            field_name = self._ORDER_TEXT_LABELS.get(label.strip().lower())
            if field_name and value.strip():
                values[field_name] = value.strip()
        return values

    @api.model
    def _payload_from_telegram_update(self, update, message):
        if not isinstance(message, dict):
            raise UserError(_('Telegram update has no message.'))
        text = message.get('text') or ''
        if not str(text).strip():
            raise UserError(_('Telegram message has no order text.'))
        values = self.parse_order_text(text)
        if not values:
            raise UserError(_('Telegram message has no order lines.'))
        sender = message.get('from') or {}
        chat = message.get('chat') or {}
        full_name = ' '.join(
            part for part in (sender.get('first_name'), sender.get('last_name')) if part
        )
        values.update({
            'telegram_user_id': sender.get('id') or False,
            'telegram_username': sender.get('username') or '',
            'telegram_user_name': full_name,
            'telegram_chat_id': chat.get('id') or False,
            'telegram_chat_type': chat.get('type') or '',
        })
        return values

    @api.model
    def create_from_telegram(self, payload):
        """Create a draft quotation from a Telegram order payload.

        The sale order is created as the Telegram user, so the document log
        shows that user as the creator. A chatter note records the source.
        """
        if not isinstance(payload, dict):
            raise UserError(_('Order data must be a JSON object.'))

        customer_name = self._telegram_pick(payload, ('customer_name', 'customer name', 'customer'))
        product_name = self._telegram_pick(payload, ('product_name', 'product name', 'product'))
        quantity_raw = self._telegram_pick(payload, ('quantity', 'qty'))
        price_raw = self._telegram_pick(payload, ('unit_price', 'unit price', 'price'))
        note = self._telegram_pick(payload, ('note',))

        if not customer_name or not str(customer_name).strip():
            raise UserError(_('Customer name is required.'))
        if not product_name or not str(product_name).strip():
            raise UserError(_('Product name is required.'))
        if quantity_raw is None:
            raise UserError(_('Quantity is required.'))
        if price_raw is None:
            raise UserError(_('Unit price is required.'))

        customer_name = str(customer_name).strip()
        product_name = str(product_name).strip()
        quantity = self._telegram_float(quantity_raw, _('Quantity'))
        unit_price = self._telegram_float(price_raw, _('Unit price'))
        if quantity <= 0:
            raise UserError(_('Quantity must be greater than zero.'))
        if unit_price < 0:
            raise UserError(_('Unit price cannot be negative.'))
        note = '' if note is None else str(note).strip()

        partner = self.env['res.partner'].sudo().search([
            ('name', '=', customer_name),
        ], limit=1, order='id')
        if not partner:
            partner = self.env['res.partner'].sudo().create({'name': customer_name})

        product = self.env['product.product'].sudo().search([
            ('name', '=', product_name),
        ], limit=1, order='id')
        if not product:
            product = self.env['product.product'].sudo().create({
                'name': product_name,
                'type': 'service',
                'list_price': unit_price,
                'sale_ok': True,
                'taxes_id': [(6, 0, [])],
                'supplier_taxes_id': [(6, 0, [])],
            })

        telegram_user = self.env.ref('telegram_sale.user_telegram_bot')
        order_vals = {
            'partner_id': partner.id,
            'user_id': telegram_user.id,
            'origin': 'Telegram',
            'telegram_created': True,
            'order_line': [(0, 0, {
                'product_id': product.id,
                'name': product_name,
                'product_uom_qty': quantity,
                'price_unit': unit_price,
            })],
        }
        if note:
            order_vals['note'] = note

        # with_user clears superuser mode, so create_uid is the Telegram user.
        order = self.with_user(telegram_user).create(order_vals)
        line_vals = {
            'price_unit': unit_price,
            'technical_price_unit': 0.0,
            'discount': 0.0,
            'tax_ids': [(5, 0, 0)],
        }
        try:
            order.order_line.write(line_vals)
        except AccessError:
            order.order_line.sudo().write(line_vals)

        body = _('Quotation created via Telegram for customer %s.', customer_name)
        if note:
            body = '%s\n%s' % (body, note)
        body = self._append_telegram_sender(body, payload)
        try:
            order.message_post(
                body=body,
                message_type='comment',
                subtype_xmlid='mail.mt_note',
            )
        except AccessError:
            order.sudo().message_post(
                body=body,
                author_id=telegram_user.partner_id.id,
                message_type='comment',
                subtype_xmlid='mail.mt_note',
            )
        order.invalidate_recordset(['amount_untaxed', 'amount_tax', 'amount_total'])
        return order

    def _append_telegram_sender(self, body, payload):
        user_name = self._telegram_pick(payload, ('telegram_user_name',))
        username = self._telegram_pick(payload, ('telegram_username',))
        user_id = self._telegram_pick(payload, ('telegram_user_id',))
        chat_id = self._telegram_pick(payload, ('telegram_chat_id',))
        chat_type = self._telegram_pick(payload, ('telegram_chat_type',))
        if not any((user_name, username, user_id, chat_id)):
            return body
        who = user_name or _('Unknown')
        if username:
            who = '%s (@%s)' % (who, username)
        if user_id:
            who = '%s, id %s' % (who, user_id)
        body = '%s\n%s' % (body, _('Telegram user: %s', who))
        if chat_id:
            chat_label = '%s (%s)' % (chat_id, chat_type) if chat_type else str(chat_id)
            body = '%s\n%s' % (body, _('Telegram chat: %s', chat_label))
        return body
