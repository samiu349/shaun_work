import logging
from odoo import models, fields, api,_
from odoo.exceptions import UserError
from requests_oauthlib import OAuth2Session
# from ..unit.quick_pay_method_exporter import QboPaymentMethodExport
from ..unit.backend_adapter import QuickExportAdapter

_logger = logging.getLogger(__name__)

class QBAccountMethod(models.Model):
    _inherit = 'payment.provider'

    backend_id = fields.Many2one(comodel_name='qb.backend',
                                 string='Quick Backend', store=True,
                                 readonly=False, required=False,
                                 )
    quickbook_id = fields.Char(
        string='ID on Quickbook', readonly=False, required=False)
    sync_date = fields.Datetime(string='Last synchronization date')
    payment_type = fields.Selection([('CREDIT_CARD', 'Credit Card'),
                                     ('NON_CREDIT_CARD', 'Non Credit Card')], 'Payment Type')

    def payment_method_import_mapper(self, backend_id, data):
        _logger.info("API DATA: %s", data)

        record = data.get('PaymentMethod', {})
        name = record.get('Name')
        payment_type = record.get('Type')
        quickbook_id = record.get('Id')

        partner_id = self.env['payment.provider'].search(
            [('quickbook_id', '=', quickbook_id), ('backend_id', '=', backend_id)]
        )
        vals = {
            'name': name,
            'payment_type': payment_type,
            'backend_id': backend_id,
            'quickbook_id': quickbook_id,
        }

        if not partner_id:
            try:
                new_partner = super(QBAccountMethod, self).create(vals)
                self.env.cr.commit()
                return new_partner
            except Exception as e:
                raise UserError(
                    _("Issue while importing {}. Please check if there are any missing values in Quickbooks.").format(
                        vals.get('name'))) from e
        else:
            partner_id.write(vals)
            return partner_id

    def payment_method_import_batch(self, backend_id, filters=None):
        """ Import Customer Details."""
        # Fetch the backend configuration
        backend = self.env['qb.backend'].browse(backend_id)
        arguments = 'paymentmethod'
        count = 1
        record_ids = ['start']
        filters['url'] = 'paymentmethod'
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
            self.payment_method_import_mapper(backend_id, data)

    def sync_PaymentMethod(self):
        for backend in self.backend_id:
            self.export_payment_method_data(backend)
        return

    # def export_payment_method_data(self, backend):
    #     """ export customer details, save username and create or update backend mapper """
    #     if not self.backend_id:
    #         return
    #     mapper = self.env['payment.provider'].search(
    #         [('backend_id', '=', backend.id), ('quickbook_id', '=', self.quickbook_id)], limit=1)
    #     method = 'paymentmethod'
    #     arguments = [mapper.quickbook_id or None, self]
    #     export = QboPaymentMethodExport(backend)
    #     res = export.export_payment_Method(method, arguments)
    #     # code for logger
    #     if res:
    #         if 'PaymentMethod' in res['data']:
    #             qb_id = res['data']['PaymentMethod']['Id']
    #         else:
    #             qb_id = None
    #         QuickExportAdapter.create_or_update_job(self, 'Export PaymentMethod', res['status'], backend.id,
    #                                                 res['data'] if res['data'] else res['errors'], res['applied_data'],
    #                                                 qb_id, self.id)

    #     if mapper.id == self.id and self.quickbook_id:
    #         if mapper and (res['status'] == 200 or res['status'] == 201):
    #             mapper.write(
    #                 {'backend_id': backend.id, 'quickbook_id': res['data']['PaymentMethod']['Id']})
    #         elif (res['status'] == 200 or res['status'] == 201):
    #             arguments[1].write(
    #                 {'backend_id': backend.id, 'quickbook_id': res['data']['PaymentMethod']['Id']})
    #     elif (res['status'] == 200 or res['status'] == 201):
    #         arguments[1].write(
    #             {'backend_id': backend.id, 'quickbook_id': res['data']['PaymentMethod']['Id']})

    #     if res['status'] == 500 or res['status'] == 400:
    #         for errors in res['errors']['Fault']['Error']:
    #             msg = errors['Message']
    #             code = errors['code']
    #             name = res['name']
    #             details = 'Message: ' + msg + '\n' + 'Code: ' + \
    #                       code + '\n' + 'Name: ' + str(name.name) + '\n' + 'Detail: ' + errors['Detail'] \
    #                       +'\n' +'Applied Data: ' + str(res['applied_data'])
    #             if errors['code']:
    #                 _logger.info(_("Payment Method Export: " + details))
