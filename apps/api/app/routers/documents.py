"""Documents vault router with encryption at rest and audited downloads."""

from __future__ import annotations

from datetime import date
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.database import get_db
from app.core.rbac import get_current_user, get_manager_report_ids
from app.models.core import Document, SystemRole, User
from app.schemas.core import DocumentOut
from app.services.core.storage import delete_blob, extract_text_best_effort, read_blob, save_blob

router = APIRouter(prefix="/documents", tags=["Documents"])

PUBLIC_INTERNAL_CATEGORIES = {"hr_policy"}


def _can_access_document(db: Session, user: User, doc: Document) -> bool:
    if user.system_role in (SystemRole.ADMIN.value, SystemRole.HR.value):
        return True
    if doc.category in PUBLIC_INTERNAL_CATEGORIES and user.system_role != SystemRole.CANDIDATE.value:
        return True
    if doc.owner_person_id == user.person_id:
        return True
    if (
        user.system_role == SystemRole.MANAGER.value
        and doc.owner_person_id is not None
        and doc.owner_person_id in get_manager_report_ids(db, user.person_id)
        and doc.category not in {"id_document", "gdpr_export"}
    ):
        return True
    return False


@router.post("", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    category: str = Form(...),
    title: str = Form(...),
    owner_person_id: uuid.UUID | None = Form(default=None),
    retention_until: date | None = Form(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentOut:
    is_hr_admin = current_user.system_role in (SystemRole.ADMIN.value, SystemRole.HR.value)
    if category == "hr_policy" and not is_hr_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "FORBIDDEN_POLICY_UPLOAD", "message": "Only HR or Admin may upload company HR policies."},
        )
    target_owner = owner_person_id if is_hr_admin else current_user.person_id
    if category == "hr_policy":
        target_owner = None

    raw_bytes = await file.read()
    encrypt = category not in PUBLIC_INTERNAL_CATEGORIES
    storage_key, checksum, size_bytes = save_blob(raw_bytes, encrypt=encrypt)
    mime_type = file.content_type or "application/octet-stream"
    extracted = extract_text_best_effort(raw_bytes, mime_type)

    doc = Document(
        owner_person_id=target_owner,
        category=category,
        title=title.strip() or (file.filename or "Untitled"),
        storage_key=storage_key,
        mime_type=mime_type,
        size_bytes=size_bytes,
        sha256_checksum=checksum,
        is_encrypted=encrypt,
        extracted_text=extracted,
        retention_until=retention_until,
        uploaded_by_user_id=current_user.id,
    )
    db.add(doc)
    db.flush()

    if doc.category == "hr_policy" and doc.extracted_text:
        from app.services.onboarding.policy_qa import index_policy_document

        index_policy_document(db, doc)

    record_audit(
        db,
        action="CREATE",
        resource_type="document",
        resource_id=doc.id,
        actor=current_user,
        target_person_id=doc.owner_person_id,
        diff={"category": doc.category, "title": doc.title, "is_encrypted": doc.is_encrypted, "size_bytes": doc.size_bytes},
        request=request,
    )
    db.commit()
    db.refresh(doc)
    return DocumentOut(
        id=doc.id,
        owner_person_id=doc.owner_person_id,
        category=doc.category,
        title=doc.title,
        mime_type=doc.mime_type,
        size_bytes=doc.size_bytes,
        sha256_checksum=doc.sha256_checksum,
        is_encrypted=doc.is_encrypted,
        retention_until=doc.retention_until,
        created_at=doc.created_at,
    )


@router.get("", response_model=list[DocumentOut])
def list_documents(
    category: str | None = None,
    owner_person_id: uuid.UUID | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DocumentOut]:
    stmt = select(Document)
    if current_user.system_role in (SystemRole.ADMIN.value, SystemRole.HR.value):
        pass
    elif current_user.system_role == SystemRole.CANDIDATE.value:
        stmt = stmt.where(Document.owner_person_id == current_user.person_id)
    elif current_user.system_role == SystemRole.MANAGER.value:
        report_ids = get_manager_report_ids(db, current_user.person_id)
        stmt = stmt.where(
            or_(
                Document.category.in_(PUBLIC_INTERNAL_CATEGORIES),
                Document.owner_person_id == current_user.person_id,
                (Document.owner_person_id.in_(report_ids)) & (~Document.category.in_({"id_document", "gdpr_export"})),
            )
        )
    else:
        stmt = stmt.where(
            or_(
                Document.category.in_(PUBLIC_INTERNAL_CATEGORIES),
                Document.owner_person_id == current_user.person_id,
            )
        )

    if category:
        stmt = stmt.where(Document.category == category)
    if owner_person_id:
        stmt = stmt.where(Document.owner_person_id == owner_person_id)

    docs = db.scalars(stmt.order_by(Document.created_at.desc())).all()
    return [
        DocumentOut(
            id=d.id,
            owner_person_id=d.owner_person_id,
            category=d.category,
            title=d.title,
            mime_type=d.mime_type,
            size_bytes=d.size_bytes,
            sha256_checksum=d.sha256_checksum,
            is_encrypted=d.is_encrypted,
            retention_until=d.retention_until,
            created_at=d.created_at,
        )
        for d in docs
    ]


@router.get("/{document_id}/download")
def download_document(
    document_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    doc = db.get(Document, document_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Document not found."})
    if not _can_access_document(db, current_user, doc):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_DOCUMENT", "message": "Access to this document is denied."})

    content = read_blob(doc.storage_key, encrypted=doc.is_encrypted)
    record_audit(
        db,
        action="READ",
        resource_type="document",
        resource_id=doc.id,
        actor=current_user,
        target_person_id=doc.owner_person_id,
        diff={"title": doc.title, "category": doc.category},
        request=request,
    )
    db.commit()
    return Response(
        content=content,
        media_type=doc.mime_type,
        headers={"Content-Disposition": f'attachment; filename="{doc.title}"'},
    )


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    doc = db.get(Document, document_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "NOT_FOUND", "message": "Document not found."})

    is_hr_admin = current_user.system_role in (SystemRole.ADMIN.value, SystemRole.HR.value)
    is_owner_resume = doc.owner_person_id == current_user.person_id and doc.category == "resume"
    if not is_hr_admin and not is_owner_resume:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_DELETE", "message": "Not permitted to delete this document."})

    delete_blob(doc.storage_key)
    record_audit(
        db,
        action="DELETE",
        resource_type="document",
        resource_id=doc.id,
        actor=current_user,
        target_person_id=doc.owner_person_id,
        diff={"title": doc.title, "category": doc.category},
        request=request,
    )
    db.delete(doc)
    db.commit()
