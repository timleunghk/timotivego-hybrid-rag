from django.contrib import admin
from .models import ChatMessage, ChatSession, DocumentChunk, KnowledgeDocument


class DocumentChunkInline(admin.TabularInline):
    model = DocumentChunk
    extra = 0
    fields = ("chunk_index", "locale", "content", "metadata")
    readonly_fields = ("chunk_index",)


@admin.register(KnowledgeDocument)
class KnowledgeDocumentAdmin(admin.ModelAdmin):
    list_display = ("title", "source_type", "is_sensitive", "updated_at")
    list_filter = ("source_type", "is_sensitive")
    search_fields = ("title", "chunks__content")
    inlines = [DocumentChunkInline]


@admin.register(DocumentChunk)
class DocumentChunkAdmin(admin.ModelAdmin):
    list_display = ("document", "chunk_index", "locale")
    list_filter = ("locale", "document__source_type")
    search_fields = ("document__title", "content")


@admin.register(ChatSession)
class ChatSessionAdmin(admin.ModelAdmin):
    list_display = ("session_key", "created_at")
    search_fields = ("session_key",)


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = ("session", "role", "route_used", "latency_ms", "created_at")
    list_filter = ("role", "route_used")
