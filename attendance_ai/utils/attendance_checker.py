import frappe
from frappe.utils import time_diff_in_hours, get_datetime
from datetime import datetime, timedelta

OVERTIME_THRESHOLD = 9.0


def get_shift_times(shift_name, date):
    """Shift ki start aur end time datetime format mein do"""
    shift = frappe.get_doc("Shift Type", shift_name)

    start_dt = datetime.combine(
        get_datetime(date).date(),
        (datetime.min + shift.start_time).time()
    )
    end_dt = datetime.combine(
        get_datetime(date).date(),
        (datetime.min + shift.end_time).time()
    )

    if shift.end_time < shift.start_time:
        end_dt += timedelta(days=1)

    return start_dt, end_dt


def get_checkin_logs(employee, date):
    """Employee ke us date ke checkin logs lao"""
    return frappe.get_all(
        "Employee Checkin",
        filters={
            "employee": employee,
            "time": ["between", [f"{date} 00:00:00", f"{date} 23:59:59"]]
        },
        fields=["name", "log_type", "time", "shift"],
        order_by="time asc"
    )


def cleanup_cancelled(employee, date):
    """Cancelled attendance records delete karo"""
    cancelled = frappe.get_all(
        "Attendance",
        filters={
            "employee": employee,
            "attendance_date": date,
            "docstatus": 2
        },
        fields=["name"]
    )
    for rec in cancelled:
        frappe.delete_doc("Attendance", rec["name"], ignore_permissions=True, force=True)
    if cancelled:
        frappe.db.commit()


def check_and_fix_attendance(employee, date):
    result = {
        "employee": employee,
        "date": date,
        "action": None,
        "reason": None,
        "working_hours": 0,
        "overtime_hours": 0,
        "is_duplicate": False
    }

    # 1. Pehle cancelled records delete karo
    cleanup_cancelled(employee, date)

    # 2. Active records fetch karo
    attendance_records = frappe.get_all(
        "Attendance",
        filters={
            "employee": employee,
            "attendance_date": date,
            "docstatus": ["!=", 2]
        },
        fields=["name", "status", "in_time", "out_time", "working_hours"]
    )

    # 3. Duplicate check — agar abhi bhi 2+ active hain
    if len(attendance_records) > 1:
        result["is_duplicate"] = True
        result["reason"] = f"{len(attendance_records)} active duplicate records found"
        result["action"] = "BLOCKED - Active duplicates exist, manual review needed"
        log_ai_result(result)
        return result

    if not attendance_records:
        result["reason"] = "No attendance record found"
        result["action"] = "No action taken"
        log_ai_result(result)
        return result

    att_doc = frappe.get_doc("Attendance", attendance_records[0]["name"])

    # 4. Agar already Present hai
    if att_doc.status != "Absent":
        if att_doc.in_time and att_doc.out_time:
            working_hrs = time_diff_in_hours(att_doc.out_time, att_doc.in_time)
            overtime_hrs = max(0, working_hrs - OVERTIME_THRESHOLD)
            result["working_hours"] = round(working_hrs, 2)
            result["overtime_hours"] = round(overtime_hrs, 2)
            result["reason"] = f"Already Present - {round(working_hrs, 2)} hrs worked"
            result["action"] = "OK"
        else:
            result["reason"] = "Already Present but missing in/out time"
            result["action"] = "FLAGGED"
        log_ai_result(result)
        return result

    # 5. Checkin logs fetch karo
    logs = get_checkin_logs(employee, date)

    has_in  = next((l for l in logs if l["log_type"] == "IN"),  None)
    has_out = next((l for l in logs if l["log_type"] == "OUT"), None)

    # 6. Dono logs missing
    if not has_in and not has_out:
        result["reason"] = "No checkin or checkout logs found in system"
        result["action"] = "CONFIRMED ABSENT - No logs exist"
        log_ai_result(result)
        return result

    # 7. Shift determine karo
    available_log = has_in or has_out
    shift_name = available_log.get("shift")

    if not shift_name:
        result["reason"] = "Log found but shift not assigned on checkin record"
        result["action"] = "FLAGGED - Cannot determine shift times"
        log_ai_result(result)
        return result

    shift_start, shift_end = get_shift_times(shift_name, date)

    # 8. Sirf OUT hai - IN missing
    if not has_in and has_out:
        in_time  = shift_start
        out_time = get_datetime(has_out["time"])
        reason   = "Only OUT log found - shift start time used as IN"

    # 9. Sirf IN hai - OUT missing
    elif has_in and not has_out:
        in_time  = get_datetime(has_in["time"])
        out_time = shift_end
        reason   = "Only IN log found - shift end time used as OUT"

    # 10. Dono hain - galat Absent mark tha
    else:
        in_time  = get_datetime(has_in["time"])
        out_time = get_datetime(has_out["time"])
        reason   = "Both IN and OUT logs found - attendance was incorrectly marked Absent"

    # 11. Working hours + overtime
    working_hrs  = time_diff_in_hours(out_time, in_time)
    overtime_hrs = max(0, working_hrs - OVERTIME_THRESHOLD)

    # 12. Cancel existing submitted doc
    att_name    = att_doc.name
    att_employee = att_doc.employee
    att_date    = att_doc.attendance_date
    att_shift   = att_doc.shift
    att_company = att_doc.company

    att_doc.cancel()
    frappe.db.commit()

    # 13. Cancelled doc delete karo — clean slate
    frappe.delete_doc("Attendance", att_name, ignore_permissions=True, force=True)
    frappe.db.commit()

    # 14. Fresh correct doc banao
    new_att = frappe.new_doc("Attendance")
    new_att.employee        = att_employee
    new_att.attendance_date = att_date
    new_att.shift           = att_shift
    new_att.company         = att_company
    new_att.status          = "Present"
    new_att.in_time         = in_time
    new_att.out_time        = out_time
    new_att.working_hours   = round(working_hrs, 2)
    new_att.insert(ignore_permissions=True)
    new_att.submit()
    frappe.db.commit()

    result["action"]         = "FIXED - Marked Present"
    result["reason"]         = reason
    result["working_hours"]  = round(working_hrs, 2)
    result["overtime_hours"] = round(overtime_hrs, 2)

    log_ai_result(result)
    return result


def log_ai_result(result):
    """Result ko Attendance AI Log mein save karo"""
    try:
        log = frappe.new_doc("Attendance AI Log")
        log.employee       = result["employee"]
        log.date           = result["date"]
        log.working_hours  = result.get("working_hours", 0)
        log.overtime_hours = result.get("overtime_hours", 0)
        log.ai_reason      = result.get("reason", "")
        log.ai_action      = result.get("action", "")
        log.is_duplicate   = result.get("is_duplicate", 0)
        log.insert(ignore_permissions=True)
        frappe.db.commit()
    except Exception as e:
        frappe.log_error(f"AI Log Error: {str(e)}", "Attendance AI")