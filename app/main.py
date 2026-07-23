from pathlib import Path
import json
import shutil
import uuid

from fastapi import FastAPI, Request, Depends, UploadFile, File, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from .db import Base, engine, SessionLocal
from .models import Exam, Submission
from .services.importers import import_file
from .services.grading import grade_questions
from .services.docx_kingedu import import_docx_kingedu

BASE_DIR = Path(__file__).resolve().parent.parent
UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)

app = FastAPI(title="Học Toán Online – Editor AST")
Base.metadata.create_all(bind=engine)

app.mount("/static", StaticFiles(directory=BASE_DIR / "app" / "static"), name="static")
app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")
templates = Jinja2Templates(directory=BASE_DIR / "app" / "templates")

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

@app.get("/health")
def health():
    return {"ok": True, "architecture": "document-editor-ast"}

@app.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)):
    exams = db.query(Exam).order_by(Exam.id.desc()).all()
    return templates.TemplateResponse("home.html", {
        "request": request,
        "exams": exams,
    })

@app.get("/editor/new", response_class=HTMLResponse)
def new_editor(request: Request):
    return templates.TemplateResponse("editor.html", {
        "request": request,
        "exam": None,
        "exam_json": "{}",
    })

@app.get("/editor/{exam_id}", response_class=HTMLResponse)
def edit_exam(exam_id: int, request: Request, db: Session = Depends(get_db)):
    exam = db.get(Exam, exam_id)
    if not exam:
        raise HTTPException(status_code=404, detail="Không tìm thấy đề")
    return templates.TemplateResponse("editor.html", {
        "request": request,
        "exam": exam,
        "exam_json": json.dumps({
            "id": exam.id,
            "title": exam.title,
            "description": exam.description,
            "duration_minutes": exam.duration_minutes,
            "document_html": exam.document_html,
            "ast": json.loads(exam.ast_json or "{}"),
            "questions": json.loads(exam.questions_json or "[]"),
            "published": exam.published,
            "show_solutions": exam.show_solutions,
        }, ensure_ascii=False),
    })

@app.post("/api/import")
async def api_import(file: UploadFile = File(...)):
    suffix = Path(file.filename or "").suffix.lower()
    safe_name = f"{uuid.uuid4().hex}{suffix}"
    target = UPLOAD_DIR / safe_name

    with target.open("wb") as output:
        shutil.copyfileobj(file.file, output)

    try:
        document_html, raw_text = import_file(target, UPLOAD_DIR)
    except Exception as exc:
        target.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(exc))

    return {
        "filename": file.filename,
        "stored_name": safe_name,
        "document_html": document_html,
        "raw_text": raw_text,
    }


@app.post("/api/import/docx-questions")
async def api_import_docx_questions(file: UploadFile = File(...)):
    """
    Upload file Word (.docx) và tách sẵn thành từng câu hỏi, công thức toán được
    chuyển thành MathML thật (không phải ảnh) — giống luồng "Upload từ file Word
    (docx)" của Kingedu. Khác với /api/import (chỉ trả HTML thô để dán vào
    Document Mode), endpoint này trả sẵn mảng questions để nạp thẳng vào
    Question Mode.
    """
    if Path(file.filename or "").suffix.lower() != ".docx":
        raise HTTPException(status_code=400, detail="Chỉ hỗ trợ file .docx cho chức năng tách câu hỏi tự động")

    safe_name = f"{uuid.uuid4().hex}.docx"
    target = UPLOAD_DIR / safe_name
    with target.open("wb") as output:
        shutil.copyfileobj(file.file, output)

    try:
        result = import_docx_kingedu(target, UPLOAD_DIR)
    except Exception as exc:
        target.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Không đọc được file Word: {exc}")

    return {
        "filename": file.filename,
        "stored_name": safe_name,
        **result,
    }


@app.post("/api/media")
async def upload_media(file: UploadFile = File(...)):
    content_type = (file.content_type or "").lower()
    if not content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Chỉ nhận file hình ảnh")

    suffix = Path(file.filename or "clipboard.png").suffix.lower() or ".png"
    if suffix not in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"}:
        suffix = ".png"
    safe_name = f"{uuid.uuid4().hex}{suffix}"
    target = UPLOAD_DIR / safe_name
    with target.open("wb") as output:
        shutil.copyfileobj(file.file, output)
    return {"ok": True, "url": f"/uploads/{safe_name}"}

@app.post("/api/exams")
async def save_exam(request: Request, db: Session = Depends(get_db)):
    payload = await request.json()

    exam_id = payload.get("id")
    exam = db.get(Exam, exam_id) if exam_id else None
    if exam is None:
        exam = Exam(title=payload.get("title") or "Đề thi chưa đặt tên")
        db.add(exam)

    exam.title = payload.get("title") or "Đề thi chưa đặt tên"
    exam.description = payload.get("description") or ""
    exam.duration_minutes = int(payload.get("duration_minutes") or 45)
    exam.document_html = payload.get("document_html") or ""
    exam.ast_json = json.dumps(payload.get("ast") or {"type": "document", "children": []}, ensure_ascii=False)
    exam.questions_json = json.dumps(payload.get("questions") or [], ensure_ascii=False)
    exam.published = bool(payload.get("published"))
    exam.show_solutions = bool(payload.get("show_solutions", True))

    db.commit()
    db.refresh(exam)

    return {"ok": True, "id": exam.id}

@app.post("/api/exams/{exam_id}/publish")
def publish_exam(exam_id: int, db: Session = Depends(get_db)):
    exam = db.get(Exam, exam_id)
    if not exam:
        raise HTTPException(status_code=404)
    exam.published = True
    db.commit()
    return {"ok": True}

@app.get("/exam/{exam_id}", response_class=HTMLResponse)
def take_exam(exam_id: int, request: Request, db: Session = Depends(get_db)):
    exam = db.get(Exam, exam_id)
    if not exam or not exam.published:
        raise HTTPException(status_code=404, detail="Đề chưa được phát hành")

    return templates.TemplateResponse("take_exam.html", {
        "request": request,
        "exam": exam,
        "questions_json": exam.questions_json or "[]",
    })

@app.post("/api/exams/{exam_id}/submit")
async def submit_exam(exam_id: int, request: Request, db: Session = Depends(get_db)):
    exam = db.get(Exam, exam_id)
    if not exam or not exam.published:
        raise HTTPException(status_code=404)

    payload = await request.json()
    questions = json.loads(exam.questions_json or "[]")
    answers = payload.get("answers") or {}
    grading = grade_questions(questions, answers)

    submission = Submission(
        exam_id=exam.id,
        student_name=payload.get("student_name") or "Học sinh",
        answers_json=json.dumps(answers, ensure_ascii=False),
        score=grading["score"],
        max_score=grading["max_score"],
        grading_json=json.dumps(grading, ensure_ascii=False),
    )
    db.add(submission)
    db.commit()
    db.refresh(submission)

    return {
        "ok": True,
        "submission_id": submission.id,
        **grading,
        "show_solutions": exam.show_solutions,
        "questions": questions if exam.show_solutions else [],
    }

@app.get("/submissions/{exam_id}", response_class=HTMLResponse)
def submissions(exam_id: int, request: Request, db: Session = Depends(get_db)):
    exam = db.get(Exam, exam_id)
    if not exam:
        raise HTTPException(status_code=404)
    rows = db.query(Submission).filter(Submission.exam_id == exam_id).order_by(Submission.id.desc()).all()
    return templates.TemplateResponse("submissions.html", {
        "request": request,
        "exam": exam,
        "submissions": rows,
    })
