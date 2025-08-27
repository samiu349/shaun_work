import logging
from odoo import models, fields, api, _
from odoo.exceptions import UserError
from ..unit.backend_adapter import QuickExportAdapter
from ..unit.quick_product_expoter import QboProductExport

_logger = logging.getLogger(__name__)


class QBProductTemplate(models.Model):
    _inherit = 'product.template'

    backend_id = fields.Many2one(comodel_name='qb.backend',
                                 string='Quick Backend', store=True,
                                 readonly=False, required=False,
                                 )

    quickbook_id = fields.Char(
        string='ID on Quickbook', readonly=False, required=False)
    image_name = fields.Char('Image Name', help='QBO Image Name')
    image_id = fields.Char('Image ID', help='QBO Image ID')
    purchase_tax_included = fields.Boolean(
        string='Purchase Tax Included', default=False)
    sales_tax_included = fields.Boolean(
        string='Sales Tax Included', default=False)
    abatement_rate = fields.Char()
    reverse_charge_rate = fields.Char()
    taxable = fields.Boolean(string='Taxable', default=False)

    def product_import_mapper(self, backend_id, data):
        # Extract record data (handle nested 'Item' if present)
        rec = data.get('Item', data)
        _logger.info("API DATA: %s", data)

        # Use dictionary.get to extract fields with defaults
        name = rec.get('Name', False)
        sku = rec.get('Sku', False)
        active = rec.get('Active', True)
        lst_price = float(rec.get('UnitPrice')) if rec.get('UnitPrice') else False
        purchase_tax_included = rec.get('PurchaseTaxIncluded', False)
        sales_tax_included = rec.get('SalesTaxIncluded', False)
        taxable = rec.get('Taxable', False)
        abatement_rate = rec.get('AbatementRate')
        reverse_charge_rate = rec.get('ReverseChargeRate')

        # Map product type; if not provided, default to 'product'
        product_type = {'Service': 'service',
                        'NonInventory': 'consu',
                        'Inventory': 'consu'}.get(rec.get('Type'), 'product')

        description = rec.get('Description', False)
        description_sale = rec.get('Description', False)
        standard_price = rec.get('PurchaseCost', False)

        # Lookup income and expense accounts if provided
        income_ref = rec.get('IncomeAccountRef')
        if income_ref:
            income_account = self.env['account.account'].search(
                [('quickbook_id', '=', income_ref.get('value'))])
            property_item_income = income_account.id if income_account else False
        else:
            property_item_income = False

        expense_ref = rec.get('ExpenseAccountRef')
        if expense_ref:
            expense_account = self.env['account.account'].search(
                [('quickbook_id', '=', expense_ref.get('value'))])
            property_item_expense = expense_account.id if expense_account else False
        else:
            property_item_expense = False

        # Determine product category from ParentRef if available
        product_category = ""
        parent_ref = rec.get('ParentRef', {})
        if parent_ref.get('name'):
            categ_name = parent_ref.get('name')
            parts = categ_name.split(':')
            search_name = parts[-1] if len(parts) > 1 else categ_name
            search_categ = self.env['product.category'].search([('name', '=', search_name)])
            product_category = next((cat.id for cat in search_categ if cat.quickbook_id), "")

        # Lookup tax records
        taxes_ids = []
        sales_tax = rec.get('SalesTaxCodeRef')
        if sales_tax:
            tax = self.env['account.tax'].search([
                ('type_tax_use', '=', 'sale'),
                ('quickbook_id', '=', sales_tax.get('value'))
            ])
            if tax:
                taxes_ids.append(tax.id)

        supplier_taxes_ids = []
        purchase_tax = rec.get('PurchaseTaxCodeRef')
        if purchase_tax:
            supplier_tax = self.env['account.tax'].search([
                ('type_tax_use', '=', 'purchase'),
                ('quickbook_id', '=', purchase_tax.get('value'))
            ])
            if supplier_tax:
                supplier_taxes_ids.append(supplier_tax.id)

        description_purchase = rec.get('PurchaseDesc', None)
        qty_available = rec.get('QtyOnHand', 0.0)
        quickbook_id = rec.get('Id')

        # Get warehouse record (assumes one warehouse with code 'WH')
        warehouse = self.env['stock.warehouse'].search([('code', '=', 'WH')])

        # Build values dictionary for product.template
        vals = {
            'name': name,
            'default_code': sku,
            'active': active,
            'list_price': lst_price,
            'purchase_tax_included': purchase_tax_included,
            'sales_tax_included': sales_tax_included,
            'taxable': taxable,
            'abatement_rate': abatement_rate,
            'reverse_charge_rate': reverse_charge_rate,
            'type': product_type,
            'description': description,
            'property_account_income_id': property_item_income,
            'taxes_id': [(6, 0, taxes_ids)] if taxes_ids else None,
            'supplier_taxes_id': [(6, 0, supplier_taxes_ids)] if supplier_taxes_ids else None,
            'description_sale': description_sale,
            'standard_price': standard_price,
            'description_purchase': description_purchase,
            'is_storable': True if rec.get('Type') == 'Inventory' else False,
            'backend_id': backend_id,
            'quickbook_id': quickbook_id,
        }
        if product_category:
            vals['categ_id'] = product_category

        # For products with no type specified (i.e. 'product'), add extra fields
        if product_type == 'consu' or rec.get('Type') == 'Inventory':
            vals.update({
                'qty_available': qty_available,
                'property_account_expense_id': property_item_expense,
            })
        # For inactive products, remove any suffixes from the name
        if not active and name:
            vals['name'] = str(name).split("(")[0]

        # Search for an existing product template
        item_id = self.env['product.template'].search([
            ('quickbook_id', '=', quickbook_id),
            ('backend_id', '=', backend_id),
            ('active', '=', active)
        ], limit=1)

        # Helper functions to create product and update inventory for Inventory items
        def create_product():
            # Depending on context, call super create appropriately.
            if __name__ == 'main':
                product_template = super(QBProductTemplate, self).create(vals)
            else:
                product_template = super(QBProductTemplate, self.env['product.template']).create(vals)
            product_template.env.cr.commit()
            return product_template

        def update_inventory(product_template):
            variant = self.env['product.product'].search([
                ('product_tmpl_id', '=', product_template.id),
                ('active', '=', active)
            ], limit=1)
            # If there are multiple variants, update inventory for each.
            if product_template.product_variant_ids:
                for var in product_template.product_variant_ids:
                    self.env['stock.quant'].with_context(inventory_mode=True).create({
                        'product_id': var.id,
                        'location_id': warehouse.lot_stock_id.id,
                        'inventory_quantity': rec.get('QtyOnHand', 0.0),
                    })
            else:
                self.env['stock.quant'].with_context(inventory_mode=True).create({
                    'product_id': variant.id,
                    'inventory_quantity': rec.get('QtyOnHand', 0.0),
                    'location_id': warehouse.lot_stock_id.id,
                })
            self.env['stock.quant'].search([('product_id', '=', variant.id)]).action_apply_inventory()

        # Create or update the product template
        if not item_id:
            try:
                if rec.get('Type') == 'Inventory':
                    product_template = create_product()
                    update_inventory(product_template)
                    return product_template
                elif rec.get('Type') in ['Service', 'NonInventory']:
                    product_template = create_product()
                    return product_template
            except Exception:
                _logger.info(
                    _("Issue while importing Product %s. Please check if there are any missing values in Quickbooks.")
                    % vals.get('name'))
        else:
            # For existing Inventory products, update stock if QtyOnHand is provided
            if rec.get('Type') == 'Inventory' and rec.get('QtyOnHand'):
                variant = self.env['product.product'].search([
                    ('product_tmpl_id', '=', item_id.id),
                    ('active', '=', active)
                ], limit=1)
                self.env['stock.quant'].with_context(inventory_mode=True).create({
                    'product_id': variant.id,
                    'inventory_quantity': rec.get('QtyOnHand', 0.0),
                    'location_id': warehouse.lot_stock_id.id,
                })
                self.env['stock.quant'].search([('product_id', '=', variant.id)]).action_apply_inventory()
            item_id.write(vals)
            return item_id

    def item_import_batch_new(self, backend_id, filters=None):
        """ Import Product Details. """
        backend = self.env['qb.backend'].browse(backend_id)
        arguments = 'item'
        count = 1
        filters['url'] = 'item'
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

    def importer(self, arguments, backend_id, filters, record_id):
        backend = self.env['qb.backend'].browse(backend_id)
        quick_export_adapter = QuickExportAdapter(backend)
        data = quick_export_adapter.get_ids(arguments, backend, filters, record_id)
        if data:
            self.product_import_mapper(backend_id, data)

    def sync_product(self):
        """ Export the inventory configuration and quantity of a product. """
        for backend in self.backend_id:
            self.export_product_data(backend)
        return

    def sync_product_multiple(self):
        for rec in self:
            for backend in rec.backend_id:
                rec.with_delay(channel="root.data").export_product_data(backend)
        return

    def export_product_data(self, backend):
        """ export customer details, save username and create or update backend mapper """
        if not self.backend_id:
            return
        mapper = self.env['product.template'].search(
            [('backend_id', '=', backend.id), ('quickbook_id', '=', self.quickbook_id)], limit=1)
        method = 'item'
        arguments = [mapper.quickbook_id or None, self]
        export = QboProductExport(backend)
        res = export.export_product(method, arguments)

        if mapper.id == self.id and self.quickbook_id:
            if mapper and (res['status'] == 200 or res['status'] == 201):
                mapper.write(
                    {'backend_id': backend.id, 'quickbook_id': res['data']['Item']['Id']})
            elif (res['status'] == 200 or res['status'] == 201):
                arguments[1].write(
                    {'backend_id': backend.id, 'quickbook_id': res['data']['Item']['Id']})
        elif (res['status'] == 200 or res['status'] == 201):
            arguments[1].write(
                {'backend_id': backend.id, 'quickbook_id': res['data']['Item']['Id']})

        if res['status'] == 500 or res['status'] == 400:
            for errors in res['errors']['Fault']['Error']:
                msg = errors['Message']
                code = errors['code']
                name = res['name']
                details = 'Message: ' + msg + '\n' + 'Code: ' + \
                          code + '\n' + 'Name: ' + str(name.name) + '\n' + 'Detail: ' + errors['Detail'] \
                          +'\n' +'Applied Data: ' + str(res['applied_data'])
                if errors['code']:
                    _logger.info(_("Export product: "+details))

    @api.model
    def default_get(self, fields):
        res = super(QBProductTemplate, self).default_get(fields)
        ids = self.env['qb.backend'].search([]).id
        res['backend_id'] = ids
        return res
