import logging
import time

from datetime import datetime
from odoo import models, fields, api, _
from odoo.exceptions import UserError
from requests_oauthlib import OAuth2Session
from ..unit.quick_purchase_exporter import QboPurchaseExport
from .quick_product import QBProductTemplate
from ..unit.backend_adapter import QuickExportAdapter

_logger = logging.getLogger(__name__)

class QBPurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    backend_id = fields.Many2one(comodel_name='qb.backend',
                                 string='Quick Backend', store=True,
                                 readonly=False, required=False,
                                 )
    quickbook_id = fields.Char(
        string='ID on Quickbook', readonly=False, required=False)
    location_id = fields.Many2one('stock.location', 'Destination', required=False)
    pricelist_id = fields.Many2one('product.pricelist', 'Pricelist', required=False)
    doc_number = fields.Char(string='QBO Doc Number', help='Stores QBO document number for reference purpose')

    def purchase_import_mapper(self, backend_id, data):
        record = data
        _logger.info("API DATA :%s", data)
        if 'PurchaseOrder' not in record:
            return

        rec = record['PurchaseOrder']
        partner_id = False
        if 'VendorRef' in rec:
            partner = self.env['res.partner'].search([
                ('supplier_rank', '>', 0),
                ('quickbook_id', '=', rec['VendorRef']['value'])
            ], limit=1)
            partner_id = partner.id if partner else False

        product_ids = []
        if 'Line' in rec:
            for lines in rec['Line']:
                detail = lines.get('ItemBasedExpenseLineDetail')
                if not detail or 'value' not in detail.get('ItemRef', {}):
                    continue

                # Product lookup and import if missing
                product_template = self.env['product.template'].search([
                    ('quickbook_id', '=', detail['ItemRef']['value'])
                ], limit=1)
                product = self.env['product.product'].search([
                    ('product_tmpl_id', '=', product_template.id)
                ], limit=1)

                if not product:
                    backend = self.backend_id.browse(backend_id)
                    headeroauth = OAuth2Session(backend.client_key)
                    headers = {
                        'Authorization': 'Bearer %s' % backend.access_token,
                        'content-type': 'application/json',
                        'accept': 'application/json'
                    }
                    arguments = 'item'
                    record_id = detail['ItemRef']['value']
                    headeroauth.get(
                        backend.location + backend.company_id +
                        '/' + arguments + '/' + str(record_id) + '?minorversion=75',
                        headers=headers
                    )
                    obj = QBProductTemplate
                    quick_export_adapter = QuickExportAdapter(backend)
                    data2 = quick_export_adapter.get_ids(self, arguments, backend_id, {}, record_id)
                    obj.product_import_mapper(self, backend_id, data2)
                    product_template = self.env['product.template'].search([
                        ('quickbook_id', '=', detail['ItemRef']['value']),
                        ('active', '=', data2['Item']['Active'])
                    ], limit=1)
                    product = self.env['product.product'].search([
                        ('product_tmpl_id', '=', product_template.id),
                        ('active', '=', data2['Item']['Active'])
                    ], limit=1)

                order_id = self.env['purchase.order'].search([
                    ('backend_id', '=', backend_id),
                    ('quickbook_id', '=', rec['Id'])
                ], limit=1)

                # Tax logic
                tax_id = []
                country_code = self.env.company.partner_id.country_id.code
                if country_code != 'US':
                    tax_code_ref = detail.get('TaxCodeRef', {}).get('value')
                    if tax_code_ref:
                        taxs_id = self.env['account.tax'].search([
                            ('type_tax_use', '=', 'purchase'),
                            ('amount_type', '=', 'group'),
                            ('quickbook_id', '=', tax_code_ref)
                        ], limit=1).id
                        if taxs_id:
                            tax_id.append(taxs_id)
                else:
                    if detail.get('TaxCodeRef', {}).get('value') == 'TAX':
                        txn_tax_detail = rec.get('TxnTaxDetail', {})
                        txn_tax_code_ref = txn_tax_detail.get('TxnTaxCodeRef', {}).get('value')
                        if txn_tax_code_ref:
                            taxs_id = self.env['account.tax'].search([
                                ('type_tax_use', '=', 'purchase'),
                                ('amount_type', '=', 'group'),
                                ('quickbook_id', '=', txn_tax_code_ref)
                            ], limit=1).id
                            if taxs_id:
                                tax_id.append(taxs_id)

                order_line = self.env['purchase.order.line'].search([
                    ('order_id', '=', order_id.id),
                    ('quickbook_id', '=', lines['Id'])
                ], limit=1)

                result = {
                    'product_id': product.id,
                    'price_unit': detail.get('UnitPrice'),
                    'product_qty': detail.get('Qty'),
                    'product_uom': 1,
                    'taxes_id': [(6, 0, tax_id)],
                    'price_subtotal': lines.get('Amount'),
                    'name': lines.get('Description') or product.name,
                    'quickbook_id': lines['Id'],
                    'date_planned': rec.get('TxnDate')
                }
                if not order_line:
                    product_ids.append([0, 0, result])
                else:
                    product_ids.append([1, order_line.id, result])

        amount_total = rec.get('TotalAmt', 0)
        po_status = rec.get('POStatus', 'Open')
        status = 'draft' if po_status == 'Open' else 'done' if po_status == 'Closed' else 'Open'
        quickbook_id = rec.get('Id')
        currency = None
        if 'CurrencyRef' in rec:
            currency = self.env['res.currency'].search([
                ('name', '=', rec['CurrencyRef'].get('value'))
            ], limit=1).id

        purchase_id = self.env['purchase.order'].search([
            ('quickbook_id', '=', quickbook_id),
            ('backend_id', '=', backend_id)
        ], limit=1)

        vals = {
            'partner_id': partner_id,
            'date_order': rec.get('TxnDate'),
            'doc_number': rec.get('DocNumber', ''),
            'amount_total': amount_total,
            'state': status,
            'order_line': product_ids,
            'quickbook_id': quickbook_id,
            'backend_id': backend_id,
            'currency_id': currency,
        }
        try:
            if not purchase_id:
                purchase = super(QBPurchaseOrder, self).create(vals)
                purchase.button_confirm()
                return purchase
            else:
                purchase_id.write(vals)
                return purchase_id
        except Exception:
            raise UserError(_("Issue while importing Purchase Order %s. Please check if there are any missing values in Quickbooks. If no, then please make sure other dependent fields have been imported first.") % vals.get('doc_number'))
    
    def purchase_import_batch(self, backend_id, filters=None):
        """ Import purchase Details. """
        backend = self.env['qb.backend'].browse(backend_id)
        arguments = 'purchaseorder'
        count = 1
        filters['url'] = 'purchaseorder'
        filters['count'] = count
        # Create an instance of QuickExportAdapter with the backend
        quick_export_adapter = QuickExportAdapter(backend)

        try:
            # Fetch record IDs from QuickBooks
            record_ids = quick_export_adapter.get_ids(arguments, backend, filters, record_id=False)
            if record_ids:
                # Import each account using the fetched record IDs
                for record in record_ids:
                    if 'Id' in record:
                        record_id = int(record['Id'])
                        self.with_delay(channel="root.data").importer(arguments=arguments, backend_id=backend_id,
                                      filters=filters, record_id=record_id)
                    else:
                        _logger.warning("Record without 'Id' found, skipping.")
            else:
                _logger.info("No records found for import.")

        except Exception as e:
            _logger.error("Error during account import: %s", str(e))
            raise UserError(_("There was an issue importing payments. Please check the logs for details."))


    def importer(self, arguments, backend_id, filters, record_id):
        backend = self.env['qb.backend'].browse(backend_id)
        quick_export_adapter = QuickExportAdapter(backend)
        data = quick_export_adapter.get_ids(arguments, backend, filters, record_id)
        if data:
            self.purchase_import_mapper(backend_id, data)

    def sync_purchase(self):
        for backend in self.backend_id:
            self.export_purchase_data(backend)
        return

    def export_purchase_data(self, backend):
        """ export purchase details, save username and create or update backend mapper """
        if not self.backend_id:
            return
        mapper = self.env['purchase.order'].search(
            [('backend_id', '=', backend.id), ('quickbook_id', '=', self.quickbook_id)], limit=1)
        method = 'purchaseorder'
        arguments = [mapper.quickbook_id or None, self]
        export = QboPurchaseExport(backend)
        res = export.export_purchase_order(method, arguments)
        
        if mapper.id == self.id and self.quickbook_id:
            if mapper and (res['status'] == 200 or res['status'] == 201):
                mapper.write(
                    {'backend_id': backend.id, 'quickbook_id': res['data']['PurchaseOrder']['Id']})
                response = res['data']
                count = 0
                for lines in response['PurchaseOrder']['Line']:
                    if 'Id' in lines:
                        order_lines = arguments[1].order_line
                        order_lines[count].write({'quickbook_id': lines['Id']})
                        count += 1
            elif (res['status'] == 200 or res['status'] == 201):
                arguments[1].write(
                    {'backend_id': backend.id, 'quickbook_id': res['data']['PurchaseOrder']['Id']})
                response = res['data']
                count = 0
                for lines in response['PurchaseOrder']['Line']:
                    if 'Id' in lines:
                        order_lines = arguments[1].order_line
                        order_lines[count].write({'quickbook_id': lines['Id']})
                        count += 1
        elif (res['status'] == 200 or res['status'] == 201):
            arguments[1].write(
                {'backend_id': backend.id, 'quickbook_id': res['data']['PurchaseOrder']['Id']})
            response = res['data']
            count = 0
            for lines in response['PurchaseOrder']['Line']:
                if 'Id' in lines:
                    order_lines = arguments[1].order_line
                    order_lines[count].write({'quickbook_id': lines['Id']})
                    count += 1

        if res['status'] == 500 or res['status'] == 400:
            for errors in res['errors']['Fault']['Error']:
                msg = errors['Message']
                code = errors['code']
                name = res['name']
                details = 'Message: ' + msg + '\n' + 'Code: ' + code + '\n' + 'Name: ' + str(name.name) + '\n' + 'Detail: ' + \
                          errors['Detail']  + '\n' +'Applied Data: ' + str(res['applied_data'])
                if errors['code']:
                    _logger.info("Purchase order export:" + details)

    @api.model
    def default_get(self, fields):
        res = super(QBPurchaseOrder, self).default_get(fields)
        ids = self.env['qb.backend'].search([]).id
        res['backend_id'] = ids
        return res


class QBPurchaseOrder_line(models.Model):
    _inherit = 'purchase.order.line'

    backend_id = fields.Many2one(comodel_name='qb.backend',
                                 string='quick Backend', store=True,
                                 readonly=False, required=False,
                                 )

    quickbook_id = fields.Char(
        string='ID on Quickbook', readonly=False, required=False)
