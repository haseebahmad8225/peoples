"""Grounded HR Policy Q&A assistant backed strictly by uploaded hr_policy documents via LLMService."""

from __future__ import annotations

import hashlib
import math
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.core import Document, DocumentChunk, User
from app.models.onboarding import PolicyQAMessage
from app.services.llm import get_llm_service

EMBED_DIM = 128
MIN_RELEVANCE_SCORE = 0.30

STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "can", "company", "do", "does",
        "eligible", "employee", "employees", "for", "from", "get", "have", "how", "hr",
        "i", "if", "in", "is", "it", "many", "may", "me", "my", "of", "on", "or", "our",
        "peopleos", "policies", "policy", "rule", "rules", "the", "their", "to", "what",
        "when", "where", "which", "who", "will", "with", "we", "you", "your",
    }
)


def _tokenize(text: str) -> list[str]:
    raw = re.findall(r"[a-z0-9]+", text.lower())
    return [tok for tok in raw if len(tok) > 1 and tok not in STOPWORDS]


def compute_hashed_embedding(text: str) -> list[float]:
    """Deterministic lightweight hashed token+bigram unit vector for local hybrid RAG."""
    tokens = _tokenize(text)
    vec = [0.0] * EMBED_DIM
    if not tokens:
        return vec
    features = list(tokens) + [f"{tokens[i]}_{tokens[i+1]}" for i in range(len(tokens) - 1)]
    for feat in features:
        digest = hashlib.sha256(feat.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:2], "big") % EMBED_DIM
        sign = 1.0 if (digest[2] & 1) == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [round(v / norm, 5) for v in vec]


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b))


def chunk_policy_text(text: str) -> list[str]:
    """Split HR policy text cleanly by clauses/paragraphs so citations pinpoint exact rules."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return []

    chunks: list[str] = []
    header = lines[0] if len(lines) > 1 else ""
    for line in lines[1:] if header else lines:
        if len(line) < 25 and chunks:
            chunks[-1] = f"{chunks[-1]} {line}"
        else:
            chunk = f"{header}: {line}" if header and not line.startswith(header) else line
            chunks.append(chunk)
    return chunks or [text.strip()]


def index_policy_document(db: Session, document: Document) -> int:
    """Chunk and embed an uploaded hr_policy document into document_chunks."""
    if document.category != "hr_policy" or not document.extracted_text:
        return 0

    # Replace existing chunks cleanly
    db.query(DocumentChunk).filter(DocumentChunk.document_id == document.id).delete()
    db.flush()

    chunks = chunk_policy_text(document.extracted_text)
    for idx, content in enumerate(chunks):
        db.add(
            DocumentChunk(
                document_id=document.id,
                chunk_index=idx,
                content=content,
                embedding_vector=compute_hashed_embedding(content),
            )
        )
    db.flush()
    return len(chunks)


def retrieve_policy_chunks(db: Session, question: str, *, top_k: int = 3) -> list[dict[str, Any]]:
    """Hybrid lexical + hashed-vector retrieval strictly across uploaded hr_policy documents."""
    chunks = db.scalars(
        select(DocumentChunk)
        .join(Document, Document.id == DocumentChunk.document_id)
        .options(selectinload(DocumentChunk.document))
        .where(Document.category == "hr_policy")
    ).all()
    if not chunks:
        return []

    q_tokens = set(_tokenize(question))
    if not q_tokens:
        return []
    q_vec = compute_hashed_embedding(question)

    # Require substantive topic coverage so out-of-policy nouns (e.g. "yacht") trigger refusal
    min_hits = 1 if len(q_tokens) == 1 else 2

    scored: list[tuple[float, DocumentChunk]] = []
    for chunk in chunks:
        c_tokens = set(_tokenize(chunk.content))
        if not c_tokens:
            continue
        overlap_tokens = q_tokens & c_tokens
        if len(overlap_tokens) < min_hits:
            continue
        lexical_overlap = len(overlap_tokens) / max(len(q_tokens), 1)
        vec_sim = max(0.0, _cosine_similarity(q_vec, chunk.embedding_vector or []))
        score = round(0.70 * lexical_overlap + 0.30 * vec_sim, 4)
        if score >= MIN_RELEVANCE_SCORE:
            scored.append((score, chunk))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    results: list[dict[str, Any]] = []
    for score, chunk in scored[:top_k]:
        results.append(
            {
                "document_id": str(chunk.document_id),
                "title": chunk.document.title if chunk.document else "HR Policy",
                "chunk_index": chunk.chunk_index,
                "excerpt": chunk.content,
                "score": score,
            }
        )
    return results


def ask_policy_question(db: Session, *, user: User, question: str) -> PolicyQAMessage:
    """Answer an employee/HR question strictly grounded in uploaded hr_policy documents via LLMService."""
    retrieved = retrieve_policy_chunks(db, question, top_k=3)
    llm = get_llm_service()
    suggestion = llm.suggest(
        task="policy_qa",
        system_prompt=(
            "You are the PeopleOS HR Policy Q&A Assistant. Answer strictly using ONLY the provided "
            "retrieved_chunks from uploaded HR policy documents. Never invent benefits, numbers, or rules. "
            "If retrieved_chunks is empty, explicitly state that the uploaded policies do not cover this topic."
        ),
        payload={"question": question, "retrieved_chunks": retrieved},
        db=db,
        actor=user,
        resource_type="policy_qa",
        resource_id=user.id,
        target_person_id=user.person_id,
    )

    citations = [
        {
            "document_id": c["document_id"],
            "title": c["title"],
            "chunk_index": c["chunk_index"],
            "excerpt": c["excerpt"],
        }
        for c in retrieved
    ]

    msg = PolicyQAMessage(
        user_id=user.id,
        question=question.strip(),
        answer=suggestion.suggestion,
        citations=citations,
        confidence=suggestion.confidence,
        grounded_only=True,
        llm_provider=suggestion.provider,
        llm_model=suggestion.model,
    )
    db.add(msg)
    db.flush()
    return msg
