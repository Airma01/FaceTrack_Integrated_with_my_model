import csv
from datetime import date
from io import BytesIO, StringIO

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from app.core.config import get_settings
from app.core.dependencies import get_current_user, require_roles
from app.database import get_db
from app.models import User
from app.services import report_service

router = APIRouter(prefix="/reports", tags=["reports"])
VIEWERS = Depends(require_roles("admin", "teacher", "operator"))


@router.get("/overview", dependencies=[VIEWERS])
def report_overview(db=Depends(get_db), user: User = Depends(get_current_user)):
    return report_service.overview(db, user)


@router.get("/daily", dependencies=[VIEWERS])
def daily_report(session_date: date = Query(default_factory=date.today), classroom_id: int | None = None,
                 status: str | None = None,
                 academic_year: str | None = None, limit: int = Query(100, ge=1, le=500),
                 offset: int = Query(0, ge=0), db=Depends(get_db), user: User = Depends(get_current_user)):
    if status is not None and status not in report_service.STATUSES:
        raise HTTPException(status_code=422, detail="status must be present, late, absent or excused")
    return report_service.daily_report(db, user, session_date, classroom_id, academic_year, limit, offset, status)


@router.get("/monthly", dependencies=[VIEWERS])
def monthly_report(year: int = Query(ge=2000, le=2200), month: int = Query(ge=1, le=12),
                   classroom_id: int | None = None, limit: int = Query(100, ge=1, le=500),
                   offset: int = Query(0, ge=0), db=Depends(get_db), user: User = Depends(get_current_user)):
    result = report_service.monthly_report(db, user, year, month, classroom_id, limit, offset)
    counts = report_service._status_counts(db, user, classroom_id=classroom_id, year=year, month=month)
    result["summary"] = {key: counts.get(key, 0) for key in report_service.STATUSES}
    result["summary"]["total"] = sum(counts.values())
    return result


@router.get("/classroom/{classroom_id}", dependencies=[VIEWERS])
def classroom_report(classroom_id: int, db=Depends(get_db), user: User = Depends(get_current_user)):
    return report_service.classroom_report(db, user, classroom_id)


@router.get("/student/{student_id}", dependencies=[VIEWERS])
def student_report(student_id: int, db=Depends(get_db), user: User = Depends(get_current_user)):
    return report_service.student_report(db, user, student_id)


@router.get("/trends", dependencies=[VIEWERS])
def report_trends(start_date: date | None = None, end_date: date | None = None,
                  classroom_id: int | None = None, db=Depends(get_db), user: User = Depends(get_current_user)):
    if start_date and end_date and start_date > end_date:
        raise HTTPException(status_code=422, detail="start_date must not be after end_date")
    return {"items": report_service.trends(db, user, start_date, end_date, classroom_id)}


@router.get("/low-attendance", dependencies=[VIEWERS])
def low_attendance(threshold: float | None = Query(default=None, ge=0, le=100),
                   limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
                   db=Depends(get_db), user: User = Depends(get_current_user)):
    return report_service.low_attendance(db, user, threshold if threshold is not None else get_settings().low_attendance_threshold,
                                         limit, offset)


def _export_rows(db, user, session_date, classroom_id, student_id, status, year, month):
    return report_service.attendance_rows(db, user, session_date=session_date, classroom_id=classroom_id,
        student_id=student_id, status=status, year=year, month=month, limit=50000, offset=0)["items"]


@router.get("/export/csv", dependencies=[VIEWERS])
def export_csv(session_date: date | None = None, classroom_id: int | None = None,
               student_id: int | None = None, status: str | None = None,
               year: int | None = Query(default=None, ge=2000, le=2200), month: int | None = Query(default=None, ge=1, le=12),
               db=Depends(get_db), user: User = Depends(get_current_user)):
    if status and status not in report_service.STATUSES:
        raise HTTPException(status_code=422, detail="status must be present, late, absent or excused")
    rows = _export_rows(db, user, session_date, classroom_id, student_id, status, year, month)
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["Student code", "Student name", "Classroom", "Session date", "Session", "Check-in time", "Status", "Recognition method"])
    for row in rows:
        writer.writerow([row["student_code"], row["student_name"], row["classroom_name"], row["session_date"],
                         row["session_name"], row["check_in_time"], row["status"], row["recognition_method"]])
    return Response(content="\ufeff" + output.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=facetrack-attendance.csv"})


@router.get("/export/pdf", dependencies=[VIEWERS])
def export_pdf(session_date: date | None = None, classroom_id: int | None = None,
               student_id: int | None = None, status: str | None = None,
               year: int | None = Query(default=None, ge=2000, le=2200), month: int | None = Query(default=None, ge=1, le=12),
               db=Depends(get_db), user: User = Depends(get_current_user)):
    if status and status not in report_service.STATUSES:
        raise HTTPException(status_code=422, detail="status must be present, late, absent or excused")
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ImportError as exc:
        raise HTTPException(status_code=503, detail="PDF export dependency is unavailable; install reportlab") from exc
    rows = _export_rows(db, user, session_date, classroom_id, student_id, status, year, month)
    buffer = BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=landscape(A4), rightMargin=12 * mm,
                                 leftMargin=12 * mm, topMargin=12 * mm, bottomMargin=12 * mm)
    styles = getSampleStyleSheet()
    data = [["Code", "Student", "Classroom", "Date", "Session", "Check-in", "Status", "Method"]]
    for row in rows:
        data.append([row["student_code"] or "", row["student_name"] or "", row["classroom_name"] or "",
                     row["session_date"].isoformat() if row["session_date"] else "", row["session_name"] or "",
                     row["check_in_time"].strftime("%H:%M") if row["check_in_time"] else "—",
                     row["status"], row["recognition_method"] or "—"])
    table = Table(data, repeatRows=1, colWidths=[25 * mm, 39 * mm, 32 * mm, 23 * mm, 42 * mm, 22 * mm, 20 * mm, 25 * mm])
    table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#183451")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8), ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#D8E0EA")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F4F7FA")]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5), ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    document.build([Paragraph("FaceTrack Attendance Report", styles["Title"]),
                    Paragraph(f"Generated {date.today().isoformat()} · {len(rows)} finalized-session record(s)", styles["Normal"]),
                    Spacer(1, 5 * mm), table])
    return Response(content=buffer.getvalue(), media_type="application/pdf",
                    headers={"Content-Disposition": "attachment; filename=facetrack-attendance.pdf"})
