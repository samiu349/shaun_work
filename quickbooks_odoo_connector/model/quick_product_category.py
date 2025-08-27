import logging
from odoo import models, fields, api, _
from odoo.exceptions import UserError
from ..unit.quick_product_category_exporter import QboProductCategoryExport
from ..unit.backend_adapter import QuickExportAdapter
_logger = logging.getLogger(__name__)


class QBProductCategory(models.Model):
    _inherit = 'product.category'

    backend_id = fields.Many2one(comodel_name='qb.backend',
                                 string='Quick Backend', store=True,
                                 readonly=False, required=False,
                                 )
    quickbook_id = fields.Char(
        string='ID on Quickbook', readonly=False, required=False)
    quickbook_name=fields.Char(string='Quickbook Name')

    def product_category_import_mapper(self, backend_id, data):
        _logger.info("API DATA: %s", data)

        name = data.get('Name', False)
        quickbook_id = data.get('Id')

        # Get parent quickbook id from data and search for the corresponding category
        parent_ref_value = data.get('ParentRef', {}).get('value')
        parent_id = False
        if parent_ref_value:
            parent = self.env['product.category'].search([('quickbook_id', '=', parent_ref_value)], limit=1)
            parent_id = parent.id if parent else False

        vals = {
            'name': name,
            'parent_id': parent_id,
            'quickbook_id': quickbook_id,
        }

        # Update if exists; otherwise, create a new record.
        category = self.env['product.category'].search([('quickbook_id', '=', quickbook_id)], limit=1)
        if category:
            category.write(vals)
            return category
        else:
            return super(QBProductCategory, self).create(vals)

    def sync_product(self):
        """ Export the inventory configuration and quantity of a product. """
        for backend in self.backend_id:
            self.export_product_category_data(backend)
        return

    def export_product_category_data(self, backend):
        """ export customer details, save username and create or update backend mapper """
        if not self.backend_id:
            return
        mapper = self.env['product.category'].search(
            [('backend_id', '=', backend.id), ('quickbook_id', '=', self.quickbook_id)], limit=1)
        method = 'item'
        arguments = [mapper.quickbook_id or None, self]
        export = QboProductCategoryExport(backend)
        res = export.export_product_category(method, arguments, backend)
        if res['status'] == 555:
            values = {
                'name': self.name + ' ' + '(Category deleted from Quickbook)',
                'code': res['status'],
                'backend_id': backend,
                'response': res['data'],
                'quickbook_id': self.quickbook_id,
                'odoo_id': self.id,
            }
            return
        if mapper.id == self.id and self.quickbook_id:
            if mapper and (res['status'] == 200 or res['status'] == 201):
                try:
                    mapper.write(
                        {'backend_id': backend.id, 'quickbook_id': res['data']['Item']['Id'],'quickbook_name':res['data']['Item']['FullyQualifiedName']})
                except:
                    mapper.write(
                        {'backend_id': backend.id, 'quickbook_id': res['data']['Item']['Id']})

            elif (res['status'] == 200 or res['status'] == 201):
                try:
                    arguments[1].write(
                        {'backend_id': backend.id, 'quickbook_id': res['data']['Item']['Id'],
                         'quickbook_name': res['data']['Item']['FullyQualifiedName']})
                except:
                    arguments[1].write(
                        {'backend_id': backend.id, 'quickbook_id': res['data']['Item']['Id']})

        elif (res['status'] == 200 or res['status'] == 201):
                try:
                    arguments[1].write(
                        {'backend_id': backend.id, 'quickbook_id': res['data']['Item']['Id'],'quickbook_name':res['data']['Item']['FullyQualifiedName']})
                except:
                    arguments[1].write(
                        {'backend_id': backend.id, 'quickbook_id': res['data']['Item']['Id']})
        if res['status'] == 500 or res['status'] == 400:
            try:
                for errors in res['data']['Fault']['Error']:
                    msg = errors['Message']
                    code = errors['code']
                    name = res['name']
                    details = 'Message: ' + msg + '\n' + 'Code: ' + \
                        code + '\n' + 'Name: '+ str(name.name) + '\n' + 'Detail: ' + errors['Detail'] \
                            +'\n' + 'Applied Data: ' + str(res['applied_data'])
                    if errors['code']:
                        _logger.info(_(details))
            except:
                for errors in res['errors']['Fault']['Error']:
                    msg = errors['Message']
                    code = errors['code']
                    name = res['name']
                    details = 'Message: ' + msg + '\n' + 'Code: ' + \
                        code + '\n' + 'Name: '+ str(name.name) + '\n' + 'Detail: ' + errors['Detail'] \
                              +'\n' + 'Applied Data: ' + str(res['applied_data'])
                    if errors['code']:
                        _logger.info(_(details))

    def item_category_import_batch_new(self, backend_id, filters=None):
        """ Import Product Category Details. """
        backend = self.env['qb.backend'].browse(backend_id)
        arguments = 'item'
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
            raise UserError(_("There was an issue importing category. Please check the logs for details."))

    def importer(self, arguments, backend_id, filters, record_id):
        backend = self.env['qb.backend'].browse(backend_id)
        quick_export_adapter = QuickExportAdapter(backend)
        data = quick_export_adapter.get_ids(arguments, backend, filters, record_id)
        # If data is a dict with an 'Item' key, extract it and wrap it in a list.
        if isinstance(data, dict) and 'Item' in data:
            # Optionally, you can keep additional metadata from data (e.g., data.get('time'))
            data = [data['Item']]

        # Define processing order and initialize groups
        processing_order = ['root', 1, 2, 3]
        category_groups = {key: [] for key in processing_order}

        # Categorize records
        for record in data:
            if not record.get('ParentRef'):
                category_groups['root'].append(record)
                continue

            level = record.get('Level', 3)
            # Only allow valid levels (1, 2, 3), default to 3 otherwise.
            level = level if level in (1, 2, 3) else 3
            category_groups[level].append(record)

        # Process records in hierarchical order
        for level in processing_order:
            for category_data in category_groups[level]:
                self.product_category_import_mapper(backend_id, category_data)

    @api.model
    def default_get(self, fields):
        res = super(QBProductCategory, self).default_get(fields)
        ids = self.env['qb.backend'].search([]).id
        res['backend_id'] = ids
        return res