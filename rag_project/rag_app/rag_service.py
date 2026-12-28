from concurrent.futures import ThreadPoolExecutor
import json
import math
import re
from django.conf import settings
from django.db import transaction

from .models import ChatMessage, DocumentChunk, KnowledgeDocument
from .providers import HybridAIProvider

SUPPORTED_LOCALES = ("zh-Hant", "zh-Hans", "en", "ja")

# 常見簡體專用字（作零成本快速啟發式判斷）
_SIMPLIFIED_HINT_CHARS = set("这为国个时来们到对会过还进发经体学机实关开点与现后")
_TRADITIONAL_HINT_CHARS = set("這為國個時來們到對會過還進發經體學機實關開點與現後")


def _cosine_distance(vec_a: list[float], vec_b: list[float]) -> float:
    """純 Python 計算 Cosine Distance (0 = 完全相同，1 = 無關，2 = 相反)。"""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 1.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 1.0
    similarity = dot / (norm_a * norm_b)
    return 1.0 - similarity


def detect_locale(text: str) -> str:
    """
    零成本快速偵測文字語言（只限 zh-Hant / zh-Hans / en / ja）。
    Ingest 時唔需要逐塊 call LLM，速度極快。
    """
    sample = (text or "").strip()
    if not sample:
        return "zh-Hant"

    # 1. 有一定比例平假名／片假名 -> 日文
    kana_count = len(re.findall(r"[\u3040-\u30ff]", sample))
    if kana_count >= 3 or (len(sample) > 0 and kana_count / len(sample) > 0.05):
        return "ja"

    # 2. CJK 漢字比例極低、拉丁字母為主 -> 英文
    cjk_count = len(re.findall(r"[\u4e00-\u9fff]", sample))
    ascii_letters = len(re.findall(r"[A-Za-z]", sample))
    if cjk_count == 0 or (ascii_letters > cjk_count * 3):
        return "en"

    # 3. 透過常見繁簡特徵字快速區分
    simp_hits = sum(1 for ch in sample if ch in _SIMPLIFIED_HINT_CHARS)
    trad_hits = sum(1 for ch in sample if ch in _TRADITIONAL_HINT_CHARS)
    if simp_hits > trad_hits:
        return "zh-Hans"
    return "zh-Hant"


def _resolve_source_type_policy(source_type: str, is_sensitive: bool = False) -> tuple[str, bool]:
    """按 settings.py / .env 政策驗證 source_type 並決定是否強制敏感。"""
    normalized = (source_type or "public").strip().lower()
    default_sensitive = {s.lower() for s in getattr(settings, "DEFAULT_SENSITIVE_SOURCE_TYPES", [])}
    local_only = {s.lower() for s in getattr(settings, "LOCAL_ONLY_SOURCE_TYPES", [])}
    cloud_allowed = {s.lower() for s in getattr(settings, "CLOUD_ALLOWED_SOURCE_TYPES", ["public", "faq"])}
    strict_validation = getattr(settings, "STRICT_SOURCE_TYPE_VALIDATION", False)

    allowed_types = default_sensitive | local_only | cloud_allowed
    if strict_validation and allowed_types and normalized not in allowed_types:
        raise ValueError(
            f"不支援的 source_type: '{normalized}'。允許值：{', '.join(sorted(allowed_types))}"
        )

    enforced_sensitive = bool(
        is_sensitive or normalized in default_sensitive or normalized in local_only
    )
    return normalized, enforced_sensitive


def _should_force_local_for_query_expansion() -> bool:
    """
    PDPO 私隱防護：
    若開啟 STRICT_LOCAL_QUERY_EXPANSION，或知識庫中存在任何敏感文件，
    Query Expansion 一律強制走本機 LLM，避免用戶問題在檢索前送往雲端。
    """
    if getattr(settings, "STRICT_LOCAL_QUERY_EXPANSION", True):
        return True
    return KnowledgeDocument.objects.filter(is_sensitive=True).exists()


def expand_and_translate_queries(
    query: str,
    provider: HybridAIProvider | None = None,
    force_local: bool | None = None,
) -> tuple[str, dict[str, list[str]]]:
    """
    一次 LLM 呼叫同時識別用戶語言 (user_locale)，並產出繁／簡／英／日四種語言的檢索詞。
    相容 DeepSeek 與 Qwen（不依賴 OpenAI / Google 專屬 JSON mode）。
    """
    provider = provider or HybridAIProvider()
    if force_local is None:
        force_local = _should_force_local_for_query_expansion()

    fallback_locale = detect_locale(query)
    fallback_queries = {loc: [query] for loc in SUPPORTED_LOCALES}

    prompt = (
        "你是一個跨語言企業知識庫的檢索關鍵詞優化器。\n"
        "請針對以下用戶問題：\n"
        "1. 判斷用戶問題的語言 user_locale（只限 zh-Hant、zh-Hans、en、ja）。\n"
        "2. 分別為 zh-Hant、zh-Hans、en、ja 生成 2 至 3 個意思相同、適合向量檢索的搜尋短句"
        "（例如將香港口語轉成書面語、補充常見同義術語及結構詞如標題／簡介／資格／條款）。\n"
        "只准輸出一個純 JSON 物件，不要任何解釋、Markdown 標記或額外文字，格式如下：\n"
        '{"user_locale":"zh-Hant","queries":{"zh-Hant":["詞1","詞2"],"zh-Hans":["词1","词2"],"en":["term 1","term 2"],"ja":["語1","語2"]}}\n\n'
        f"用戶問題：{query}"
    )
    try:
        route, chunks = provider.stream_chat(
            [{"role": "user", "content": prompt}],
            force_local=force_local,
        )
        raw = "".join(str(c) for c in chunks)
        print(f"[Query Expansion | route={route} | force_local={force_local}] {raw}", flush=True)
        # 清理可能出現的 ```json ... ``` 或 DeepSeek 思考標籤 <think>...</think>
        cleaned = re.sub(r"<think>.*?</think>", "", str(raw), flags=re.DOTALL).strip()
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned).strip()
        data = json.loads(cleaned)

        user_locale = str(data.get("user_locale", fallback_locale)).strip()
        if user_locale not in SUPPORTED_LOCALES:
            user_locale = fallback_locale

        # 若問題本身有明顯日文假名，強制覆寫為 ja
        if user_locale != "ja" and len(re.findall(r"[\u3040-\u30ff]", query)) >= 3:
            user_locale = "ja"

        raw_queries = data.get("queries", {})
        parsed_queries: dict[str, list[str]] = {}
        for loc in SUPPORTED_LOCALES:
            items = raw_queries.get(loc, [])
            deduped = []
            if loc == user_locale:
                deduped.append(query)
            if isinstance(items, list):
                for q in items:
                    q_str = str(q).strip()
                    if q_str and q_str not in deduped:
                        deduped.append(q_str)
            parsed_queries[loc] = deduped[:3] if deduped else [query]

        return user_locale, parsed_queries
    except Exception as e:
        print(f"[Query Expansion Fallback] {e}", flush=True)
        return fallback_locale, fallback_queries


def chunk_text(text: str, chunk_size: int = 250, overlap: int = 40) -> list[str]:
    """優先按段落邊界切塊，保持語意完整。"""
    cleaned = re.sub(r"\n{3,}", "\n\n", text.strip())
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    paragraphs = [p.strip() for p in re.split(r"\n{2,}|\n", cleaned) if p.strip()]
    chunks = []
    current = ""

    for p in paragraphs:
        if len(current) + len(p) + 1 <= chunk_size:
            current = f"{current}\n{p}".strip() if current else p
        else:
            if current:
                chunks.append(current)
            tail = current[-overlap:] if overlap and current else ""
            if len(p) <= chunk_size:
                current = f"{tail}\n{p}".strip() if tail else p
            else:
                step = max(1, chunk_size - overlap)
                for i in range(0, len(p), step):
                    chunks.append(p[i : i + chunk_size].strip())
                current = ""

    if current:
        chunks.append(current)
    return chunks


def ingest_document(
    title: str,
    full_text: str,
    source_type: str = "public",
    source_url: str = "",
    uploaded_file=None,
    is_sensitive: bool = False,
) -> KnowledgeDocument:
    normalized_type, enforced_sensitive = _resolve_source_type_policy(
        source_type=source_type,
        is_sensitive=is_sensitive,
    )
    provider = HybridAIProvider()
    doc = KnowledgeDocument.objects.create(
        title=title,
        source_type=normalized_type,
        source_url=source_url,
        uploaded_file=uploaded_file,
        is_sensitive=enforced_sensitive,
    )
    pieces = chunk_text(full_text)
    for idx, piece in enumerate(pieces):
        locale = detect_locale(piece)
        vec = provider.embed_text(f"{title}\n{piece}")
        DocumentChunk.objects.create(
            document=doc,
            chunk_index=idx,
            locale=locale,
            content=piece,
            metadata={
                "title": title,
                "source_type": normalized_type,
                "is_sensitive": enforced_sensitive,
                "locale": locale,
            },
            embedding=vec,
        )
    return doc


def _search_single_locale(
    locale: str,
    queries: list[str],
    chunks: list[DocumentChunk],
    provider: HybridAIProvider,
    max_distance: float,
    per_locale_k: int,
) -> list[DocumentChunk]:
    """純計算＋API Embedding 呼叫，不觸碰 SQLite，適合放入 ThreadPoolExecutor 並行執行。"""
    if not queries or not chunks:
        return []
    query_vecs = [provider.embed_text(q) for q in queries]
    scored = []
    for c in chunks:
        best_dist = min(_cosine_distance(qv, c.embedding) for qv in query_vecs)
        if best_dist <= max_distance:
            c.distance = best_dist
            scored.append(c)
    scored.sort(key=lambda x: x.distance)
    return scored[:per_locale_k]


def retrieve_context(
    query: str,
    top_k: int = 5,
    max_distance: float = 0.60,
    use_query_expansion: bool = True,
    include_intro_chunk: bool = True,
):
    provider = HybridAIProvider()
    force_local = _should_force_local_for_query_expansion()

    # 1. 偵測用戶語言並擴寫跨語言檢索詞
    if use_query_expansion:
        user_locale, queries_by_locale = expand_and_translate_queries(
            query, provider=provider, force_local=force_local
        )
    else:
        user_locale = detect_locale(query)
        queries_by_locale = {loc: [query] for loc in SUPPORTED_LOCALES}

    print(
        f"\n=== User Locale: {user_locale} | Expanded Queries: {queries_by_locale} ===",
        flush=True,
    )

    # 2. 在主 thread 一次過按 locale 分組撈出所有有 embedding 的 chunks（避免 SQLite multi-thread lock）
    all_chunks = list(
        DocumentChunk.objects.select_related("document").exclude(embedding__isnull=True)
    )
    chunks_by_locale: dict[str, list[DocumentChunk]] = {}
    for c in all_chunks:
        chunks_by_locale.setdefault(c.locale or "zh-Hant", []).append(c)

    # 3. 針對實際存在的 locale 並行檢索
    matched_pool: list[DocumentChunk] = []
    active_locales = list(chunks_by_locale.keys())
    if active_locales:
        with ThreadPoolExecutor(max_workers=min(4, len(active_locales))) as executor:
            futures = [
                executor.submit(
                    _search_single_locale,
                    loc,
                    queries_by_locale.get(loc, [query]),
                    chunks_by_locale[loc],
                    provider,
                    max_distance,
                    top_k,
                )
                for loc in active_locales
            ]
            for fut in futures:
                matched_pool.extend(fut.result())

    # 4. 合併排序並取 top_k
    matched_pool.sort(key=lambda x: x.distance)
    matched = matched_pool[:top_k]

    # 5. 自動保送命中文件的 Chunk #0（標題／對象／簡介）
    if include_intro_chunk and matched:
        matched_doc_ids = {c.document_id for c in matched}
        matched_chunk_ids = {c.id for c in matched}
        intro_chunks = (
            DocumentChunk.objects.select_related("document")
            .filter(document_id__in=matched_doc_ids, chunk_index=0)
            .exclude(id__in=matched_chunk_ids)
        )
        for ic in intro_chunks:
            ic_queries = queries_by_locale.get(ic.locale or "zh-Hant", [query])
            ic_vecs = [provider.embed_text(q) for q in ic_queries]
            ic.distance = (
                min(_cosine_distance(qv, ic.embedding) for qv in ic_vecs)
                if ic.embedding and ic_vecs
                else 1.0
            )
            ic.is_intro_boost = True
            matched.insert(0, ic)

    has_sensitive = any(c.document.is_sensitive for c in matched)

    citations = []
    seen_docs = set()
    for c in matched:
        if c.document_id not in seen_docs:
            seen_docs.add(c.document_id)
            citations.append(
                {
                    "id": c.document_id,
                    "title": c.document.title,
                    "locale": c.locale,
                    "source_url": c.document.source_url,
                    "is_sensitive": c.document.is_sensitive,
                    "score": round(1 - float(c.distance), 3),
                }
            )

    print(
        f"=== Retrieved {len(matched)} chunks, {len(citations)} citations, "
        f"has_sensitive={has_sensitive}, user_locale={user_locale} ===",
        flush=True,
    )
    for i, c in enumerate(matched, start=1):
        sim_score = round(1 - float(c.distance), 3)
        tag = " [INTRO]" if getattr(c, "is_intro_boost", False) else ""
        preview = c.content.replace("\n", " ")[:120]
        print(
            f"  [{i}] {c.document.title} (Chunk #{c.chunk_index} [{c.locale}]{tag}) | "
            f"distance={c.distance:.3f} | score={sim_score} | sensitive={c.document.is_sensitive}",
            flush=True,
        )
        print(f"      內容: {preview}...", flush=True)
    print("========================================\n", flush=True)

    return matched, citations, has_sensitive, user_locale


def build_rag_messages(
    question: str,
    chunks: list[DocumentChunk],
    history: list[dict],
    user_locale: str = "zh-Hant",
) -> list[dict]:
    # 雙重保險：如果問句本身有明顯日文假名，強制鎖定 ja（避免 LLM 判斷 JSON 時判錯）
    if user_locale != "ja" and len(re.findall(r"[\u3040-\u30ff]", question)) >= 3:
        user_locale = "ja"

    print(f"[build_rag_messages] final user_locale={user_locale}", flush=True)

    # 按 user_locale 整段切換 System Prompt（徹底避免被中文 System Prompt 拉走）
    if user_locale == "ja":
        system_prompt = (
            "あなたは TimotiveGo の多言語エンタープライズ知識ベースアシスタントです。以下のルールを厳守してください：\n"
            "1. **回答言語**：参照資料が中国語や英語であっても、回答本文は必ず**自然で丁寧な日本語のみ**で記述してください。中国語や英語で回答本文を書かないでください。\n"
            "2. **原文引用**：参照資料が日本語以外の場合、要点の翻訳・説明のあとに「**原文引用：**」として、根拠となる元の文をそのまま一字一句変えずに添えてください。\n"
            "3. **ハルシネーション防止**：下の【参照資料】に書かれている内容のみで回答してください。情報が不足している場合は「現在のナレッジベースには該当する資料が見つかりませんでした。」とだけ答えてください。\n"
            "4. **形式**：箇条書きを使って分かりやすく整理し、資料のファイル名を明記してください。"
        )
        ctx_header, q_header, lang_header = "【参照資料】", "【ユーザーの質問】", "【重要指示】"
        strict_rule = "必ず日本語で回答してください。原文の引用のみ「原文引用：」の後に元の言語のまま記載してください。"
        empty_ctx = "（一致する参照資料はありません）"
        doc_label = lambda i, c: f"【参照資料 {i+1}｜{c.document.title}｜言語：{c.locale}】\n{c.content}"

    elif user_locale == "en":
        system_prompt = (
            "You are the TimotiveGo multi-lingual enterprise knowledge base assistant. Follow these rules strictly:\n"
            "1. **Response Language**: Reply strictly in natural, clear, professional **English**, even if the reference documents are in Chinese or Japanese.\n"
            "2. **Original Quotes**: When the source document is not in English, translate and explain the key points in English first, then include the exact verbatim source sentence under **Original quote:**.\n"
            "3. **No Hallucination**: Answer ONLY using the provided Reference Materials. If insufficient, state that the information is not found in the current knowledge base.\n"
            "4. **Format**: Use clear bullet points and cite the source document title."
        )
        ctx_header, q_header, lang_header = "[Reference Materials]", "[User Question]", "[CRITICAL]"
        strict_rule = "You MUST answer strictly in English (only keep verbatim source text inside Original quote)."
        empty_ctx = "(No matching reference materials)"
        doc_label = lambda i, c: f"[Reference {i+1} | {c.document.title} | Locale: {c.locale}]\n{c.content}"

    elif user_locale == "zh-Hans":
        system_prompt = (
            "你是 TimotiveGo 企业级跨语言知识库助理。请严格遵守以下规则：\n"
            "1. **回答语言**：一律使用自然、清晰、专业的**简体中文**作答。\n"
            "2. **跨语言翻译与附带原文**：若【参考资料】原文非简体中文，请先翻译为简体中文解答，再在末尾用「**原文引用：**」附上最关键的原句（保持原语言不变）。\n"
            "3. **严格防幻觉**：只能根据下方【参考资料】回答问题；若资料不足，请直接说明「暂时在现有知识库中找不到相关资料」。\n"
            "4. **格式与来源**：使用项目符号清晰整理重点，并注明来源文件名称。"
        )
        ctx_header, q_header, lang_header = "【参考资料】", "【用户问题】", "【回答语言强制要求】"
        strict_rule = "一律使用自然、清晰的简体中文作答。"
        empty_ctx = "（无匹配的参考资料）"
        doc_label = lambda i, c: f"【参考资料 {i+1}｜{c.document.title}｜语言：{c.locale}】\n{c.content}"

    else:
        system_prompt = (
            "你是 TimotiveGo 企業級跨語言知識庫助理。請嚴格遵守以下規則：\n"
            "1. **回答語言**：一律使用自然、清晰、專業的**香港繁體中文**作答。\n"
            "2. **跨語言翻譯與附帶原文**：若【參考資料】原文非繁體中文，請先翻譯成香港繁體中文回答，再在重點下或末尾用「**原文引用：**」附上最關鍵嘅原文句子（保持原語言一字不改）。\n"
            "3. **嚴格防幻覺**：只能根據下方【參考資料】回答問題；若資料不足，請直接說明「暫時在現有知識庫中找不到相關資料，請嘗試上傳相關文件或換個方式提問」。\n"
            "4. **格式與來源**：善用項目符號清晰列出重點，並註明資料來源文件名稱。"
        )
        ctx_header, q_header, lang_header = "【參考資料】", "【使用者問題】", "【回答語言強制要求】"
        strict_rule = "一律使用自然、清晰的香港繁體中文作答。"
        empty_ctx = "（無匹配的參考資料）"
        doc_label = lambda i, c: f"【參考資料 {i+1}｜{c.document.title}｜語言：{c.locale}】\n{c.content}"

    context_block = "\n\n".join(doc_label(i, c) for i, c in enumerate(chunks)) if chunks else empty_ctx

    messages = [{"role": "system", "content": system_prompt}]
    messages.extend(history[-4:])
    messages.append(
        {
            "role": "user",
            "content": (
                f"{ctx_header}\n{context_block}\n\n"
                f"{q_header}\n{question}\n\n"
                f"{lang_header}\n{strict_rule}"
            ),
        }
    )
    return messages


def delete_document_and_vectors(doc_id: int, purge_citations: bool = False) -> dict:
    """徹底刪除指定文件、所有對應的向量分塊 (Chunks)、硬碟實體檔案，並可選擇性清理歷史對話紀錄中的引用。"""
    with transaction.atomic():
        doc = KnowledgeDocument.objects.select_for_update().get(pk=doc_id)
        title = doc.title
        chunk_count = doc.chunks.count()

        file_field = doc.uploaded_file
        file_name = file_field.name if file_field else None

        DocumentChunk.objects.filter(document=doc).delete()
        doc.delete()

        cleaned_messages = 0
        if purge_citations:
            for msg in ChatMessage.objects.exclude(citations=[]):
                if not msg.citations:
                    continue
                new_citations = [
                    c for c in msg.citations if c.get("id") != doc_id and c.get("title") != title
                ]
                if len(new_citations) != len(msg.citations):
                    msg.citations = new_citations
                    msg.save(update_fields=["citations"])
                    cleaned_messages += 1

    file_deleted = False
    if file_field and file_name:
        storage = file_field.storage
        if storage.exists(file_name):
            storage.delete(file_name)
            file_deleted = True

    return {
        "deleted_document_id": doc_id,
        "deleted_title": title,
        "deleted_chunks": chunk_count,
        "deleted_file": file_deleted,
        "cleaned_citation_messages": cleaned_messages,
    }


def clear_all_documents(purge_citations: bool = False) -> dict:
    """清空整個知識庫所有文件、向量分塊及實體檔案（方便 Demo 重置）。"""
    doc_ids = list(KnowledgeDocument.objects.values_list("id", flat=True))
    total_chunks = 0
    for doc_id in doc_ids:
        result = delete_document_and_vectors(doc_id, purge_citations=purge_citations)
        total_chunks += result["deleted_chunks"]

    return {
        "deleted_documents": len(doc_ids),
        "deleted_chunks": total_chunks,
    }
