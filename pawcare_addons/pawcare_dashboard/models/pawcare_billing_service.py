# -*- coding: utf-8 -*-
import csv
import io
import re
from datetime import date, timedelta
from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class PawcareBillingServiceApi(models.AbstractModel):
    _name = 'pawcare.billing.service.api'
    _description = 'PawCare Billing & Payments 2-Page ORM Service (native Odoo Accounting)'

    def _can_bill(self):
        return (
            self.env.user.has_group('pawcare_core.group_pawcare_front_desk')
            or self.env.user.has_group('pawcare_core.group_pawcare_manager')
            or self.env.user.has_group('account.group_account_invoice')
            or self.env.su
        )

    def _can_post_or_refund(self):
        return (
            self.env.user.has_group('pawcare_core.group_pawcare_manager')
            or self.env.user.has_group('account.group_account_invoice')
            or self.env.user.has_group('account.group_account_manager')
            or self.env.su
        )

    def _compute_display_status(self, m, today=None):
        today = today or date.today()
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
        Move = self.env['account.move']
        Payment = self.env['account.payment']
        today = date.today()

        domain = [('move_type', 'in', ('out_invoice', 'out_refund'))]
        if date_from:
            domain.append(('invoice_date', '>=', date_from))
        if date_to:
            domain.append(('invoice_date', '<=', date_to))
        q = (search or '').strip()
        if q:
            domain += ['|', '|', ('name', 'ilike', q), ('partner_id.name', 'ilike', q), ('pawcare_pet_id.name', 'ilike', q)]

        all_moves = Move.search(domain, order='invoice_date desc, id desc')
        posted_inv = all_moves.filtered(lambda m: m.move_type == 'out_invoice' and m.state == 'posted')
        posted_ref = all_moves.filtered(lambda m: m.move_type == 'out_refund' and m.state == 'posted')

        gross_invoiced = sum(posted_inv.mapped('amount_total'))
        total_refunds = sum(posted_ref.mapped('amount_total'))
        total_revenue = gross_invoiced - total_refunds
        amount_collected = sum((m.amount_total - m.amount_residual) for m in posted_inv)
        pending_payments = sum(m.amount_residual for m in posted_inv if m.amount_residual > 0)
        overdue_moves = posted_inv.filtered(lambda m: m.payment_state not in ('paid', 'in_payment', 'reversed') and m.invoice_date_due and m.invoice_date_due < today)
        partial_moves = posted_inv.filtered(lambda m: m.payment_state == 'partial')

        # Revenue chart by daily / weekly / monthly
        rev_buckets = {}
        for m in posted_inv:
            d = m.invoice_date or today
            if period == 'daily':
                key = d.strftime('%Y-%m-%d')
                lbl = d.strftime('%d %b')
            elif period == 'weekly':
                iso_y, iso_w, _ = d.isocalendar()
                key = f'{iso_y}-W{iso_w:02d}'
                lbl = f'W{iso_w} {iso_y}'
            else:
                key = d.strftime('%Y-%m')
                lbl = d.strftime('%b %Y')
            if key not in rev_buckets:
                rev_buckets[key] = {'key': key, 'label': lbl, 'amount': 0.0}
            rev_buckets[key]['amount'] += (m.amount_total or 0.0)
        rev_list = sorted(rev_buckets.values(), key=lambda x: x['key'])[-8:]
        max_rev = max((r['amount'] for r in rev_list), default=1.0) or 1.0
        for r in rev_list:
            r['amount'] = round(r['amount'], 2)
            r['pct'] = round((r['amount'] / max_rev) * 100)

        # Payments & payment method distribution
        pay_domain = [('payment_type', '=', 'inbound'), ('partner_type', '=', 'customer')]
        if date_from:
            pay_domain.append(('date', '>=', date_from))
        if date_to:
            pay_domain.append(('date', '<=', date_to))
        if payment_method and payment_method != 'all':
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

        # Status distribution & filtered table rows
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
        page = max(int(page or 1), 1)
        page_size = max(int(page_size or 10), 1)
        total_pages = max((total + page_size - 1) // page_size, 1)
        page = min(page, total_pages)
        start = (page - 1) * page_size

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
            'rows': rows[start:start + page_size],
            'pagination': {'page': page, 'page_size': page_size, 'total_records': total, 'total_pages': total_pages},
        }

    @api.model
    def get_invoice_details(self, move_id=False):
        Move = self.env['account.move']
        today = date.today()
        recent_list = Move.search([('move_type', 'in', ('out_invoice', 'out_refund'))], order='invoice_date desc, id desc', limit=20)
        move = Move.browse(int(move_id)).exists() if move_id else (recent_list[:1] if recent_list else False)
        if not move:
            return {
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
            disc_amt = gross * ((ln.discount or 0.0) / 100.0)
            discount_total += disc_amt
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

        # Tax breakdown from native tax lines
        tax_breakdown = []
        for tln in move.line_ids.filtered(lambda l: l.tax_line_id):
            tax_breakdown.append({
                'label': tln.tax_line_id.name,
                'amount': round(abs(tln.balance), 2),
            })

        # Payments from native widget + partner payments referencing invoice
        payments = []
        seen_pay = set()
        widget = move.invoice_payments_widget
        if isinstance(widget, dict):
            for item in widget.get('content') or []:
                pid = item.get('account_payment_id')
                tx_ref = ''
                method = item.get('journal_name') or 'Payment'
                rec_by = ''
                if pid:
                    pay = self.env['account.payment'].browse(pid).exists()
                    if pay:
                        seen_pay.add(pay.id)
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

        # Linked refunds/credit notes
        refunds_recs = Move.search([('reversed_entry_id', '=', move.id)], order='id desc')
        refunds = [self._serialize_move(r, today) for r in refunds_recs]

        # Audit trail from mail.message
        msgs = self.env['mail.message'].search([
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
        parents = self.env['res.partner'].search([('is_pet_parent', '=', True)], order='name', limit=200)
        pets = self.env['pawcare.pet'].search([('active', '=', True)], order='name', limit=300)
        products = self.env['product.product'].search([('sale_ok', '=', True), ('active', '=', True)], order='name', limit=200)
        taxes = self.env['account.tax'].search([('type_tax_use', '=', 'sale'), ('company_id', '=', self.env.company.id)], order='name')
        journals = self.env['account.journal'].search([('type', 'in', ('bank', 'cash')), ('company_id', '=', self.env.company.id)], order='type, name')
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
        if not self._can_bill():
            raise UserError(_('You do not have permission to create or edit invoices.'))
        partner_id = int(vals.get('partner_id') or 0)
        if not partner_id:
            raise ValidationError(_('Customer / Pet Parent is required.'))
        raw_lines = [l for l in (vals.get('lines') or []) if l.get('description') or l.get('product_id')]
        if not raw_lines:
            raise ValidationError(_('Add at least one invoice line item.'))

        inv_lines = []
        for l in raw_lines:
            qty = float(l.get('quantity') or 0.0)
            price = float(l.get('price_unit') or 0.0)
            disc = float(l.get('discount') or 0.0)
            if qty <= 0:
                raise ValidationError(_('Line quantity must be greater than zero.'))
            if price < 0:
                raise ValidationError(_('Unit price cannot be negative.'))
            if disc < 0 or disc > 100:
                raise ValidationError(_('Discount percentage must be between 0 and 100.'))
            tax_id = int(l.get('tax_id') or 0)
            inv_lines.append((0, 0, {
                'product_id': int(l['product_id']) if l.get('product_id') else False,
                'name': (l.get('description') or 'Clinic Service').strip(),
                'quantity': qty,
                'price_unit': price,
                'discount': disc,
                'tax_ids': [(6, 0, [tax_id])] if tax_id else [(5, 0, 0)],
            }))

        clean = {
            'move_type': 'out_invoice',
            'partner_id': partner_id,
            'pawcare_pet_id': int(vals['pet_id']) if vals.get('pet_id') else False,
            'pawcare_service_type': vals.get('service_type') or 'other',
            'pawcare_source_ref': (vals.get('source_ref') or '').strip() or False,
            'pawcare_notes': (vals.get('notes') or '').strip() or False,
            'invoice_date': vals.get('invoice_date') or fields.Date.context_today(self),
            'invoice_date_due': vals.get('due_date') or fields.Date.context_today(self),
        }
        Move = self.env['account.move']
        if move_id:
            move = Move.browse(int(move_id)).exists()
            if not move or move.state != 'draft':
                raise UserError(_('Only draft invoices can be edited.'))
            move.invoice_line_ids.unlink()
            clean['invoice_line_ids'] = inv_lines
            move.write(clean)
        else:
            clean['invoice_line_ids'] = inv_lines
            move = Move.create(clean)
        return {'ok': True, 'move_id': move.id}

    @api.model
    def post_invoice(self, move_id):
        if not self._can_post_or_refund():
            raise UserError(_('Only Clinic Managers or Accounting staff can post invoices.'))
        move = self.env['account.move'].browse(int(move_id)).exists()
        if not move or move.state != 'draft':
            raise UserError(_('Only draft invoices can be posted.'))
        move.action_post()
        return {'ok': True, 'name': move.name}

    @api.model
    def record_payment(self, move_id, vals):
        if not self._can_bill():
            raise UserError(_('You do not have permission to record payments.'))
        move = self.env['account.move'].browse(int(move_id)).exists()
        if not move or move.state != 'posted':
            raise UserError(_('Payments can only be recorded against posted invoices.'))
        amount = float(vals.get('amount') or 0.0)
        if amount <= 0:
            raise ValidationError(_('Payment amount must be greater than zero.'))
        if amount > (move.amount_residual + 0.01):
            raise ValidationError(_('Payment amount exceeds remaining balance of ₹%.2f.', move.amount_residual))
        journal_id = int(vals.get('journal_id') or 0)
        if not journal_id:
            j = self.env['account.journal'].search([('type', 'in', ('bank', 'cash')), ('company_id', '=', self.env.company.id)], limit=1)
            journal_id = j.id
        tx_ref = (vals.get('tx_ref') or '').strip()
        if tx_ref:
            dup = self.env['account.payment'].search([
                ('pawcare_tx_ref', '=ilike', tx_ref),
                ('state', 'not in', ('canceled', 'rejected')),
            ], limit=1)
            if dup:
                raise ValidationError(_('Duplicate transaction/UTR reference "%s" already exists.', tx_ref))

        wiz = self.env['account.payment.register'].with_context(
            active_model='account.move',
            active_ids=move.ids,
        ).create({
            'amount': amount,
            'journal_id': journal_id,
            'payment_date': vals.get('payment_date') or fields.Date.context_today(self),
            'communication': tx_ref or move.name,
        })
        payments = wiz._create_payments()
        if payments:
            payments.write({
                'pawcare_method_label': vals.get('method') or 'cash',
                'pawcare_tx_ref': tx_ref or False,
                'pawcare_received_by_id': self.env.user.id,
                'pawcare_notes': (vals.get('notes') or '').strip() or False,
            })
        move.message_post(body=_(
            'Payment of ₹%(amt).2f recorded via %(method)s (Ref: %(ref)s).',
            amt=amount, method=(vals.get('method') or 'cash').upper(), ref=tx_ref or 'N/A',
        ))
        return {'ok': True}

    @api.model
    def create_credit_note(self, move_id, reason=''):
        if not self._can_post_or_refund():
            raise UserError(_('Only Clinic Managers or Accounting staff can issue credit notes / refunds.'))
        if not (reason or '').strip():
            raise ValidationError(_('A reason is required to issue a credit note / refund.'))
        move = self.env['account.move'].browse(int(move_id)).exists()
        if not move or move.state != 'posted' or move.move_type != 'out_invoice':
            raise UserError(_('Credit notes can only be created from posted customer invoices.'))
        refunds = move._reverse_moves(default_values_list=[{
            'ref': reason.strip(),
            'pawcare_notes': reason.strip(),
            'invoice_date': fields.Date.context_today(self),
        }])
        refund = refunds[0]
        refund.action_post()
        move.message_post(body=_('Credit Note %(cn)s issued. Reason: %(r)s', cn=refund.name, r=reason.strip()))
        return {'ok': True, 'refund_id': refund.id, 'refund_name': refund.name}

    @api.model
    def cancel_invoice(self, move_id):
        if not self._can_post_or_refund():
            raise UserError(_('Only Clinic Managers or Accounting staff can cancel invoices.'))
        move = self.env['account.move'].browse(int(move_id)).exists()
        if not move:
            raise UserError(_('Invoice not found.'))
        move.button_cancel()
        return {'ok': True}

    @api.model
    def get_pdf_action(self, move_id):
        move = self.env['account.move'].browse(int(move_id)).exists()
        if not move:
            raise UserError(_('Invoice not found.'))
        return self.env.ref('account.account_invoices').report_action(move)

    @api.model
    def send_invoice_action(self, move_id):
        move = self.env['account.move'].browse(int(move_id)).exists()
        if not move:
            raise UserError(_('Invoice not found.'))
        return move.action_invoice_sent()

    @api.model
    def export_report_csv(self, date_from='', date_to='', status='all'):
        data = self.get_dashboard_data(date_from=date_from, date_to=date_to, status=status, page=1, page_size=500)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(['Invoice Number', 'Pet Parent', 'Pet', 'Service', 'Invoice Date', 'Due Date', 'Subtotal', 'Tax', 'Total', 'Paid', 'Balance Due', 'Status'])
        for r in data['rows']:
            writer.writerow([
                r['name'], r['partner_name'], r['pet_name'], r['service_type_label'],
                r['invoice_date'], r['due_date'], r['amount_untaxed'], r['amount_tax'],
                r['amount_total'], r['amount_paid'], r['amount_residual'], r['status_label'],
            ])
        return buf.getvalue()
