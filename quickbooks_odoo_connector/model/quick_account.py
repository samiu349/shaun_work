import logging
from odoo import models, fields, api, _
from odoo.exceptions import UserError
from ..unit.backend_adapter import QuickExportAdapter
from ..unit.quick_account_exporter import QboAccountExport
_logger = logging.getLogger(__name__)


class QBAccounts(models.Model):
    _inherit = 'account.account'

    backend_id = fields.Many2one(comodel_name='qb.backend',
                                 string='Quick Backend', store=True,
                                 readonly=False, required=False,
                                 )
    quickbook_id = fields.Char(
        string='ID on Quickbook', readonly=False, required=False)
    account_type = fields.Selection(
        selection=[
            ("asset_receivable", "Receivable"),
            ("asset_cash", "Bank and Cash"),
            ("asset_current", "Current Assets"),
            ("asset_non_current", "Non-current Assets"),
            ("asset_prepayments", "Prepayments"),
            ("asset_fixed", "Fixed Assets"),
            ("liability_payable", "Payable"),
            ("liability_credit_card", "Credit Card"),
            ("liability_current", "Current Liabilities"),
            ("liability_non_current", "Non-current Liabilities"),
            ("equity", "Equity"),
            ("equity_unaffected", "Current Year Earnings"),
            ("income", "Income"),
            ("income_other", "Other Income"),
            ("expense", "Expenses"),
            ("expense_depreciation", "Depreciation"),
            ("expense_direct_cost", "Cost of Revenue"),
            ("off_balance", "Off-Balance Sheet"),
            ("liability_qb_1", "Accounts Payable"),
            ("asset_qb_1", "Accounts Receivable"),
            ("expense_qb_1", "Expense"),
            ("liability_qb_2", "Other Current Liability"),
            ("asset_qb_2", "Other Current Asset"),
            ("asset_qb_3", "Bank"),
            ("expense_qb_2", "Cost of Goods Sold"),
            ("expense_qb_3", "Other Expense"),
            ("expense_qb_4", "Other Income"),
            ("liability_qb_4", "Credit Card"),
            ("liability_qb_3", "Long Term Liability"),
            ("equity_qb_1", "Equity"),
            ("asset_qb_4", "Fixed Asset"),
            ("asset_qb_5", "Other Assets"),
        ],
        string="Type", tracking=True,
        required=True,
        compute='_compute_account_type', store=True, readonly=False, precompute=True,
        help="Account Type is used for information purpose, to generate country-specific legal reports, and set the rules to close a fiscal year and generate opening entries."
    )

    def account_import_mapper(self, backend_id, data):
        _logger.info("API DATA: %s", data)

        # Ensure we have account data
        rec = data.get('Account')
        if not rec:
            raise UserError(_("No Account data found in the response."))

        # Retrieve name and code; generate a code if not provided
        name = rec.get('Name', False)
        code = rec.get('AcctNum') or self.env['ir.sequence'].next_by_code('account.account')

        # Set reconcile flag and map account type if provided
        reconcile = False
        if rec.get('AccountType'):
            account_type_dict = dict(self._fields['account_type'].selection)
            # Map the API account type to our internal key
            user_type = next((k for k, v in account_type_dict.items() if v == rec['AccountType']), False)
            if rec['AccountType'] in ('Accounts Receivable', 'Accounts Payable'):
                reconcile = True
        else:
            user_type = False

        quickbook_id = rec.get('Id', False)

        # Search for an existing account using quickbook_id and backend_id
        account_obj = self.env['account.account']
        account_record = account_obj.search([
            ('quickbook_id', '=', quickbook_id),
            ('backend_id', '=', backend_id)
        ])

        # Prepare values to update or create the account
        vals = {
            'name': name,
            'code': code,
            'account_type': user_type or False,
            'backend_id': backend_id,
            'quickbook_id': quickbook_id,
            'reconcile': reconcile,
        }

        # If the account doesn't exist, create it; otherwise, update it
        if not account_record:
            try:
                new_account = super(QBAccounts, self).create(vals)
                self.env.cr.commit()  # Note: use commit with caution
                return new_account
            except Exception as e:
                raise UserError(
                    _("Issue while importing Chart of Account '%s'. Please check if there are any missing values in QuickBooks. Error: %s") % (
                    name, e))
        else:
            account_record.write(vals)
            return account_record

    def account_import_batch_new(self, backend_id, filters=None):
        """ Import Account Details. """
        # Fetch the backend configuration
        backend = self.env['qb.backend'].browse(backend_id)

        # Initialize arguments and filters
        arguments = 'account'
        filters = filters or {}  # Avoid issues if filters are None
        filters['url'] = 'account'
        filters['count'] = 1  # Starting count is 1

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
            self.account_import_mapper(backend_id, data)

    def sync_account(self):
        for backend in self.backend_id:
            self.export_account_data(backend)
        return

    def sync_account_multiple(self):
        for rec in self:
            for backend in rec.backend_id:
                rec.export_account_data(backend)
        return

    def export_account_data(self, backend):
        """ export account and create or update backend """
        if not self.backend_id:
            return
        mapper = self.env['account.account'].search(
            [('backend_id', '=', backend.id), ('quickbook_id', '=', self.quickbook_id)], limit=1)
        method = 'account'
        arguments = [mapper.quickbook_id or None, self]
        export = QboAccountExport(backend)
        res = export.export_account(method, arguments)

        if mapper.id == self.id and self.quickbook_id:
            if mapper and (res['status'] == 200 or res['status'] == 201):
                mapper.write(
                    {'backend_id': backend.id, 'quickbook_id': res['data']['Account']['Id']})
            elif (res['status'] == 200 or res['status'] == 201):
                arguments[1].write(
                    {'backend_id': backend.id, 'quickbook_id': res['data']['Account']['Id']})
        elif (res['status'] == 200 or res['status'] == 201):
            arguments[1].write(
                {'backend_id': backend.id, 'quickbook_id': res['data']['Account']['Id']})

        if res['status'] == 500 or res['status'] == 400:
            for errors in res['errors']['Fault']['Error']:
                msg = errors['Message']
                code = errors['code']
                name = res['name']
                details = 'Message: ' + msg + '\n' + 'Code: ' + \
                          code + '\n' + 'Name: ' + \
                    str(name.name) + '\n' + 'Detail: ' + errors['Detail'] +'\n' +'Applied Data: ' + str(res['applied_data'])
                
                
                if msg == "Duplicate Name Exists Error":
                    dup_id = details.split("=")[1]

                    self.quickbook_id = dup_id
                    
                else:
                    
                    if errors['code'] == '2090':
                        _logger.info(_("Account export" + details))
                        # raise UserError(
                        #     _("Please Check Whether Income Account Field and Expense Account Field Empty Or Not Synced "))
                    else:
                         _logger.info(_("Account export" + details))

    @api.model
    def default_get(self, fields):
        res = super(QBAccounts, self).default_get(fields)
        ids = self.env['qb.backend'].search([]).id
        res['backend_id'] = ids
        return res


