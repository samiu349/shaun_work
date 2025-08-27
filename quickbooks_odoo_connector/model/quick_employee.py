import logging
from odoo import models, fields, api, _
from odoo.exceptions import UserError
from ..unit.quick_employee_exporter import QboEmployeeExport
from ..unit.backend_adapter import QuickExportAdapter

_logger = logging.getLogger(__name__)

class QBEmployee(models.Model):
    _inherit = 'hr.employee'

    backend_id = fields.Many2one(comodel_name='qb.backend',
                                 string='Quick Backend', store=True,
                                 readonly=False, required=False,
                                 )
    quickbook_id = fields.Char(
        string='ID on Quickbook', readonly=False, required=False)
    first_name = fields.Char('First Name', readonly=False)
    middle_name = fields.Char('Middle Name', readonly=False)
    last_name = fields.Char('Last Name', readonly=False)
    billable_time = fields.Boolean(
        'Billable Time', readonly=False, default=False)
    hired_date = fields.Date('Hired Date', readonly=False, required=False)
    released_date = fields.Date(
        'Released Date', readonly=False, required=False)
    bill_rate = fields.Float('Bill Rate', readonly=False, required=False)

    def employee_import_mapper(self, backend_id, data):
        record = data
        _logger.info("API DATA: %s", data)

        if 'Employee' not in record:
            _logger.warning("No Employee data found in record")
            return

        rec = record['Employee']
        quickbook_id = rec.get('Id')
        if not quickbook_id:
            raise UserError(_("Missing QuickBooks ID in employee data"))

        # Name handling
        name = rec.get('DisplayName') or f"{rec.get('GivenName', '')} {rec.get('FamilyName', '')}".strip()

        # Contact info extraction
        def get_nested(key1, key2):
            return rec.get(key1, {}).get(key2)

        # Gender mapping
        gender_map = {'Male': 'male', 'Female': 'female'}

        # Prepare values
        vals = {
            'name': name,
            'first_name': rec.get('GivenName'),
            'last_name': rec.get('FamilyName'),
            'middle_name': rec.get('MiddleName'),
            'gender': gender_map.get(rec.get('Gender')),
            'active': rec.get('Active', True),
            'work_phone': get_nested('PrimaryPhone', 'FreeFormNumber'),
            'work_email': get_nested('PrimaryEmailAddr', 'Address'),
            'mobile_phone': get_nested('Mobile', 'FreeFormNumber'),
            'birthday': rec.get('BirthDate'),
            'barcode': rec.get('EmployeeNumber'),
            'identification_id': rec.get('SSN'),
            'billable_time': rec.get('BillableTime'),
            'hired_date': rec.get('HiredDate'),
            'released_date': rec.get('ReleasedDate'),
            'bill_rate': rec.get('BillRate'),
            'backend_id': backend_id,
            'quickbook_id': quickbook_id,
        }

        # Find existing employee
        employee = self.env['hr.employee'].search([
            ('quickbook_id', '=', quickbook_id),
            ('backend_id', '=', backend_id)
        ], limit=1)

        try:
            if employee:
                result = employee.write(vals)
            else:
                result = self.env['hr.employee'].create(vals)

            self.env.cr.commit()
            return result
        except Exception as e:
            self.env.cr.rollback()
            _logger.error("Employee import failed: %s", str(e), exc_info=True)
            raise UserError(_("Error importing employee %s: %s") % (vals.get('name'), str(e)))

    def employee_import_batch_new(self, backend_id, filters=None):
        """ Import Employee Details. """
        backend = self.env['qb.backend'].browse(backend_id)
        arguments = 'employee'
        count = 1
        record_ids = ['start']
        filters['url'] = 'employee'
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
            self.employee_import_mapper(backend_id, data)

    def sync_employee(self):
        for backend in self.backend_id:
            self.export_employee_data(backend)
        return

    def sync_employee_multiple(self):
        for rec in self:
            for backend in rec.backend_id:
                rec.with_delay(channel="root.data").export_employee_data(backend)
        return

    def export_employee_data(self, backend):
        """ export employee and create or update backend """
        if not self.backend_id:
            return
        mapper = self.env['hr.employee'].search(
            [('backend_id', '=', backend.id), ('quickbook_id', '=', self.quickbook_id)], limit=1)
        method = 'employee'
        arguments = [mapper.quickbook_id or None, self]
        export = QboEmployeeExport(backend)
        res = export.export_employee(method, arguments)
        
        if mapper.id == self.id and self.quickbook_id:
            if mapper and (res['status'] == 200 or res['status'] == 201):
                mapper.write(
                    {'backend_id': backend.id, 'quickbook_id': res['data']['Employee']['Id']})
            elif (res['status'] == 200 or res['status'] == 201):
                arguments[1].write(
                    {'backend_id': backend.id, 'quickbook_id': res['data']['Employee']['Id']})
        elif (res['status'] == 200 or res['status'] == 201):
            arguments[1].write(
                {'backend_id': backend.id, 'quickbook_id': res['data']['Employee']['Id']})

        if res['status'] == 500 or res['status'] == 400:
            for errors in res['errors']['Fault']['Error']:
                msg = errors['Message']
                code = errors['code']
                name = res['name']
                details = 'Message: ' + msg + '\n' + 'Code: ' + \
                          code + '\n' + 'Name: ' + str(name.name) + '\n' + 'Detail: ' + errors['Detail'] \
                          + '\n' + 'Applied Data: ' + str(res['applied_data'])
                if errors['code']:
                    _logger.info(_("Export employee: " + details))

    @api.model
    def default_get(self, fields):
        res = super(QBEmployee, self).default_get(fields)
        ids = self.env['qb.backend'].search([]).id
        res['backend_id'] = ids
        return res