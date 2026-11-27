from pathlib import Path
from datetime import datetime, time as datetime_time
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .auth import require_role, seed_predefined_users
from .database import Base, SessionLocal, engine, get_db
from .models import AppSetting, EntryLog, GateAlert, Student, User
from .schemas import ScanRequest, ScanResponse, ExitTimeRequest, ExitTimeResponse
from .scanner import process_scan, get_current_ist_time
from .routes.authentication import router as authentication_router

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="College ID Scanner",
    description="Role-based college entry/exit system",
    version="0.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://id-scanner-prototype.netlify.app",
        "http://localhost:5500",
        "http://127.0.0.1:5500",
        "http://[::]:5500",
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(authentication_router)

FRONTEND_DIR = BASE_DIR / "frontend"

app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.on_event("startup")
def create_predefined_accounts():
    db = SessionLocal()
    try:
        seed_predefined_users(db)
    finally:
        db.close()


@app.get("/")
def frontend():
    return FileResponse(FRONTEND_DIR / "index.html")


@app.post("/api/scan", response_model=ScanResponse)
def scan(
    request: ScanRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_role("guard")),
):
    log = process_scan(
        db=db,
        student_id=request.student_id,
        approve_early_exit=request.approve_early_exit,
    )

    if log is None:
        raise HTTPException(status_code=404, detail="Student ID not found.")

    return log


@app.post("/api/settings/exit-time", response_model=ExitTimeResponse)
def set_exit_time(
    request: ExitTimeRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_role("guard")),
):
    setting = db.query(AppSetting).filter(
        AppSetting.key == "exit_allowed_time"
    ).first()

    if setting is None:
        setting = AppSetting(key="exit_allowed_time", value=request.exit_time)
        db.add(setting)
    else:
        setting.value = request.exit_time

    db.commit()
    return {"exit_time": setting.value}


IST = ZoneInfo("Asia/Kolkata")


class EarlyExitDeclineRequest(BaseModel):
    student_id: str = Field(min_length=1, max_length=30)


@app.post("/api/scan/decline-early-exit")
def decline_early_exit(
    request: EarlyExitDeclineRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_role("guard")),
):
    """Persist an early-exit attempt when the guard declines approval."""
    student = db.query(Student).filter(
        Student.student_id == request.student_id.strip()
    ).first()
    if student is None:
        raise HTTPException(status_code=404, detail="Student ID not found.")

    alert = GateAlert(
        student_id=student.student_id,
        student_name=student.name,
        course=student.course,
        year=student.year,
        alert_type="early_exit_blocked",
        message="Early exit request declined by the guard.",
        timestamp=get_current_ist_time().replace(tzinfo=None),
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)
    return {"message": "Early-exit attempt recorded.", "alert_id": alert.alert_id}


@app.get("/api/admin/dashboard")
def admin_dashboard(
    db: Session = Depends(get_db),
    user: User = Depends(require_role("admin")),
):
    """Return live dashboard data calculated from the shared college database."""
    now = datetime.now(IST)
    today = now.date()
    today_start = datetime.combine(today, datetime_time.min)

    students = db.query(Student).order_by(
        Student.course.asc(), Student.year.asc(), Student.name.asc()
    ).all()
    all_logs = db.query(EntryLog).order_by(
        EntryLog.timestamp.desc(), EntryLog.log_id.desc()
    ).all()

    # Latest scan determines today's campus status. A student without a scan
    # today is counted as not arrived, even if they have older records.
    latest_by_student = {}
    for log in all_logs:
        if log.student_id not in latest_by_student:
            latest_by_student[log.student_id] = log

    student_status = {}
    for student in students:
        latest = latest_by_student.get(student.student_id)
        if latest is None or latest.timestamp.date() != today:
            state = "not_arrived"
        elif latest.status.lower() == "entry":
            state = "present"
        elif latest.status.lower() == "exit":
            state = "exited"
        else:
            state = "not_arrived"
        student_status[student.student_id] = state

    total = len(students)
    present = sum(value == "present" for value in student_status.values())
    exited = sum(value == "exited" for value in student_status.values())
    not_arrived = total - present - exited

    class_buckets = {}
    for student in students:
        label = f"{student.course} · Year {student.year}"
        bucket = class_buckets.setdefault(label, {
            "label": label, "course": student.course, "year": student.year,
            "total": 0, "present": 0, "exited": 0, "not_arrived": 0,
        })
        bucket["total"] += 1
        bucket[student_status[student.student_id]] += 1
        bucket["blocked"] = 0

    alerts_today = db.query(GateAlert).filter(
        GateAlert.timestamp >= today_start
    ).order_by(GateAlert.timestamp.desc(), GateAlert.alert_id.desc()).all()
    for alert in alerts_today:
        label = f"{alert.course} · Year {alert.year}"
        if label in class_buckets:
            class_buckets[label]["blocked"] += 1

    recent_alerts = db.query(GateAlert).order_by(
        GateAlert.timestamp.desc(), GateAlert.alert_id.desc()
    ).limit(100).all()

    timeline = []
    for log in all_logs[:500]:
        activity = "Entry" if log.status.lower() == "entry" else "Exit"
        timeline.append({
            "id": f"log-{log.log_id}", "student_id": log.student_id,
            "student_name": log.student_name, "course": log.course,
            "year": log.year, "class_label": f"{log.course} · Year {log.year}",
            "activity": activity,
            "result": "Entry recorded" if activity == "Entry" else "Exit recorded",
            "timestamp": log.timestamp.isoformat(),
        })
    for alert in recent_alerts:
        timeline.append({
            "id": f"alert-{alert.alert_id}", "student_id": alert.student_id,
            "student_name": alert.student_name, "course": alert.course,
            "year": alert.year, "class_label": f"{alert.course} · Year {alert.year}",
            "activity": "Blocked", "result": alert.message,
            "timestamp": alert.timestamp.isoformat(),
        })
    timeline.sort(key=lambda item: item["timestamp"], reverse=True)

    current_exit_setting = db.query(AppSetting).filter(
        AppSetting.key == "exit_allowed_time"
    ).first()
    exit_time = current_exit_setting.value if current_exit_setting else "16:00"

    def alert_payload(alert):
        return {
            "id": alert.alert_id, "student_id": alert.student_id,
            "student_name": alert.student_name, "course": alert.course,
            "year": alert.year,
            "class_label": f"{alert.course} · Year {alert.year}",
            "message": alert.message, "timestamp": alert.timestamp.isoformat(),
        }

    return {
        "date": today.isoformat(),
        "generated_at": now.isoformat(),
        "exit_time": exit_time,
        "summary": {
            "total_students": total, "present": present, "exited": exited,
            "not_arrived": not_arrived, "blocked_today": len(alerts_today),
        },
        "class_stats": list(class_buckets.values()),
        "activity": timeline[:500],
        "alerts": [alert_payload(alert) for alert in recent_alerts],
    }
