import os
import shutil
import tempfile
from sqlalchemy.orm import Session
from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
)

from app.schemas.investment_import_request import InvestmentImportRequest, InvestmentImportResponse

from app.imports.investment_import_service import (
    InvestmentImportService,
)

from app.schemas.investment_import import (
    InvestmentImportPreview,
)
from app.database import SessionLocal
from app.dependencies import get_current_user
from app.schemas.schemas import ApiResponse

router = APIRouter()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

@router.post(
    "/preview/ecas",
    response_model=InvestmentImportPreview,
)
async def preview_ecas(
    file: UploadFile = File(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=400,
            detail="Only PDF files are supported.",
        )

    temp_dir = tempfile.mkdtemp()

    file_path = os.path.join(
        temp_dir,
        file.filename,
    )

    try:
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(
                file.file,
                buffer,
            )

        preview = InvestmentImportService.preview(
            pdf_path=file_path,
            password=password,
        )
        preview.analysis = InvestmentImportService.analyze(
            db,
            preview,
            user_id,
        )
        return preview

    finally:
        shutil.rmtree(
            temp_dir,
            ignore_errors=True,
        )
    
@router.post(
    "/import",
    response_model=ApiResponse
)
async def import_investments(
    request: InvestmentImportRequest,
    db: Session = Depends(get_db),
    user_id=Depends(get_current_user),
):
    result = InvestmentImportService.import_data(
        db=db,
        user_id=user_id,
        request=request,
    )
    return ApiResponse(
        success=True,
        message="Investment imported successfully.",
        data=result,
    )