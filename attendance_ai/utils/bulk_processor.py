import frappe
from frappe.utils import add_days, today, getdate
from attendance_ai.utils.attendance_checker import check_and_fix_attendance, cleanup_cancelled

COMPANY = "ATS Synthetic (Private) Ltd"

def process_previous_day_attendance():
    """
    Har roz 14:30 baje previous day ki poori attendance process karo
    """
    process_date = add_days(today(), -1)
    frappe.logger().info(f"Attendance AI: Processing date {process_date}")

    # Sare active employees fetch karo
    employees = frappe.get_all(
        "Employee",
        filters={
            "company": COMPANY,
            "status": "Active"
        },
        fields=["name"]
    )

    summary = {
        "date": str(process_date),
        "total": len(employees),
        "fixed": 0,
        "confirmed_absent": 0,
        "flagged": 0,
        "ok": 0,
        "blocked": 0,
        "no_record": 0,
        "errors": 0
    }

    for emp in employees:
        try:
            result = check_and_fix_attendance(emp["name"], str(process_date))
            action = result.get("action", "") or ""

            if "FIXED" in action:
                summary["fixed"] += 1
            elif "CONFIRMED ABSENT" in action:
                summary["confirmed_absent"] += 1
            elif "FLAGGED" in action:
                summary["flagged"] += 1
            elif "OK" in action:
                summary["ok"] += 1
            elif "BLOCKED" in action:
                summary["blocked"] += 1
            elif "No action" in action:
                summary["no_record"] += 1

        except Exception as e:
            summary["errors"] += 1
            frappe.log_error(
                f"Employee: {emp['name']} | Date: {process_date} | Error: {str(e)}",
                "Attendance AI Bulk Error"
            )

    # Summary log karo
    frappe.logger().info(f"Attendance AI Summary: {summary}")
    log_bulk_summary(summary)

    return summary


def log_bulk_summary(summary):
    """Bulk run ka summary Frappe log mein save karo"""
    try:
        msg = (
            f"Date: {summary['date']} | "
            f"Total: {summary['total']} | "
            f"Fixed: {summary['fixed']} | "
            f"Absent: {summary['confirmed_absent']} | "
            f"Flagged: {summary['flagged']} | "
            f"OK: {summary['ok']} | "
            f"Blocked: {summary['blocked']} | "
            f"No Record: {summary['no_record']} | "
            f"Errors: {summary['errors']}"
        )
        frappe.log_error(msg, "Attendance AI Daily Summary")
    except Exception as e:
        frappe.log_error(str(e), "Attendance AI Log Error")