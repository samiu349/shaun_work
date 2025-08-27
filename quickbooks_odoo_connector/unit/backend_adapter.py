import json
import logging
import time
import datetime
from requests_oauthlib import OAuth1
from requests_oauthlib import OAuth2Session

from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class QboLocation(object):

    def __init__(self, location, client_key, client_secret, resource_owner_key, resource_owner_secret, company_id,
                 asset_account_ref, access_token, type):
        self._location = location
        self.client_key = client_key
        self.client_secret = client_secret
        self.resource_owner_key = resource_owner_key
        self.resource_owner_secret = resource_owner_secret
        self.company_id = company_id
        self.asset_account_ref = asset_account_ref
        self.access_token = access_token
        self.type = type

    @property
    def location(self):
        location = self._location
        return location


class QuickExportAdapter(object):
    """ External Records Adapter for QBO """

    def __init__(self, backend):

        backend = backend
        quick = QboLocation(
            backend.location,
            backend.client_key,
            backend.client_secret,
            backend.resource_owner_key,
            backend.resource_owner_secret,
            backend.company_id,
            backend.asset_account_ref,
            backend.access_token,
            backend.type)
        self.quick = quick


    def export(self, method, result_dict, arguments):

        def myconverter(o):
            if isinstance(o, datetime.date):
                return str(o)
        """ Export all data to quickbook"""
        if self.quick.type == 'oauth1':

            headeroauth = OAuth1(self.quick.client_key, self.quick.client_secret,
                                 self.quick.resource_owner_key, self.quick.resource_owner_secret,
                                 signature_type='auth_header')
        elif self.quick.type == 'oauth2':

            headeroauth = OAuth2Session(self.quick.client_key)

        headers = {'Authorization': 'Bearer %s' % self.quick.access_token,
                   'content-type': 'application/json', 'accept': 'application/json'}
        response_export = headeroauth.post(self.get_api_method(method, arguments), data=json.dumps(result_dict, default=myconverter), headers=headers)
        if response_export.status_code == 429:
            arguments[1].env.cr.commit()
            time.sleep(60)
            response_export = headeroauth.post(self.get_api_method(method, arguments), data=json.dumps(result_dict, default=myconverter), headers=headers)

        _logger.info("Export to api %s, status: %s, res : %s", self.get_api_method(method, arguments), response_export.status_code,
                     response_export.json())
        return response_export

    def importer_updater(self, method, arguments):
        """ Export all data to quickbook"""
        if self.quick.type == 'oauth1':

            headeroauth = OAuth1(self.quick.client_key, self.quick.client_secret,
                                 self.quick.resource_owner_key, self.quick.resource_owner_secret,
                                 signature_type='auth_header')
        elif self.quick.type == 'oauth2':

            headeroauth = OAuth2Session(self.quick.client_key)

        headers = {'Authorization': 'Bearer %s' % self.quick.access_token,
                   'content-type': 'application/json', 'accept': 'application/json'}
        ris = self.quick.location + self.quick.company_id + \
              '/' + method + '/' + str(arguments[0]) + '?minorversion=75'
        response = headeroauth.get(ris, headers=headers)
        if response.status_code == 429:
            arguments[1].env.cr.commit()
            time.sleep(60)
            response = headeroauth.get(ris, headers=headers)
        return response.json()

    def get_ids(self, arguments, backend, filters, record_id):
        headeroauth = OAuth2Session(backend.client_key)
        headers = {
            'Authorization': 'Bearer %s' % backend.access_token,
            'content-type': 'application/json',
            'accept': 'application/json'
        }
        base_query = '/query?query=select%20ID%20from%20'
        page_size = 1000  # maximum records per page
        results = []
        if not record_id:
            if backend.data == 'custom':
                sd = "{}-{}-{}".format(
                    backend.start_date.year,
                    str(backend.start_date.month).zfill(2),
                    str(backend.start_date.day).zfill(2)
                )
                ed = "{}-{}-{}".format(
                    backend.end_date.year,
                    str(backend.end_date.month).zfill(2),
                    str(backend.end_date.day).zfill(2)
                )
                start_position = 1
                while True:
                    query = (
                            "select ID from " + arguments +
                            " Where Metadata.CreateTime>'" + sd +
                            "' and Metadata.CreateTime<'" + ed + "' " +
                            "STARTPOSITION " + str(start_position) +
                            " MAXRESULTS " + str(page_size)
                    )
                    url = backend.location + backend.company_id + "/query?query=" + query + "&minorversion=75"
                    data = headeroauth.get(url, headers=headers)
                    if data.status_code != 200:
                        _logger.error("Failed to fetch data: %s", data.text)
                        break
                    page_result = self._process_response(data.content)
                    query_response = page_result.get('QueryResponse', {})
                    expected_keys = ['Account', 'TaxCode', 'Term', 'PaymentMethod', 'Customer', 'Vendor', 'Employee',
                                    'Department', 'Item', 'SalesReceipt', 'Estimate', 'Invoice', 'Payment',
                                    'PurchaseOrder', 'Bill', 'BillPayment', 'JournalEntry']
                    record_keys = [key for key in query_response if key in expected_keys]

                    if record_keys:
                        for key in record_keys:
                            key_records = query_response.get(key, [])
                            results.extend(key_records)
                    else:
                        _logger.warning("None of the expected keys found in QueryResponse: %s", query_response)

                    # Check if the total records fetched across all keys is less than page_size
                    combined_length = sum(len(query_response.get(key, [])) for key in record_keys)
                    if combined_length < page_size:
                        break
                    start_position += page_size

            elif backend.data == 'all':
                if backend.company_id:
                    start_position = backend.record_no or 1
                    while True:
                        url = (
                                backend.location + backend.company_id +
                                base_query + arguments +
                                "%20STARTPOSITION%20" + str(start_position) +
                                "%20MAXRESULTS%20" + str(page_size) +
                                "&minorversion=75"
                        )
                        data = headeroauth.get(url, headers=headers)
                        if data.status_code != 200:
                            _logger.error("Failed to fetch data: %s", data.text)
                            break
                        page_result = self._process_response(data.content)
                        query_response = page_result.get('QueryResponse', {})
                        expected_keys = ['Account', 'TaxCode', 'Term', 'PaymentMethod', 'Customer', 'Vendor', 'Employee',
                                        'Department', 'Item', 'SalesReceipt', 'Estimate', 'Invoice', 'Payment',
                                        'PurchaseOrder', 'Bill', 'BillPayment', 'JournalEntry']

                        record_keys = [key for key in query_response if key in expected_keys]

                        if record_keys:
                            for key in record_keys:
                                key_records = query_response.get(key, [])
                                results.extend(key_records)
                        else:
                            _logger.warning("None of the expected keys found in QueryResponse: %s", query_response)

                        # Check if the total records fetched across all keys is less than page_size
                        combined_length = sum(len(query_response.get(key, [])) for key in record_keys)
                        if combined_length < page_size:
                            break
                        start_position += page_size
                else:
                    raise UserError('Please add company ID')
        else:
            url = backend.location + backend.company_id + '/' + arguments + '/' + str(record_id) + '?minorversion=75'
            data = headeroauth.get(url, headers=headers)
            if data.status_code == 429:
                self.env.cr.commit()
                time.sleep(60)
                data = headeroauth.get(url, headers=headers)
            results = self._process_response(data.content)

        return results

    def _process_response(self, content):
        """
        Helper method to process the API response content.
        Ideally, use json.loads if the response is JSON.
        """
        try:
            data_decode = content.decode('utf-8')
            # For safety, use json.loads instead of eval if possible:
            import json
            result = json.loads(data_decode)
            return result
        except Exception as e:
            _logger.error("Error processing response: %s", e)
            return {}
    
    def get_api_method(self, method, args):
        """ get api for while exporting data"""
        api_method = None
        if method:
            if not args[0]:
                api_method = self.quick.location + \
                             self.quick.company_id + '/' + f'{method}' + '?minorversion=75'
            else:
                api_method = self.quick.location + self.quick.company_id + '/' + f'{method}' + '?operation=update&minorversion=75'
        return api_method

    def _check_queue_job_installed(self):
        """ 
        This method checks if the queue_job module is installed.
        If not, it raises an error to prevent further execution.
        """
        # Check if 'queue_job' is in the list of installed modules
        installed_modules = self.env['ir.module.module'].search([
            ('name', '=', 'queue_job'),
            ('state', '=', 'installed')
        ])

        if not installed_modules:
            raise UserError("The 'queue_job' module is required but not installed. Please install it first.")
