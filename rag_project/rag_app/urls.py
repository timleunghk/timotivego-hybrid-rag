from django.urls import path
from . import views

urlpatterns = [
    path("", views.index_view, name="chat-index"),
    # REST / JSON APIs
    path("api/documents/", views.api_documents_view, name="api-documents"),
    path("api/documents/<int:doc_id>/", views.api_document_detail_view, name="api-document-detail"),
    path("api/sessions/<str:session_key>/", views.api_session_detail_view, name="api-session-detail"),
    path("api/chat/", views.api_chat_json_view, name="api-chat-json"),
    # SSE Streaming API
    path("api/chat/stream/", views.chat_stream_view, name="chat-stream"),
    path("upload/", views.upload_page_view, name="upload-document"),

]
