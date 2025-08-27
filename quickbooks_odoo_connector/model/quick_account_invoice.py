import logging
from odoo import models, fields, api, _
from odoo.exceptions import UserError
from requests_oauthlib import OAuth2Session
from ..unit.quick_invoice_exporter import QboInvoiceExport
from ..unit.backend_adapter import QuickExportAdapter
from . import quick_product

_logger = logging.getLogger(__name__)


class QBAccountInvoice(models.Model):
    _inherit = 'account.move'

    backend_id = fields.Many2one(comodel_name='qb.backend',
                                 string='Quick Backend', store=True,
                                 readonly=False, required=False,
                                 )

    quickbook_id = fields.Char(
        string='ID on Quickbooks', readonly=False, required=False)
    doc_number = fields.Char(string='QBO Doc Number', help='Stores QBO document number for reference purpose')


    def get_account_id(self, backend_id, qb_id):
        """This method is used to get Income account id from quickbook
        @param backend_id: Id of the backend configuration
        @param qb_id: Id of the quickbook to know the account id"""
        backend = self.env['qb.backend'].browse(backend_id)
        headeroauth = OAuth2Session(backend.client_key)
        headers = {'Authorization': 'Bearer %s' % backend.access_token,
                   'content-type': 'application/json', 'accept': 'application/json'}
        data = headeroauth.get(
            backend.location + backend.company_id + "/item/" + qb_id + "/" + '?minorversion=75',
            headers=headers)
        if data.status_code == 200:
            data_json = data.json()
            if 'IncomeAccountRef' in data_json['Item']:
                property_item_income_id = data_json['Item']['IncomeAccountRef']['value']
                account_id = self.env['account.account'].search([('quickbook_id', '=', property_item_income_id)]).id
                return account_id

    def invoice_import_mapper(self, backend_id, data):
        _logger.info("API DATA :%s", data)
        backend = self.env['qb.backend'].browse(backend_id)
        quick_export_adapter = QuickExportAdapter(backend)

        # Determine if we are processing an Invoice (customer) or a Bill (vendor)
        if 'Invoice' in data:
            rec = data['Invoice']
            inv_type = 'out_invoice'
        elif 'Bill' in data:
            rec = data['Bill']
            inv_type = 'in_invoice'
        else:
            return

        # ------------------------------
        # 1. Partner (Customer/Vendor) Lookup/Creation
        # ------------------------------
        if inv_type == 'out_invoice':
            # For invoices, use CustomerRef to search for the partner
            customer_ref = rec.get('CustomerRef', {})
            partner = self.env['res.partner'].search([
                ('quickbook_id', '=', customer_ref.get('value')),
                ('name', '=', customer_ref.get('name'))
            ], limit=1)
            if not partner:
                # If not found, attempt to import the customer
                filters = {'url': 'customer', 'count': 1}
                arguments = 'customer'
                record_id = int(customer_ref.get('value', 0))
                cdata = quick_export_adapter.get_ids(arguments=arguments, backend=backend, filters=filters,
                                                        record_id=record_id)
                _logger.info("Customer API DATA : %s", cdata)
                if 'Customer' in cdata:
                    crec = cdata['Customer']
                    partner_vals = {
                        'first_name': crec.get('GivenName'),
                        'last_name': crec.get('FamilyName'),
                        'name': crec.get('DisplayName'),
                        'supplier_rank': 0,
                        'customer_rank': 1,
                        'phone': crec.get('PrimaryPhone', {}).get('FreeFormNumber'),
                        'email': crec.get('PrimaryEmailAddr', {}).get('Address'),
                        'website': crec.get('WebAddr', {}).get('URI'),
                        'street': crec.get('BillAddr', {}).get('Line1'),
                        'street2': crec.get('BillAddr', {}).get('Line2'),
                        'city': crec.get('BillAddr', {}).get('City'),
                        'zip': crec.get('BillAddr', {}).get('PostalCode'),
                        'state_id': self.env['res.country.state'].search(
                            [('code', '=', crec.get('BillAddr', {}).get('CountrySubDivisionCode'))], limit=1).id,
                        'country_id': self.env['res.country'].search(
                            [('code', '=', crec.get('BillAddr', {}).get('Country'))], limit=1).id,
                        'backend_id': backend_id,
                        'quickbook_id': crec.get('Id'),
                        'company_name': crec.get('CompanyName'),
                        'property_payment_term_id': self.env['account.payment.term'].search(
                            [('quickbook_id', '=', crec.get('SalesTermRef', {}).get('value'))], limit=1).id,
                        'property_product_pricelist': self.env['product.pricelist'].search(
                            [('currency_id.name', '=', crec.get('CurrencyRef', {}).get('value'))], limit=1).id,
                        'property_purchase_currency_id': self.env['res.currency'].search(
                            [('name', '=', crec.get('CurrencyRef', {}).get('value'))], limit=1).id,
                    }
                    partner = self.env['res.partner'].create(partner_vals)
            partner_id = partner.id if partner else False
            account_id = partner.property_account_receivable_id.id if partner else None

        else:
            # For bills, use VendorRef to search for the partner
            vendor_ref = rec.get('VendorRef', {})
            partner = self.env['res.partner'].search([
                ('quickbook_id', '=', vendor_ref.get('value')),
                ('name', '=', vendor_ref.get('name'))
            ], limit=1)
            if not partner:
                filters = {'url': 'vendor', 'count': 1}
                arguments = 'vendor'
                record_id = int(vendor_ref.get('value', 0))
                cdata = quick_export_adapter.get_ids(arguments=arguments, backend=backend, filters=filters,
                                                        record_id=record_id)
                _logger.info("Vendor API DATA : %s", cdata)
                if 'Vendor' in cdata:
                    crec = cdata['Vendor']
                    partner_vals = {
                        'first_name': crec.get('GivenName'),
                        'last_name': crec.get('FamilyName'),
                        'name': crec.get('DisplayName'),
                        'supplier_rank': 1,
                        'customer_rank': 0,
                        'phone': crec.get('PrimaryPhone', {}).get('FreeFormNumber'),
                        'email': crec.get('PrimaryEmailAddr', {}).get('Address'),
                        'website': crec.get('WebAddr', {}).get('URI'),
                        'street': crec.get('BillAddr', {}).get('Line1'),
                        'street2': crec.get('BillAddr', {}).get('Line2'),
                        'city': crec.get('BillAddr', {}).get('City'),
                        'zip': crec.get('BillAddr', {}).get('PostalCode'),
                        'state_id': self.env['res.country.state'].search(
                            [('code', '=', crec.get('BillAddr', {}).get('CountrySubDivisionCode'))], limit=1).id,
                        'country_id': self.env['res.country'].search(
                            [('code', '=', crec.get('BillAddr', {}).get('Country'))], limit=1).id,
                        'backend_id': backend_id,
                        'quickbook_id': crec.get('Id'),
                        'company_name': crec.get('CompanyName'),
                        'property_payment_term_id': self.env['account.payment.term'].search(
                            [('quickbook_id', '=', crec.get('TermRef', {}).get('value'))], limit=1).id,
                        'property_product_pricelist': self.env['product.pricelist'].search(
                            [('currency_id.name', '=', crec.get('CurrencyRef', {}).get('value'))], limit=1).id,
                        'property_purchase_currency_id': self.env['res.currency'].search(
                            [('name', '=', crec.get('CurrencyRef', {}).get('value'))], limit=1).id,
                    }
                    partner = self.env['res.partner'].create(partner_vals)
            partner_id = partner.id if partner else False
            account_id = partner.property_account_payable_id.id if partner else None

        # ------------------------------
        # 2. Common Invoice Fields
        # ------------------------------
        doc_number = rec.get('DocNumber')
        date_due = rec.get('DueDate')
        date_invoice = rec.get('TxnDate')
        payment_term = False
        if rec.get('SalesTermRef'):
            payment_term = self.env['account.payment.term'].search(
                [('quickbook_id', '=', rec.get('SalesTermRef').get('value'))], limit=1).id
        quickbook_id = rec.get('Id')

        # ------------------------------
        # 3. Process Invoice/Bill Lines
        # ------------------------------
        product_ids = []
        discount_percentage = 0  # default discount
        # Depending on the type, process different line details:
        for line in rec.get('Line', []):
            if inv_type == 'out_invoice' and 'SalesItemLineDetail' in line:
                detail = line['SalesItemLineDetail']
                item_ref = detail.get('ItemRef', {})
                if not ('value' in item_ref and 'name' in item_ref):
                    continue

                # If product is marked as deleted, try to create it
                if 'deleted' in item_ref.get('name', '').lower():
                    product_exist = self.env['product.template'].search(
                        [('quickbook_id', '=', item_ref.get('value'))], limit=1)
                    if not product_exist:
                        qb_id = item_ref.get('value')
                        # Split on "-" or ":" to clean up the name
                        split_values = [p for p in (item_ref.get('name', '').replace('-', ':')).split(':') if p]
                        name_val = split_values[-1] if split_values else item_ref.get('name', '')
                        income_id = self.get_account_id(backend_id, qb_id)
                        prod = self.env['product.template'].create({
                            'name': name_val,
                            'backend_id': backend_id,
                            'quickbook_id': qb_id,
                        })
                        if detail.get('Qty'):
                            prod.update({'qty_available': detail.get('Qty')})
                        if income_id:
                            prod.update({'property_account_income_id': income_id})
                        prod.env.cr.commit()

                product_template = self.env['product.template'].search(
                    [('quickbook_id', '=', item_ref.get('value'))], limit=1)
                product = self.env['product.product'].search(
                    [('product_tmpl_id', '=', product_template.id)], limit=1)
                # Update product income account if provided
                if product and detail.get('ItemAccountRef'):
                    item_account_ref = detail.get('ItemAccountRef', {})
                    if 'value' in item_account_ref and 'name' in item_account_ref:
                        account_income = self.env['account.account'].search(
                            [('quickbook_id', '=', item_account_ref.get('value'))], limit=1)
                        if account_income:
                            product.update({'property_account_income_id': account_income.id})
                # Find existing invoice (account.move)
                order = self.env['account.move'].search([
                    ('backend_id', '=', backend_id),
                    ('quickbook_id', '=', quickbook_id)
                ], limit=1)
                # Determine applicable taxes
                tax_ids = []
                if self.env.company.partner_id.country_id.code != 'US':
                    if detail.get('TaxCodeRef') and rec.get('TxnTaxDetail', {}).get('TxnTaxCodeRef'):
                        tax_obj = self.env['account.tax'].search([
                            ('type_tax_use', '=', 'sale'),
                            ('amount_type', '=', 'group'),
                            ('quickbook_id', '=', rec['TxnTaxDetail']['TxnTaxCodeRef']['value'])
                        ], limit=1)
                        if tax_obj:
                            tax_ids.append(tax_obj.id)
                else:
                    if detail.get('TaxCodeRef', {}).get('value') == 'TAX' and rec.get('TxnTaxDetail', {}).get(
                            'TxnTaxCodeRef'):
                        tax_obj = self.env['account.tax'].search([
                            ('type_tax_use', '=', 'sale'),
                            ('amount_type', '=', 'group'),
                            ('quickbook_id', '=', rec['TxnTaxDetail']['TxnTaxCodeRef']['value'])
                        ], limit=1)
                        if tax_obj:
                            tax_ids.append(tax_obj.id)
                unitprice = detail.get('UnitPrice', product.list_price)
                qty = detail.get('Qty', product.qty_available)
                line_name = line.get('Description') or product.name
                result = {
                    'product_id': product.id,
                    'price_unit': unitprice,
                    'quantity': qty,
                    'tax_ids': [(6, 0, tax_ids)],
                    'account_id': product.property_account_income_id.id if product else None,
                    'product_uom_id': 1,
                    'price_subtotal': line.get('Amount'),
                    'name': line_name,
                    'quickbook_id': line.get('Id'),
                }
                if not result['account_id']:
                    return
                existing_line = self.env['account.move.line'].search([
                    ('move_id', '=', order.id if order else False),
                    ('quickbook_id', '=', line.get('Id')),
                    ('name', '=', line.get('Description'))
                ], limit=1)
                if not existing_line:
                    product_ids.append([0, 0, result])
                else:
                    product_ids.append([1, existing_line.id, result])

            elif inv_type == 'in_invoice':
                # For Bills, process ItemBasedExpenseLineDetail or AccountBasedExpenseLineDetail
                if 'ItemBasedExpenseLineDetail' in line:
                    detail = line['ItemBasedExpenseLineDetail']
                    item_ref = detail.get('ItemRef', {})
                    if not ('value' in item_ref and 'name' in item_ref):
                        continue
                    if 'deleted' in item_ref.get('name', '').lower():
                        product_exist = self.env['product.template'].search(
                            [('quickbook_id', '=', item_ref.get('value'))], limit=1)
                        if not product_exist:
                            qb_id = item_ref.get('value')
                            split_values = [p for p in (item_ref.get('name', '').replace('-', ':')).split(':') if p]
                            name_val = split_values[-1] if split_values else item_ref.get('name', '')
                            income_id = self.get_account_id(backend_id, qb_id)
                            prod = self.env['product.template'].create({
                                'name': name_val,
                                'backend_id': backend_id,
                                'quickbook_id': qb_id,
                            })
                            if detail.get('Qty'):
                                prod.update({'qty_available': detail.get('Qty')})
                            if income_id:
                                prod.update({'property_account_income_id': income_id})
                            prod.env.cr.commit()
                    product_template = self.env['product.template'].search(
                        [('quickbook_id', '=', item_ref.get('value'))], limit=1)
                    product = self.env['product.product'].search(
                        [('product_tmpl_id', '=', product_template.id)], limit=1)
                    if product and detail.get('ItemAccountRef'):
                        item_account_ref = detail.get('ItemAccountRef', {})
                        if 'value' in item_account_ref and 'name' in item_account_ref:
                            account_income = self.env['account.account'].search(
                                [('quickbook_id', '=', item_account_ref.get('value'))], limit=1)
                            if account_income:
                                product.update({'property_account_income_id': account_income.id})
                    order = self.env['account.move'].search([
                        ('backend_id', '=', backend_id),
                        ('quickbook_id', '=', quickbook_id)
                    ], limit=1)
                    tax_ids = []
                    if self.env.company.partner_id.country_id.code != 'US':
                        if detail.get('TaxCodeRef'):
                            tax_obj = self.env['account.tax'].search([
                                ('type_tax_use', '=', 'purchase'),
                                ('amount_type', '=', 'group'),
                                ('quickbook_id', '=', detail.get('TaxCodeRef').get('value'))
                            ], limit=1)
                            if tax_obj:
                                tax_ids.append(tax_obj.id)
                    else:
                        if detail.get('TaxCodeRef', {}).get('value') == 'TAX' and rec.get('TxnTaxDetail', {}).get(
                                'TxnTaxCodeRef'):
                            tax_obj = self.env['account.tax'].search([
                                ('type_tax_use', '=', 'purchase'),
                                ('amount_type', '=', 'group'),
                                ('quickbook_id', '=', rec['TxnTaxDetail']['TxnTaxCodeRef']['value'])
                            ], limit=1)
                            if tax_obj:
                                tax_ids.append(tax_obj.id)
                    unitprice = detail.get('UnitPrice', product.list_price)
                    qty = detail.get('Qty', product.qty_available)
                    line_name = line.get('Description') or product.name
                    result = {
                        'product_id': product.id,
                        'price_unit': unitprice,
                        'quantity': qty,
                        'tax_ids': [(6, 0, tax_ids)],
                        'account_id': product.property_account_expense_id.id if product else None,
                        'product_uom_id': 1,
                        'price_subtotal': line.get('Amount'),
                        'name': line_name,
                        'quickbook_id': line.get('Id'),
                    }
                    if not result['account_id']:
                        return
                    existing_line = self.env['account.move.line'].search([
                        ('move_id', '=', order.id if order else False),
                        ('quickbook_id', '=', line.get('Id')),
                        ('name', '=', line.get('Description'))
                    ], limit=1)
                    if not existing_line:
                        product_ids.append([0, 0, result])
                    else:
                        product_ids.append([1, existing_line.id, result])
                elif 'AccountBasedExpenseLineDetail' in line:
                    detail = line['AccountBasedExpenseLineDetail']
                    account_ref = detail.get('AccountRef', {})
                    product_account = self.env['account.account'].search(
                        [('quickbook_id', '=', account_ref.get('value'))], limit=1)
                    order = self.env['account.move'].search([
                        ('backend_id', '=', backend_id),
                        ('quickbook_id', '=', quickbook_id)
                    ], limit=1)
                    tax_ids = []
                    if detail.get('TaxCodeRef', {}).get('value') == 'TAX' and rec.get('TxnTaxDetail', {}).get(
                            'TxnTaxCodeRef'):
                        tax_obj = self.env['account.tax'].search([
                            ('type_tax_use', '=', 'purchase'),
                            ('amount_type', '=', 'group'),
                            ('quickbook_id', '=', rec['TxnTaxDetail']['TxnTaxCodeRef']['value'])
                        ], limit=1)
                        if tax_obj:
                            tax_ids.append(tax_obj.id)
                    result = {
                        'product_id': False,
                        'price_unit': line.get('Amount'),
                        'quantity': 1,
                        'tax_ids': [(6, 0, tax_ids)],
                        'account_id': product_account.id if product_account else None,
                        'product_uom_id': 1,
                        'price_subtotal': line.get('Amount'),
                        'name': line.get('Description') or product_account.name,
                        'quickbook_id': line.get('Id'),
                    }
                    if not result['account_id']:
                        return
                    existing_line = self.env['account.move.line'].search([
                        ('move_id', '=', order.id if order else False),
                        ('quickbook_id', '=', line.get('Id')),
                        ('name', '=', line.get('Description'))
                    ], limit=1)
                    if not existing_line:
                        product_ids.append([0, 0, result])
                    else:
                        product_ids.append([1, existing_line.id, result])
        # End processing invoice lines

        # Apply discount percentage if any (loop through invoice lines)
        for line_group in product_ids:
            for entry in line_group:
                if isinstance(entry, dict):
                    entry.update({'discount': discount_percentage})

        # ------------------------------
        # 4. Currency and Invoice Creation/Update
        # ------------------------------
        currency = None
        if rec.get('CurrencyRef'):
            currency_ref = rec.get('CurrencyRef')
            curr_rec = self.env['res.currency'].search(
                [('name', '=', currency_ref.get('value'))], limit=1)
            currency = curr_rec.id if curr_rec else None

        invoice = self.env['account.move'].search([
            ('quickbook_id', '=', quickbook_id),
            ('backend_id', '=', backend_id)
        ], limit=1)

        vals = {
            'partner_id': partner_id,
            'move_type': inv_type,
            'doc_number': doc_number or rec.get('DocNumber'),
            'invoice_date_due': date_due or rec.get('DueDate'),
            'invoice_date': date_invoice or rec.get('TxnDate'),
            'invoice_line_ids': product_ids,
            'invoice_payment_term_id': payment_term,
            'partner_shipping_id': partner_id,
            'quickbook_id': quickbook_id,
            'backend_id': backend_id,
            'name': '/',
            'currency_id': currency,
        }

        if not invoice:
            try:
                invoice = super(QBAccountInvoice, self).create(vals)
                invoice.action_post()
                invoice.env.cr.commit()
                return invoice
            except Exception as e:
                _logger.error("Invoice not created: %s", e)
        else:
            if invoice.state == 'draft':
                invoice.write(vals)
            return invoice

    def invoice_import_batch(self, backend_id, filters=None):
        """ Import Invoice Details. """
        backend = self.env['qb.backend'].browse(backend_id)
        arguments = 'invoice'
        count = 1
        filters['url'] = 'invoice'
        filters['count'] = count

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
            raise UserError(_("There was an issue importing employees. Please check the logs for details."))

    def bill_import_batch(self, backend_id, filters=None):
        """ Import Invoice Details. """
        backend = self.env['qb.backend'].browse(backend_id)
        arguments = 'bill'
        count = 1
        record_ids = ['start']
        filters['url'] = 'bill'
        filters['count'] = count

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
            raise UserError(_("There was an issue importing bills. Please check the logs for details."))

    def importer(self, arguments, backend_id, filters, record_id):
        backend = self.env['qb.backend'].browse(backend_id)
        quick_export_adapter = QuickExportAdapter(backend)
        data = quick_export_adapter.get_ids(arguments, backend, filters, record_id)
        if data:
            self.invoice_import_mapper(backend_id, data)

    def sync_invoice(self):
        for backend in self.backend_id:
            self.export_invoice_data(backend)
            payment_ids = self.env['account.payment'].search([('memo', '=', self.name)])
            if payment_ids:
                for payment in payment_ids:
                    payment.export_payment_data(backend)

    def sync_bill(self):
        for backend in self.backend_id:
            self.export_bill_data(backend)
            payment_ids = self.env['account.payment'].search([('memo', '=', self.name)])
            if payment_ids:
                for payment in payment_ids:
                    payment.export_billpayment_data(backend)

    def _export_move_data(self, backend, move_type):
        """
        Export invoice or bill data to QBO, create/update backend mapper and lines.
        move_type: 'invoice' or 'bill'
        """
        if not self.backend_id:
            return

        model_key = 'Invoice' if move_type == 'invoice' else 'Bill'
        mapper = self.env['account.move'].search(
            [('backend_id', '=', backend.id), ('quickbook_id', '=', self.quickbook_id)], limit=1)
        method = move_type
        arguments = [mapper.quickbook_id or None, self]
        export = QboInvoiceExport(backend)
        res = export.export_invoice(method, arguments) if move_type == 'invoice' else export.export_bill(method, arguments)

        def _write_move_and_lines(target):
            target.write({'backend_id': backend.id, 'quickbook_id': res['data'][model_key]['Id']})
            response = res['data']
            order_lines = arguments[1].invoice_line_ids
            for idx, line in enumerate(response[model_key]['Line']):
                if 'Id' in line and idx < len(order_lines):
                    order_lines[idx].write({'quickbook_id': line['Id']})

        if res['status'] in [200, 201]:
            if mapper.id == self.id and self.quickbook_id:
                _write_move_and_lines(mapper)
            else:
                _write_move_and_lines(arguments[1])

        if res['status'] in [500, 400]:
            for error in res.get('errors', {}).get('Fault', {}).get('Error', []):
                msg = error.get('Message', '')
                code = error.get('code', '')
                name = getattr(res.get('name', ''), 'name', '')
                details = (
                    f"Message: {msg}\nCode: {code}\nName: {name}\nDetail: {error.get('Detail', '')}\nApplied Data: {res.get('applied_data', '')}"
                )
                if code:
                    _logger.info(_(f"Export {model_key}: {details}"))

    def export_invoice_data(self, backend):
        self._export_move_data(backend, move_type='invoice')

    def export_bill_data(self, backend):
        self._export_move_data(backend, move_type='bill')

class quickbook_product(models.Model):
    _inherit = 'account.move.line'

    backend_id = fields.Many2one(comodel_name='qb.backend',
                                 string='quick Backend', store=True,
                                 readonly=False, required=False,
                                 )

    quickbook_id = fields.Char(
        string='ID on Quickbook', readonly=False, required=False)


class quickbook_acount_tax(models.Model):
    _inherit = 'account.tax'

    backend_id = fields.Many2one(comodel_name='qb.backend',
                                 string='quick Backend', store=True,
                                 readonly=False, required=False,
                                 )

    quickbook_id = fields.Char(
        string='ID on Quickbook', readonly=False, required=False)


class quickbook_product_product(models.Model):
    _inherit = 'product.product'

    backend_id = fields.Many2one(comodel_name='qb.backend',
                                 string='quick Backend', store=True,
                                 readonly=False, required=False,
                                 )

    quickbook_id = fields.Char(
        string='ID on Quickbook', readonly=False, required=False)
