from .models import ChatMessage, ChatSession, KnowledgeDocument


def serialize_document(doc: KnowledgeDocument) -> dict:
    return {
        "id": doc.id,
        "title": doc.title,
        "source_type": doc.source_type,
        "source_type_display": doc.get_source_type_display(),
        "source_url": doc.source_url,
        "file_name": doc.uploaded_file.name.split("/")[-1] if doc.uploaded_file else None,
        "file_url": doc.uploaded_file.url if doc.uploaded_file else None,
        "is_sensitive": doc.is_sensitive,
        "chunk_count": getattr(doc, "chunk_count", doc.chunks.count()),
        "created_at": doc.created_at.isoformat() if doc.created_at else None,
        "updated_at": doc.updated_at.isoformat() if doc.updated_at else None,
    }


def serialize_message(msg: ChatMessage) -> dict:
    return {
        "id": msg.id,
        "role": msg.role,
        "content": msg.content,
        "route_used": msg.route_used,
        "citations": msg.citations,
        "latency_ms": msg.latency_ms,
        "created_at": msg.created_at.isoformat() if msg.created_at else None,
    }


def serialize_session(session: ChatSession, include_messages: bool = True) -> dict:
    data = {
        "session_key": session.session_key,
        "created_at": session.created_at.isoformat() if session.created_at else None,
    }
    if include_messages:
        data["messages"] = [serialize_message(m) for m in session.messages.all()]
    return data
