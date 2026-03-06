# -*- coding: utf-8 -*-
from odoo import fields, models

class PosConfig(models.Model):
    _inherit = 'pos.config'

    upi_id = fields.Char(
        string='UPI ID',
        help='Your UPI ID e.g. khatridesigner@upi',
    )
    upi_merchant_name = fields.Char(
        string='UPI Merchant Name',
        help='Name shown on customer UPI payment screen',
    )
    show_upi_qr = fields.Boolean(
        string='Show UPI QR Code on Receipt',
        default=False,
    )
