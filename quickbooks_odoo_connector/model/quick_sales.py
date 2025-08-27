import logging
from odoo.exceptions import UserError
from odoo import models, fields, api, _
from requests_oauthlib import OAuth2Session
from ..unit.quick_sale_order_exporter import QboSalesOrderExport
from ..unit.backend_adapter import QuickExportAdapter

_logger = logging.getLogger(__name__)

class QBSaleOrder(models.Model):

    _inherit = 'sale.order'

    backend_id = fields.Many2one(comodel_name='qb.backend',
                                 string='Quick Backend', store=True,
                                 readonly=False, required=False,
                                 )
    quickbook_id = fields.Char(
        string='ID on Quickbook', readonly=False, required=False)
    send_as = fields.Selection([('salesreceipt','Sales Order'),('estimate','Estimate')],string='Send As')

    def sale_import_mapper(self, backend_id, data):
        _logger.info("API DATA: %s", data)
        backend = self.env['qb.backend'].browse(backend_id)
        quick_export_adapter = QuickExportAdapter(backend)
        rec = data.get('SalesReceipt', {})

        # Process customer/partner lookup
        customer_ref = rec.get('CustomerRef', {})
        partner = self.env['res.partner'].search([
            ('customer_rank', '>', 0),
            ('quickbook_id', '=', customer_ref.get('value'))
        ])
        partner_id = partner.id if partner else False
        # If no partner found, try to import customer
        if not partner_id:
            filters = {'url': 'customer', 'count': 1, 'end': 1000}
            customer_model = self.env['res.partner']
            customer_data = quick_export_adapter.get_ids('customer', backend_id, filters, customer_ref.get('value'))
            created_customer = customer_model.customer_import_mapper(backend_id, customer_data)
            partner_id = created_customer.quickbook_id

        quickbook_id = rec.get('Id')

        # Process order lines
        product_ids = []
        discount_percentage = 0  # default discount
        subtotal_value = next((item['Amount'] for item in rec.get('Line', []) if item.get('DetailType') == 'SubTotalLineDetail'), 0.0)
        for line in rec.get('Line', []):
            # Process SalesItemLineDetail lines
            discount_detail = line.get('DiscountLineDetail', {})
            if 'SalesItemLineDetail' in line:
                sales_detail = line['SalesItemLineDetail']
                item_ref = sales_detail.get('ItemRef', {})
                # Ensure both value and name are provided
                if 'value' in item_ref and 'name' in item_ref:
                    # Skip deleted items (checking case-insensitively)
                    if 'deleted' in item_ref.get('name', '').lower():
                        return
                    product_template = self.env['product.template'].search([
                        ('quickbook_id', '=', item_ref.get('value'))
                    ])
                    if not product_template:
                        continue
                    product = self.env['product.product'].search([
                        ('name', '=', product_template.name)
                    ], limit=1)
                    order = self.env['sale.order'].search([
                        ('backend_id', '=', backend_id),
                        ('quickbook_id', '=', quickbook_id)
                    ])

                    # Determine applicable tax(s)
                    tax_ids = []
                    tax_detail = rec.get('TxnTaxDetail', {}).get('TxnTaxCodeRef', {})
                    if self.env.company.partner_id.country_id.code != 'US':
                        if sales_detail.get('TaxCodeRef') and tax_detail:
                            tax_obj = self.env['account.tax'].search([
                                ('type_tax_use', '=', 'sale'),
                                ('amount_type', '=', 'group'),
                                ('quickbook_id', '=', tax_detail.get('value'))
                            ])
                            if tax_obj:
                                tax_ids.append(tax_obj.id)
                    else:
                        tax_code = sales_detail.get('TaxCodeRef', {}).get('value')
                        if tax_code == 'TAX' and tax_detail:
                            tax_obj = self.env['account.tax'].search([
                                ('type_tax_use', '=', 'sale'),
                                ('amount_type', '=', 'group'),
                                ('quickbook_id', '=', tax_detail.get('value'))
                            ])
                            if tax_obj:
                                tax_ids.append(tax_obj.id)

                    # Determine quantity and price unit
                    qty = sales_detail.get('Qty', 1)
                    price_unit = sales_detail.get('UnitPrice', line.get('Amount', 0.0))
                    # If Qty is missing, override price_unit and clear tax_ids
                    if 'Qty' not in sales_detail:
                        price_unit = line.get('Amount', 0.0)
                        tax_ids = []

                    result = {
                        'product_id': product.id,
                        'sequence': line.get('LineNum'),
                        'price_unit': price_unit,
                        'product_uom_qty': qty,
                        'tax_id': [(6, 0, tax_ids)],
                        'product_uom': 1,
                        'price_subtotal': line.get('Amount'),
                        'name': line.get('Description') or product.name,
                        'quickbook_id': line.get('Id'),
                    }

                    order_line = self.env['sale.order.line'].search([
                        ('order_id', '=', order.id),
                        ('quickbook_id', '=', line.get('Id'))
                    ])
                    if not order_line:
                        product_ids.append([0, 0, result])
                    else:
                        product_ids.append([1, order_line.id, result])
            # Process discount details if present
            elif 'DiscountLineDetail' in line:
                discount_amount = line.get('Amount', 0.0)
                total_tax = rec.get('TxnTaxDetail', {}).get('TotalTax', 0.0)
                if discount_detail.get('PercentBased') == False:
                    if line.get('DetailType') == 'DiscountLineDetail' and rec.get('ApplyTaxAfterDiscount') == True:
                        if subtotal_value > 0:
                            discount_percentage = (discount_amount / subtotal_value) * 100
                elif discount_detail.get('PercentBased') == True:
                    if line.get('DetailType') == 'DiscountLineDetail' and rec.get('ApplyTaxAfterDiscount') == False:
                        discount_percentage = discount_amount / (subtotal_value + total_tax) * 100
                    else:
                        discount_percentage = discount_detail.get('DiscountPercent', 0)
                else:
                    discount_percentage = 0

        # Now apply the discount percentage to the product_ids that have taxes
        for group in product_ids:
            for entry in group:
                if isinstance(entry, dict):
                    if entry.get('tax_id') and entry['tax_id'] != [(6, 0, [])] and rec.get('ApplyTaxAfterDiscount') == True:
                        entry.update({'discount': discount_percentage})

        # After updating discount percentage, apply the discount to all lines
        for group in product_ids:
            for entry in group:
                if isinstance(entry, dict):
                    entry.update({'discount': discount_percentage})
        # Get pricelist based on CurrencyRef
        price_list = False
        currency_ref = rec.get('CurrencyRef', {})
        if currency_ref:
            pricelist_rec = self.env['product.pricelist'].search([
                ('currency_id.name', '=', currency_ref.get('value'))
            ], limit=1)
            if pricelist_rec:
                price_list = pricelist_rec.id
            else:
                raise UserError('Create Pricelist of Currency {} - {}'.format(
                    currency_ref.get('value'), currency_ref.get('name')))

        # Search for an existing sale order
        order = self.env['sale.order'].search([
            ('quickbook_id', '=', quickbook_id),
            ('backend_id', '=', backend_id)
        ])

        vals = {
            'partner_id': partner_id,
            'date_order': rec.get('TxnDate'),
            'client_order_ref': rec.get('DocNumber', ''),
            'order_line': product_ids,
            'quickbook_id': quickbook_id,
            'backend_id': backend_id,
            'pricelist_id': price_list,
            'send_as': 'salesreceipt'
        }
        if not order:
            try:
                order = super(QBSaleOrder, self).create(vals)
                if discount_detail.get('PercentBased') == False and rec.get('ApplyTaxAfterDiscount') == False:
                    discount = self.env['sale.order.discount'].create({
                        'discount_type': 'amount',
                        'sale_order_id': order.id,
                        'discount_amount': discount_amount if discount_amount else 0.0,
                    })
                    discount.action_apply_discount()
                order.action_confirm()
                return order
            except Exception:
                raise UserError(_(
                    "Issue while importing Sales Receipt {}. Please check if there are any missing values in Quickbooks. "
                    "If not, then please make sure other dependent fields have been imported first."
                ).format(vals.get('client_order_ref')))
        else:
            return order

    def estimate_import_mapper(self, backend_id, data):
        _logger.info("API DATA :%s", data)
        backend = self.env['qb.backend'].browse(backend_id)
        quick_export_adapter = QuickExportAdapter(backend)
        # Extract the Estimate record; exit early if missing.
        rec = data.get('Estimate')
        if not rec:
            return

        # Partner lookup: first try to find an existing customer.
        customer_ref = rec.get('CustomerRef', {})
        partner = self.env['res.partner'].search([
            ('customer_rank', '>', 0),
            ('quickbook_id', '=', customer_ref.get('value'))
        ], limit=1)
        partner_id = partner.id if partner else False

        # If partner not found, attempt to customer.
        if not partner_id:
            filters = {'url': 'customer', 'count': 1, 'end': 1000}
            customer_model = self.env['res.partner']
            customer_data = quick_export_adapter.get_ids('customer', backend_id, filters, customer_ref.get('value'))
            created_customer = customer_model.customer_import_mapper(backend_id, customer_data)
            partner_id = created_customer.quickbook_id

        quickbook_id = rec.get('Id')

        # Process Estimate lines for order lines.
        product_ids = []
        for line in rec.get('Line', []):
            # Only process SalesItemLineDetail lines.
            if 'SalesItemLineDetail' not in line:
                continue
            sales_detail = line['SalesItemLineDetail']
            item_ref = sales_detail.get('ItemRef', {})
            # Ensure both keys exist.
            if not ('value' in item_ref and 'name' in item_ref):
                continue

            # If the item reference indicates deletion, exit (or consider skipping).
            if 'deleted' in item_ref.get('name', '').lower():
                return

            # Lookup the product template and product.
            product_template = self.env['product.template'].search([
                ('quickbook_id', '=', item_ref.get('value'))
            ], limit=1)
            if not product_template:
                continue
            product = self.env['product.product'].search([
                ('product_tmpl_id', '=', product_template.id)
            ], limit=1)

            # Lookup existing order for this estimate (if any).
            order = self.env['sale.order'].search([
                ('backend_id', '=', backend_id),
                ('quickbook_id', '=', quickbook_id)
            ], limit=1)

            # Determine applicable tax(s) based on country.
            tax_ids = []
            if self.env.company.partner_id.country_id.code != 'US':
                if sales_detail.get('TaxCodeRef'):
                    tax_obj = self.env['account.tax'].search([
                        ('type_tax_use', '=', 'sale'),
                        ('quickbook_id', '=', sales_detail.get('TaxCodeRef').get('value'))
                    ], limit=1)
                    if tax_obj:
                        tax_ids.append(tax_obj.id)
            else:
                if sales_detail.get('TaxCodeRef', {}).get('value') == 'TAX':
                    txn_tax_detail = rec.get('TxnTaxDetail', {}).get('TxnTaxCodeRef', {})
                    if txn_tax_detail:
                        tax_obj = self.env['account.tax'].search([
                            ('type_tax_use', '=', 'sale'),
                            ('quickbook_id', '=', txn_tax_detail.get('value'))
                        ], limit=1)
                        if tax_obj:
                            tax_ids.append(tax_obj.id)

            # Determine quantity and unit price.
            qty = sales_detail.get('Qty', 1)
            price_unit = sales_detail.get('UnitPrice', line.get('Amount', 0.0))
            if 'Qty' not in sales_detail:
                qty = 1
                price_unit = line.get('Amount', 0.0)
                tax_ids = []

            # Prepare the order line values.
            result = {
                'product_id': product.id,
                'sequence': line.get('LineNum'),
                'price_unit': price_unit,
                'product_uom_qty': qty,
                'tax_id': [(6, 0, tax_ids)],
                'product_uom': 1,
                'price_subtotal': line.get('Amount'),
                'name': line.get('Description') or product.name,
                'quickbook_id': line.get('Id'),
            }

            # Check if the order line already exists.
            existing_line = self.env['sale.order.line'].search([
                ('order_id', '=', order.id if order else False),
                ('quickbook_id', '=', line.get('Id'))
            ], limit=1)
            if not existing_line:
                product_ids.append([0, 0, result])
            else:
                product_ids.append([1, existing_line.id, result])

        # Lookup pricelist based on CurrencyRef.
        price_list = False
        currency_ref = rec.get('CurrencyRef', {})
        if currency_ref:
            pricelist_rec = self.env['product.pricelist'].search([
                ('currency_id.name', '=', currency_ref.get('value'))
            ], limit=1)
            if pricelist_rec:
                price_list = pricelist_rec.id
            else:
                raise UserError('Create Pricelist of Currency {} - {}'.format(
                    currency_ref.get('value'),
                    currency_ref.get('name')
                ))

        # Search for an existing sale order.
        order_id = self.env['sale.order'].search([
            ('quickbook_id', '=', quickbook_id),
            ('backend_id', '=', backend_id)
        ], limit=1)

        # Build values for the sale order.
        vals = {
            'partner_id': partner_id,
            'date_order': rec.get('TxnDate'),
            'client_order_ref': rec.get('DocNumber', ''),
            'order_line': product_ids,
            'quickbook_id': quickbook_id,
            'backend_id': backend_id,
            'pricelist_id': price_list,
            'send_as': 'estimate'
        }

        # Create a new sale order if one doesn't exist; otherwise, update it.
        if not order_id:
            try:
                order = super(QBSaleOrder, self).create(vals)
                txn_status = rec.get('TxnStatus')
                if txn_status == 'Pending':
                    return order
                elif txn_status == 'Accepted':
                    order.action_confirm()
                elif txn_status in ['Rejected', 'Closed']:
                    order._action_cancel()
                order.env.cr.commit()
                return order
            except Exception:
                raise UserError(_(
                    "Issue while importing Sales Receipt {}. Please check if there are any missing values in Quickbooks. "
                    "If not, then please make sure other dependent fields have been imported first."
                ).format(vals.get('client_order_ref')))
        else:
            if order_id.state == 'draft':
                order_id.write(vals)
                txn_status = rec.get('TxnStatus')
                if txn_status == 'Pending':
                    return order_id
                elif txn_status == 'Accepted' and order_id.state != 'sale':
                    order_id.action_confirm()
                elif txn_status in ['Rejected', 'Closed'] and order_id.state != 'cancel':
                    order_id._action_cancel()
                return order_id
            elif order_id.state == 'sale':
                if rec.get('TxnStatus') in ['Rejected', 'Closed'] and order_id.state != 'cancel':
                    order_id._action_cancel()
                return order_id
            else:
                return order_id

    def sale_import_batch(self, backend_id, filters=None):
        """ Import Sales Details. """
        backend = self.env['qb.backend'].browse(backend_id)
        arguments = 'salesreceipt'
        count = 1
        record_ids = ['start']
        filters['url'] = 'salesreceipt'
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
                        self.importer(arguments=arguments, backend_id=backend_id,
                                      filters=filters, record_id=record_id)
                    else:
                        _logger.warning("Record without 'Id' found, skipping.")
            else:
                _logger.info("No records found for import.")

        except Exception as e:
            _logger.error("Error during account import: %s", str(e))
            raise UserError(_("There was an issue importing sales. Please check the logs for details."))

    def importer(self, arguments, backend_id, filters, record_id):
        backend = self.env['qb.backend'].browse(backend_id)
        quick_export_adapter = QuickExportAdapter(backend)
        data = quick_export_adapter.get_ids(arguments, backend, filters, record_id)
        if data:
            self.sale_import_mapper(backend_id, data)

    def estimate_import_batch(self, backend_id, filters=None):
        """ Import Estimate Details. """
        backend = self.env['qb.backend'].browse(backend_id)
        arguments = 'estimate'
        count = 1
        record_ids = ['start']
        filters['url'] = 'estimate'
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
                        self.with_delay(channel="root.data").estimate_importer(arguments=arguments, backend_id=backend_id,
                                      filters=filters, record_id=record_id)
                    else:
                        _logger.warning("Record without 'Id' found, skipping.")
            else:
                _logger.info("No records found for import.")

        except Exception as e:
            _logger.error("Error during account import: %s", str(e))
            raise UserError(_("There was an issue importing estimates. Please check the logs for details."))


    def estimate_importer(self, arguments, backend_id, filters, record_id):
        backend = self.env['qb.backend'].browse(backend_id)
        quick_export_adapter = QuickExportAdapter(backend)
        data = quick_export_adapter.get_ids(arguments, backend, filters, record_id)
        if data:
            self.estimate_import_mapper(backend_id, data)

    def sync_sale(self):
        for backend in self.backend_id:
            self.export_sale_data(backend)
        return

    def export_sale_data(self, backend):
        """Export sale order details, save username and create or update backend mapper."""
        if not self.backend_id:
            return

        mapper = self.env['sale.order'].search(
            [('backend_id', '=', backend.id), ('quickbook_id', '=', self.quickbook_id)], limit=1)
        method = self.send_as
        arguments = [mapper.quickbook_id or None, self]
        export = QboSalesOrderExport(backend)
        res = export.export_sales_receipt(method, arguments)

        def _write_order_and_lines(target, data_key):
            target.write({'backend_id': backend.id, 'quickbook_id': res['data'][data_key]['Id']})
            response = res['data']
            order_lines = arguments[1].order_line
            for idx, line in enumerate(response[data_key]['Line']):
                if 'Id' in line and idx < len(order_lines):
                    order_lines[idx].write({'sequence': line['LineNum'], 'quickbook_id': line['Id']})

        if res['status'] in [200, 201]:
            data_key = 'SalesReceipt' if 'SalesReceipt' in res['data'] else 'Estimate'
            if mapper.id == self.id and self.quickbook_id:
                _write_order_and_lines(mapper, data_key)
            else:
                _write_order_and_lines(arguments[1], data_key)

        if res['status'] in [500, 400]:
            for error in res.get('errors', {}).get('Fault', {}).get('Error', []):
                msg = error.get('Message', '')
                code = error.get('code', '')
                name = getattr(res.get('name', ''), 'name', '')
                details = (
                    f"Message: {msg}\nCode: {code}\nName: {name}\nDetail: {error.get('Detail', '')}"
                )
                if code:
                    _logger.info(_("Export sale: " + details))
    @api.model
    def default_get(self,fields):
        res=super(QBSaleOrder,self).default_get(fields)
        ids=self.env['qb.backend'].search([]).id
        res['backend_id']=ids
        return res


class QBSaleOrder_line(models.Model):

    _inherit = 'sale.order.line'

    backend_id = fields.Many2one(comodel_name='qb.backend',
                                 string='quick Backend', store=True,
                                 readonly=False, required=False,
                                 )

    quickbook_id = fields.Char(
        string='ID on Quickbook', readonly=False, required=False)
