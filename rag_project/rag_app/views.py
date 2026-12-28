import json
import time
import uuid
from django.db.models import Count
from django.http import JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.csrf import csrf_exempt, ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .models import ChatMessage, ChatSession, KnowledgeDocument
from .parsers import extract_text_from_upload
from .providers import HybridAIProvider
from .rag_service import (
    build_rag_messages,
    clear_all_documents,
    delete_document_and_vectors,
    ingest_document,
    retrieve_context,
)
from .serializers import serialize_document, serialize_session


@ensure_csrf_cookie
def index_view(request):
    return render(request, "rag_app/index.html")


@csrf_exempt
@require_http_methods(["GET", "POST"])
def api_documents_view(request):
    """JSON API: 列出所有文件 / 上傳新文件 (PDF or DOCX)"""
    if request.method == "GET":
        docs = KnowledgeDocument.objects.annotate(chunk_count=Count("chunks"))
        return JsonResponse(
            {"documents": [serialize_document(d) for d in docs]},
            json_dumps_params={"ensure_ascii": False},
        )

    upload = request.FILES.get("file")
    title = (request.POST.get("title") or "").strip()
    source_type = (request.POST.get("source_type") or "public").strip()
    source_url = (request.POST.get("source_url") or "").strip()
    is_sensitive = str(request.POST.get("is_sensitive", "")).lower() in ("true", "1", "on")

    if not upload:
        return JsonResponse({"error": "請選擇 PDF 或 DOCX 檔案"}, status=400)

    if not title:
        title = upload.name.rsplit(".", 1)[0]

    try:
        extracted_text = extract_text_from_upload(upload)
        if not extracted_text.strip():
            return JsonResponse(
                {"error": "未能從檔案擷取文字（可能為純掃描圖片檔，需另加 OCR）"},
                status=400,
            )

        doc = ingest_document(
            title=title,
            full_text=extracted_text,
            source_type=source_type,
            source_url=source_url,
            uploaded_file=upload,
            is_sensitive=is_sensitive,
        )
        return JsonResponse(
            {
                "message": f"已成功匯入「{doc.title}」",
                "document": serialize_document(doc),
            },
            status=201,
            json_dumps_params={"ensure_ascii": False},
        )
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except Exception as exc:
        return JsonResponse({"error": f"處理失敗：{exc}"}, status=500)


@require_GET
def api_session_detail_view(request, session_key: str):
    """JSON API: 取得對話紀錄"""
    session = get_object_or_404(ChatSession, session_key=session_key)
    return JsonResponse(
        serialize_session(session, include_messages=True),
        json_dumps_params={"ensure_ascii": False},
    )


@csrf_exempt
@require_POST
def api_chat_json_view(request):
    """JSON API: 非串流問答（方便手機 App / 外部前端直接呼叫）"""
    try:
        body = json.loads(request.body.decode("utf-8"))
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    question = (body.get("message") or "").strip()
    session_key = (body.get("session_key") or "").strip() or str(uuid.uuid4())

    if not question:
        return JsonResponse({"error": "請輸入問題"}, status=400)

    session, _ = ChatSession.objects.get_or_create(session_key=session_key)
    past_msgs = list(
        session.messages.order_by("-created_at")[:4].values("role", "content")
    )[::-1]

    ChatMessage.objects.create(
        session=session,
        role=ChatMessage.Role.USER,
        content=question,
    )

    start_ts = time.perf_counter()
    chunks, citations, has_sensitive, user_locale = retrieve_context(question)
    messages = build_rag_messages(question, chunks, past_msgs, user_locale=user_locale)

    provider = HybridAIProvider()
    route_used, token_stream = provider.stream_chat(messages, force_local=has_sensitive)

    try:
        full_reply = "".join(token for token in token_stream)
    except Exception as exc:
        return JsonResponse({"error": f"模型呼叫失敗：{exc}"}, status=502)

    latency_ms = int((time.perf_counter() - start_ts) * 1000)
    ChatMessage.objects.create(
        session=session,
        role=ChatMessage.Role.ASSISTANT,
        content=full_reply,
        route_used=route_used,
        citations=citations,
        latency_ms=latency_ms,
    )

    return JsonResponse(
        {
            "session_key": session.session_key,
            "user_locale": user_locale,
            "reply": full_reply,
            "route": route_used,
            "citations": citations,
            "latency_ms": latency_ms,
        },
        json_dumps_params={"ensure_ascii": False},
    )


@csrf_exempt
@require_POST
def chat_stream_view(request):
    """SSE Streaming API: 供 Web Demo 介面串流顯示"""
    try:
        body = json.loads(request.body.decode("utf-8"))
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    question = (body.get("message") or "").strip()
    session_key = (body.get("session_key") or "").strip() or str(uuid.uuid4())

    if not question:
        return JsonResponse({"error": "請輸入問題"}, status=400)

    session, _ = ChatSession.objects.get_or_create(session_key=session_key)
    past_msgs = list(
        session.messages.order_by("-created_at")[:4].values("role", "content")
    )[::-1]

    ChatMessage.objects.create(
        session=session,
        role=ChatMessage.Role.USER,
        content=question,
    )

    start_ts = time.perf_counter()
    chunks, citations, has_sensitive, user_locale = retrieve_context(question)
    messages = build_rag_messages(question, chunks, past_msgs, user_locale=user_locale)

    provider = HybridAIProvider()
    route_used, token_stream = provider.stream_chat(messages, force_local=has_sensitive)

    def event_generator():
        full_reply = []
        meta = json.dumps(
            {
                "type": "meta",
                "session_key": session.session_key,
                "user_locale": user_locale,
                "route": route_used,
                "citations": citations,
            },
            ensure_ascii=False,
        )
        yield f"data: {meta}\n\n"

        try:
            for token in token_stream:
                full_reply.append(token)
                payload = json.dumps(
                    {"type": "delta", "content": token},
                    ensure_ascii=False,
                )
                yield f"data: {payload}\n\n"
        except Exception as exc:
            err = json.dumps(
                {"type": "error", "message": f"模型呼叫失敗：{exc}"},
                ensure_ascii=False,
            )
            yield f"data: {err}\n\n"
            return

        latency_ms = int((time.perf_counter() - start_ts) * 1000)
        ChatMessage.objects.create(
            session=session,
            role=ChatMessage.Role.ASSISTANT,
            content="".join(full_reply),
            route_used=route_used,
            citations=citations,
            latency_ms=latency_ms,
        )
        done = json.dumps(
            {"type": "done", "latency_ms": latency_ms},
            ensure_ascii=False,
        )
        yield f"data: {done}\n\n"

    response = StreamingHttpResponse(event_generator(), content_type="text/event-stream")
    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"
    return response


def upload_page_view(request):
    return render(request, "rag_app/upload.html")


@csrf_exempt
@require_http_methods(["GET", "DELETE"])
def api_document_detail_view(request, doc_id: int):
    """
    GET /api/documents/<doc_id>/ -> 取得單一文件詳情
    DELETE /api/documents/<doc_id>/?purge_citations=true -> 徹底刪除文件與向量
    """
    if request.method == "DELETE":
        if not KnowledgeDocument.objects.filter(pk=doc_id).exists():
            return JsonResponse({"error": "找不到該文件"}, status=404)

        purge = request.GET.get("purge_citations", "").lower() in ("true", "1")
        result = delete_document_and_vectors(doc_id, purge_citations=purge)
        return JsonResponse(
            {
                "message": f"已徹底刪除「{result['deleted_title']}」及 {result['deleted_chunks']} 個向量分塊",
                "details": result,
            },
            json_dumps_params={"ensure_ascii": False},
        )

    doc = get_object_or_404(KnowledgeDocument, pk=doc_id)
    return JsonResponse(
        {"document": serialize_document(doc)},
        json_dumps_params={"ensure_ascii": False},
    )


@csrf_exempt
@require_http_methods(["DELETE"])
def api_documents_clear_view(request):
    """DELETE /api/documents/clear/ -> 一鍵清空知識庫（Demo 重置用）"""
    purge = request.GET.get("purge_citations", "").lower() in ("true", "1")
    result = clear_all_documents(purge_citations=purge)
    return JsonResponse(
        {
            "message": f"已清空 {result['deleted_documents']} 份文件及 {result['deleted_chunks']} 個向量分塊",
            "details": result,
        },
        json_dumps_params={"ensure_ascii": False},
    )
