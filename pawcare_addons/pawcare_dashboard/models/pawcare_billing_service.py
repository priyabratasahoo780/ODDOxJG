# -*- coding: utf-8 -*-
import csv
import io
import re
from datetime import date, datetime
import pytz
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError

_LOCK_BILL_PAY = 0x50425059  # 'PBPY'
_LOCK_BILL_REF = 0x50425246  # 'PBRF'
_ALLOWED_SERVICE_TYPES = {'consultation', 'vaccination', 'grooming', 'boarding', 'pharmacy', 'package', 'membership', 'other'}
_ALLOWED_METHODS = {'cash', 'upi', 'card', 'bank', 'other'}
_ALLOWED_PERIODS = {'daily', 'weekly', 'monthly'}


def _csv_safe(val):
    s = str(val if val is not None else '')
    if s and s[0] in ('=', '+', '-', '@', '\t', '\r'):
        return "'" + s
    return s


class PawcareBillingServiceApi(models.AbstractModel):
    _name = 'pawcare.billing.service.api'
    _description = 'PawCare Billing & Payments 2-Page ORM Service (native Odoo Accounting)'

    def _local_today(self):
        tz_name = self.env.user.tz or self.env.context.get('tz') or 'Asia/Kolkata'
        try:
            tz = pytz.timezone(tz_name)
        except Exception:
            tz = pytz.timezone('Asia/Kolkata')
        return datetime.now(tz).date()

    def _can_bill(self):
        user = self.env.user
        return (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
            or user.has_group('pawcare_core.group_pawcare_front_desk')
            or user.has_group('account.group_account_invoice')
            or user.has_group('account.group_account_manager')
        )

    def _can_post_or_refund(self):
        user = self.env.user
        return (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
            or user.has_group('account.group_account_invoice')
            or user.has_group('account.group_account_manager')
        )

    def _check_bill_access(self):
        if not self._can_bill():
            raise AccessError(_('You are not authorized to access Billing & Payments records.'))

    def _check_post_or_refund_access(self):
        if not self._can_post_or_refund():
            raise AccessError(_('Only Clinic Managers or Accounting staff can post invoices, cancel documents, or issue credit notes.'))

    def _safe_int(self, val, label='value'):
        if val in (None, False, '', 'all'):
            return 0
        try:
            return int(val)
        except (ValueError, TypeError):
            raise ValidationError(_('Invalid numeric %(label)s.', label=label))

    def _safe_float(self, val, label='amount'):
        try:
            return float(val)
        except (ValueError, TypeError):
            raise ValidationError(_('Invalid numeric %(label)s.', label=label))

    def _safe_date(self, val, label='date'):
        if not val:
            return False
        if isinstance(val, date):
            return val
        try:
            d = fields.Date.from_string(str(val).strip())
        except Exception:
            raise ValidationError(_('Invalid %(label)s format. Expected YYYY-MM-DD.', label=label))
        if not d:
            raise ValidationError(_('Invalid %(label)s format. Expected YYYY-MM-DD.', label=label))
        return d

    def _get_customer_move(self, move_id):
        mid = self._safe_int(move_id, 'invoice ID')
        move = self.env['account.move'].sudo().browse(mid).exists()
        if not move or move.move_type not in ('out_invoice', 'out_refund') or move.company_id != self.env.company:
            raise UserError(_('Customer invoice not found.'))
        return move

    def _compute_display_status(self, m, today=None):
        today = today or self._local_today()
        if m.move_type == 'out_refund':
            return ('credit_note', 'Credit Note') if m.state != 'cancel' else ('cancelled', 'Cancelled')
        if m.state == 'cancel':
            return ('cancelled', 'Cancelled')
        if m.state == 'draft':
            return ('draft', 'Draft')
        if m.payment_state in ('paid', 'in_payment'):
            return ('paid', 'Paid')
        if m.payment_state == 'reversed':
            return ('credit_note', 'Refunded')
        if m.payment_state == 'partial':
            if m.invoice_date_due and m.invoice_date_due < today:
                return ('overdue', 'Overdue (Partial)')
            return ('partial', 'Partially Paid')
        if m.invoice_date_due and m.invoice_date_due < today:
            return ('overdue', 'Overdue')
        return ('posted', 'Posted')

    def _serialize_move(self, m, today=None):
        st_code, st_label = self._compute_display_status(m, today)
        total = m.amount_total or 0.0
        residual = m.amount_residual or 0.0
        paid = max(total - residual, 0.0) if m.state == 'posted' else 0.0
        srv_map = dict(m._fields['pawcare_service_type'].selection)
        return {
            'id': m.id,
            'name': m.name if m.name and m.name != '/' else f'DRAFT-{m.id}',
            'move_type': m.move_type,
            'partner_id': m.partner_id.id if m.partner_id else False,
            'partner_name': m.partner_id.name if m.partner_id else '—',
            'pet_id': m.pawcare_pet_id.id if m.pawcare_pet_id else False,
            'pet_name': m.pawcare_pet_id.name if m.pawcare_pet_id else '—',
            'service_type': m.pawcare_service_type or 'other',
            'service_type_label': srv_map.get(m.pawcare_service_type or '', 'General'),
            'source_ref': m.pawcare_source_ref or '',
            'invoice_date': str(m.invoice_date) if m.invoice_date else '',
            'due_date': str(m.invoice_date_due) if m.invoice_date_due else '',
            'amount_untaxed': round(m.amount_untaxed or 0.0, 2),
            'amount_tax': round(m.amount_tax or 0.0, 2),
            'amount_total': round(total, 2),
            'amount_paid': round(paid, 2),
            'amount_residual': round(residual, 2),
            'state': m.state,
            'payment_state': m.payment_state,
            'status': st_code,
            'status_label': st_label,
        }

    @api.model
    def get_dashboard_data(self, period='monthly', search='', status='all', payment_method='all', date_from='', date_to='', sort_by='invoice_date', sort_dir='desc', page=1, page_size=10):
        self._check_bill_access()
        if period not in _ALLOWED_PERIODS:
            period = 'monthly'
        Move = self.env['account.move'].sudo()
        Payment = self.env['account.payment'].sudo()
        today = self._local_today()

        domain = [
            ('move_type', 'in', ('out_invoice', 'out_refund')),
            ('company_id', '=', self.env.company.id),
        ]
        dt_from = self._safe_date(date_from, 'start date')
        dt_to = self._safe_date(date_to, 'end date')
        if dt_from and dt_to and dt_to < dt_from:
            raise ValidationError(_('End date cannot be earlier than start date.'))
        if dt_from:
            domain.append(('invoice_date', '>=', dt_from))
        if dt_to:
            domain.append(('invoice_date', '<=', dt_to))
        q = (search or '').strip()
        if q:
            domain += ['|', '|', ('name', 'ilike', q), ('partner_id.name', 'ilike', q), ('pawcare_pet_id.name', 'ilike', q)]

        all_moves = Move.search(domain, order='invoice_date desc, id desc')
        posted_inv = all_moves.filtered(lambda m: m.move_type == 'out_invoice' and m.state == 'posted')
        posted_ref = all_moves.filtered(lambda m: m.move_type == 'out_refund' and m.state == 'posted')

        gross_invoiced = sum(posted_inv.mapped('amount_total'))
        total_refunds = sum(posted_ref.mapped('amount_total'))
        total_revenue = gross_invoiced - total_refunds
        amount_collected = sum(max((m.amount_total or 0.0) - (m.amount_residual or 0.0), 0.0) for m in posted_inv)
        pending_payments = sum(m.amount_residual for m in posted_inv if (m.amount_residual or 0.0) > 0)
        overdue_moves = posted_inv.filtered(lambda m: m.payment_state not in ('paid', 'in_payment', 'reversed') and m.invoice_date_due and m.invoice_date_due < today)
        partial_moves = posted_inv.filtered(lambda m: m.payment_state == 'partial')

        # Net revenue chart (posted invoices minus posted credit notes)
        rev_buckets = {}
        def _bucket(d):
            if period == 'daily':
                return d.strftime('%Y-%m-%d'), d.strftime('%d %b')
            if period == 'weekly':
                iso_y, iso_w, _ = d.isocalendar()
                return f'{iso_y}-W{iso_w:02d}', f'W{iso_w} {iso_y}'
            return d.strftime('%Y-%m'), d.strftime('%b %Y')

        for m in posted_inv:
            key, lbl = _bucket(m.invoice_date or today)
            rev_buckets.setdefault(key, {'key': key, 'label': lbl, 'amount': 0.0})
            rev_buckets[key]['amount'] += (m.amount_total or 0.0)
        for r in posted_ref:
            key, lbl = _bucket(r.invoice_date or today)
            rev_buckets.setdefault(key, {'key': key, 'label': lbl, 'amount': 0.0})
            rev_buckets[key]['amount'] -= (r.amount_total or 0.0)

        rev_list = sorted(rev_buckets.values(), key=lambda x: x['key'])[-8:]
        max_rev = max((abs(r['amount']) for r in rev_list), default=1.0) or 1.0
        for r in rev_list:
            r['amount'] = round(r['amount'], 2)
            r['pct'] = max(round((max(r['amount'], 0.0) / max_rev) * 100), 0)

        # Payments — strictly confirmed/valid payments (exclude draft, canceled, rejected)
        pay_domain = [
            ('payment_type', '=', 'inbound'),
            ('partner_type', '=', 'customer'),
            ('company_id', '=', self.env.company.id),
            ('state', 'not in', ('draft', 'canceled', 'rejected')),
        ]
        if dt_from:
            pay_domain.append(('date', '>=', dt_from))
        if dt_to:
            pay_domain.append(('date', '<=', dt_to))
        if payment_method and payment_method != 'all':
            if payment_method not in _ALLOWED_METHODS:
                raise ValidationError(_('Invalid payment method filter.'))
            pay_domain.append(('pawcare_method_label', '=', payment_method))
        payments = Payment.search(pay_domain, order='date desc, id desc')
        method_labels = dict(Payment._fields['pawcare_method_label'].selection)
        method_buckets = {}
        for p in payments:
            mk = p.pawcare_method_label or 'other'
            lbl = method_labels.get(mk, mk.title())
            method_buckets[lbl] = method_buckets.get(lbl, 0.0) + (p.amount or 0.0)
        total_pay_amt = sum(method_buckets.values()) or 1.0
        method_chart = [
            {'label': k, 'amount': round(v, 2), 'pct': round((v / total_pay_amt) * 100)}
            for k, v in sorted(method_buckets.items(), key=lambda x: x[1], reverse=True)
        ]

        serialized_all = [self._serialize_move(m, today) for m in all_moves]
        st_buckets = {}
        for r in serialized_all:
            st_buckets[r['status_label']] = st_buckets.get(r['status_label'], 0) + 1
        total_cnt = len(serialized_all) or 1
        status_chart = [
            {'label': k, 'count': v, 'pct': round((v / total_cnt) * 100)}
            for k, v in sorted(st_buckets.items(), key=lambda x: x[1], reverse=True)
        ]

        rows = serialized_all
        if status and status != 'all':
            rows = [r for r in rows if r['status'] == status]

        sort_map = {
            'name': lambda r: r['name'],
            'partner_name': lambda r: (r['partner_name'] or '').lower(),
            'invoice_date': lambda r: r['invoice_date'] or '',
            'due_date': lambda r: r['due_date'] or '',
            'amount_total': lambda r: r['amount_total'],
            'amount_residual': lambda r: r['amount_residual'],
        }
        rows.sort(key=sort_map.get(sort_by, sort_map['invoice_date']), reverse=(sort_dir == 'desc'))

        total = len(rows)
        page_num = max(self._safe_int(page, 'page') or 1, 1)
        size_num = min(max(self._safe_int(page_size, 'page size') or 10, 1), 500)
        total_pages = max((total + size_num - 1) // size_num, 1)
        page_num = min(page_num, total_pages)
        start = (page_num - 1) * size_num

        recent_tx = [{
            'id': p.id,
            'name': p.name or f'PAY-{p.id}',
            'partner_name': p.partner_id.name if p.partner_id else '—',
            'date': str(p.date) if p.date else '',
            'amount': round(p.amount or 0.0, 2),
            'method': method_labels.get(p.pawcare_method_label or 'cash', 'Cash'),
            'tx_ref': p.pawcare_tx_ref or '',
            'state': p.state,
        } for p in payments[:6]]

        return {
            'today': str(today),
            'can_bill': self._can_bill(),
            'can_post_or_refund': self._can_post_or_refund(),
            'kpis': {
                'total_revenue': round(total_revenue, 2),
                'amount_collected': round(amount_collected, 2),
                'pending_payments': round(pending_payments, 2),
                'overdue_count': len(overdue_moves),
                'overdue_amount': round(sum(overdue_moves.mapped('amount_residual')), 2),
                'partial_count': len(partial_moves),
                'partial_amount': round(sum(partial_moves.mapped('amount_residual')), 2),
                'refund_count': len(posted_ref),
                'refund_amount': round(total_refunds, 2),
            },
            'revenue_chart': rev_list,
            'method_chart': method_chart,
            'status_chart': status_chart,
            'recent_transactions': recent_tx,
            'overdue_alerts': [self._serialize_move(m, today) for m in overdue_moves[:5]],
            'rows': rows[start:start + size_num],
            'pagination': {'page': page_num, 'page_size': size_num, 'total_records': total, 'total_pages': total_pages},
        }

    @api.model
    def get_invoice_details(self, move_id=False):
        self._check_bill_access()
        Move = self.env['account.move'].sudo()
        today = self._local_today()
        recent_list = Move.search([
            ('move_type', 'in', ('out_invoice', 'out_refund')),
            ('company_id', '=', self.env.company.id),
        ], order='invoice_date desc, id desc', limit=20)
        move = self._get_customer_move(move_id) if move_id else (recent_list[:1] if recent_list else False)
        if not move:
            return {
                'today': str(today),
                'can_bill': self._can_bill(),
                'can_post_or_refund': self._can_post_or_refund(),
                'invoices_list': [],
                'invoice': None,
                'lines': [],
                'tax_breakdown': [],
                'payments': [],
                'refunds': [],
                'activity': [],
            }

        lines = []
        discount_total = 0.0
        for ln in move.invoice_line_ids.filtered(lambda l: l.display_type == 'product'):
            gross = (ln.quantity or 0.0) * (ln.price_unit or 0.0)
            discount_total += gross * ((ln.discount or 0.0) / 100.0)
            lines.append({
                'id': ln.id,
                'product_id': ln.product_id.id if ln.product_id else False,
                'product_name': ln.product_id.name if ln.product_id else 'Service',
                'description': ln.name or '',
                'quantity': round(ln.quantity or 0.0, 2),
                'price_unit': round(ln.price_unit or 0.0, 2),
                'discount': round(ln.discount or 0.0, 2),
                'tax_ids': ln.tax_ids.ids,
                'tax_names': ', '.join(ln.tax_ids.mapped('name')) or 'No Tax',
                'price_subtotal': round(ln.price_subtotal or 0.0, 2),
                'price_total': round(ln.price_total or 0.0, 2),
            })

        tax_breakdown = [{
            'label': tln.tax_line_id.name,
            'amount': round(abs(tln.balance), 2),
        } for tln in move.line_ids.filtered(lambda l: l.tax_line_id)]

        payments = []
        widget = move.invoice_payments_widget
        if isinstance(widget, dict):
            for item in widget.get('content') or []:
                pid = item.get('account_payment_id')
                tx_ref = ''
                method = item.get('journal_name') or 'Payment'
                rec_by = ''
                if pid:
                    pay = self.env['account.payment'].sudo().browse(pid).exists()
                    if pay:
                        tx_ref = pay.pawcare_tx_ref or ''
                        method = dict(pay._fields['pawcare_method_label'].selection).get(pay.pawcare_method_label or '', method)
                        rec_by = pay.pawcare_received_by_id.name if pay.pawcare_received_by_id else ''
                payments.append({
                    'id': item.get('move_id') or pid or len(payments) + 1,
                    'date': str(item.get('date') or ''),
                    'amount': round(float(item.get('amount') or 0.0), 2),
                    'method': method,
                    'ref': item.get('ref') or tx_ref or '',
                    'received_by': rec_by,
                })

        refunds_recs = Move.search([('reversed_entry_id', '=', move.id), ('company_id', '=', self.env.company.id)], order='id desc')
        refunds = [self._serialize_move(r, today) for r in refunds_recs]

        msgs = self.env['mail.message'].sudo().search([
            ('model', '=', 'account.move'),
            ('res_id', '=', move.id),
            ('message_type', 'in', ('comment', 'notification')),
        ], order='date desc', limit=20)
        activity = []
        for msg in msgs:
            clean = re.sub(r'<[^>]+>', '', msg.body or '').strip()
            if clean:
                activity.append({
                    'id': msg.id,
                    'date': fields.Datetime.to_string(msg.date)[:16] if msg.date else '',
                    'author': msg.author_id.name if msg.author_id else 'System',
                    'body': clean,
                })

        inv_data = self._serialize_move(move, today)
        inv_data['discount_total'] = round(discount_total, 2)
        inv_data['notes'] = move.pawcare_notes or move.narration or ''

        return {
            'today': str(today),
            'can_bill': self._can_bill(),
            'can_post_or_refund': self._can_post_or_refund(),
            'invoices_list': [self._serialize_move(m, today) for m in recent_list],
            'invoice': inv_data,
            'lines': lines,
            'tax_breakdown': tax_breakdown,
            'payments': payments,
            'refunds': refunds,
            'activity': activity,
        }

    @api.model
    def get_form_lookups(self):
        self._check_bill_access()
        parents = self.env['res.partner'].search([('is_pet_parent', '=', True)], order='name', limit=200)
        pets = self.env['pawcare.pet'].search([('active', '=', True)], order='name', limit=300)
        products = self.env['product.product'].search([('sale_ok', '=', True), ('active', '=', True)], order='name', limit=200)
        taxes = self.env['account.tax'].sudo().search([('type_tax_use', '=', 'sale'), ('company_id', '=', self.env.company.id)], order='name')
        journals = self.env['account.journal'].sudo().search([('type', 'in', ('bank', 'cash')), ('company_id', '=', self.env.company.id)], order='type, name')
        return {
            'parents': [{'id': p.id, 'name': p.name} for p in parents],
            'pets': [{'id': pt.id, 'name': pt.name, 'parent_id': pt.partner_id.id if pt.partner_id else False} for pt in pets],
            'products': [{
                'id': pr.id,
                'name': pr.name,
                'price': pr.list_price or 0.0,
                'tax_ids': pr.taxes_id.filtered(lambda t: t.company_id == self.env.company).ids,
            } for pr in products],
            'taxes': [{'id': t.id, 'name': t.name, 'amount': t.amount} for t in taxes],
            'journals': [{'id': j.id, 'name': j.name, 'type': j.type} for j in journals],
        }

    @api.model
    def save_invoice(self, vals, move_id=False):
        self._check_bill_access()
        if not isinstance(vals, dict):
            raise ValidationError(_('Invalid invoice payload.'))
        partner_id = self._safe_int(vals.get('partner_id'), 'customer ID')
        if not partner_id:
            raise ValidationError(_('Customer / Pet Parent is required.'))
        partner = self.env['res.partner'].browse(partner_id).exists()
        if not partner:
            raise ValidationError(_('Selected customer not found.'))

        pet_id = self._safe_int(vals.get('pet_id'), 'pet ID') or False
        if pet_id:
            pet = self.env['pawcare.pet'].browse(pet_id).exists()
            if not pet:
                raise ValidationError(_('Selected pet not found.'))
            if pet.partner_id != partner:
                raise ValidationError(_('Selected pet does not belong to this Pet Parent.'))

        service_type = vals.get('service_type') or 'other'
        if service_type not in _ALLOWED_SERVICE_TYPES:
            raise ValidationError(_('Invalid service type.'))

        today = self._local_today()
        inv_date = self._safe_date(vals.get('invoice_date'), 'invoice date') or today
        due_date = self._safe_date(vals.get('due_date'), 'due date') or inv_date
        if due_date < inv_date:
            raise ValidationError(_('Due date cannot be earlier than the invoice date.'))

        raw_lines = [l for l in (vals.get('lines') or []) if l.get('description') or l.get('product_id')]
        if not raw_lines:
            raise ValidationError(_('Add at least one invoice line item.'))

        Tax = self.env['account.tax'].sudo()
        Product = self.env['product.product']
        inv_lines = []
        for l in raw_lines:
            qty = self._safe_float(l.get('quantity') or 0.0, 'quantity')
            price = self._safe_float(l.get('price_unit') or 0.0, 'unit price')
            disc = self._safe_float(l.get('discount') or 0.0, 'discount')
            if qty <= 0:
                raise ValidationError(_('Line quantity must be greater than zero.'))
            if price < 0:
                raise ValidationError(_('Unit price cannot be negative.'))
            if disc < 0 or disc > 100:
                raise ValidationError(_('Discount percentage must be between 0 and 100.'))
            prod_id = self._safe_int(l.get('product_id'), 'product ID') or False
            if prod_id and not Product.browse(prod_id).exists():
                raise ValidationError(_('Selected product on invoice line was not found.'))
            tax_id = self._safe_int(l.get('tax_id'), 'tax ID') or False
            if tax_id:
                tax = Tax.browse(tax_id).exists()
                if not tax or tax.type_tax_use != 'sale' or tax.company_id != self.env.company:
                    raise ValidationError(_('Selected tax is invalid for customer invoices.'))
            inv_lines.append((0, 0, {
                'product_id': prod_id,
                'name': (l.get('description') or 'Clinic Service').strip(),
                'quantity': qty,
                'price_unit': price,
                'discount': disc,
                'tax_ids': [(6, 0, [tax_id])] if tax_id else [(5, 0, 0)],
            }))

        clean = {
            'move_type': 'out_invoice',
            'partner_id': partner.id,
            'pawcare_pet_id': pet_id,
            'pawcare_service_type': service_type,
            'pawcare_source_ref': (vals.get('source_ref') or '').strip() or False,
            'pawcare_notes': (vals.get('notes') or '').strip() or False,
            'invoice_date': inv_date,
            'invoice_date_due': due_date,
        }
        if move_id:
            move = self._get_customer_move(move_id)
            if move.state != 'draft':
                raise UserError(_('Only draft invoices can be edited.'))
            move.invoice_line_ids.unlink()
            clean['invoice_line_ids'] = inv_lines
            move.write(clean)
        else:
            clean['invoice_line_ids'] = inv_lines
            move = self.env['account.move'].sudo().create(clean)
        return {'ok': True, 'move_id': move.id}

    @api.model
    def post_invoice(self, move_id):
        self._check_post_or_refund_access()
        move = self._get_customer_move(move_id)
        if move.state != 'draft':
            raise UserError(_('Only draft invoices can be posted.'))
        move.action_post()
        if 'pawcare.audit.log' in self.env:
            self.env['pawcare.audit.log'].log_event(
                'invoice_posted',
                summary=f'Invoice {move.name} posted (₹{move.amount_total:.2f})',
                target_model='account.move',
                target_res_id=move.id,
                target_name=move.name,
                new_value='posted',
            )
        return {'ok': True, 'name': move.name}

    @api.model
    def record_payment(self, move_id, vals):
        self._check_bill_access()
        if not isinstance(vals, dict):
            raise ValidationError(_('Invalid payment payload.'))
        move = self._get_customer_move(move_id)

        # Serialize concurrent payments against the same invoice to prevent overpayment races
        self.env.cr.execute("SELECT pg_advisory_xact_lock(%s, %s)", (_LOCK_BILL_PAY, move.id))
        move.invalidate_recordset(['state', 'amount_residual', 'payment_state'])

        if move.state != 'posted' or move.move_type != 'out_invoice':
            raise UserError(_('Payments can only be recorded against posted customer invoices.'))
        amount = self._safe_float(vals.get('amount') or 0.0, 'payment amount')
        if amount <= 0:
            raise ValidationError(_('Payment amount must be greater than zero.'))
        if amount > ((move.amount_residual or 0.0) + 0.01):
            raise ValidationError(_('Payment amount exceeds remaining balance of ₹%.2f.', move.amount_residual))

        method = vals.get('method') or 'cash'
        if method not in _ALLOWED_METHODS:
            raise ValidationError(_('Invalid payment method.'))

        journal_id = self._safe_int(vals.get('journal_id'), 'journal ID')
        if journal_id:
            journal = self.env['account.journal'].sudo().browse(journal_id).exists()
            if not journal or journal.type not in ('bank', 'cash') or journal.company_id != self.env.company:
                raise ValidationError(_('Invalid payment journal for this company.'))
        else:
            journal = self.env['account.journal'].sudo().search([('type', 'in', ('bank', 'cash')), ('company_id', '=', self.env.company.id)], limit=1)
            if not journal:
                raise UserError(_('No bank or cash payment journal is configured.'))

        tx_ref = (vals.get('tx_ref') or '').strip()
        if tx_ref:
            dup = self.env['account.payment'].sudo().search([
                ('pawcare_tx_ref', '=ilike', tx_ref),
                ('state', 'not in', ('canceled', 'rejected')),
            ], limit=1)
            if dup:
                raise ValidationError(_('Duplicate transaction/UTR reference "%s" already exists.', tx_ref))

        pay_date = self._safe_date(vals.get('payment_date'), 'payment date') or self._local_today()
        wiz = self.env['account.payment.register'].sudo().with_context(
            active_model='account.move',
            active_ids=move.ids,
        ).create({
            'amount': amount,
            'journal_id': journal.id,
            'payment_date': pay_date,
            'communication': tx_ref or move.name,
        })
        payments = wiz._create_payments()
        if payments:
            payments.write({
                'pawcare_method_label': method,
                'pawcare_tx_ref': tx_ref or False,
                'pawcare_received_by_id': self.env.user.id,
                'pawcare_notes': (vals.get('notes') or '').strip() or False,
            })
        move.message_post(body=_(
            'Payment of ₹%(amt).2f recorded via %(method)s (Ref: %(ref)s) by %(user)s.',
            amt=amount, method=method.upper(), ref=tx_ref or 'N/A', user=self.env.user.name,
        ))
        if 'pawcare.audit.log' in self.env:
            self.env['pawcare.audit.log'].log_event(
                'payment_recorded',
                summary=f'Payment ₹{amount:.2f} recorded on {move.name} ({method.upper()})',
                target_model='account.move',
                target_res_id=move.id,
                target_name=move.name,
                new_value=f'{amount:.2f}',
            )
        return {'ok': True}

    @api.model
    def create_credit_note(self, move_id, reason=''):
        self._check_post_or_refund_access()
        clean_reason = (reason or '').strip()
        if not clean_reason:
            raise ValidationError(_('A reason is required to issue a credit note / refund.'))
        move = self._get_customer_move(move_id)

        self.env.cr.execute("SELECT pg_advisory_xact_lock(%s, %s)", (_LOCK_BILL_REF, move.id))
        move.invalidate_recordset(['state', 'payment_state'])

        if move.state != 'posted' or move.move_type != 'out_invoice':
            raise UserError(_('Credit notes can only be created from posted customer invoices.'))
        if move.payment_state == 'reversed':
            raise UserError(_('Invoice %s has already been reversed by a credit note.', move.name))
        existing_cn = self.env['account.move'].sudo().search([
            ('reversed_entry_id', '=', move.id),
            ('state', '!=', 'cancel'),
        ], limit=1)
        if existing_cn:
            raise UserError(_('Invoice %(inv)s already has an active credit note (%(cn)s).', inv=move.name, cn=existing_cn.name))

        refunds = move._reverse_moves(default_values_list=[{
            'ref': clean_reason,
            'pawcare_notes': clean_reason,
            'invoice_date': self._local_today(),
        }])
        refund = refunds[0]
        refund.action_post()
        move.message_post(body=_('Credit Note %(cn)s issued by %(user)s. Reason: %(r)s', cn=refund.name, user=self.env.user.name, r=clean_reason))
        if 'pawcare.audit.log' in self.env:
            self.env['pawcare.audit.log'].log_event(
                'refund_issued',
                summary=f'Credit Note {refund.name} issued for {move.name}',
                target_model='account.move',
                target_res_id=move.id,
                target_name=move.name,
                new_value=refund.name,
                reason=clean_reason,
            )
        return {'ok': True, 'refund_id': refund.id, 'refund_name': refund.name}

    @api.model
    def cancel_invoice(self, move_id):
        self._check_post_or_refund_access()
        move = self._get_customer_move(move_id)
        if move.state != 'draft':
            raise UserError(_('Only draft invoices can be cancelled directly. Use a Credit Note / Refund for posted invoices.'))
        move.button_cancel()
        return {'ok': True}

    @api.model
    def get_pdf_action(self, move_id):
        self._check_bill_access()
        move = self._get_customer_move(move_id)
        return self.env.ref('account.account_invoices').report_action(move)

    @api.model
    def send_invoice_action(self, move_id):
        self._check_bill_access()
        move = self._get_customer_move(move_id)
        if move.state != 'posted':
            raise UserError(_('Only posted invoices can be sent to customers.'))
        return move.action_invoice_sent()

    @api.model
    def export_report_csv(self, date_from='', date_to='', status='all'):
        self._check_bill_access()
        data = self.get_dashboard_data(date_from=date_from, date_to=date_to, status=status, page=1, page_size=500)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(['Invoice Number', 'Pet Parent', 'Pet', 'Service', 'Invoice Date', 'Due Date', 'Subtotal', 'Tax', 'Total', 'Paid', 'Balance Due', 'Status'])
        for r in data['rows']:
            writer.writerow([
                _csv_safe(r['name']), _csv_safe(r['partner_name']), _csv_safe(r['pet_name']), _csv_safe(r['service_type_label']),
                r['invoice_date'], r['due_date'], r['amount_untaxed'], r['amount_tax'],
                r['amount_total'], r['amount_paid'], r['amount_residual'], _csv_safe(r['status_label']),
            ])
        return buf.getvalue()
