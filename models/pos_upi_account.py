# -*- coding: utf-8 -*-
import re

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

MAX_UPI_ACCOUNTS = 5

# NPCI-style VPA: handle@psp  (handle: letters/digits . - _ ; psp: starts with a letter, letters/digits)
UPI_ID_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{1,255}@[A-Za-z][A-Za-z0-9]{1,63}$')
# handle that is a mobile number, optionally with +91/91 and a suffix like -2 / .1
MOBILE_HANDLE_RE = re.compile(r'^(?:\+?91)?([6-9]\d{9})(?:[-._].*)?$')


class PosUpiAccount(models.Model):
    _name = 'pos.upi.account'
    _description = 'POS UPI Account (rotation)'
    _order = 'config_id, sequence, id'

    config_id = fields.Many2one('pos.config', string='Point of Sale', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='config_id.company_id', store=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(string='Label', required=True, help='Short name shown in POS, e.g. "UPI 1 - Owner PhonePe"')
    upi_id = fields.Char(string='UPI ID', required=True, help='e.g. 9XXXXXXXXX@ybl')
    merchant_name = fields.Char(string='Merchant Name', help='Leave empty to use the POS merchant name')
    limit_amount = fields.Float(string='Limit', help='Max amount this UPI may accept per limit period. 0 = no limit.')
    active = fields.Boolean(default=True)
    log_ids = fields.One2many('pos.upi.log', 'account_id', string='Logs')
    used_amount = fields.Float(string='Used', help='Amount accepted in the current limit period', compute='_compute_usage')
    usage_percent = fields.Float(string='Usage %', compute='_compute_usage')
    is_current = fields.Boolean(string='Active QR', compute='_compute_usage')

    @api.depends('limit_amount', 'config_id.upi_current_account_id')
    def _compute_usage(self):
        for acc in self:
            real = acc._origin  # the Settings form works on in-memory copies of the lines
            cfg = real.config_id
            used = cfg._grg_upi_used_amounts().get(real.id, 0.0) if real.id and cfg else 0.0
            acc.used_amount = used
            acc.usage_percent = (used / acc.limit_amount * 100.0) if acc.limit_amount else 0.0
            acc.is_current = bool(real.id) and cfg.upi_current_account_id.id == real.id

    @api.depends('name', 'upi_id')
    def _compute_display_name(self):
        for acc in self:
            acc.display_name = f"{acc.name or ''} ({acc.upi_id or ''})"

    @api.constrains('config_id', 'active')
    def _check_max_accounts(self):
        for config in self.mapped('config_id'):
            count = self.with_context(active_test=True).search_count([('config_id', '=', config.id)])
            if count > MAX_UPI_ACCOUNTS:
                raise ValidationError(_("You can configure a maximum of %s active UPI numbers per Point of Sale.", MAX_UPI_ACCOUNTS))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('upi_id'):
                vals['upi_id'] = vals['upi_id'].strip()
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('upi_id'):
            vals['upi_id'] = vals['upi_id'].strip()
        return super().write(vals)

    @api.model
    def _grg_upi_key(self, upi_id):
        """Identity of a UPI ID ignoring the bank/app part after '@'.
        9876543210@ybl, +919876543210@axl and 9876543210-2@paytm all give '9876543210'."""
        handle = (upi_id or '').strip().lower().split('@')[0]
        m = MOBILE_HANDLE_RE.match(handle)
        return m.group(1) if m else handle

    @api.constrains('upi_id', 'config_id')
    def _check_upi_id(self):
        for acc in self:
            upi = (acc.upi_id or '').strip()
            if not UPI_ID_RE.match(upi):
                raise ValidationError(_(
                    "'%(upi)s' is not a valid UPI ID.\n"
                    "Use the format name@bank, e.g. 9876543210@ybl or shopname@okaxis "
                    "(letters, digits, dot, hyphen or underscore before '@'; letters/digits after it; no spaces).",
                    upi=acc.upi_id or ''))
            key = self._grg_upi_key(upi)
            others = self.with_context(active_test=False).search(
                [('config_id', '=', acc.config_id.id), ('id', '!=', acc.id)])
            dup = others.filtered(lambda o: self._grg_upi_key(o.upi_id) == key)
            if dup:
                raise ValidationError(_(
                    "UPI ID '%(new)s' uses the same number/name as '%(old)s' (%(label)s), which is already added "
                    "for this Point of Sale. Each UPI number must be different.",
                    new=acc.upi_id, old=dup[0].upi_id, label=dup[0].name))

    @api.constrains('limit_amount')
    def _check_limit(self):
        for acc in self:
            if acc.limit_amount < 0:
                raise ValidationError(_("UPI acceptance limit cannot be negative."))
