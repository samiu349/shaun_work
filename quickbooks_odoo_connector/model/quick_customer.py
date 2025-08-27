import logging
from odoo import models, fields, api, _
from odoo.exceptions import  UserError
from requests_oauthlib import OAuth2Session
from ..unit.quick_customer_exporter import QboCustomerExport
from ..unit.backend_adapter import QuickExportAdapter

_logger = logging.getLogger(__name__)

class QBCustomer(models.Model):
    _inherit = 'res.partner'

    backend_id = fields.Many2one(comodel_name='qb.backend',
                                 string='Quick Backend', store=True,
                                 readonly=False, required=False,
                                 )
    company_name = fields.Char('Company Name', help='Quickbook Company Name')
    quickbook_id = fields.Char(
        string='ID on Quickbook', readonly=False, required=False, store=True)
    first_name = fields.Char('First Name', readonly=False)
    last_name = fields.Char('Last Name', readonly=False)


    def customer_import_mapper(self, backend_id, data):
        record = data
        _logger.info("API DATA :%s", data)

        # Determine record type (Customer/Vendor)
        record_type, rec = ('Customer', record['Customer']) if 'Customer' in record else \
            ('Vendor', record['Vendor']) if 'Vendor' in record else (None, None)
        if not record_type:
            return

        # Initialize common variables
        partner_vals = {
            'supplier_rank': 1 if record_type == 'Vendor' else 0,
            'customer_rank': 1 if record_type == 'Customer' else 0,
            'backend_id': backend_id,
            'quickbook_id': rec.get('Id'),
        }

        # Extract name components
        name = rec.get('DisplayName') if rec.get('DisplayName') != 'false' else ''
        first_name = rec.get('GivenName') if rec.get('GivenName') != 'false' else ''
        last_name = rec.get('FamilyName') if rec.get('FamilyName') != 'false' else ''
        partner_vals.update({
            'name': name or (f"{first_name} {last_name}" if first_name and last_name else None),
            'first_name': first_name,
            'last_name': last_name,
            'company_name': rec.get('CompanyName') if rec.get('CompanyName') != 'false' else '',
        })
        if 'Title' in rec:
            title_name = rec['Title'] if rec['Title'] != 'false' else ''
            if title_name := self.env['res.partner.title'].search(
                [('name', '=ilike', title_name)], limit=1):
                partner_vals['title'] = title_name.id
        if 'Notes' in rec:
            partner_vals['comment'] = rec['Notes'] if rec['Notes'] != 'false' else ''
        # Extract contact information
        contact_info = {}
        if 'PrimaryEmailAddr' in rec:
            contact_info['email'] = rec['PrimaryEmailAddr'].get('Address')
        if 'WebAddr' in rec:
            contact_info['website'] = rec['WebAddr'].get('URI')
        if 'PrimaryPhone' in rec:
            contact_info['phone'] = rec['PrimaryPhone'].get('FreeFormNumber')
        if 'Mobile' in rec:
            contact_info['mobile'] = rec['Mobile'].get('FreeFormNumber')
        partner_vals.update(contact_info)

        # Helper to process address
        def process_address(address, addr_type):
            if not address:
                return {}
            country = self.env['res.country'].search(
                [('name', '=ilike', address.get('Country', ''))], limit=1)
            state = self.env['res.country.state'].search([
                '|', ('name', '=ilike', address.get('CountrySubDivisionCode', '')),
                ('code', '=ilike', address.get('CountrySubDivisionCode', ''))
            ], limit=1)
            return {
                'type': addr_type,
                'street': address.get('Line1'),
                'street2': address.get('Line2'),
                'city': address.get('City'),
                'zip': address.get('PostalCode'),
                'country_id': country.id if country else None,
                'state_id': state.id if state else None,
                'name': name,
            }

        # Find existing partner first
        partner = self.env['res.partner'].search([
            ('quickbook_id', '=', partner_vals['quickbook_id']),
            ('backend_id', '=', backend_id)
        ], limit=1)

        if record_type == 'Customer':
            if partner:
                # Update existing partner data except addresses for now
                partner.write(partner_vals)

                # Update or create child addresses
                for addr_type, qb_field in [('invoice', 'BillAddr'), ('delivery', 'ShipAddr')]:
                    if addr_data := rec.get(qb_field):
                        addr_vals = process_address(addr_data, addr_type)
                        existing_child = partner.child_ids.filtered(lambda c: c.type == addr_type)
                        if existing_child:
                            existing_child.write(addr_vals)
                        else:
                            partner.write({'child_ids': [(0, 0, addr_vals)]})

            else:
                # Create new partner with children addresses
                child_ids = []
                for addr_type, qb_field in [('invoice', 'BillAddr'), ('delivery', 'ShipAddr')]:
                    if addr_data := rec.get(qb_field):
                        addr_vals = process_address(addr_data, addr_type)
                        child_ids.append((0, 0, addr_vals))
                partner_vals['child_ids'] = child_ids
                partner = self.env['res.partner'].create(partner_vals)

        else:  # Vendor
            # Map vendor address directly to main partner
            if partner:
                partner.write(partner_vals)
                if addr_data := rec.get('BillAddr'):
                    addr_vals = process_address(addr_data, 'invoice')
                    partner.write({
                        'street': addr_vals.get('street'),
                        'street2': addr_vals.get('street2'),
                        'city': addr_vals.get('city'),
                        'zip': addr_vals.get('zip'),
                        'country_id': addr_vals.get('country_id'),
                        'state_id': addr_vals.get('state_id'),
                    })
            else:
                if addr_data := rec.get('BillAddr'):
                    addr_vals = process_address(addr_data, 'invoice')
                    partner_vals.update({
                        'street': addr_vals.get('street'),
                        'street2': addr_vals.get('street2'),
                        'city': addr_vals.get('city'),
                        'zip': addr_vals.get('zip'),
                        'country_id': addr_vals.get('country_id'),
                        'state_id': addr_vals.get('state_id'),
                    })
                partner = self.env['res.partner'].create(partner_vals)

        # Process payment terms
        payment_term_field = 'SalesTermRef' if record_type == 'Customer' else 'TermRef'
        if payment_ref := rec.get(payment_term_field):
            term = self.env['account.payment.term'].search(
                [('quickbook_id', '=', payment_ref.get('value'))], limit=1)
            if term:
                key = 'property_payment_term_id' if record_type == 'Customer' else \
                    'property_supplier_payment_term_id'
                partner.write({key: term.id})

        # Process currency and pricelist
        if currency_ref := rec.get('CurrencyRef'):
            currency = self.env['res.currency'].search(
                [('name', '=', currency_ref.get('value'))], limit=1)
            if currency:
                pricelist = self.env['product.pricelist'].search(
                    [('currency_id', '=', currency.id)], limit=1)
                if not pricelist:
                    raise UserError(_("Missing pricelist for currency %s") % currency.name)
                partner.write({
                    'property_product_pricelist': pricelist.id,
                    'property_purchase_currency_id': currency.id,
                })

        return partner

    def customer_import_batch_new(self, backend_id, filters=None):
        """ Import Customer Details."""
        backend = self.env['qb.backend'].browse(backend_id)
        arguments = 'customer'
        count = 1
        end=1000
        record_ids = ['start']
        filters['url'] = 'customer'
        filters['count'] = count
        filters['end'] = end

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
            raise UserError(_("There was an issue importing customers. Please check the logs for details."))

    def vendor_import_batch_new(self, backend_id, filters=None):
        """ Prepare the import of vendor """
        backend = self.env['qb.backend'].browse(backend_id)
        arguments = 'vendor'
        count = 1
        record_ids = ['start']
        filters['url'] = 'vendor'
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
            raise UserError(_("There was an issue importing vendors. Please check the logs for details."))

    def importer(self, arguments, backend_id, filters, record_id):
        backend = self.env['qb.backend'].browse(backend_id)
        quick_export_adapter = QuickExportAdapter(backend)
        data = quick_export_adapter.get_ids(arguments, backend, filters, record_id)
        if data:
            self.customer_import_mapper(backend_id, data)

    def sync_customer_vendor(self):
        for rec in self:
            for backend in rec.backend_id:
                partner_type = 'vendor' if rec.supplier_rank else 'customer'
                rec.export_partner_data(
                    backend,
                    partner_type=partner_type
                )

    def sync_customer_multiple(self):
        for rec in self:
            for backend in rec.backend_id:
                partner_type = 'customer' if rec.customer_rank else 'vendor'
                rec.export_partner_data(
                    backend,
                    partner_type=partner_type
                )


    def export_partner_data(self, backend, partner_type='customer'):
        """
        Export customer or vendor details, save username and create or update backend mapper.
        partner_type: 'customer' or 'vendor'
        """
        if partner_type == 'customer' and not self.customer_rank > 0:
            return
        if partner_type == 'vendor' and not self.supplier_rank > 0:
            return
        mapper = self.env['res.partner'].search(
            [('backend_id', '=', backend.id), ('quickbook_id', '=', self.quickbook_id)], limit=1)
        method = partner_type
        arguments = [mapper.quickbook_id or None, self]
        export = QboCustomerExport(backend)
        res = export.export_partner(method, arguments, partner_type)

        key = 'Customer' if partner_type == 'customer' else 'Vendor'

        if mapper.id == self.id and self.quickbook_id:
            if mapper and (res['status'] == 200 or res['status'] == 201):
                mapper.write(
                    {'backend_id': backend.id, 'quickbook_id': res['data'][key]['Id']})
            elif (res['status'] == 200 or res['status'] == 201):
                arguments[1].write(
                    {'backend_id': backend.id, 'quickbook_id': res['data'][key]['Id']})
        elif (res['status'] == 200 or res['status'] == 201):
            arguments[1].write(
                {'backend_id': backend.id, 'quickbook_id': res['data'][key]['Id']})

        if res['status'] == 500 or res['status'] == 400:
            for errors in res['errors']['Fault']['Error']:
                msg = errors['Message']
                code = errors['code']
                name = res['name']
                details = (
                    'Message: ' + msg + '\n' +
                    'Code: ' + code + '\n' +
                    'Name: ' + str(name.name) + '\n' +
                    'Detail: ' + errors['Detail'] + '\n' +
                    'Applied Data: ' + str(res['applied_data'])
                )
                if errors['code']:
                    _logger.info(_(f"Export {partner_type} : {details}"))

    @api.model
    def default_get(self, fields):
        res = super(QBCustomer, self).default_get(fields)
        ids = self.env['qb.backend'].search([]).id
        res['backend_id'] = ids
        return res