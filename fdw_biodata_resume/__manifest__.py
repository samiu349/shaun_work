{
    "name": "FDW Biodata Resume",
    "version": "18.0.1.0.0",
    "summary": "Exact FDW biodata-style resume for employees with printable PDF (Odoo 18)",
    "category": "Human Resources",
    "depends": ["hr"],
    "data": [
        "security/ir.model.access.csv",
        "data/paperformat.xml",
        "views/hr_employee_form_inherit.xml",
        "report/report_fdw_biodata.xml",
        "report/fdw_biodata_template.xml"
    ],
    "license": "LGPL-3",
    "installable": True,
    "application": False
}