import logging
from odoo import models, fields, _
from odoo.exceptions import UserError
from requests_oauthlib import OAuth2Session
from ..unit.quick_payment_term_exporter import QboPaymentTermExport
from ..unit.backend_adapter import QuickExportAdapter
_logger = logging.getLogger(__name__)


class QBAccountTerm(models.Model):
    _inherit = 'account.payment.term'

    backend_id = fields.Many2one(comodel_name='qb.backend',
                                 string='Quick Backend', store=True,
                                 readonly=False, required=False,
                                 )
    quickbook_id = fields.Char(
        string='ID on Quickbook', readonly=False, required=False)

    def term_import_mapper(self, backend_id, data):
        record = data.get('Term', {})
        _logger.info("API DATA :%s", data)

        name = record.get('Name')
        note = record.get('Name')
        active = record.get('Active')
        quickbook_id = record.get('Id')

        if not name or not quickbook_id:
            return

        lines_pay_ids = []
        term = self.env['account.payment.term'].search(
            [('quickbook_id', '=', quickbook_id), ('name', '=', name)])
        line = term.line_ids

        if record.get('Type') == 'STANDARD':
            value = 'percent'
            duedate = record.get('DueDays')
        elif record.get('Type') == 'DATE_DRIVEN':
            value = 'percent'
            duedate = int(record.get('DayOfMonthDue', 1))

        result = {
            'nb_days': duedate,
            'value': value,
        }

        if not line:
            lines_pay_ids.append([0, 0, result])
        else:
            lines_pay_ids.append([1, line.id, result])

        pay_term_id = self.env['account.payment.term'].search(
            [('quickbook_id', '=', quickbook_id), ('backend_id', '=', backend_id)])
        vals = {
            'name': name,
            'note': note,
            'active': active,
            'line_ids': lines_pay_ids,
            'backend_id': backend_id,
            'quickbook_id': quickbook_id,
        }

        try:
            if not pay_term_id:
                pay_term = super(QBAccountTerm, self).create(vals)
                pay_term.env.cr.commit()
            else:
                pay_term_id.write(vals)
        except Exception as e:
            _logger.error("Payment Term not created " + str(e))

    def term_import_batch(self, backend_id, filters=None):
        """ Import term Details. """
        # Fetch the backend configuration
        backend = self.env['qb.backend'].browse(backend_id)
        arguments = 'term'
        count = 1
        record_ids = ['start']
        filters['url'] = 'term'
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


    def importer(self, arguments, backend_id, filters, record_id):
        backend = self.env['qb.backend'].browse(backend_id)
        quick_export_adapter = QuickExportAdapter(backend)
        data = quick_export_adapter.get_ids(arguments, backend, filters, record_id)
        if data:
            self.term_import_mapper(backend_id, data)

    def sync_term(self):
        for backend in self.backend_id:
            self.export_term_data(backend)
        return

    def export_term_data(self, backend):
        """ export term details, save username and create or update backend mapper """
        if not self.backend_id:
            return
        mapper = self.env['account.payment.term'].search(
            [('backend_id', '=', backend.id), ('quickbook_id', '=', self.quickbook_id)], limit=1)
        method = 'term'
        arguments = [mapper.quickbook_id or None, self]
        export = QboPaymentTermExport(backend)
        res = export.export_payment_term(method, arguments)

        if mapper.id == self.id:
            if mapper and (res['status'] == 200 or res['status'] == 201):
                mapper.write(
                    {'backend_id': backend.id, 'quickbook_id': res['data']['Term']['Id']})
            elif res['status'] == 200 or res['status'] == 201:
                self.env['account,.payment.term'].create(
                    {'backend_id': backend.id, 'quickbook_id': res['data']['Term']['Id']})
        elif res['status'] == 200 or res['status'] == 201:
            self.env['account,.payment.term'].create(
                {'backend_id': backend.id, 'quickbook_id': res['data']['Term']['Id']})

        if res['status'] == 500 or res['status'] == 400:
            for errors in res['errors']['Fault']['Error']:
                msg = errors['Message']
                code = errors['code']
                name = res['name']
                details = 'Message: ' + msg + '\n' + 'Code: ' + code + '\n' + 'Name: ' + name.name + '\n' + 'Detail: ' + \
                          errors['Detail']  +'\n' +'Applied Data: ' + str(res['applied_data'])
                if errors['code']:
                    _logger.info(_("Payment Terms :"+details))
