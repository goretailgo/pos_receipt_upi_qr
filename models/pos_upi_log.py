# -*- coding: utf-8 -*-
from odoo import fields, models

LOG_TYPES = [
    ('payment', 'Payment'),
    ('alert', 'Limit Alert'),
    ('switch', 'QR Switched'),
    ('blocked', 'Limit Full'),
    ('reset', 'Usage Reset'),
]


class PosUpiLog(models.Model):
    _name = 'pos.upi.log'
    _description = 'POS UPI Payment / Rotation Log'
    _order = 'date desc, id desc'
    _rec_name = 'order_ref'

    date = fields.Datetime(default=fields.Datetime.now, required=True, index=True)
    config_id = fields.Many2one('pos.config', string='Point of Sale', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='config_id.company_id', store=True)
    account_id = fields.Many2one('pos.upi.account', string='UPI Account', ondelete='set null', index=True,
                                 context={'active_test': False})
    upi_id = fields.Char(string='UPI ID')
    log_type = fields.Selection(LOG_TYPES, string='Type', required=True, default='payment', index=True)
    order_uuid = fields.Char(string='Order UUID', index=True)
    order_ref = fields.Char(string='Order')
    amount = fields.Float(string='Amount')
    message = fields.Char(string='Message')
    user_id = fields.Many2one('res.users', string='User', default=lambda self: self.env.user)
