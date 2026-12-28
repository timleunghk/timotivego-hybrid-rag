from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver


class KnowledgeDocument(models.Model):
    class SourceType(models.TextChoices):
        PUBLIC = "public", "一般資料"
        FAQ = "faq", "常見問答"
        INTERNAL = "internal", "內部資料"
        RESTRICTED = "restricted", "受限資料"
        CONFIDENTIAL = "confidential", "機密資料"

    title = models.CharField(max_length=255)
    source_type = models.CharField(
        max_length=20,
        choices=SourceType.choices,
        default=SourceType.PUBLIC,
    )
    source_url = models.URLField(blank=True)
    uploaded_file = models.FileField(upload_to="knowledge_docs/%Y/%m/", blank=True, null=True)
    is_sensitive = models.BooleanField(
        default=False,
        help_text="勾選後，命中此文件的查詢會強制路由至本機 LLM 處理（PDPO 私隱保護）",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return self.title


class DocumentChunk(models.Model):
    class Locale(models.TextChoices):
        ZH_HANT = "zh-Hant", "繁體中文"
        ZH_HANS = "zh-Hans", "簡體中文"
        EN = "en", "English"
        JA = "ja", "日本語"

    document = models.ForeignKey(
        KnowledgeDocument,
        on_delete=models.CASCADE,
        related_name="chunks",
    )
    chunk_index = models.PositiveIntegerField()
    locale = models.CharField(
        max_length=16,
        choices=Locale.choices,
        default=Locale.ZH_HANT,
        db_index=True,
    )
    content = models.TextField()
    metadata = models.JSONField(default=dict, blank=True)
    # 改用 JSONField 儲存 list[float] 向量，完美支援 SQLite
    embedding = models.JSONField(null=True, blank=True)

    class Meta:
        ordering = ["document_id", "chunk_index"]
        indexes = [
            models.Index(fields=["document", "chunk_index"]),
            models.Index(fields=["locale"]),
        ]

    def __str__(self):
        return f"{self.document.title} #{self.chunk_index} [{self.locale}]"


class ChatSession(models.Model):
    session_key = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.session_key


class ChatMessage(models.Model):
    class Role(models.TextChoices):
        USER = "user", "User"
        ASSISTANT = "assistant", "Assistant"

    session = models.ForeignKey(
        ChatSession,
        on_delete=models.CASCADE,
        related_name="messages",
    )
    role = models.CharField(max_length=16, choices=Role.choices)
    content = models.TextField()
    route_used = models.CharField(max_length=16, blank=True)
    citations = models.JSONField(default=list, blank=True)
    latency_ms = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


@receiver(post_delete, sender=KnowledgeDocument)
def auto_delete_file_on_delete(sender, instance, **kwargs):
    if instance.uploaded_file:
        storage = instance.uploaded_file.storage
        name = instance.uploaded_file.name
        if name and storage.exists(name):
            storage.delete(name)
