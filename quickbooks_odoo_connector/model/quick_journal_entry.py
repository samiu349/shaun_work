import logging
import time

from datetime import datetime
from odoo import models, fields, api,_
from odoo.exceptions import UserError
# from ..unit.quick_payment_term_exporter import QboPaymentTermExport
from ..unit.backend_adapter import QuickExportAdapter

_logger = logging.getLogger(__name__)

class QBJournalEntry(models.Model):
    _inherit = 'account.journal'

    backend_id = fields.Many2one(comodel_name='qb.backend',
                                 string='Quick Backend', store=True,
                                 readonly=False, required=False,
                                 )
    quickbook_id = fields.Char(
        string='ID on Quickbook', readonly=False, required=False)

    def sync_term(self):
        for backend in self.backend_id:
            self.journal_data(backend)
        return

    def journal_batch_new(self, backend_id, filters=None):
        """ Import journal Details. """
        backend = self.env['qb.backend'].browse(backend_id)
        arguments = 'journalentry'
        count = 1
        record_ids = ['start']
        filters['url'] = 'journalentry'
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
            self.journal_mapper_new(backend_id, data)

    def journal_mapper_new(self, backend_id, data):
        record = data
        _logger.info("API DATA %s", data)
        line_ids = []

        if 'JournalEntry' not in record:
            return

        rec = record['JournalEntry']
        create_date = rec.get('TxnDate')
        quickbook_id = rec.get('Id')
        doc_number = rec.get('DocNumber', '')
        refname = rec.get('PrivateNote', '')

        for lines in rec.get('Line', []):
            detail = lines.get('DetailType')
            posting_type = lines.get(detail, {}).get('PostingType')
            account_ref = lines.get(detail, {}).get('AccountRef', {}).get('value')
            description = lines.get('Description', '')
            amount = float(lines.get('Amount', 0))
            term = self.env['account.account'].search([('quickbook_id', '=', int(account_ref))], limit=1).id if account_ref else False

            if posting_type == "Credit":
                result = {'account_id': term, 'name': description, 'credit': amount}
                line_ids.append([0, 0, result])
            elif posting_type == "Debit":
                result = {'account_id': term, 'name': description, 'debit': amount}
                line_ids.append([0, 0, result])

        account_journal_id = self.env['account.move'].search([
            ('quickbook_id', '=', quickbook_id),
            ('backend_id', '=', backend_id)
        ], limit=1)

        vals = {
            'ref': refname,
            'date': create_date,
            'backend_id': backend_id,
            'quickbook_id': quickbook_id,
            'doc_number': doc_number,
            'line_ids': line_ids
        }
        if not account_journal_id:
            self.env['account.move'].create(vals)
        else:
            return account_journal_id