import logging
from odoo.exceptions import UserError
from odoo import models, fields, api, _
from ..unit.quick_department_exporter import QboDepartmentExport
from ..unit.backend_adapter import QuickExportAdapter

_logger = logging.getLogger(__name__)

class QBDepartment(models.Model):

    _inherit = 'hr.department'

    backend_id = fields.Many2one(comodel_name='qb.backend',
                                 string='Quick Backend', store=True,
                                 readonly=False, required=False,
                                 )
    quickbook_id = fields.Char(
        string='ID on Quickbook', readonly=False, required=False)

    def department_import_mapper(self, backend_id, data):
        record = data
        _logger.info("API Department Data: %s", data)

        if 'Department' not in record:
            _logger.warning("No department data found in record")
            return

        rec = record['Department']
        quickbook_id = rec.get('Id')

        if not quickbook_id:
            raise UserError(_("Missing QuickBooks ID in department data"))

        # Extract parent department if available
        parent_id = False
        if rec.get('ParentRef'):
            parent_department = self.env['hr.department'].search([
                ('quickbook_id', '=', rec['ParentRef'].get('value')),
                ('backend_id', '=', backend_id)
            ], limit=1)
            parent_id = parent_department.id if parent_department else False

        # Prepare values dictionary
        vals = {
            'name': rec.get('Name'),
            'active': rec.get('Active', False),
            'parent_id': parent_id,
            'backend_id': backend_id,
            'quickbook_id': quickbook_id,
        }

        # Find existing department
        department = self.env['hr.department'].search([
            ('quickbook_id', '=', quickbook_id),
            ('backend_id', '=', backend_id)
        ], limit=1)

        try:
            if department:
                result = department.write(vals)
            else:
                result = self.env['hr.department'].create(vals)

            self.env.cr.commit()
            return result
        except Exception as e:
            self.env.cr.rollback()
            _logger.error("Department import failed: %s", str(e), exc_info=True)
            error_msg = _("Error importing department %s: %s") % (vals.get('name'), str(e))
            raise UserError(error_msg)

    def department_import_batch(self, model_name, backend_id, filters=None):
        """ Import Customer Details. """
        backend = self.env['qb.backend'].browse(backend_id)
        arguments = 'department'
        count = 1
        record_ids = ['start']
        filters['url'] = 'department'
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
            raise UserError(_("There was an issue importing departments. Please check the logs for details."))


    def importer(self, arguments, backend_id, filters, record_id):
        backend = self.env['qb.backend'].browse(backend_id)
        quick_export_adapter = QuickExportAdapter(backend)
        data = quick_export_adapter.get_ids(arguments, backend, filters, record_id)
        if data:
            self._import_dependencies(data, filters, backend_id)
            self.department_import_mapper(backend_id, data)

    def sync_department(self):
        for backend in self.backend_id:
            self.export_department_data(backend)
        return

    def sync_employeedepartment_multiple(self):
        for rec in self:
            for backend in rec.backend_id:
               rec.with_delay(channel="root.data").export_department_data(backend)
        return

    def export_department_data(self, backend):
        """ export customer details, save username and create or update backend mapper """
        if not self.backend_id:
            return
        mapper = self.env['hr.department'].search(
            [('backend_id', '=', backend.id), ('quickbook_id', '=', self.quickbook_id)], limit=1)
        method = 'department'
        arguments = [mapper.quickbook_id or None, self]
        export = QboDepartmentExport(backend)
        res = export.export_department(method, arguments)
        
        if mapper.id == self.id and self.quickbook_id:
            if mapper and (res['status'] == 200 or res['status'] == 201):
                mapper.write(
                    {'backend_id': backend.id, 'quickbook_id': res['data']['Department']['Id']})
            elif (res['status'] == 200 or res['status'] == 201):
                arguments[1].write(
                    {'backend_id': backend.id, 'quickbook_id': res['data']['Department']['Id']})
        elif (res['status'] == 200 or res['status'] == 201):
                arguments[1].write(
                    {'backend_id': backend.id, 'quickbook_id': res['data']['Department']['Id']})

        if res['status'] == 500 or res['status'] == 400:
            for errors in res['errors']['Fault']['Error']:
                msg = errors['Message']
                code = errors['code']
                name = res['name']
                details = 'Message: ' + msg + '\n' + 'Code: ' + \
                    code + '\n' + 'Name: '+ str(name.name) + '\n' + 'Detail: ' + errors['Detail'] \
                          + '\n' + 'Applied Data: ' + str(res['applied_data'])
                if errors['code']:
                    _logger.info(_("Export Dept. :" +details))

    def _import_dependencies(self, data, filters, backend_id):
        """ Import the dependencies for the record"""
        record = data
        arguments = 'department'
        rec = record['Department']
        backend = self.env['qb.backend'].browse(backend_id)
        quick_export_adapter = QuickExportAdapter(backend)
        if rec.get('ParentRef'):
            parent_id = rec['ParentRef']['value']
            values = quick_export_adapter.get_ids(arguments, backend_id,
                                  filters, record_id=int(parent_id))
            if values:
                self.department_import_mapper(backend_id, data=values)

    @api.model
    def default_get(self,fields):
        res=super(QBDepartment,self).default_get(fields)
        ids=self.env['qb.backend'].search([]).id
        res['backend_id']=ids
        return res
