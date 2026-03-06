# -*- coding: utf-8 -*-
import io
from odoo import http
from odoo.http import request

class UpiQrController(http.Controller):

    @http.route('/pos/upi_qr', type='http', auth='public', methods=['GET'], csrf=False)
    def get_upi_qr(self, upi_id='', amount='0', merchant_name='Merchant', **kwargs):
        try:
            import qrcode
            upi_url = "upi://pay?pa=" + upi_id + "&pn=" + merchant_name + "&am=" + amount + "&cu=INR&tn=POS+Payment"
            qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=6, border=4)
            qr.add_data(upi_url)
            qr.make(fit=True)
            img = qr.make_image(fill_color="black", back_color="white")
            buffer = io.BytesIO()
            img.save(buffer, format='PNG')
            buffer.seek(0)
            return request.make_response(
                buffer.getvalue(),
                headers=[('Content-Type', 'image/png'), ('Cache-Control', 'no-cache')]
            )
        except Exception as e:
            return request.make_response(
                str(e),
                headers=[('Content-Type', 'text/plain')]
            )
