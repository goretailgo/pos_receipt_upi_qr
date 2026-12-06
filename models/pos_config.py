# -*- coding: utf-8 -*-
from datetime import datetime, timedelta

import pytz

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

from .pos_upi_account import MAX_UPI_ACCOUNTS


class PosConfig(models.Model):
    _inherit = 'pos.config'

    # ---- Original single-UPI fields (unchanged) ----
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

    # ---- Multi-UPI rotation (only used when upi_multi_enabled is True) ----
    upi_multi_enabled = fields.Boolean(
        string='Multiple UPI Rotation',
        default=False,
        help='Use up to 5 UPI numbers with acceptance limits and automatic QR switching.',
    )
    upi_account_ids = fields.One2many('pos.upi.account', 'config_id', string='UPI Numbers')
    upi_limit_period = fields.Selection([
        ('daily', 'Daily (resets every midnight)'),
        ('monthly', 'Monthly (resets on the 1st)'),
        ('none', 'Never (reset manually)'),
    ], string='Limit Period', default='daily', required=True)
    upi_alert_percent = fields.Integer(
        string='Switch At (%)', default=90,
        help='When a UPI number reaches this % of its limit, POS is notified and the QR switches to the next number.',
    )
    upi_count_method_ids = fields.Many2many(
        'pos.payment.method', 'pos_config_upi_count_method_rel', 'config_id', 'method_id',
        string='Count Payments Of',
        help='Only amounts paid with these payment methods count against the UPI limit. '
             'Leave empty to count the full order total of every receipt that carries the UPI QR.',
    )
    upi_current_account_id = fields.Many2one('pos.upi.account', string='Current UPI', copy=False)
    upi_usage_reset_at = fields.Datetime(string='Usage Reset At', copy=False)

    @api.constrains('upi_alert_percent')
    def _check_upi_alert_percent(self):
        for cfg in self:
            if cfg.upi_multi_enabled and not (1 <= (cfg.upi_alert_percent or 0) <= 100):
                raise ValidationError(_("UPI 'Switch At (%)' must be between 1 and 100."))

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _grg_upi_tz(self):
        return pytz.timezone(self.env.user.tz or self.env.context.get('tz') or 'Asia/Kolkata')

    def _grg_upi_local_start(self, kind):
        """UTC-naive datetime for the start of 'today' / 'month' in the user's timezone."""
        tz = self._grg_upi_tz()
        now_local = datetime.now(pytz.utc).astimezone(tz)
        if kind == 'daily':
            start = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
        elif kind == 'monthly':
            start = now_local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        else:
            return None
        return start.astimezone(pytz.utc).replace(tzinfo=None)

    def _grg_upi_period_start(self):
        self.ensure_one()
        start = self._grg_upi_local_start(self.upi_limit_period)
        # strictly after the manual reset (payments in the reset second belong to the old cycle)
        reset_at = self.upi_usage_reset_at and self.upi_usage_reset_at + timedelta(seconds=1)
        if reset_at and (not start or reset_at > start):
            start = reset_at
        return start

    def _grg_upi_period_key(self):
        self.ensure_one()
        now_local = datetime.now(pytz.utc).astimezone(self._grg_upi_tz())
        if self.upi_limit_period == 'daily':
            key = now_local.strftime('%Y-%m-%d')
        elif self.upi_limit_period == 'monthly':
            key = now_local.strftime('%Y-%m')
        else:
            key = 'all'
        if self.upi_usage_reset_at:
            key += '|' + fields.Datetime.to_string(self.upi_usage_reset_at)
        return key

    def _grg_upi_accounts(self):
        self.ensure_one()
        return self.sudo().upi_account_ids.filtered('active').sorted(lambda a: (a.sequence, a.id))[:MAX_UPI_ACCOUNTS]

    def _grg_upi_used_amounts(self):
        self.ensure_one()
        domain = [('config_id', '=', self.id), ('log_type', '=', 'payment'), ('account_id', '!=', False)]
        start = self._grg_upi_period_start()
        if start:
            domain.append(('date', '>=', start))
        groups = self.env['pos.upi.log'].sudo()._read_group(domain, ['account_id'], ['amount:sum'])
        return {acc.id: amount or 0.0 for acc, amount in groups}

    def _grg_upi_near_full(self, acc, used):
        if not acc.limit_amount:
            return False
        return used.get(acc.id, 0.0) >= acc.limit_amount * (self.upi_alert_percent or 90) / 100.0

    def _grg_upi_next_eligible(self, accounts, used, from_acc):
        """Next account after from_acc (circular, 1→5→1) that is below the alert %."""
        ids = accounts.ids
        n = len(ids)
        idx = ids.index(from_acc.id) if from_acc and from_acc.id in ids else -1
        for step in range(1, n + 1):
            acc = accounts[(idx + step) % n]
            if not self._grg_upi_near_full(acc, used):
                return acc
        return self.env['pos.upi.account']

    def _grg_upi_fmt(self, amount):
        return "₹{:,.2f}".format(amount or 0.0)

    def _grg_upi_evaluate(self):
        """Create alert logs and move the current-UPI pointer if needed."""
        self.ensure_one()
        cfg = self.sudo()
        Log = self.env['pos.upi.log'].sudo()
        accounts = cfg._grg_upi_accounts()
        if not accounts:
            if cfg.upi_current_account_id:
                cfg.upi_current_account_id = False
            return
        used = cfg._grg_upi_used_amounts()
        start = cfg._grg_upi_period_start()
        pct = cfg.upi_alert_percent or 90

        def _logged(log_type, account=None):
            dom = [('config_id', '=', cfg.id), ('log_type', '=', log_type)]
            if account is not None:
                dom.append(('account_id', '=', account.id if account else False))
            if start:
                dom.append(('date', '>=', start))
            return bool(Log.search_count(dom, limit=1))

        # 1) one alert per account per period when it crosses the alert %
        for acc in accounts:
            if cfg._grg_upi_near_full(acc, used) and not _logged('alert', acc):
                u = used.get(acc.id, 0.0)
                Log.create({
                    'config_id': cfg.id, 'account_id': acc.id, 'upi_id': acc.upi_id, 'log_type': 'alert',
                    'amount': u,
                    'message': _("%(name)s reached %(p)s%% of limit (%(u)s / %(l)s)",
                                 name=acc.name, p=int(u / acc.limit_amount * 100), u=cfg._grg_upi_fmt(u),
                                 l=cfg._grg_upi_fmt(acc.limit_amount)),
                })

        # 2) pointer
        current = cfg.upi_current_account_id
        if current not in accounts:
            current = accounts.filtered(lambda a: not cfg._grg_upi_near_full(a, used))[:1] or accounts[:1]
            cfg.upi_current_account_id = current
        if cfg._grg_upi_near_full(current, used):
            nxt = cfg._grg_upi_next_eligible(accounts, used, current)
            if nxt and nxt != current:
                cfg.upi_current_account_id = nxt
                Log.create({
                    'config_id': cfg.id, 'account_id': nxt.id, 'upi_id': nxt.upi_id, 'log_type': 'switch',
                    'message': _("QR switched from %(a)s to %(b)s", a=current.name, b=nxt.name),
                })
            elif not nxt and not _logged('blocked'):
                Log.create({
                    'config_id': cfg.id, 'log_type': 'blocked',
                    'message': _("All UPI numbers have reached %(p)s%% of their limit", p=pct),
                })

    # ------------------------------------------------------------------
    # RPC used by the POS frontend
    # ------------------------------------------------------------------
    def grg_upi_get_state(self):
        self.ensure_one()
        cfg = self.sudo()
        enabled = bool(cfg.show_upi_qr and cfg.upi_multi_enabled)
        if enabled:
            cfg._grg_upi_evaluate()
        # always report real usage, so a POS tab with cached settings can never over-fill a number
        used = cfg._grg_upi_used_amounts()
        accounts = []
        for acc in cfg._grg_upi_accounts():
            u = used.get(acc.id, 0.0)
            accounts.append({
                'id': acc.id,
                'sequence': acc.sequence,
                'name': acc.name,
                'upi_id': (acc.upi_id or '').strip(),
                'merchant_name': acc.merchant_name or cfg.upi_merchant_name or '',
                'limit': acc.limit_amount or 0.0,
                'used': u,
                'percent': round(u / acc.limit_amount * 100.0, 1) if acc.limit_amount else 0.0,
            })
        return {
            'enabled': enabled,
            'period': cfg.upi_limit_period,
            'period_key': cfg._grg_upi_period_key(),
            'alert_percent': cfg.upi_alert_percent or 90,
            'count_method_ids': cfg.upi_count_method_ids.ids,
            'current_account_id': cfg.upi_current_account_id.id or False,
            'merchant_name': cfg.upi_merchant_name or '',
            'accounts': accounts,
        }

    def grg_upi_register_payments(self, entries):
        """entries: [{uuid, order_ref, amount, account_id, upi_id, date}] — idempotent per order uuid."""
        self.ensure_one()
        cfg = self.sudo()
        Log = self.env['pos.upi.log'].sudo()
        Account = self.env['pos.upi.account'].sudo().with_context(active_test=False)
        now = fields.Datetime.now()
        for e in entries or []:
            uuid = e.get('uuid')
            try:
                amount = float(e.get('amount') or 0.0)
            except (TypeError, ValueError):
                amount = 0.0
            if not uuid or amount <= 0:
                continue
            if Log.search_count([('config_id', '=', cfg.id), ('order_uuid', '=', uuid),
                                 ('log_type', '=', 'payment')], limit=1):
                continue
            acc = Account.browse(int(e.get('account_id') or 0)).exists()
            if not acc or acc.config_id != cfg:
                acc = Account.search([('config_id', '=', cfg.id), ('upi_id', '=', e.get('upi_id') or '')], limit=1)
            date = now
            if e.get('date'):
                try:
                    date = min(fields.Datetime.to_datetime(e['date']), now)
                except Exception:
                    date = now
            Log.create({
                'config_id': cfg.id,
                'account_id': acc.id or False,
                'upi_id': acc.upi_id or e.get('upi_id') or '',
                'log_type': 'payment',
                'order_uuid': uuid,
                'order_ref': e.get('order_ref') or '',
                'amount': amount,
                'date': date,
                'user_id': self.env.uid,
            })
        return cfg.grg_upi_get_state()

    def grg_upi_get_logs(self, period='today', account_id=False, limit=300):
        self.ensure_one()
        cfg = self.sudo()
        state = cfg.grg_upi_get_state()
        domain = [('config_id', '=', cfg.id)]
        if period == 'today':
            start = cfg._grg_upi_local_start('daily')
        elif period == 'month':
            start = cfg._grg_upi_local_start('monthly')
        elif period == 'period':
            start = cfg._grg_upi_period_start()
        else:
            start = None
        if start:
            domain.append(('date', '>=', start))
        if account_id:
            domain.append(('account_id', '=', int(account_id)))
        Log = self.env['pos.upi.log'].sudo()
        tz_name = self._grg_upi_tz().zone
        logs = []
        for log in Log.search(domain, limit=int(limit or 300)):
            local_dt = fields.Datetime.context_timestamp(self.with_context(tz=tz_name), log.date)
            logs.append({
                'id': log.id,
                'date': local_dt.strftime('%d-%m-%Y %I:%M %p'),
                'type': log.log_type,
                'type_label': dict(log._fields['log_type'].selection).get(log.log_type, log.log_type),
                'upi_name': log.account_id.name or '',
                'upi_id': log.upi_id or '',
                'order_ref': log.order_ref or '',
                'amount': log.amount or 0.0,
                'message': log.message or '',
                'user': log.user_id.name or '',
            })
        pay_domain = domain + [('log_type', '=', 'payment')]
        summary = []
        total_amount = 0.0
        total_count = 0
        for acc, count, amount in Log._read_group(pay_domain, ['account_id'], ['__count', 'amount:sum']):
            summary.append({
                'account_id': acc.id or False,
                'name': acc.name or _('Unknown'),
                'upi_id': acc.upi_id or '',
                'count': count,
                'amount': amount or 0.0,
            })
            total_amount += amount or 0.0
            total_count += count
        return {
            'state': state,
            'logs': logs,
            'summary': summary,
            'total_amount': total_amount,
            'total_count': total_count,
        }

    def action_grg_upi_reset_usage(self):
        for cfg in self.sudo():
            cfg.upi_usage_reset_at = fields.Datetime.now()
            accounts = cfg._grg_upi_accounts()
            cfg.upi_current_account_id = accounts[:1]
            self.env['pos.upi.log'].sudo().create({
                'config_id': cfg.id, 'log_type': 'reset',
                'message': _("UPI usage counters reset manually by %s", self.env.user.name),
            })
        return True
