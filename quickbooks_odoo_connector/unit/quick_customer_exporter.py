import logging
from .backend_adapter import QuickExportAdapter

_logger = logging.getLogger(__name__)

class QboCustomerExport(QuickExportAdapter):
    """ Models for QBO customer export """

    def get_shipping_address(self, shipping_ids):
        """ return shipping address od customer """
        shipping = []
        if shipping_ids:
            for shipping_id in shipping_ids:
                shipping.append({
                    "first_name": shipping_id.ship_first_name or '',
                    "last_name": shipping_id.ship_last_name or '',
                    "address_1": shipping_id.ship_address1 or '',
                    "address_2": shipping_id.ship_address2 or '',
                    "city": shipping_id.ship_city or '',
                    "state": shipping_id.ship_state.code or '',
                    "postcode": shipping_id.ship_zip or '',
                    "country": shipping_id.ship_country.code or '',
                })
            return shipping[0]
        return shipping

    def export_partner(self, method, arguments, partner_type='customer'):
        """ Export customer or vendor data to QBO """
        _logger.debug("Start calling QBO api %s", method)
        partner = arguments[1]
        is_customer = partner_type == 'customer'

        result_dict = {
            "BillAddr": {
                "Line1": partner.street or '',
                "Line2": partner.street2 or '',
                "City": partner.city or '',
                "Country": partner.country_id.name or '',
                "CountrySubDivisionCode": partner.state_id.name or '',
                "PostalCode": partner.zip or '',
            },
            "Title": getattr(partner.title, "name", '') or '',
            "GivenName": getattr(partner, "first_name", '') or '',
            "FamilyName": getattr(partner, "last_name", '') or '',
            "CompanyName": getattr(partner, "company_name", '') or '',
            "DisplayName": partner.name,
            "PrimaryPhone": {"FreeFormNumber": partner.phone or ''},
            "PrimaryEmailAddr": {"Address": partner.email or ''},
            "Mobile": {"FreeFormNumber": partner.mobile or ''},
            "WebAddr": {"URI": partner.website or ''},
        }

        # Payment term and currency
        if is_customer:
            value = getattr(getattr(partner, "property_payment_term_id", ''), "quickbook_id", '')
            result_dict["SalesTermRef"] = {
                "value": value or ''
            }
            pricelist = getattr(partner, "property_product_pricelist", '')
            if pricelist and pricelist.currency_id:
                result_dict["CurrencyRef"] = {"value": str(pricelist.currency_id.name)}
        else:
            value = getattr(getattr(partner, "property_supplier_payment_term_id", ''), "quickbook_id", '')
            result_dict["TermRef"] = {
                "value": value or ''
            }
            currency = getattr(partner, "property_purchase_currency_id", '')
            if currency:
                result_dict["CurrencyRef"] = {"value": str(currency.name)}
        # Handle update operation
        if '?operation=update&minorversion=75' in self.get_api_method(method, arguments):
            result = self.importer_updater(method, arguments)
            key = 'Customer' if is_customer else 'Vendor'
            data = result.get(key, {})
            result_dict.update({
                "sparse": data.get('sparse'),
                "Id": data.get('Id'),
                "SyncToken": data.get('SyncToken'),
            })
        res = self.export(method, result_dict, arguments)
        res_dict = res.json() if res else None
        errors_dict = None if res else res.json()
        return {
            'status': res.status_code if res else None,
            'data': res_dict or {},
            'applied_data': result_dict,
            'errors': errors_dict or {},
            'name': partner
        }