# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from datetime import date

class HrEmployee(models.Model):
    _inherit = "hr.employee"

    # A1 Personal Information
    fdw_dob = fields.Date(string="Date of Birth")
    fdw_age = fields.Integer(string="Age", compute="_compute_fdw_age", store=False)
    fdw_place_of_birth = fields.Char(string="Place of Birth")
    fdw_height_cm = fields.Float(string="Height (cm)")
    fdw_weight_kg = fields.Float(string="Weight (kg)")
    fdw_nationality = fields.Char(string="Nationality")
    fdw_home_address = fields.Char(string="Residential Address (Home Country)")
    fdw_repatriation_port = fields.Char(string="Port/Airport for Repatriation")
    fdw_home_contact = fields.Char(string="Home Country Contact No.")
    fdw_religion = fields.Char(string="Religion")
    fdw_education_level = fields.Char(string="Education Level")
    fdw_num_siblings = fields.Integer(string="No. of Siblings")
    fdw_marital_status = fields.Selection([
        ('single', 'Single'),
        ('married', 'Married'),
        ('divorced', 'Divorced'),
        ('widowed', 'Widowed'),
    ], string="Marital Status")
    fdw_num_children = fields.Integer(string="No. of Children")
    fdw_children_ages = fields.Char(string="Age(s) of Children")

    # A2 Medical History / Dietary Restrictions
    fdw_allergies = fields.Char(string="Allergies")
    fdw_illness_mental = fields.Boolean(string="Mental Illness")
    fdw_illness_epilepsy = fields.Boolean(string="Epilepsy")
    fdw_illness_asthma = fields.Boolean(string="Asthma")
    fdw_illness_diabetes = fields.Boolean(string="Diabetes")
    fdw_illness_hypertension = fields.Boolean(string="Hypertension")
    fdw_illness_tuberculosis = fields.Boolean(string="Tuberculosis")
    fdw_illness_heart_disease = fields.Boolean(string="Heart Disease")
    fdw_illness_malaria = fields.Boolean(string="Malaria")
    fdw_illness_operations = fields.Boolean(string="Operations")
    fdw_illness_others = fields.Char(string="Other Illnesses")
    fdw_physical_disabilities = fields.Char(string="Physical Disabilities")
    fdw_dietary_restrictions = fields.Char(string="Dietary Restrictions")
    fdw_food_no_pork = fields.Boolean(string="No Pork")
    fdw_food_no_beef = fields.Boolean(string="No Beef")
    fdw_food_others = fields.Char(string="Food Pref. Others")

    # A3 Others
    fdw_rest_days_per_month = fields.Integer(string="Rest Day(s) per month")
    fdw_other_remarks_a = fields.Text(string="Other Remarks (A3)")

    # B1 Method of Evaluation of Skills (check options)
    fdw_eval_declared = fields.Boolean(string="Based on FDW's declaration")
    fdw_eval_sg_ea = fields.Boolean(string="Interviewed by Singapore EA")
    fdw_eval_phone = fields.Boolean(string="Interviewed via telephone/teleconference")
    fdw_eval_video = fields.Boolean(string="Interviewed via videoconference")
    fdw_eval_in_person = fields.Boolean(string="Interviewed in person")
    fdw_eval_in_person_observed = fields.Boolean(string="Interviewed in person with observation")

    # B (overseas training centre / EA)
    fdw_overseas_tc_checked = fields.Boolean(string="Interviewed by overseas training centre / EA")
    fdw_overseas_tc_name = fields.Char(string="Foreign training centre / EA name")
    fdw_overseas_tc_certified = fields.Char(string="Certification/Audit status")

    # Skills lines (two categories)
    fdw_skill_line_ids = fields.One2many("fdw.skill.line", "employee_id", string="Skills (SG/Observed/General)")

    # C Employment History
    fdw_emphist_overseas_ids = fields.One2many("fdw.employment.history.overseas", "employee_id", string="Employment History Overseas")
    fdw_prev_sg_experience = fields.Boolean(string="Previous working experience in Singapore")
    fdw_feedback_obtained = fields.Selection([('not_obtained','Feedback was not obtained'),('obtained','Feedback was obtained')], string="Feedback Status", default='not_obtained')
    fdw_feedback_line_ids = fields.One2many("fdw.feedback.line", "employee_id", string="Feedback from previous employers in Singapore")

    # D Availability for Interview
    fdw_interview_availability = fields.Selection([
        ('not_available','FDW is not available for interview'),
        ('phone','FDW can be interviewed by phone'),
        ('video','FDW can be interviewed by video-conference'),
        ('in_person','FDW can be interviewed in person'),
    ], string="Availability for Interview")

    # E Other Remarks
    fdw_other_remarks_e = fields.Text(string="Other Remarks (E)")

    # Signatures / names
    fdw_ea_personnel_name = fields.Char(string="EA Personnel Name")
    fdw_ea_personnel_regno = fields.Char(string="EA Personnel Registration Number")
    fdw_ea_sign_date = fields.Date(string="EA Sign Date")
    fdw_fdw_sign_date = fields.Date(string="FDW Sign Date")

    fdw_employer_name_nric = fields.Char(string="Employer Name and NRIC No.")
    fdw_employer_confirm_date = fields.Date(string="Employer Confirmation Date")

    @api.depends('fdw_dob')
    def _compute_fdw_age(self):
        for rec in self:
            if rec.fdw_dob:
                today = date.today()
                rec.fdw_age = today.year - rec.fdw_dob.year - ((today.month, today.day) < (rec.fdw_dob.month, rec.fdw_dob.day))
            else:
                rec.fdw_age = 0


class FdwSkillLine(models.Model):
    _name = "fdw.skill.line"
    _description = "FDW Skill Evaluation Line"
    _order = "sequence, id"

    employee_id = fields.Many2one("hr.employee", ondelete="cascade", required=True)
    sequence = fields.Integer(default=10)

    category = fields.Selection([
        ('sg', 'Singapore EA / Observed'),
        ('overseas', 'Overseas training centre / EA'),
    ], default='sg', required=True)

    area = fields.Selection([
        ('infants_children', 'Care of infants/children'),
        ('elderly', 'Care of elderly'),
        ('disabled', 'Care of disabled'),
        ('housework', 'General housework'),
        ('cooking', 'Cooking'),
        ('language', 'Language abilities (spoken)'),
        ('other', 'Other skills'),
    ], required=True, string="Area of Work")

    willingness = fields.Boolean(string="Willingness")
    experience = fields.Boolean(string="Experience")
    years = fields.Float(string="No. of years")
    assessment = fields.Selection([
        ('1','1'), ('2','2'), ('3','3'), ('4','4'), ('5','5'), ('na','N.A'),
    ], string="Assessment/Rating")
    notes = fields.Char(string="Assessment/Observation Notes")

    # Additional text fields depending on area
    age_range = fields.Char(string="Age range (for infants/children)")
    cuisines = fields.Char(string="Cuisines (for cooking)")
    language_detail = fields.Char(string="Language (for language abilities)")
    other_skill = fields.Char(string="Other skill (for other)")


class FdwEmploymentHistoryOverseas(models.Model):
    _name = "fdw.employment.history.overseas"
    _description = "FDW Employment History Overseas"
    _order = "date_from desc, id desc"

    employee_id = fields.Many2one("hr.employee", ondelete="cascade", required=True)
    date_from = fields.Date(string="From")
    date_to = fields.Date(string="To")
    country = fields.Char(string="Country (incl. home country)")
    employer = fields.Char(string="Employer")
    work_duties = fields.Char(string="Work Duties")
    remarks = fields.Char(string="Remarks")


class FdwFeedbackLine(models.Model):
    _name = "fdw.feedback.line"
    _description = "Feedback from Previous Employers in Singapore"

    employee_id = fields.Many2one("hr.employee", ondelete="cascade", required=True)
    employer_name = fields.Char(string="Employer")
    feedback = fields.Text(string="Feedback")