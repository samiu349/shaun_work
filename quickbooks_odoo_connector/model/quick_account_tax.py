import logging
import time
from datetime import datetime
from odoo import models, fields, api, _
from odoo.exceptions import UserError
from requests_oauthlib import OAuth2Session
from ..unit.backend_adapter import QuickExportAdapter

_logger = logging.getLogger(__name__)

class QBAccountTaxGroup(models.Model):

    _inherit = 'account.tax.group'

    backend_id = fields.Many2one(comodel_name='qb.backend',
                                 string='Quick Backend', store=True,
                                 readonly=False, required=False,
                                 )
    quickbook_id = fields.Char(
        string='ID on Quickbook', readonly=False, required=False)

class QBAccountTax(models.Model):

    _inherit = 'account.tax'

    backend_id = fields.Many2one(comodel_name='qb.backend',
                                 string='Quick Backend', store=True,
                                 readonly=False, required=False,
                                 )
    quickbook_id = fields.Char(
        string='ID on Quickbook', readonly=False, required=False)
    rate_quickbook_id = fields.Char(
        string='Rate ID on Quickbook', readonly=False, required=False)

    def tax_code_import_mapper(self, backend_id, data):
        record = data
        description = None
        active = False
        _logger.info("API DATA :%s", data)
        if 'TaxCode' in record:
            rec = record['TaxCode']
            if 'SalesTaxRateList' in rec:
                if 'TaxRateDetail' in rec['SalesTaxRateList']:
                    for rate in rec['SalesTaxRateList']['TaxRateDetail']:
                        if 'Name' in rec:
                            name = 'QB_Sale-' + rec['Name']
                        if 'Description' in rec:
                            description = rec['Description'] or None

                        if 'Active' in rec:
                            active = rec['Active']

                        if 'TaxGroup' in rec:
                            if rec['TaxGroup'] == True:
                                option = 'group'
                                amount = 0
                        rate_ids = []
                        if rate['TaxRateRef']:
                            user_type = self.env['account.tax'].search(
                                [('name', '=', rate['TaxRateRef']['name']),
                                ('rate_quickbook_id', '=', rate['TaxRateRef']['value'])])
                            if user_type:
                                rate_ids.append(user_type.id)
                        if rec['Id']:
                            quickbook_id = rec['Id']

                        tax_code_id = self.env['account.tax'].search([('quickbook_id', '=', quickbook_id),
                                        ('type_tax_use', '=', 'sale'), ('backend_id', '=', backend_id)])
                        vals = {
                            'name': name or 'QBO' + rec['Name'],
                            'description': description,
                            'amount': amount,
                            'amount_type': option,
                            'tax_group_id': 1,
                            'children_tax_ids': [(6, 0, rate_ids)] or None,
                            'type_tax_use': 'sale',
                            'backend_id': backend_id,
                            'quickbook_id': quickbook_id,
                        }
                        if not tax_code_id:
                            try:
                                a = super(QBAccountTax, self).create(vals)
                                a.env.cr.commit()
                                return a
                            except:
                                _logger.info(_("Issue while importing Account Sale Tax " + vals.get('name') + ". Please check if there are any missing values in Quickbooks."))
                        else:
                            tax_code = tax_code_id.write(vals)
                            return tax_code

            if 'PurchaseTaxRateList' in rec:
                if 'TaxRateDetail' in rec['PurchaseTaxRateList']:
                    for rate in rec['PurchaseTaxRateList']['TaxRateDetail']:
                        if 'Name' in rec:
                            name = 'QB_Purchase-' + rec['Name']
                        if 'Description' in rec:
                            description = rec['Description'] or None

                        if 'Active' in rec:
                            active = rec['Active']

                        if 'TaxGroup' in rec:
                            if rec['TaxGroup'] == True:
                                option = 'group'
                                amount = 0
                        rate_ids = []
                        if rate['TaxRateRef']:
                            user_type = self.env['account.tax'].search(
                                [('name', '=', rate['TaxRateRef']['name']),
                                ('rate_quickbook_id', '=', rate['TaxRateRef']['value'])])
                            if user_type:
                                rate_ids.append(user_type.id)
                        if rec['Id']:
                            quickbook_id = rec['Id']

                        tax_code_id = self.env['account.tax'].search([('quickbook_id', '=', quickbook_id),
                                          ('type_tax_use', '=', 'purchase'), ('backend_id', '=', backend_id)])
                        vals = {
                            'name': name or 'QBO' + rec['Name'],
                            'description': description,
                            'amount': amount,
                            'amount_type': option,
                            'tax_group_id': 1,
                            'children_tax_ids': [(6, 0, rate_ids)] or None,
                            'type_tax_use': 'purchase',
                            'backend_id': backend_id,
                            'quickbook_id': quickbook_id,
                        }
                        if not tax_code_id:
                            try:
                                a = super(QBAccountTax, self).create(vals)
                                a.env.cr.commit()
                                return a
                            except:
                                _logger.info(_("Issue while importing Account Purchase Tax " + vals.get('name') + ". Please check if there are any missing values in Quickbooks."))
                        else:
                            tax_code = tax_code_id.write(vals)
                            return tax_code

    def tax_import_batch(self, backend_id, filters=None):
        """ Import Tax Code Details. """
        # Fetch the backend configuration
        backend = self.env['qb.backend'].browse(backend_id)

        arguments = 'taxcode'
        count = 1
        record_ids = ['start']
        filters['url'] = 'taxcode'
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
            raise UserError(_("There was an issue importing accounts. Please check the logs for details."))

    def tax_rate_import_batch(self, model_name, backend_id, filters=None):
        """ Prepare the import of vendor """
        arguments = 'taxrate'
        record_ids = self.get_ids(arguments, backend_id, record_id=False)
        if record_ids:
            if 'Vendor' in record_ids['QueryResponse']:
                record_ids = record_ids['QueryResponse']['Vendor']
                for record_id in record_ids:
                    self.env['res.partner'].with_delay(channel="root.data").importer(arguments=arguments, backend_id=backend_id, record_id=int(record_id['Id']))

    def importer(self, arguments, backend_id, filters, record_id):
        backend = self.env['qb.backend'].browse(backend_id)
        quick_export_adapter = QuickExportAdapter(backend)
        data = quick_export_adapter.get_ids(arguments, backend, filters, record_id)
        if data:
            self._import_dependencies(data, filters, backend_id)
            self.tax_code_import_mapper(backend_id, data)

    def _import_dependencies(self, data, filters, backend_id):
        """Import the dependencies for the record."""
        backend = self.env['qb.backend'].browse(backend_id)
        quick_export_adapter = QuickExportAdapter(backend)
        record = data
        _logger.info("API DATA: %s", data)

        def process_tax_rate_list(tax_rate_list, tax_use, get_ids_func):
            """Process a tax rate list for a given tax use (sale or purchase)."""
            if tax_rate_list and tax_rate_list.get('TaxRateDetail'):
                for rate in tax_rate_list.get('TaxRateDetail', []):
                    # Extract the TaxRateRef value and ensure it's cast to int when needed
                    tax_rate_ref = rate.get('TaxRateRef', {}).get('value')
                    try:
                        tax_rate_ref = int(tax_rate_ref)
                    except (ValueError, TypeError):
                        pass

                    # Retrieve tax rate details. Depending on your design, you can choose either:
                    # quick_export_adapter.get_ids or self.get_ids. Here, we use the passed-in function.
                    values = get_ids_func('taxrate', backend, filters, record_id=tax_rate_ref)
                    if not values:
                        continue

                    val = values.get('TaxRate')
                    if not val:
                        continue

                    # Determine adjustment flag and amount based on SpecialTaxType.
                    special_type = val.get('SpecialTaxType', '')
                    if special_type == "ADJUSTMENT_RATE":
                        adjustment = True
                        amount = 0
                    else:
                        adjustment = False
                        amount = val.get('RateValue', 0)

                    # Search for an existing account.tax record.
                    search_tax = self.env['account.tax'].search([
                        ('backend_id', '=', backend_id),
                        ('rate_quickbook_id', '=', val.get('Id'))
                    ])
                    # Prepare the tax record values.
                    tax_vals = {
                        'name': val.get('Name'),
                        'description': val.get('Description'),
                        'amount': amount,
                        'tax_group_id': 1,
                        'type_tax_use': tax_use,
                        'amount_type': search_tax.amount_type if search_tax else 'percent',
                        'active': val.get('Description'),
                        'rate_quickbook_id': val.get('Id'),
                        'backend_id': backend_id,
                    }

                    if search_tax:pass
                        # search_tax.write(tax_vals)
                    else:
                        try:
                            self.env['account.tax'].create(tax_vals)
                        except Exception as e:
                            _logger.error("Account Tax creation error: %s", str(e))

        # Process SalesTaxRateList if present.
        tax_code = record.get('TaxCode', {})
        if 'SalesTaxRateList' in tax_code:
            process_tax_rate_list(
                tax_code.get('SalesTaxRateList'),
                tax_use='sale',
                get_ids_func=quick_export_adapter.get_ids
            )
        # Process PurchaseTaxRateList if present.
        if 'PurchaseTaxRateList' in tax_code:
            # Notice here we are using self.get_ids; if possible, consider unifying the approach.
            process_tax_rate_list(
                tax_code.get('PurchaseTaxRateList'),
                tax_use='purchase',
                get_ids_func=quick_export_adapter.get_ids
            )
        return

    @api.model
    def default_get(self,fields):
        res=super(QBAccountTax,self).default_get(fields)
        ids=self.env['qb.backend'].search([]).id
        res['backend_id']=ids
        return res