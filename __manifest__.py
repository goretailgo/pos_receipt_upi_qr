# -*- coding: utf-8 -*-
{
    'name': 'POS Receipt UPI QR Code',
    'version': '1.1.0',
    'category': 'Point of Sale',
    'summary': 'Add UPI QR Code to POS Receipt for direct payment scanning (optional multi-UPI rotation with limits & logs)',
    'author': 'Khatri Designer',
    'depends': ['point_of_sale'],
    'data': [
        'security/ir.model.access.csv',
        'views/pos_upi_views.xml',
        'views/res_config_settings_views.xml',
    ],
    'assets': {
        'point_of_sale._assets_pos': [
            'pos_receipt_qr/static/src/js/receipt_qr.js',
            'pos_receipt_qr/static/src/js/upi_multi.js',
            'pos_receipt_qr/static/src/js/upi_logs_dialog.js',
            'pos_receipt_qr/static/src/xml/receipt_qr.xml',
            'pos_receipt_qr/static/src/xml/upi_logs_dialog.xml',
        ],
    },
    'installable': True,
    'auto_install': False,
    'license': 'LGPL-3',
}
