import webbrowser
from base64 import b64encode
from datetime import datetime

from stdnum.exceptions import ValidationError

from odoo import models, fields, api, _
from odoo.exceptions import UserError
from requests_oauthlib import OAuth1Session
from requests_oauthlib import OAuth2Session
from urllib.parse import urlparse
from urllib.parse import parse_qs
import logging
from ..unit.backend_adapter import QuickExportAdapter

class bk_backend(models.Model):
    _name = 'qb.backend'
    _description = 'Quickbook Backend Configuration'

    name = fields.Char(string='name')
    location = fields.Char("Url", required=True, default="Enter url")
    client_key = fields.Char("Consumer key",  default='Enter key')
    client_secret = fields.Char("Consumer Secret", default='Enter secret')
    type = fields.Selection([('oauth1', 'OAuth1'),
                             ('oauth2', 'OAuth2')],
                            default='oauth2',
                            string='Oauth Type')
    connection_type = fields.Selection([('sandbox','Sandbox'),('production','Production')], string='Connection To')

    # oauth1 fields
    request_token_url = fields.Char(
        "Request Token URl", default='https://oauth.intuit.com/oauth/v1/get_request_token')
    access_token_url = fields.Char(
        "Access Token URl", default='https://oauth.intuit.com/oauth/v1/get_access_token')
    authorization_base_url = fields.Char(
        "Authorization Base URl", default='https://appcenter.intuit.com/connect/begin')
    company_id = fields.Char("Company Id")
    resource_owner_key = fields.Char(string="Token")
    resource_owner_secret = fields.Char(string="Token Secret")
    signature_method = fields.Char(string="Signature Method")
    verify_ssl = fields.Boolean("Verify SSL")
    default_lang_id = fields.Many2one(
        comodel_name='res.lang',
        string='Default Language',
        help="If a default language is selected, the records "
             "will be imported in the translation of this language.\n"
             "Note that a similar configuration exists "
             "for each storeview.",
    )
    asset_account_ref = fields.Many2one(
        comodel_name='account.account',
        string="Asset Account",
    )
    new_url = fields.Char("Authorized New Url")
    go_to = fields.Char("Go to this link")

    # oauth2 fields
    redirect_uri = fields.Char("Redirect URI", required=True, default=("/callback"), help= "If your are running on the localhost remove https//")
    oauth2_authorization_base_url = fields.Char("Authorization Base URL", required=True,
                                                default='https://appcenter.intuit.com/connect/oauth2',readonly=True)
    token_url = fields.Char("Token URL", required=True,
                            default='https://oauth.platform.intuit.com/oauth2/v2/tokens/bearer' ,readonly=True)
    scope = fields.Selection([
        ('com.intuit.quickbooks.accounting', 'Accounting'),
        ('com.intuit.quickbooks.payment', 'Payment'),
        ('all', 'All')],
        string='Scope', default='com.intuit.quickbooks.accounting')
    token_type = fields.Char(string='Token Type',
                             help='Identifies the type of token returned. At this time, this field will always have the value Bearer', readonly=True)
    x_refresh_token_expires_in = fields.Char(string='X Refresh Token Expires In ',
                                             help='The remaining lifetime, in seconds, for the connection, after which time the user must re-grant access, See refresh_token policy for details.')
    refresh_token = fields.Char(string='Refresh Token', help='A token used when refreshing the access token.' , readonly=True)
    access_token = fields.Char(string='Access Token', help='The token that must be used to access the QuickBooks API.', readonly=True)
    expires_in = fields.Char(string='Expires In',help='The remaining lifetime of the access token in seconds. The value always returned is 3600 seconds (one hour). Use the refresh token to get a fresh one',readonly=True)
    expires_at = fields.Char(string='Expires At',help='The remaining lifetime of the access token in seconds. The value always returned is 3600 seconds (one hour). Use the refresh token to get a fresh one. See Refreshing the access token for further information.',readonly=True)
    token = fields.Char(string='Token', help='The token that must be used to access the QuickBooks API.', readonly=True)
    o2_auth_url = fields.Char("Authorized Url")
    o2_go_to = fields.Char(string="Go to link" )
    data = fields.Selection(selection=[
        ('all', 'Import All Data'),
        ('custom', 'Import Custom Data'),
    ], string='Import Data', default='all', required=True)
    copied_redirect_url = fields.Char('Copied Redirect URL',readonly=True)
    start_date = fields.Date(string='Data Import Start Date')
    end_date = fields.Date(string='Data Import End Date')
    connection_by = fields.Selection([('open', 'Open ID'), ('oauth2', 'Oauth2')], string='Connection Type')

    # check dates constraints
    @api.constrains('start_date', 'end_date')
    def _check_dates(self):
        for record in self:
            if record.start_date >record.end_date:
                raise UserError("Start date should be less than end date!")

    record_no = fields.Char(string='Record No', default='1')

    @api.onchange('connection_type')
    def get_connection_location(self):
        for rec in self:
            if rec.connection_by == 'open':
                redirect_uri = (
                    f"https://odooqbo.techspawn.net/openid_auth?"
                    f"domain={rec.redirect_uri}&purchase_code=vropco@123!"
                    f"&purchase_username=mark@seasidevacationhomes.com&base_url="
                )
                if rec.connection_type == 'sandbox':
                    rec.location = 'https://sandbox-quickbooks.api.intuit.com/v3/company/'
                    redirect_uri += "sandbox-quickbooks.api.intuit.com"
                else:
                    rec.location = 'https://quickbooks.api.intuit.com/v3/company/'
                    redirect_uri += "quickbooks.api.intuit.com"
                rec.o2_go_to = redirect_uri
            else:
                if rec.connection_type == 'sandbox':
                    rec.location = 'https://sandbox-quickbooks.api.intuit.com/v3/company/'
                else:
                    rec.location = 'https://quickbooks.api.intuit.com/v3/company/'

    def test_open_id(self):
        url = self.copied_redirect_url
        parsed_url = urlparse(url)
        captured_value = parse_qs(parsed_url.query)['access_token'][0]
        self.access_token = captured_value

        company_id_fetched = parse_qs(parsed_url.query)['company_id'][0]
        self.company_id = company_id_fetched

        refresh_token_fetched = parse_qs(parsed_url.query)['refresh_token'][0]
        self.refresh_token = refresh_token_fetched

        token_type_fetched = parse_qs(parsed_url.query)['token_type'][0]
        self.token_type = token_type_fetched

        client_id_fetched = parse_qs(parsed_url.query)['client_id'][0]
        self.client_key = client_id_fetched

        client_secret_fetched = parse_qs(parsed_url.query)['client_secret_key'][0]
        self.client_secret = client_secret_fetched

    # Two step oauth2 authorization
    def qb_authorization_o2_step1(self):
        if self.scope == 'all':
            scope = ['com.intuit.quickbooks.accounting',
                     'com.intuit.quickbooks.payment',
                     'openid',
                     'profile',
                     'email',
                     'phone',
                     'address']
        elif self.scope == 'com.intuit.quickbooks.accounting':
            scope = self.scope
        elif self.scope == 'com.intuit.quickbooks.payment':
            scope = self.scope
        qbo = OAuth2Session(self.client_key, scope=scope, redirect_uri=self.redirect_uri)
        authorization_url, state = qbo.authorization_url(self.oauth2_authorization_base_url)
        self.write({'o2_go_to': authorization_url,
                    'o2_auth_url': self.o2_auth_url, })

    def qb_authorization_o2_step2(self):
        if self.scope == 'all':
            scope = ['com.intuit.quickbooks.accounting',
                     'com.intuit.quickbooks.payment',
                     'openid',
                     'profile',
                     'email',
                     'phone',
                     'address']
        elif self.scope == 'com.intuit.quickbooks.accounting':
            scope = self.scope
        elif self.scope == 'com.intuit.quickbooks.payment':
            scope = self.scope
        qbo = OAuth2Session(self.client_key, scope=scope, redirect_uri=self.redirect_uri)
        redirect_response = self.o2_auth_url
        fetch_toke = qbo.fetch_token(self.token_url, client_secret=self.client_secret,
                                     authorization_response=redirect_response)
        self.write({'token_type': fetch_toke.get('token_type'),
                    'x_refresh_token_expires_in': fetch_toke.get('x_refresh_token_expires_in'),
                    'refresh_token': fetch_toke.get('refresh_token'),
                    'access_token': fetch_toke.get('access_token'),
                    'expires_in': fetch_toke.get('expires_in'),
                    'expires_at': fetch_toke.get('expires_at')})
        self.write({'token': fetch_toke})
        con_url = self.location + self.company_id + '/customer/1'
        r = qbo.get(con_url)

    def qb_auth_o2_auto_step2(self, context):
        obj = self.env['qb.backend'].search([('id', '=', context['id'])])
        if context['scope'] == 'all':
            scope = ['com.intuit.quickbooks.accounting',
                     'com.intuit.quickbooks.payment',
                     'openid', 'profile', 'email', 'phone', 'address']
        elif context['scope'] == 'com.intuit.quickbooks.accounting':
            scope = context['scope']
        elif context['scope'] == 'com.intuit.quickbooks.payment':
            scope = context['scope']
        qbo = OAuth2Session(context['client_key'], scope=scope, redirect_uri=context['redirect_uri'])
        redirect_response = context['o2_auth_url']
        fetch_toke = qbo.fetch_token(context['token_url'], client_secret=context['client_secret'],
                                     authorization_response=redirect_response)
        obj.write({'token_type': fetch_toke.get('token_type'),
                   'x_refresh_token_expires_in': fetch_toke.get('x_refresh_token_expires_in'),
                   'refresh_token': fetch_toke.get('refresh_token'),
                   'access_token': fetch_toke.get('access_token'),
                   'expires_in': fetch_toke.get('expires_in'),
                   'expires_at': fetch_toke.get('expires_at')})
        obj.write({'token': fetch_toke})
        con_url = context['location'] + context['company_id'] + '/customer/1'
        r = qbo.get(con_url)

    def test_connection(self):
        """ Test backend connection """
        location = self.location
        cons_key = self.client_key
        sec_key = self.client_secret
        verify_ssl = self.verify_ssl
        realm_id = self.company_id
        headerauth = OAuth2Session(cons_key)
        headers = {'Authorization': 'Bearer %s' % self.access_token, 'content-type': 'application/json',
                   'accept': 'application/json'}

        # con_url = str(self.location +'/' + self.company_id + '/customer/1')
        con_url = f"{location}{realm_id}/companyinfo/{realm_id}?minorversion=75"

        re = headerauth.get(con_url, headers=headers)
        if not self.o2_go_to and self.company_id:
            raise UserError(_("please check comapny id or go to link"))

        if re.status_code == 404:
            raise UserError(_("Enter Valid url"))

        val = re.json()
        logging.info(val)
        msg = ''
        if 'errors' in re.json():
            msg = val['errors'][0]['message'] + '\n' + val['errors'][0]['code']
            raise UserError(_(msg))
        elif re.status_code == 200:
            message_id = self.env['message.wizard'].create({'message': _("Great! Connection Successful")})
            return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }
        elif re.status_code == 400 and val['Fault']['Error'][0]['code'] == '610':
            raise UserError(_("Connection Establised! Something you're trying to use has been made inactive"))
        else:
            raise UserError(_(
                "Connection Lost! Please check the values entered and extra space after the values given by mistake or Refresh the Connection"))

    def refresh_connection(self):
        """ Refresh backend connection """

        headeroauth = OAuth2Session(self.client_key)

        client_cred = (self.client_key + ":" + self.client_secret).encode('utf-8')
        b = bytes(client_cred)
        auth = "Basic " + b64encode(b).decode('utf-8')

        api_method = 'https://oauth.platform.intuit.com/oauth2/v2/tokens/bearer'

        headers = {
            'authorization': auth,
            'accept': 'application/json',
            'content-type': 'application/x-www-form-urlencoded',
        }
        body = {
            'grant_type': 'refresh_token',
            'refresh_token': self.refresh_token
        }
        fetch_toke = headeroauth.post(api_method, data=body, headers=headers)

        if fetch_toke.status_code == 200:
            keys = fetch_toke.json()
            self.write({'refresh_token': keys['refresh_token'],
                        'access_token': keys['access_token'],
                        'token_type': keys['token_type'],
                        'x_refresh_token_expires_in': keys['x_refresh_token_expires_in'],
                        'expires_in': keys['expires_in'], })
            self.write({'token': fetch_toke})

    def refresh_connection_action(self):
        """ Refresh backend connection """

        self = self.search([('type', '=', 'oauth2')])
        headeroauth = OAuth2Session(self.client_key)

        client_cred = (self.client_key + ":" + self.client_secret).encode('utf-8')
        b = bytes(client_cred)
        auth = "Basic " + b64encode(b).decode('utf-8')

        api_method = 'https://oauth.platform.intuit.com/oauth2/v2/tokens/bearer'
        headers = {
            'authorization': auth,
            'accept': 'application/json',
            'content-type': 'application/x-www-form-urlencoded',
        }
        body = {
            'grant_type': 'refresh_token',
            'refresh_token': self.refresh_token
        }
        fetch_toke = headeroauth.post(api_method, data=body, headers=headers)
        if fetch_toke.status_code == 200:
            keys = fetch_toke.json()
            self.write({'refresh_token': keys['refresh_token'],
                        'access_token': keys['access_token'],
                        'token_type': keys['token_type'],
                        'x_refresh_token_expires_in': keys['x_refresh_token_expires_in'],
                        'expires_in': keys['expires_in'], })
            self.write({'token': fetch_toke})

    def qb_authorization(self):

        oauth = OAuth1Session(self.client_key, self.client_secret,
                              callback_uri='http://localhost:8069/web/auth/')
        request_response = oauth.fetch_request_token(self.request_token_url)
        self.write({'resource_owner_key': request_response.get('oauth_token')})
        self.write(
            {'resource_owner_secret': request_response.get('oauth_token_secret')})
        # 3. Redirect user to your provider implementation for authorization
        # Cut and paste the authorization_url and run it in a browser
        authorization_url = oauth.authorization_url(
            self.authorization_base_url)
        webbrowser.open(authorization_url)
        self.write({'go_to': authorization_url})
        # 4. Get the authorization verifier code from the casllback url
        # redirect response is the complete callback_uri after you have
        # authorized access to a company
        # string_vals = request.httprequest.query_string

    def qb_authorization_step2(self):

        oauth = OAuth1Session(self.client_key, self.client_secret,
                              self.resource_owner_key, self.resource_owner_secret)
        redirect_response = self.new_url
        data = oauth.parse_authorization_response(redirect_response)
        self.write({'company_id': data.get('realmId')})
        # 5. Fetch the access token
        # At this point, oauth session object already has the request token and
        # At this point, oauth session object already has the request token and
        # request token secret
        fetch_response = oauth.fetch_access_token(self.access_token_url)
        self.write({'resource_owner_key': fetch_response.get('oauth_token')})
        self.write(
            {'resource_owner_secret': fetch_response.get('oauth_token_secret')})

    def import_account_new(self):
        import_start_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        self.env['account.account'].account_import_batch_new(
            backend_id=self.id,
            filters={'from_date': None, 'to_date': import_start_time}
        )
        return True

    def import_accounts(self):
        """ Import Accounts from QBO """
        QuickExportAdapter._check_queue_job_installed(self)
        for backend in self:
            backend.test_connection()
            backend.import_account_new()
        message_id = self.env['message.wizard'].create({'message': _("Accounts imported Successfully")})
        return {
            'name': _('Successful'),
            'type': 'ir.actions.act_window',
            'view_mode': 'form',
            'res_model': 'message.wizard',
            'res_id': message_id.id,
            'target': 'new'
        }

    def import_taxcode(self):
        import_start_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        backend_id = self.id
        from_date = None
        self.env['account.tax'].tax_import_batch(
            backend_id=backend_id,
            filters={'from_date': from_date,
                     'to_date': import_start_time}
        )
        return True

    def import_taxes(self):
        """ Import Tax Code From QBO """
        QuickExportAdapter._check_queue_job_installed(self)
        for backend in self:
            backend.test_connection()
            backend.import_taxcode()
        message_id = self.env['message.wizard'].create({'message': _("Taxcode imported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }

    def import_employee_new(self):
        import_start_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        backend_id = self.id
        from_date = None
        self.env['hr.employee'].employee_import_batch_new(
            backend_id=backend_id,
            filters={'from_date': from_date,
                     'to_date': import_start_time}
        )
        return True

    def import_employees_new(self):
        """ Import Employees From QBO """
        QuickExportAdapter._check_queue_job_installed(self)
        for backend in self:
            backend.test_connection()
            backend.import_employee_new()
        message_id = self.env['message.wizard'].create({'message': _("Employee imported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }

    def import_department(self):
        import_start_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        backend_id = self.id
        from_date = None
        self.env['hr.department'].department_import_batch(
            model_name='hr.department', backend_id=backend_id,
            filters={'from_date': from_date,
                     'to_date': import_start_time}
        )
        return True

    def import_departments(self):
        """ Import Department From QBO """
        QuickExportAdapter._check_queue_job_installed(self)
        for backend in self:
            backend.test_connection()
            backend.import_department()
        message_id = self.env['message.wizard'].create({'message': _("Employee's Department imported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }

    def import_invoice(self):
        import_start_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        backend_id = self.id
        from_date = None
        self.env['account.move'].invoice_import_batch(
            backend_id=backend_id,
            filters={'from_date': from_date,
                     'to_date': import_start_time}
        )
        return True

    def import_invoices(self):
        """ Import Invoices from QBO """
        QuickExportAdapter._check_queue_job_installed(self)
        for backend in self:
            backend.test_connection()
            backend.import_invoice()
        message_id = self.env['message.wizard'].create({'message': _("Invoices imported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }

    def import_bill(self):
        import_start_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        backend_id = self.id
        from_date = None
        self.env['account.move'].bill_import_batch(
            backend_id=backend_id,
            filters={'from_date': from_date,
                     'to_date': import_start_time}
        )
        return True

    def import_bills(self):
        """ Import categories from all websites """
        QuickExportAdapter._check_queue_job_installed(self)
        for backend in self:
            backend.test_connection()
            backend.import_bill()
        message_id = self.env['message.wizard'].create({'message': _("Bills imported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }

    def import_billpayment(self):
        import_start_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        backend_id = self.id
        from_date = None
        self.env['account.payment'].BillPayment_import_batch(
            backend_id=backend_id,
            filters={'from_date': from_date,
                     'to_date': import_start_time}
        )
        return True

    def import_billpayments(self):
        """ Import Vendor Bill Payment from all websites """
        QuickExportAdapter._check_queue_job_installed(self)
        for backend in self:
            backend.test_connection()
            backend.import_billpayment()
        message_id = self.env['message.wizard'].create({'message': _("Bills Payment imported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }

    def import_journal(self):
        import_start_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        backend_id = self.id
        from_date = None
        self.env['account.journal'].journal_batch_new(
            backend_id=backend_id,
            filters={'from_date': from_date,
                     'to_date': import_start_time}
        )
        return True

    def import_journals(self):
        """ Import journal Payment from all websites """
        QuickExportAdapter._check_queue_job_installed(self)
        for backend in self:
            backend.test_connection()
            backend.import_journal()
        message_id = self.env['message.wizard'].create({'message': _("Journal imported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }

    def import_invoicePayment(self):
        import_start_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        backend_id = self.id
        from_date = None
        self.env['account.payment'].payment_import_batch(
            backend_id=backend_id,
            filters={'from_date': from_date,
                     'to_date': import_start_time}
        )
        return True

    def import_invoicePayments(self):
        """ Import Cutsomer Invoice Payment from all websites """
        QuickExportAdapter._check_queue_job_installed(self)
        for backend in self:
            backend.test_connection()
            backend.import_invoicePayment()
        message_id = self.env['message.wizard'].create({'message': _("Invoice Payments imported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }

    def import_term(self):
        import_start_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        backend_id = self.id
        from_date = None
        self.env['account.payment.term'].term_import_batch(
            backend_id=backend_id,
            filters={'from_date': from_date,
                     'to_date': import_start_time}
        )
        return True

    def import_terms(self):
        """ Import Terms From QBO """
        QuickExportAdapter._check_queue_job_installed(self)
        for backend in self:
            backend.test_connection()
            backend.import_term()
        message_id = self.env['message.wizard'].create({'message': _("Payments terms imported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }

    def import_payment_method(self):
        import_start_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        backend_id = self.id
        from_date = None
        self.env['payment.provider'].payment_method_import_batch(
            backend_id=backend_id,
            filters={'from_date': from_date,
                     'to_date': import_start_time}
        )
        return True

    def import_payment_methods(self):
        """ Import Payment Method From QBO """
        QuickExportAdapter._check_queue_job_installed(self)
        for backend in self:
            backend.test_connection()
            backend.import_payment_method()
        message_id = self.env['message.wizard'].create({'message': _("Payments methods imported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }

    def import_customer_new(self):
        import_start_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        backend_id = self.id
        from_date = None
        self.env['res.partner'].customer_import_batch_new(
            backend_id=backend_id,
            filters={'from_date': from_date,
                     'to_date': import_start_time}
        )
        return True

    def import_customers_new(self):
        """ Import categories from all websites """
        QuickExportAdapter._check_queue_job_installed(self)
        for backend in self:
            backend.test_connection()
            backend.import_customer_new()
        message_id = self.env['message.wizard'].create({'message': _("Customer imported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }

    def import_vendor_new(self):
        import_start_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        backend_id = self.id
        from_date = None
        self.env['res.partner'].vendor_import_batch_new(
            backend_id=backend_id,
            filters={'from_date': from_date,
                     'to_date': import_start_time}
        )
        return True

    def import_vendors_new(self):
        """ Import categories from all websites """
        QuickExportAdapter._check_queue_job_installed(self)
        for backend in self:
            backend.test_connection()
            backend.import_vendor_new()
        message_id = self.env['message.wizard'].create({'message': _("Vendors imported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }

    def import_product_category(self):
        backend_id = self.id
        self.env['product.category'].item_category_import_batch_new(
            backend_id=backend_id,
        )
        return True

    def import_products_category(self):
        """ Import product or item from QBO """
        QuickExportAdapter._check_queue_job_installed(self)
        for backend in self:
            backend.test_connection()
            backend.import_product_category()
        message_id = self.env['message.wizard'].create({'message': _("Products Category imported Successfully")})
        return {
            'name': _('Successful'),
            'type': 'ir.actions.act_window',
            'view_mode': 'form',
            'res_model': 'message.wizard',
            'res_id': message_id.id,
            'target': 'new'
        }

    def import_product_new(self):
        import_start_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        backend_id = self.id
        from_date = None
        self.env['product.template'].item_import_batch_new(
            backend_id=backend_id,
            filters={'from_date': from_date,
                     'to_date': import_start_time}
        )
        return True

    def import_products_new(self):
        """ Import product or item from QBO """
        QuickExportAdapter._check_queue_job_installed(self)
        for backend in self:
            backend.test_connection()
            backend.import_product_new()
        message_id = self.env['message.wizard'].create({'message': _("Products imported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }

    def import_sale(self):
        import_start_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        backend_id = self.id
        from_date = None
        self.env['sale.order'].sale_import_batch(
            backend_id=backend_id,
            filters={'from_date': from_date,
                     'to_date': import_start_time}
        )
        return True

    def import_sales(self):
        """ Import SalesReceipt from all websites """
        QuickExportAdapter._check_queue_job_installed(self)
        for backend in self:
            backend.test_connection()
            backend.import_sale()
        message_id = self.env['message.wizard'].create({'message': _("Sales imported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }

    def import_estimate(self):
        import_start_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        backend_id = self.id
        from_date = None
        self.env['sale.order'].estimate_import_batch(
            backend_id=backend_id,
            filters={'from_date': from_date,
                     'to_date': import_start_time}
        )
        return True

    def import_estimates(self):
        """ Import Accounts from QBO """
        QuickExportAdapter._check_queue_job_installed(self)
        for backend in self:
            backend.test_connection()
            backend.import_estimate()
        message_id = self.env['message.wizard'].create({'message': _("Estimates imported Successfully")})
        return {
            'name': _('Successful'),
            'type': 'ir.actions.act_window',
            'view_mode': 'form',
            'res_model': 'message.wizard',
            'res_id': message_id.id,
            'target': 'new'
        }

    def import_purchase(self):
        import_start_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        backend_id = self.id
        from_date = None
        self.env['purchase.order'].purchase_import_batch(
            backend_id=backend_id,
            filters={'from_date': from_date,
                     'to_date': import_start_time}
        )
        return True

    def import_purchases(self):
        """ Import purchase from QBO """
        QuickExportAdapter._check_queue_job_installed(self)
        for backend in self:
            backend.test_connection()
            backend.import_purchase()
        message_id = self.env['message.wizard'].create({'message': _("Purchase orders imported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }

    def export_customers(self):
        """ Export all the customers of particular backend """
        self.test_connection()
        all_customers = self.env['res.partner'].search(
            [('backend_id', '=', self.id), ('customer_rank', '>', 0)])
        for customer in all_customers:
            QuickExportAdapter._check_queue_job_installed(self)
            customer.with_delay(channel="root.data").export_partner_data(self, partner_type='customer')
        message_id = self.env['message.wizard'].create({'message': _("Customer Exported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }
    
    def export_vendors(self):
        """ Export all the customers of particular backend """
        self.test_connection()
        all_vendors = self.env['res.partner'].search(
            [('backend_id', '=', self.id), ('supplier_rank', '>', 0)])
        for vendor in all_vendors:
            QuickExportAdapter._check_queue_job_installed(self)
            vendor.with_delay(channel="root.data").export_partner_data(self, partner_type='vendor')
        message_id = self.env['message.wizard'].create({'message': _("Vendors Exported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }
    
    def export_items(self):
        """ Export all the Product/items of particular backend """
        self.test_connection()
        all_items = self.env['product.template'].search(
            [('backend_id', '=', self.id)])
        for item in all_items:
            QuickExportAdapter._check_queue_job_installed(self)
            item.with_delay(channel="root.data").export_product_data(self)
        message_id = self.env['message.wizard'].create({'message': _("Product Exported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }
    def export_payment_methods(self):
        """ Export all the Payment methods of particular backend """
        self.test_connection()
        all_pay_methods = self.env['payment.provider'].search(
            [('backend_id', '=', self.id)])
        for methods in all_pay_methods:
            QuickExportAdapter._check_queue_job_installed(self)
            methods.with_delay(channel="root.data").export_payment_method_data(self)
        message_id = self.env['message.wizard'].create({'message': _("Payment Methods Exported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }
    def export_purchases(self):
        """ Export all the Payment methods of particular backend """
        self.test_connection()
        all_purchase = self.env['purchase.order'].search(
            [('backend_id', '=', self.id)])
        for purchase in all_purchase:
            QuickExportAdapter._check_queue_job_installed(self)
            purchase.with_delay(channel="root.data").export_purchase_data(self)
        message_id = self.env['message.wizard'].create({'message': _("Purchase orders Exported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }
    def export_invoice(self):
        """ Export all the Invoices of particular backend """
        self.test_connection()
        all_invoice = self.env['account.move'].search(
            [('backend_id', '=', self.id), ('move_type', '=', 'out_invoice')])
        for invoice in all_invoice:
            QuickExportAdapter._check_queue_job_installed(self)
            invoice.with_delay(channel="root.data").export_invoice_data(self)
        message_id = self.env['message.wizard'].create({'message': _("Invoices Exported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }
    def export_employees(self):
        """ Export all the Employees of particular backend """
        self.test_connection()
        all_emp = self.env['hr.employee'].search(
            [('backend_id', '=', self.id)])
        for emp in all_emp:
            QuickExportAdapter._check_queue_job_installed(self)
            emp.with_delay(channel="root.data").export_employee_data(self)
        message_id = self.env['message.wizard'].create({'message': _("Employee Exported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }
    def export_payments(self):
        """ Export all the Payment methods of particular backend """
        self.test_connection()
        all_payments = self.env['account.payment'].search(
            [('backend_id', '=', self.id)])
        for methods in all_payments:
            #Export Paid Invoice
            if methods.payment_type=='inbound':
                QuickExportAdapter._check_queue_job_installed(self)
                methods.with_delay(channel="root.data").export_payment_data(self)
            #Export Paid Vendor Bill
            if methods.payment_type=='outbound':
                QuickExportAdapter._check_queue_job_installed(self)
                methods.with_delay(channel="root.data").export_billpayment_data(self)
        message_id = self.env['message.wizard'].create({'message': _("Payment Exported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }
    def export_bills(self):
        """ Export all the Bills of particular backend """
        self.test_connection()
        all_bill = self.env['account.move'].search(
            [('backend_id', '=', self.id), ('move_type', '=', 'in_invoice')])
        for bill in all_bill:
            QuickExportAdapter._check_queue_job_installed(self)
            bill.with_delay(channel="root.data").export_bill_data(self)
        message_id = self.env['message.wizard'].create({'message': _("Bills Exported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }
    def export_accounts(self):
        """ Export all the Account of particular backend """
        self.test_connection()
        all_account = self.env['account.account'].search(
            [('backend_id', '=', self.id)])
        for acc in all_account:
            QuickExportAdapter._check_queue_job_installed(self)
            acc.with_delay(channel="root.data").export_account_data(self)
        message_id = self.env['message.wizard'].create({'message': _("Accounts Exported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }
    def export_departments(self):
        """ Export all the Departments of particular backend """
        self.test_connection()
        all_departments = self.env['hr.department'].search(
            [('backend_id', '=', self.id)])
        for dep in all_departments:
            QuickExportAdapter._check_queue_job_installed(self)
            dep.with_delay(channel="root.data").export_department_data(self)
        message_id = self.env['message.wizard'].create({'message': _("Departments Exported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }
    def export_sales(self):
        """ Export all the Sales of particular backend """
        self.test_connection()
        all_sales = self.env['sale.order'].search(
            [('backend_id', '=', self.id), ('send_as', '=', 'salesreceipt')])
        for sale in all_sales:
            QuickExportAdapter._check_queue_job_installed(self)
            sale.with_delay(channel="root.data").export_sale_data(self)
        message_id = self.env['message.wizard'].create({'message': _("Sales orders Exported Successfully")})
        return {
            'name': _('Successful'),
            'type': 'ir.actions.act_window',
            'view_mode': 'form',
            'res_model': 'message.wizard',
            'res_id': message_id.id,
            'target': 'new'
        }

    def export_estimate(self):
        """ Export all the Estimate of particular backend """
        self.test_connection()
        all_sales = self.env['sale.order'].search(
            [('backend_id', '=', self.id), ('send_as', '=', 'estimate')])
        for sale in all_sales:
            QuickExportAdapter._check_queue_job_installed(self)
            sale.with_delay(channel="root.data").export_sale_data(self)
        message_id = self.env['message.wizard'].create({'message': _("Estimates orders Exported Successfully")})
        return {
            'name': _('Successful'),
            'type': 'ir.actions.act_window',
            'view_mode': 'form',
            'res_model': 'message.wizard',
            'res_id': message_id.id,
            'target': 'new'
        }
    def export_tax(self):
        """ Export all tax the t of particular backend """
        self.test_connection()
        all_tax = self.env['account.tax'].search(
            [('backend_id', '=', self.id)])
        for tax in all_tax:
            QuickExportAdapter._check_queue_job_installed(self)
            tax.with_delay(channel="root.data").export_tax_data(self)
        message_id = self.env['message.wizard'].create({'message': _("Tax Exported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }
    def export_category(self):
        """ Export all the Product/items of particular backend """
        self.test_connection()
        all_items = self.env['product.category'].search(
            [('backend_id', '=', self.id)])
        for item in all_items:
            QuickExportAdapter._check_queue_job_installed(self)
            item.with_delay(channel="root.data").export_product_category_data(self)
        message_id = self.env['message.wizard'].create({'message': _("Product Category Exported Successfully")})
        return {
                'name': _('Successful'),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'message.wizard',
                'res_id': message_id.id,
                'target': 'new'
            }

class MessageWizard(models.TransientModel):
    _name = 'message.wizard'

    message = fields.Text('Message', readonly=True)
    name = fields.Text("Name")

    def action_ok(self):
        return {'type': 'ir.actions.act_window_close'}
