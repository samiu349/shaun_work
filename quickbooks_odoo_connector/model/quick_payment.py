import logging
import time

from datetime import datetime
from odoo import models, fields, api, _
from odoo.exceptions import UserError
from ..unit.quick_payment_exporter import QboPaymentExport
from ..unit.backend_adapter import QuickExportAdapter

_logger = logging.getLogger(__name__)

class QBAccountPayment(models.Model):
    _inherit = 'account.payment'

    backend_id = fields.Many2one(comodel_name='qb.backend',
                                 string='Quick Backend', store=True,
                                 readonly=False, required=False,
                                 )
    quickbook_id = fields.Char(
        string='ID on Quickbook', readonly=False, required=False)
    linked_doc_number = fields.Char(
        string='Linked txnReferenceNumber', readonly=False, required=False)
    doc_number = fields.Char(string='QBO Doc Number', help='Stores QBO document number for reference purpose', readonly=True)
    provider_name = fields.Char(string='Provider Name', help='Stores the name of the provider', readonly=True)


    def payment_import_mapper(self, backend_id, data):
        def get_partner(rec, key):
            partner = self.env['res.partner'].search([('quickbook_id', '=', rec.get(key, {}).get('value'))])
            if partner and partner.customer_rank > 0:
                return partner.id, 'customer'
            elif partner:
                return partner.id, 'supplier'
            return False, None

        def get_journal_and_method(pay_type, direction):
            if pay_type == 'Check':
                method = self.env['account.payment.method.line'].search([('name', '=', 'Checks')], limit=1).id
            else:
                method = self.env['account.payment.method.line'].search([('name', '=', 'Manual Payment')], limit=1).id
            journal = self.env['account.journal'].search([('type', 'in', ('bank', 'cash'))], limit=1)
            return method, direction, journal

        def reconcile_payment(payment, linked_doc_number, is_bill=False):
            if not linked_doc_number:
                return
            a = self.env['account.move'].search([('name', '=', payment.name)])
            if is_bill:
                b = self.env['account.move'].search([('quickbook_id', '=', payment.linked_doc_number)])
                account_field = 'property_account_payable_id'
            else:
                b = self.env['account.move'].search([('doc_number', '=', payment.linked_doc_number)])
                account_field = 'property_account_receivable_id'
            lines = False
            for l in b.line_ids:
                if getattr(b.partner_id, account_field) == l.account_id:
                    lines = l
            if lines:
                payment_lines = a.line_ids
                for account in payment_lines.account_id:
                    (payment_lines + lines).filtered_domain([
                        ('account_id', '=', account.id), ('reconciled', '=', False)
                    ]).reconcile()

        record = data
        _logger.info("API DATA :%s", data)
        ID, state = [], None

        is_payment = 'Payment' in record
        is_billpayment = 'BillPayment' in record
        rec = record.get('Payment') or record.get('BillPayment')
        if not rec:
            return

        linked_doc_number = ''
        partner_key = 'CustomerRef' if is_payment else 'VendorRef'
        partner_ids, partner_type = get_partner(rec, partner_key)

        payment_date = rec.get('TxnDate')
        quickbook_id = rec.get('Id')
        doc_number = rec.get('DocNumber')
        currency = self.env['res.currency'].search([('name', '=', rec.get('CurrencyRef', {}).get('value'))]).id if rec.get('CurrencyRef') else None

        pay_type = rec.get('PayType')
        direction = 'inbound' if is_payment else 'outbound'
        payment_method_id, payment_type, journal_id = get_journal_and_method(pay_type, direction)

        total_amt = rec.get('TotalAmt', 0)
        diffrence = 0.0

        if 'Line' in rec:
            for lines in rec['Line']:
                for trnx in lines.get('LinkedTxn', []):
                    txn_type = trnx.get('TxnType')
                    if txn_type in ['Invoice', 'Bill']:
                        inv_id = self.env['account.move'].search([('quickbook_id', '=', trnx['TxnId'])])
                        amount = lines.get('Amount') or 0
                        if inv_id:
                            ID = inv_id.id
                            state = inv_id.state
                            if hasattr(inv_id, 'move_type') and inv_id.move_type in ['in_invoice', 'out_refund']:
                                diffrence = amount - inv_id.amount_total
                            else:
                                diffrence = inv_id.amount_total - amount
                            if is_billpayment:
                                linked_doc_number = trnx['TxnId']
                for data_ex in lines.get('LineEx', []):
                    if isinstance(data_ex, dict):
                        for dict_data in data_ex.get('any', []):
                            if dict_data['value'].get('Name') == 'txnReferenceNumber':
                                linked_doc_number = dict_data['value'].get('Value', linked_doc_number)
                                total_amt = lines.get('Amount', total_amt)

        payment_id = self.env['account.payment'].search([
            ('quickbook_id', '=', quickbook_id),
            ('backend_id', '=', backend_id)
        ])

        if ID and state == 'posted':
            vals = {
                'partner_id': partner_ids,
                'partner_type': partner_type,
                'date': payment_date,
                'amount': total_amt,
                'journal_id': journal_id.id if journal_id else False,
                'payment_type': payment_type,
                'payment_method_line_id': payment_method_id,
                'backend_id': backend_id,
                'quickbook_id': quickbook_id,
                'currency_id': currency,
                'doc_number': doc_number,
            }
            if not vals['journal_id'] or not vals['payment_method_line_id']:
                return

            vals['linked_doc_number'] = linked_doc_number
            if pay_type:
                vals['provider_name'] = pay_type

            if not payment_id:
                payment = super(QBAccountPayment, self).create(vals)
                payment.action_post()
                reconcile_payment(payment, linked_doc_number, is_bill=is_billpayment)
            else:
                try:
                    payment_id.write(vals)
                except Exception as e:
                    _logger.info(_("Error in Import %s: %s" % ('Payment' if is_payment else 'BillPayment', str(e))))
            return payment_id if payment_id else payment
    
    def _import_payment_or_billpayment_batch(self, backend_id, filters=None, is_payment=True):
        """Import Payment or BillPayment Details."""
        backend = self.env['qb.backend'].browse(backend_id)
        arguments = 'payment' if is_payment else 'billpayment'
        filters = filters or {}
        filters['url'] = arguments
        filters['count'] = 1
        quick_export_adapter = QuickExportAdapter(backend)

        try:
            # Fetch record IDs from QuickBooks
            record_ids = quick_export_adapter.get_ids(arguments, backend, filters, record_id=False)
            if record_ids:
                for record in record_ids:
                    if 'Id' in record:
                        record_id = int(record['Id'])
                        self.importer(arguments=arguments, backend_id=backend_id, filters=filters, record_id=record_id)
                    else:
                        _logger.warning("Record without 'Id' found, skipping.")
            else:
                _logger.info("No records found for import.")
        except Exception as e:
            _logger.error("Error during %s import: %s", arguments, str(e))
            raise UserError(_("There was an issue importing payments. Please check the logs for details."))

    def payment_import_batch(self, backend_id, filters=None):
        self._import_payment_or_billpayment_batch(backend_id, filters, is_payment=True)

    def BillPayment_import_batch(self, backend_id, filters=None):
        self._import_payment_or_billpayment_batch(backend_id, filters, is_payment=False)
    
    def importer(self, arguments, backend_id, filters, record_id):
        backend = self.env['qb.backend'].browse(backend_id)
        quick_export_adapter = QuickExportAdapter(backend)
        data = quick_export_adapter.get_ids(arguments, backend, filters, record_id)
        if data:
            self.payment_import_mapper(backend_id, data)

    def sync_payment(self):
        for backend in self.backend_id:
            if self.partner_type == 'customer':
                self.export_payment_data(backend)
            elif self.partner_type == 'supplier':
                self.export_billpayment_data(backend)
        return

    def _export_payment_or_billpayment_data(self, backend, is_payment=True):
        """Export payment or bill payment and create/update backend mapper."""
        if not self.backend_id:
            return

        model_key = 'Payment' if is_payment else 'BillPayment'
        method = 'payment' if is_payment else 'billpayment'
        mapper = self.env['account.payment'].search(
            [('backend_id', '=', backend.id), ('quickbook_id', '=', self.quickbook_id)], limit=1)
        arguments = [mapper.quickbook_id or None, self]
        export = QboPaymentExport(backend)
        res = export.export_payment(method, arguments) if is_payment else export.export_billpayment(method, arguments)

        # Write logic
        if mapper.id == self.id and (not is_payment or self.quickbook_id):
            if mapper and res['status'] in [200, 201]:
                mapper.write({'backend_id': backend.id, 'quickbook_id': res['data'][model_key]['Id']})
            elif res['status'] in [200, 201]:
                arguments[1].write({'backend_id': backend.id, 'quickbook_id': res['data'][model_key]['Id']})
        elif res['status'] in [200, 201]:
            arguments[1].write({'backend_id': backend.id, 'quickbook_id': res['data'][model_key]['Id']})

        # Error logging
        error_key = 'data' if is_payment else 'errors'
        if res['status'] in [500, 400]:
            errors = res.get(error_key, {}).get('Fault', {}).get('Error', [])
            for err in errors:
                msg = err.get('Message', '')
                code = err.get('code', '')
                name = getattr(res.get('name', ''), 'name', '')
                details = (
                    f"Message: {msg}\nCode: {code}\nName: {name}\nDetail: {err.get('Detail', '')}\nApplied Data: {res.get('applied_data', '')}"
                )
                if code:
                    log_msg = details if is_payment else f"Export billpayment Data: {details}"
                    _logger.info(_(log_msg))

    def export_payment_data(self, backend):
        self._export_payment_or_billpayment_data(backend, is_payment=True)

    def export_billpayment_data(self, backend):
        self._export_payment_or_billpayment_data(backend, is_payment=False)

    @api.model
    def default_get(self, fields):
        res = super(QBAccountPayment, self).default_get(fields)
        ids = self.env['qb.backend'].search([]).id
        res['backend_id'] = ids
        return res