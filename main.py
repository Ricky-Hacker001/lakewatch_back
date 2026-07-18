"""
LakeWatch Anekal — FastAPI backend
Run with: uvicorn main:app --reload --port 3001
Docs:     http://localhost:3001/docs
"""

from contextlib import asynccontextmanager
from typing import List, Optional
import os
import shutil
import uuid
import json
from datetime import datetime
from io import BytesIO

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import StreamingResponse

from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Image, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors

from database import get_db, init_db
from models import ReportResponse, StatusUpdate, LakeResponse, RemarksUpdate, LoginRequest

UPLOAD_DIR = "uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

VALID_STATUSES = {"New", "Under Review", "Resolved", "Escalated"}
VALID_TYPES = {"Illegal Dumping", "Construction Encroachment", "Industrial Sludge", "Other"}


def is_point_in_polygon(lat: float, lng: float, polygon_geojson: dict) -> bool:
    """Standard ray-casting Point-in-Polygon check. polygon_geojson follows standard [lng, lat] coordinate format."""
    try:
        coords = polygon_geojson["coordinates"][0]
    except (KeyError, IndexError, TypeError):
        return False

    inside = False
    n = len(coords)
    if n < 3:
        return False

    p1x, p1y = coords[0][0], coords[0][1]
    for i in range(n + 1):
        p2x, p2y = coords[i % n][0], coords[i % n][1]
        if lng > min(p1x, p2x):
            if lng <= max(p1x, p2x):
                if lat <= max(p1y, p2y):
                    if p1x != p2x:
                        xinters = (lng - p1x) * (p2y - p1y) / (p2x - p1x) + p1y
                    if p1y == p2y or lat <= xinters:
                        inside = not inside
        p1x, p1y = p2x, p2y

    return inside


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize DB on startup."""
    init_db()
    yield


app = FastAPI(
    title="LakeWatch Anekal API",
    description="Crowdsourced lake encroachment reporting — SDG 15: Life on Land",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve uploaded photos as static files
app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")


# ── Health ────────────────────────────────────────────────────────────────────

@app.get("/api/health", tags=["Health"])
def health_check():
    return {"status": "ok", "service": "LakeWatch Anekal API"}


# ── Auth ──────────────────────────────────────────────────────────────────────

@app.post("/api/auth/login", tags=["Auth"])
def login(request: LoginRequest):
    """Validate credentials and return a session token for demo purposes."""
    if request.username == "admin@lakewatch.org" and request.password == "password":
        return {"token": "mock-admin-token-12345", "role": "admin"}
    elif request.username == "user@lakewatch.org" and request.password == "password":
        return {"token": "mock-user-token-67890", "role": "user"}
    raise HTTPException(status_code=401, detail="Invalid username or password")


# ── Lakes ─────────────────────────────────────────────────────────────────────

@app.get("/api/lakes", response_model=List[LakeResponse], tags=["Lakes"])
def list_lakes():
    """Return all lake boundaries and buffer zones."""
    conn = get_db()
    rows = conn.execute("SELECT * FROM lakes").fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ── Reports ───────────────────────────────────────────────────────────────────

@app.get("/api/reports", response_model=List[ReportResponse], tags=["Reports"])
def list_reports(
    status: Optional[str] = None,
    type: Optional[str] = None,
):
    """
    Return all reports, optionally filtered by status and/or violation_type.
    High Priority + Escalated reports are sorted to the top, followed by newest-first.
    """
    conn = get_db()
    query = "SELECT * FROM reports WHERE 1=1"
    params: List = []

    if status:
        query += " AND status = ?"
        params.append(status)
    if type:
        query += " AND violation_type = ?"
        params.append(type)

    query += " ORDER BY (buffer_zone_flag = 1 AND status = 'Escalated') DESC, timestamp DESC"
    
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.post("/api/reports", response_model=ReportResponse, status_code=201, tags=["Reports"])
async def create_report(
    latitude: float = Form(..., description="GPS latitude of the incident"),
    longitude: float = Form(..., description="GPS longitude of the incident"),
    violation_type: str = Form(..., description="One of the four violation categories"),
    description: str = Form("", description="Free-text description of the incident"),
    photo: Optional[UploadFile] = File(None, description="Optional photo evidence"),
):
    """Create a new encroachment report. Performs geofencing check."""
    if violation_type not in VALID_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"violation_type must be one of: {sorted(VALID_TYPES)}",
        )

    # Geofence check
    conn = get_db()
    lakes = conn.execute("SELECT * FROM lakes").fetchall()
    
    buffer_zone_flag = 0
    for lake in lakes:
        try:
            poly_geojson = json.loads(lake["buffer_polygon"])
            if is_point_in_polygon(latitude, longitude, poly_geojson):
                buffer_zone_flag = 1
                break
        except Exception as e:
            print(f"Error parsing buffer polygon for lake {lake['name']}: {e}")

    report_id = f"RPT-{uuid.uuid4().hex[:8].upper()}"
    timestamp = datetime.now().isoformat()
    photo_url: Optional[str] = None

    if photo and photo.filename:
        ext = os.path.splitext(photo.filename or "")[1].lower() or ".jpg"
        filename = f"{report_id}{ext}"
        dest = os.path.join(UPLOAD_DIR, filename)
        with open(dest, "wb") as buf:
            shutil.copyfileobj(photo.file, buf)
        photo_url = f"/uploads/{filename}"

    conn.execute(
        """
        INSERT INTO reports
            (id, photo_url, latitude, longitude, violation_type, description, timestamp, status, buffer_zone_flag, upvotes, admin_remarks)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'New', ?, 0, NULL)
        """,
        (report_id, photo_url, latitude, longitude, violation_type, description, timestamp, buffer_zone_flag),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
    conn.close()
    return dict(row)


@app.patch(
    "/api/reports/{report_id}/status",
    response_model=ReportResponse,
    tags=["Reports"],
)
def update_status(report_id: str, update: StatusUpdate):
    """Update the status of an existing report."""
    if update.status not in VALID_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"status must be one of: {sorted(VALID_STATUSES)}",
        )

    conn = get_db()
    row = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail=f"Report '{report_id}' not found.")

    conn.execute("UPDATE reports SET status = ? WHERE id = ?", (update.status, report_id))
    conn.commit()
    row = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
    conn.close()
    return dict(row)


@app.patch(
    "/api/reports/{report_id}/remarks",
    response_model=ReportResponse,
    tags=["Reports"],
)
def update_remarks(report_id: str, update: RemarksUpdate):
    """Update administrative remarks for a report."""
    conn = get_db()
    row = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail=f"Report '{report_id}' not found.")

    conn.execute("UPDATE reports SET admin_remarks = ? WHERE id = ?", (update.admin_remarks, report_id))
    conn.commit()
    row = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
    conn.close()
    return dict(row)


@app.post(
    "/api/reports/{report_id}/confirm",
    response_model=ReportResponse,
    tags=["Reports"],
)
def confirm_report(report_id: str):
    """Increment upvotes and auto-escalate if count >= 3."""
    conn = get_db()
    row = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail=f"Report '{report_id}' not found.")

    new_upvotes = row["upvotes"] + 1
    current_status = row["status"]
    
    if new_upvotes >= 3 and current_status != "Resolved":
        new_status = "Escalated"
    else:
        new_status = current_status

    conn.execute(
        "UPDATE reports SET upvotes = ?, status = ? WHERE id = ?",
        (new_upvotes, new_status, report_id)
    )
    conn.commit()
    
    row = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
    conn.close()
    return dict(row)


@app.get("/api/reports/{report_id}/pdf", tags=["Reports"])
def generate_complaint_pdf(report_id: str):
    """Generate and download a municipal complaint PDF for a report."""
    conn = get_db()
    row = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail=f"Report '{report_id}' not found.")
    
    lakes = conn.execute("SELECT * FROM lakes").fetchall()
    nearest_lake_name = "Anekal Area"
    for lake in lakes:
        try:
            poly_geojson = json.loads(lake["buffer_polygon"])
            if is_point_in_polygon(row["latitude"], row["longitude"], poly_geojson):
                nearest_lake_name = lake["name"]
                break
        except:
            pass
    conn.close()

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        rightMargin=36,
        leftMargin=36,
        topMargin=36,
        bottomMargin=36
    )

    styles = getSampleStyleSheet()
    primary_color = colors.HexColor("#065f46")
    secondary_color = colors.HexColor("#1e293b")
    
    title_style = ParagraphStyle(
        'DocTitle',
        parent=styles['Heading1'],
        fontSize=20,
        leading=24,
        textColor=primary_color,
        spaceAfter=12
    )
    
    header_style = ParagraphStyle(
        'HeaderStyle',
        parent=styles['Heading2'],
        fontSize=12,
        leading=15,
        textColor=secondary_color,
        spaceBefore=12,
        spaceAfter=6
    )
    
    body_style = ParagraphStyle(
        'BodyStyle',
        parent=styles['Normal'],
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#334155")
    )
    
    label_style = ParagraphStyle(
        'LabelStyle',
        parent=styles['Normal'],
        fontSize=9,
        leading=13,
        fontName='Helvetica-Bold',
        textColor=colors.HexColor("#0f172a")
    )

    story = []

    # Title
    story.append(Paragraph("MUNICIPAL COMPLAINT SUMMARY: LAKE ENCROACHMENT", title_style))
    story.append(Paragraph("Generated via LakeWatch Anekal System · SDG 15: Life on Land", body_style))
    story.append(Spacer(1, 12))

    # Details
    data = [
        [Paragraph("Complaint ID", label_style), Paragraph(row["id"], body_style)],
        [Paragraph("Violation Category", label_style), Paragraph(row["violation_type"], body_style)],
        [Paragraph("Report Status", label_style), Paragraph(row["status"], body_style)],
        [Paragraph("Date Reported", label_style), Paragraph(row["timestamp"], body_style)],
        [Paragraph("GPS Coordinates", label_style), Paragraph(f"{row['latitude']:.6f}, {row['longitude']:.6f}", body_style)],
        [Paragraph("Affected Lake Belt", label_style), Paragraph(nearest_lake_name, body_style)],
        [Paragraph("Buffer Zone Infringement", label_style), Paragraph("Yes (High Priority Buffer Violation)" if row["buffer_zone_flag"] == 1 else "No", body_style)],
        [Paragraph("Citizen Verifications", label_style), Paragraph(f"{row['upvotes']} confirmations", body_style)],
    ]
    
    t = Table(data, colWidths=[140, 400])
    t.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor("#f8fafc")),
        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor("#e2e8f0")),
        ('PADDING', (0,0), (-1,-1), 6),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
    ]))
    story.append(t)
    story.append(Spacer(1, 10))

    # Description
    story.append(Paragraph("Incident Description & Citizen Notes", header_style))
    story.append(Paragraph(row["description"] or "No detailed description provided.", body_style))
    story.append(Spacer(1, 10))

    # Admin Remarks
    story.append(Paragraph("Action Records & Administrative Remarks", header_style))
    story.append(Paragraph(row["admin_remarks"] or "Pending further administrative reviews.", body_style))
    story.append(Spacer(1, 12))

    # Photo
    if row["photo_url"]:
        photo_filename = os.path.basename(row["photo_url"])
        photo_path = os.path.join(UPLOAD_DIR, photo_filename)
        if os.path.exists(photo_path):
            story.append(Paragraph("Photographic Evidence", header_style))
            try:
                img = Image(photo_path, width=200, height=150)
                img.hAlign = 'LEFT'
                story.append(img)
            except Exception as e:
                story.append(Paragraph(f"[Evidence attachment load error: {e}]", body_style))
    
    doc.build(story)
    buffer.seek(0)
    
    filename = f"complaint-{row['id']}.pdf"
    return StreamingResponse(
        buffer,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )
