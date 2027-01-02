"""/api/hr/ — HR's office screens (G2b): employees, sites, shifts."""
from django.urls import path

from apps.sites.hr_views import ShiftDetailView, ShiftListView, SiteDetailView, SiteListView, SitePinView

from apps.attendance.hr_views import DailyView, DayDetailView, DecideView, FixTimesView, ReviewQueueView, SelfieView
from apps.attendance.holiday_views import HolidaysMissingView, HolidaysView                  # G45-5a
from apps.core.history_views import HistoryView                                           # G45-3a
from apps.payroll.views import OvertimeMonthView
from apps.attendance.dashboard import SummaryView
from apps.attendance.period_summary import PeriodSummaryView                              # G55
from apps.attendance.phone_home import PhoneHomeView                                      # G34-1
from apps.payroll.payrun_views import (MachineGapView, ItemDeleteView, LineDetailView, LineItemsView, RunDetailView, RunListView,
                                       RunLockView, RunRecalculateView, SettingsView)
from apps.payroll.payrun_views import LineRecalculateView                                  # G21-2
from apps.payroll.slip_views import SlipsView, TransfersView
from apps.payroll.phone_slip_views import HrPhoneSlipsView                                       # G42
from apps.payroll.daftar_gaji import DaftarGajiDataView, DaftarGajiView                        # G24-1, G27-1
from apps.payroll.report_views import ReportViewDetailView, ReportViewsView                   # G45-4a
from apps.payroll.bpjs_pph21 import BpjsPph21DataView, BpjsPph21View                          # G27-2
from apps.payroll.item_grid import ItemGridView                                            # G13
from apps.payroll.production import HrProductionDayView, HrProductionDeleteView, HrProductionView   # G26-2, G26-3
from apps.payroll.production import HrProductionDayFixView, HrProductionPersonView                      # G43-1a
from apps.payroll.production_move import ProductionMoveView                                                  # G48
from apps.payroll.production import HrFuelDeleteView, HrFuelView                                          # G43-2a
from apps.payroll.production_bulk import (ProductionBulkTemplateView, ProductionBulkView,                   # G45-2a
                                          ProductionUploadsView, ProductionUploadUndoView)
from apps.payroll.loan_views import LoanDetailView, LoanListView                            # G13 part 2
from apps.payroll.kasbon import HrKasbonDecideView, HrKasbonListView, HrKasbonPayView        # G29-1
from apps.payroll.kasbon_export import KasbonExportPeriodsView, KasbonExportView                 # G37-K
from apps.payroll.loan_book_views import (LoanBookTemplateView, LoanBookUndoView, LoanBookUploadsView,   # G40-1
                                          LoanBookView)
from apps.payroll.law_check import LawCheckView                                            # G18-1
from apps.payroll.opening_views import OpeningImportView, OpeningListView                  # G16-2
from apps.payroll.final_pay_views import (FinalPayAttachView, FinalPayDetailView,               # G16-4
                                          FinalPayPreviewView, FinalPayView)
from apps.leave.hr_views import HrLeaveAttachmentView, HrLeaveBalanceView, HrLeaveDecideView, HrLeaveListView
from apps.leave.hr_views import HrLeaveSettingsView                                      # G14-1
from apps.leave.annual_views import (AnnualOpeningView, AnnualRuleCancelView, AnnualRuleSaveView, AnnualRulesView,   # G36-1
                                     HrLeavePreviewView, AnnualBalancesView, AnnualLedgerView)          # G41c
from apps.leave.half_day import HalfDayCancelView, HalfDayView                             # G27-8
from apps.leave.waiting import HrLeaveWaitingView                                          # G34-2

from .hr_views import EmployeeDetailView, EmployeeListView, EmployeeLoginView, EmployeePinEmailView   # G31-1
from .contract_views import ContractDecideView, ContractsDueView, ContractSettingsView            # G43-3a
from .bulk_views import BulkAtasanView, BulkPhoneLoginView                                  # G25-0
from apps.attendance.settings_views import AttendanceSettingsView                          # G25-0
from .import_views import EmployeeImportView, EmployeeTemplateView
from apps.attendance.fingerprint_views import FingerprintImportView
from apps.attendance.fingerprint_delete_views import FingerprintDeleteView
from apps.attendance.machine_views import (EmployeeMachineIdsView, FillSiteView, MachineDetailView,  # G17-12
                                           MachineListView, MainMachineView)
from apps.attendance.fingerprint_link import FingerprintLinkView
from apps.attendance.day_notes_views import DayNotesDeleteView, DayNotesImportView
from apps.attendance.exemption_views import EmployeeExemptionsView, ExemptionDetailView
from apps.attendance.event_views import EventDetailView, EventListView
from apps.attendance.spl_views import SplAttachmentView, SplCancelView, SplDetailView, SplListView   # G17-E1
from apps.attendance.note_decision_views import NoteDecisionApplyView, NoteDecisionsView, NoteDecisionUndoView
from apps.attendance.rekap import RekapExportView, RekapView
from apps.attendance.review_bulk import BulkDecideView, ReviewPeriodView
from apps.attendance.review_overtime import BulkUndoView                                   # G17-6
from apps.attendance.checklist import ChecklistDismissView, ChecklistView                  # G17-7
from apps.attendance.attendance_log import AttendanceLogView                                # G20-1
from apps.attendance.ringkasan import RingkasanView                                      # G21-1
from apps.attendance.day_resolve import DayResolveView                                    # G28-1
from apps.attendance.meal_views import MealDecisionView                                   # G46a
from apps.attendance.hr_notes_template import HrNotesImportView, HrNotesTemplateView       # G28-4
from apps.attendance.suggestion_actions import (SuggestionApplyView, SuggestionDismissView,  # G21-3b
                                                SuggestionPreviewView, SuggestionUndoView)
from apps.attendance.overtime_import_views import OvertimeImportView                       # G17-8

urlpatterns = [
    path("phone-home/",               PhoneHomeView.as_view(),      name="hr-phone-home"),           # G34-1
    path("employees/",                EmployeeListView.as_view(),   name="hr-employees"),
    path("production/",               HrProductionView.as_view(),       name="hr-production"),           # G26-2
    path("production/day/",           HrProductionDayView.as_view(),    name="hr-production-day"),       # G26-3
    path("production/person/",        HrProductionPersonView.as_view(), name="hr-production-person"),    # G43-1a
    path("production/day-fix/",       HrProductionDayFixView.as_view(), name="hr-production-day-fix"),   # G43-1a
    path("production/bulk/",          ProductionBulkView.as_view(),     name="hr-production-bulk"),      # G45-2a
    path("production/bulk/template/", ProductionBulkTemplateView.as_view(), name="hr-production-bulk-template"),
    path("production/bulk/uploads/",  ProductionUploadsView.as_view(),  name="hr-production-bulk-uploads"),
    path("production/bulk/uploads/<uuid:pk>/undo/", ProductionUploadUndoView.as_view(), name="hr-production-bulk-undo"),
    path("production/move/",          ProductionMoveView.as_view(),     name="hr-production-move"),      # G48
    path("production/fuel/",          HrFuelView.as_view(),             name="hr-production-fuel"),      # G43-2a
    path("production/fuel/<uuid:pk>/", HrFuelDeleteView.as_view(),      name="hr-production-fuel-entry"),
    path("contracts/",                ContractsDueView.as_view(),       name="hr-contracts"),            # G43-3a
    path("contracts/settings/",       ContractSettingsView.as_view(),   name="hr-contract-settings"),
    path("contracts/<uuid:pk>/",      ContractDecideView.as_view(),     name="hr-contract-decide"),
    path("production/<uuid:pk>/",     HrProductionDeleteView.as_view(), name="hr-production-entry"),
    path("employees/<uuid:pk>/",      EmployeeDetailView.as_view(), name="hr-employee"),
    path("employees/<uuid:pk>/login/", EmployeeLoginView.as_view(), name="hr-employee-login"),
    path("employees/<uuid:pk>/login/email/", EmployeePinEmailView.as_view(), name="hr-employee-pin-email"),  # G31-1
    path("employees/bulk/atasan/",      BulkAtasanView.as_view(),     name="hr-employees-bulk-atasan"),   # G25-0
    path("employees/bulk/phone-login/", BulkPhoneLoginView.as_view(), name="hr-employees-bulk-phone"),    # G25-0
    path("attendance/settings/",        AttendanceSettingsView.as_view(), name="hr-attendance-settings"),  # G25-0
    # imports (G9)
    path("employees/import/",          EmployeeImportView.as_view(),   name="hr-employee-import"),
    path("employees/import/template/", EmployeeTemplateView.as_view(), name="hr-employee-template"),
    path("attendance/fingerprint/import/", FingerprintImportView.as_view(), name="hr-fingerprint-import"),
    path("attendance/fingerprint/delete/", FingerprintDeleteView.as_view(), name="hr-fingerprint-delete"),   # G9b
    # fingerprint machines and IDs per machine (G12f.1a)
    path("fingerprint/machines/",            MachineListView.as_view(),        name="hr-fp-machines"),
    path("fingerprint/machines/main/",       MainMachineView.as_view(),        name="hr-fp-machine-main"),     # G17-12
    path("fingerprint/machines/fill-site/",  FillSiteView.as_view(),           name="hr-fp-machine-fill-site"),
    path("fingerprint/machines/<uuid:pk>/",  MachineDetailView.as_view(),      name="hr-fp-machine"),
    path("employees/<uuid:pk>/machine-ids/", EmployeeMachineIdsView.as_view(), name="hr-employee-machine-ids"),
    path("employees/<uuid:pk>/attendance-exemptions/", EmployeeExemptionsView.as_view(), name="hr-employee-exemptions"),
    path("attendance-exemptions/<uuid:pk>/", ExemptionDetailView.as_view(), name="hr-exemption-detail"),   # G12i
    path("attendance/events/",               EventListView.as_view(),   name="hr-events"),                 # G17-2
    path("attendance/events/<uuid:pk>/",     EventDetailView.as_view(), name="hr-event"),
    path("holidays/",                        HolidaysView.as_view(),    name="hr-holidays"),               # G45-5a
    path("holidays/missing/",                HolidaysMissingView.as_view(), name="hr-holidays-missing"),
    path("attendance/spl/",                       SplListView.as_view(),       name="hr-spl"),            # G17-E1
    path("attendance/spl/<uuid:pk>/",             SplDetailView.as_view(),     name="hr-spl-detail"),
    path("attendance/spl/<uuid:pk>/cancel/",      SplCancelView.as_view(),     name="hr-spl-cancel"),
    path("attendance/spl/<uuid:pk>/attachment/",  SplAttachmentView.as_view(), name="hr-spl-attachment"),
    path("attendance/note-decisions/",        NoteDecisionsView.as_view(),     name="hr-note-decisions"),   # G17-4
    path("attendance/note-decisions/apply/",  NoteDecisionApplyView.as_view(), name="hr-note-decisions-apply"),
    path("attendance/note-decisions/undo/",   NoteDecisionUndoView.as_view(),  name="hr-note-decisions-undo"),   # G17-8.1
    path("attendance/fingerprint/link/",     FingerprintLinkView.as_view(),    name="hr-fingerprint-link"),   # G12f.2
    # HR's notes per day from the recap (G12f.3.1)
    path("attendance/notes/import/", DayNotesImportView.as_view(), name="hr-day-notes-import"),
    path("attendance/notes/delete/", DayNotesDeleteView.as_view(), name="hr-day-notes-delete"),
    # Rekap Absensi (G10)
    path("attendance/rekap/",        RekapView.as_view(),       name="hr-att-rekap"),
    # Tinjau massal per periode (G11)
    path("attendance/review/period/", ReviewPeriodView.as_view(), name="hr-att-review-period"),
    path("attendance/review/bulk/",   BulkDecideView.as_view(),   name="hr-att-review-bulk"),
    path("attendance/review/undo/",   BulkUndoView.as_view(),     name="hr-att-review-undo"),     # G17-6
    path("attendance/checklist/",     ChecklistView.as_view(),    name="hr-att-checklist"),       # G17-7
    path("attendance/log/",           AttendanceLogView.as_view(), name="hr-att-log"),             # G20-1
    path("attendance/ringkasan/",     RingkasanView.as_view(), name="hr-att-ringkasan"),       # G21-1
    path("attendance/day-resolve/",   DayResolveView.as_view(), name="hr-att-day-resolve"),    # G28-1
    path("attendance/meals/",         MealDecisionView.as_view(), name="hr-att-meals"),        # G46a
    path("attendance/hr-notes/template/", HrNotesTemplateView.as_view(), name="hr-att-hr-notes-template"),  # G28-4
    path("attendance/hr-notes/import/",   HrNotesImportView.as_view(),   name="hr-att-hr-notes-import"),    # G28-4
    path("attendance/suggestions/preview/", SuggestionPreviewView.as_view(), name="hr-att-saran-preview"),  # G21-3b
    path("attendance/suggestions/apply/",   SuggestionApplyView.as_view(),   name="hr-att-saran-apply"),
    path("attendance/suggestions/dismiss/", SuggestionDismissView.as_view(), name="hr-att-saran-dismiss"),
    path("attendance/suggestions/undo/",    SuggestionUndoView.as_view(),    name="hr-att-saran-undo"),
    path("attendance/overtime/import/", OvertimeImportView.as_view(), name="hr-att-overtime-import"),   # G17-8
    path("attendance/checklist/dismiss/", ChecklistDismissView.as_view(), name="hr-att-checklist-dismiss"),
    path("attendance/rekap/export/", RekapExportView.as_view(), name="hr-att-rekap-export"),
    path("sites/",                    SiteListView.as_view(),       name="hr-sites"),
    path("sites/<uuid:pk>/",          SiteDetailView.as_view(),     name="hr-site"),
    path("sites/<uuid:pk>/pin/",      SitePinView.as_view(),        name="hr-site-pin"),
    path("shifts/",                   ShiftListView.as_view(),      name="hr-shifts"),
    path("shifts/<uuid:pk>/",         ShiftDetailView.as_view(),    name="hr-shift"),
    # attendance review (G3)
    path("attendance/daily/",                  DailyView.as_view(),       name="hr-att-daily"),
    path("attendance/review/",                 ReviewQueueView.as_view(), name="hr-att-review"),
    path("attendance/days/<uuid:pk>/",         DayDetailView.as_view(),   name="hr-att-day"),
    path("attendance/days/<uuid:pk>/decide/",  DecideView.as_view(),      name="hr-att-decide"),
    path("attendance/fix/",                    FixTimesView.as_view(),    name="hr-att-fix"),
    path("attendance/events/<uuid:pk>/selfie/", SelfieView.as_view(),     name="hr-att-selfie"),
    # overtime in rupiah, PP 35/2021 (G4a)
    path("overtime/",                          OvertimeMonthView.as_view(), name="hr-overtime"),
    # Riwayat perubahan (G45-3a): the change log, for HR only
    path("history/",                           HistoryView.as_view(),     name="hr-history"),
    # the Ringkasan dashboard in one call (G6)
    path("summary/",                           SummaryView.as_view(),     name="hr-summary"),
    path("summary/period/",                    PeriodSummaryView.as_view(), name="hr-summary-period"),      # G55
    # cuti & izin (G7)
    path("leave/",                             HrLeaveListView.as_view(),       name="hr-leave"),
    path("leave/<uuid:pk>/decide/",            HrLeaveDecideView.as_view(),     name="hr-leave-decide"),
    path("leave/waiting/",                     HrLeaveWaitingView.as_view(),    name="hr-leave-waiting"),    # G34-2
    path("leave/settings/",                    HrLeaveSettingsView.as_view(),   name="hr-leave-settings"),   # G14-1
    path("leave/annual/",                      AnnualRulesView.as_view(),       name="hr-leave-annual"),     # G36-1
    path("leave/annual/rule/",                 AnnualRuleSaveView.as_view(),    name="hr-leave-annual-rule"),
    path("leave/annual/rule/cancel/",          AnnualRuleCancelView.as_view(),  name="hr-leave-annual-rule-cancel"),
    path("leave/annual/opening/",              AnnualOpeningView.as_view(),     name="hr-leave-annual-opening"),
    path("leave/annual/balances/",             AnnualBalancesView.as_view(),    name="hr-leave-annual-balances"),   # G41c
    path("leave/annual/balances/<uuid:employee_id>/", AnnualLedgerView.as_view(), name="hr-leave-annual-ledger"),
    path("leave/preview/",                     HrLeavePreviewView.as_view(),    name="hr-leave-preview"),    # G36-1
    path("leave/half-day/",                    HalfDayView.as_view(),           name="hr-leave-half-day"),   # G27-8
    path("leave/half-day/<uuid:pk>/cancel/",   HalfDayCancelView.as_view(),     name="hr-leave-half-day-cancel"),
    path("leave/<uuid:pk>/attachment/",        HrLeaveAttachmentView.as_view(), name="hr-leave-attachment"),
    path("leave/balance/<uuid:employee_id>/",  HrLeaveBalanceView.as_view(),    name="hr-leave-balance"),
    # payroll (G8b part 1)
    path("payroll/settings/",                                    SettingsView.as_view(),       name="hr-payroll-settings"),
    path("payroll/law-check/",                                   LawCheckView.as_view(),       name="hr-payroll-law-check"),   # G18-1
    path("payroll/pph21-opening/",                               OpeningListView.as_view(),    name="hr-payroll-pph21-opening"),   # G16-2
    path("payroll/pph21-opening/import/",                        OpeningImportView.as_view(),  name="hr-payroll-pph21-import"),    # G16-2
    path("payroll/final-pay/",                                   FinalPayView.as_view(),        name="hr-payroll-final-pay"),          # G16-4
    path("payroll/final-pay/preview/",                           FinalPayPreviewView.as_view(), name="hr-payroll-final-pay-preview"),
    path("payroll/final-pay/<uuid:pk>/",                         FinalPayDetailView.as_view(),  name="hr-payroll-final-pay-detail"),
    path("payroll/final-pay/<uuid:pk>/attach/",                  FinalPayAttachView.as_view(),  name="hr-payroll-final-pay-attach"),
    path("payroll/loans/",                                       LoanListView.as_view(),       name="hr-payroll-loans"),
    path("payroll/loans/<uuid:pk>/",                             LoanDetailView.as_view(),     name="hr-payroll-loan"),
    path("payroll/loans/book/",                                  LoanBookView.as_view(),       name="hr-payroll-loan-book"),           # G40-1
    path("payroll/loans/book/template/",                         LoanBookTemplateView.as_view(), name="hr-payroll-loan-book-template"),
    path("payroll/loans/book/uploads/",                          LoanBookUploadsView.as_view(), name="hr-payroll-loan-book-uploads"),
    path("payroll/loans/book/uploads/<uuid:pk>/undo/",           LoanBookUndoView.as_view(),   name="hr-payroll-loan-book-undo"),
    path("payroll/kasbon/",                                      HrKasbonListView.as_view(),   name="hr-payroll-kasbon"),       # G29-1
    path("payroll/kasbon/<uuid:pk>/decide/",                     HrKasbonDecideView.as_view(), name="hr-payroll-kasbon-decide"),
    path("payroll/kasbon/<uuid:pk>/pay/",                        HrKasbonPayView.as_view(),    name="hr-payroll-kasbon-pay"),
    path("payroll/kasbon/export/",                               KasbonExportView.as_view(),   name="hr-payroll-kasbon-export"),          # G37-K
    path("payroll/kasbon/export/periods/",                       KasbonExportPeriodsView.as_view(), name="hr-payroll-kasbon-export-periods"),
    path("payroll/machine-gap/",                                 MachineGapView.as_view(),     name="hr-payroll-machine-gap"),   # G36-3
    path("payroll/runs/",                                        RunListView.as_view(),        name="hr-payroll-runs"),
    path("payroll/runs/<uuid:pk>/",                              RunDetailView.as_view(),      name="hr-payroll-run"),
    path("payroll/runs/<uuid:pk>/recalculate/",                  RunRecalculateView.as_view(), name="hr-payroll-recalc"),
    path("payroll/runs/<uuid:pk>/lock/",                         RunLockView.as_view(),        name="hr-payroll-lock"),
    path("payroll/runs/<uuid:pk>/lines/<uuid:line_id>/",         LineDetailView.as_view(),     name="hr-payroll-line"),
    path("payroll/runs/<uuid:pk>/lines/<uuid:line_id>/items/",   LineItemsView.as_view(),      name="hr-payroll-items"),
    path("payroll/runs/<uuid:pk>/lines/<uuid:line_id>/recalculate/", LineRecalculateView.as_view(),
         name="hr-payroll-line-recalc"),                                                     # G21-2
    path("payroll/runs/<uuid:pk>/items/<uuid:item_id>/",         ItemDeleteView.as_view(),     name="hr-payroll-item"),
    path("payroll/runs/<uuid:pk>/items/grid/",                   ItemGridView.as_view(),       name="hr-payroll-item-grid"),   # G13
    path("payroll/runs/<uuid:pk>/daftar-gaji/data/",             DaftarGajiDataView.as_view(), name="hr-payroll-daftar-gaji-data"),  # G27-1
    path("payroll/runs/<uuid:pk>/bpjs-pph21/data/",              BpjsPph21DataView.as_view(),  name="hr-payroll-bpjs-pph21-data"),  # G27-2
    path("payroll/runs/<uuid:pk>/bpjs-pph21/",                   BpjsPph21View.as_view(),      name="hr-payroll-bpjs-pph21"),       # G27-2
    path("payroll/runs/<uuid:pk>/slips/",                        SlipsView.as_view(),          name="hr-payroll-slips"),
    path("payroll/runs/<uuid:pk>/phone-slips/",                  HrPhoneSlipsView.as_view(),   name="hr-payroll-phone-slips"),  # G42
    path("payroll/runs/<uuid:pk>/transfers/",                    TransfersView.as_view(),      name="hr-payroll-transfers"),
    path("payroll/runs/<uuid:pk>/daftar-gaji/",                  DaftarGajiView.as_view(),     name="hr-payroll-daftar-gaji"),  # G24-1
    path("payroll/report-views/",                                ReportViewsView.as_view(),    name="hr-payroll-report-views"),  # G45-4a
    path("payroll/report-views/<str:key>/",                      ReportViewDetailView.as_view(), name="hr-payroll-report-view"),
]
