"""FastAPI 安全网关主入口

职责：
1. 持有 API Key，前端绝不接触密钥
2. 统一转发到 Kimi / Codex（OpenAI 兼容）
3. 以 Vercel AI SDK 数据流协议返回，供前端 useChat 直接消费
4. 限流、日志、错误处理
5. 会话管理（LibreChat 风格：多会话、系统提示词、临时对话）
"""
import json
import logging
import time
from collections import defaultdict, deque
from typing import Deque, Dict, Optional

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from sqlalchemy.orm import Session

from . import __version__
from .config import settings
from .crud import (
    add_document,
    add_message,
    create_conversation,
    delete_conversation,
    delete_document,
    delete_last_assistant_message,
    delete_message,
    get_conversation,
    get_document,
    get_message,
    list_conversations,
    list_documents,
    list_messages,
    search_documents,
    search_messages,
    truncate_messages_from,
    update_conversation,
)
from .db import get_db, init_db
from .middleware.logging import AccessLogMiddleware
from .middleware.request_id import RequestIdMiddleware, request_id_ctx
from .providers import get_provider, list_providers, provider_details
from .providers.base import ProviderError
from .schemas import (
    ChatRequest,
    ConversationCreate,
    ConversationDetail,
    ConversationOut,
    ConversationUpdate,
    DocumentOut,
    HealthResponse,
    KnowledgeSearchResult,
    MessageOut,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("ai_assistant")

app = FastAPI(title="AI Assistant Gateway", version=__version__)

app.add_middleware(AccessLogMiddleware)
app.add_middleware(RequestIdMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup() -> None:
    init_db()
    logger.info("database initialized")


# 简易内存限流器（按客户端 IP）
_rate_buckets: Dict[str, Deque[float]] = defaultdict(deque)


def _is_rate_limited(client_ip: str) -> bool:
    now = time.time()
    bucket = _rate_buckets[client_ip]
    while bucket and now - bucket[0] > 60:
        bucket.popleft()
    if len(bucket) >= settings.rate_limit_per_minute:
        return True
    bucket.append(now)
    return False


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


# ============ 健康检查 ============
@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(status="ok", version=__version__)


@app.get("/health/detail")
async def health_detail() -> dict:
    return {"status": "ok", "version": __version__, "providers": provider_details()}


# ============ 供应商 ============
@app.get("/api/providers")
async def providers() -> dict:
    return {"providers": list_providers()}


@app.get("/api/providers/detail")
async def providers_detail() -> dict:
    return {"providers": provider_details()}


# ============ 会话管理（LibreChat 风格） ============
@app.get("/api/conversations", response_model=list[ConversationOut])
def api_list_conversations(db: Session = Depends(get_db)):
    """列出所有会话（按更新时间倒序）。"""
    return list_conversations(db)


@app.post("/api/conversations", response_model=ConversationOut, status_code=201)
def api_create_conversation(body: ConversationCreate, db: Session = Depends(get_db)):
    """创建新会话。"""
    conv = create_conversation(
        db,
        title=body.title,
        provider=body.provider,
        system_prompt=body.system_prompt,
        is_temporary=body.is_temporary,
    )
    return conv


@app.get("/api/conversations/{conv_id}", response_model=ConversationDetail)
def api_get_conversation(conv_id: str, db: Session = Depends(get_db)):
    """获取会话详情（含消息历史）。"""
    conv = get_conversation(db, conv_id)
    if not conv:
        raise HTTPException(status_code=404, detail="会话不存在")
    return conv


@app.patch("/api/conversations/{conv_id}", response_model=ConversationOut)
def api_update_conversation(
    conv_id: str, body: ConversationUpdate, db: Session = Depends(get_db)
):
    """更新会话（标题、供应商、系统提示词）。"""
    conv = get_conversation(db, conv_id)
    if not conv:
        raise HTTPException(status_code=404, detail="会话不存在")
    fields = body.model_dump(exclude_unset=True)
    return update_conversation(db, conv, **fields)


@app.delete("/api/conversations/{conv_id}", status_code=204)
def api_delete_conversation(conv_id: str, db: Session = Depends(get_db)):
    """删除会话及其所有消息。"""
    conv = get_conversation(db, conv_id)
    if not conv:
        raise HTTPException(status_code=404, detail="会话不存在")
    delete_conversation(db, conv)
    return None


@app.get("/api/conversations/{conv_id}/messages", response_model=list[MessageOut])
def api_list_messages(conv_id: str, db: Session = Depends(get_db)):
    """获取会话的消息列表。"""
    conv = get_conversation(db, conv_id)
    if not conv:
        raise HTTPException(status_code=404, detail="会话不存在")
    return list_messages(db, conv_id)


@app.get("/api/conversations/{conv_id}/export")
def api_export_conversation(conv_id: str, format: str = "markdown", db: Session = Depends(get_db)):
    """导出会话为 Markdown 或 JSON。"""
    conv = get_conversation(db, conv_id)
    if not conv:
        raise HTTPException(status_code=404, detail="会话不存在")
    msgs = list_messages(db, conv_id)

    if format == "json":
        payload = {
            "id": conv.id,
            "title": conv.title,
            "provider": conv.provider,
            "system_prompt": conv.system_prompt,
            "created_at": conv.created_at.isoformat() if conv.created_at else None,
            "messages": [
                {"role": m.role, "content": m.content, "created_at": m.created_at.isoformat() if m.created_at else None}
                for m in msgs
            ],
        }
        return JSONResponse(
            payload,
            headers={"Content-Disposition": f'attachment; filename="conversation-{conv.id}.json"'},
        )

    if format != "markdown":
        raise HTTPException(status_code=400, detail="format 仅支持 markdown / json")

    lines = [f"# {conv.title}", ""]
    if conv.system_prompt:
        lines += ["> **系统提示词**", ">", f"> {conv.system_prompt}", ""]
    lines += [f"- 供应商: {conv.provider}", f"- 创建时间: {conv.created_at}", ""]
    for m in msgs:
        role = {"user": "🧑 用户", "assistant": "🤖 助手", "system": "⚙ 系统"}.get(m.role, m.role)
        lines += [f"## {role}", "", m.content, ""]
    return PlainTextResponse(
        "\n".join(lines),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="conversation-{conv.id}.md"'},
    )


@app.delete("/api/conversations/{conv_id}/messages/{msg_id}", status_code=204)
def api_delete_message(
    conv_id: str, msg_id: str, truncate: bool = False, db: Session = Depends(get_db)
):
    """删除消息。truncate=true 时同时删除其后的所有消息（用于编辑重发）。"""
    conv = get_conversation(db, conv_id)
    if not conv:
        raise HTTPException(status_code=404, detail="会话不存在")
    msg = get_message(db, conv_id, msg_id)
    if not msg:
        raise HTTPException(status_code=404, detail="消息不存在")
    if truncate:
        truncate_messages_from(db, conv_id, msg_id)
    else:
        delete_message(db, msg)
    return None


@app.post("/api/conversations/{conv_id}/regenerate")
def api_regenerate(conv_id: str, db: Session = Depends(get_db)):
    """移除末尾的助手回复，供前端重新生成。"""
    conv = get_conversation(db, conv_id)
    if not conv:
        raise HTTPException(status_code=404, detail="会话不存在")
    removed = delete_last_assistant_message(db, conv_id)
    return {"deleted": removed}


@app.get("/api/search")
def api_search(keyword: str, db: Session = Depends(get_db)):
    """跨会话搜索消息。"""
    if not keyword.strip():
        return {"results": []}
    results = search_messages(db, keyword.strip())
    return {"results": results}


# ============ 文件上传（RAG 基础：文本提取） ============
ALLOWED_EXTENSIONS = {".txt", ".md", ".markdown", ".json", ".csv", ".log", ".py", ".js", ".ts", ".html", ".css"}
MAX_UPLOAD_SIZE = 5 * 1024 * 1024  # 5MB


@app.post("/api/upload")
async def api_upload(
    file: UploadFile = File(...),
    persist: bool = True,
    conversation_id: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """上传文本文件：返回提取的文本，默认同时持久化到知识库供 RAG 检索。

    conversation_id 非空时，文档归属该会话（仅在该会话内参与检索）。
    """
    filename = file.filename or ""
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"不支持的文件类型: {ext}")

    content = await file.read()
    if len(content) > MAX_UPLOAD_SIZE:
        raise HTTPException(status_code=413, detail="文件大小超过 5MB 上限")

    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        try:
            text = content.decode("gbk")
        except UnicodeDecodeError:
            raise HTTPException(status_code=400, detail="文件编码无法识别，请上传 UTF-8 文本文件")

    # 持久化到知识库（默认开启），供后续聊天检索
    doc_id = None
    if persist:
        doc = add_document(db, filename=filename, content=text, conversation_id=conversation_id)
        doc_id = doc.id

    return {
        "filename": filename,
        "size": len(content),
        "content": text,
        "truncated": len(text) > settings.max_message_length,
        "document_id": doc_id,
        "persisted": persist,
    }


# ============ 知识库管理 ============
@app.get("/api/documents", response_model=list[DocumentOut])
def api_list_documents(db: Session = Depends(get_db)):
    """列出知识库中的所有文档。"""
    return list_documents(db)


@app.delete("/api/documents/{doc_id}", status_code=204)
def api_delete_document(doc_id: str, db: Session = Depends(get_db)):
    """从知识库删除文档。"""
    doc = get_document(db, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在")
    delete_document(db, doc)
    return None


@app.get("/api/knowledge/search", response_model=list[KnowledgeSearchResult])
def api_knowledge_search(
    keyword: str,
    top_k: int = 3,
    conversation_id: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """检索知识库，返回匹配片段（供调试与前端预览）。

    conversation_id 非空时只检索全局文档与该会话专属文档。
    """
    if not keyword.strip():
        return []
    hits = search_documents(db, keyword.strip(), top_k=top_k, conversation_id=conversation_id)
    return [
        KnowledgeSearchResult(id=doc.id, filename=doc.filename, score=round(score, 3), snippet=snippet)
        for doc, score, snippet in hits
    ]


# ============ 聊天（流式） ============
@app.post("/api/chat")
async def chat(request: Request, db: Session = Depends(get_db)):
    client_ip = _client_ip(request)
    if _is_rate_limited(client_ip):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="请求过于频繁，请稍后再试")

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="请求体必须是 JSON")

    try:
        chat_req = ChatRequest(**body)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"参数错误: {e}")

    provider_name = chat_req.provider
    try:
        provider = get_provider(provider_name)
    except ProviderError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # 输入校验
    if len(chat_req.messages) > settings.max_messages:
        raise HTTPException(status_code=413, detail=f"消息数量超过上限 {settings.max_messages}")
    for i, m in enumerate(chat_req.messages):
        if len(m.content) > settings.max_message_length:
            raise HTTPException(status_code=413, detail=f"第 {i + 1} 条消息长度超过上限 {settings.max_message_length}")
        if m.role not in {"system", "user", "assistant"}:
            raise HTTPException(status_code=422, detail=f"非法角色: {m.role}")

    messages = [m.model_dump() for m in chat_req.messages]
    logger.info(
        "chat request req_id=%s ip=%s provider=%s msgs=%d conv=%s",
        request_id_ctx.get(), client_ip, provider_name, len(messages),
        chat_req.conversation_id or "-",
    )

    # 解析会话：未指定 conversation_id 且非临时对话时，自动创建会话
    conv = None
    auto_created = False
    if chat_req.conversation_id:
        conv = get_conversation(db, chat_req.conversation_id)
        if not conv:
            raise HTTPException(status_code=404, detail="会话不存在")
    elif not chat_req.is_temporary:
        first_user = next((m for m in chat_req.messages if m.role == "user"), None)
        title = first_user.content[:30] if first_user else "新对话"
        conv = create_conversation(
            db,
            title=title,
            provider=provider_name,
            system_prompt=chat_req.system_prompt,
            is_temporary=False,
        )
        auto_created = True

    # 持久化用户消息（重新生成时不重复写入）
    if conv and not conv.is_temporary and not chat_req.is_regenerate:
        last_user = next((m for m in reversed(chat_req.messages) if m.role == "user"), None)
        if last_user:
            add_message(db, conv.id, "user", last_user.content)

    # RAG：用最后一条用户消息检索知识库，命中则将参考片段作为临时 system 消息注入（不持久化）
    # 仅检索全局文档与当前会话专属文档，避免跨会话知识串入。
    provider_messages = messages
    sources_meta: list[dict] = []
    query_msg = next((m for m in reversed(chat_req.messages) if m.role == "user"), None)
    if query_msg:
        hits = search_documents(
            db, query_msg.content, top_k=3, conversation_id=conv.id if conv else None
        )
        if hits:
            parts = [f"[文档: {doc.filename}]\n{snippet}" for doc, _score, snippet in hits]
            context = (
                "以下是知识库中检索到的参考片段，请基于这些内容回答用户问题；若片段与问题无关则忽略：\n\n"
                + "\n\n---\n\n".join(parts)
            )
            provider_messages = [{"role": "system", "content": context}] + messages
            sources_meta = [
                {"id": doc.id, "filename": doc.filename, "score": round(score, 3)}
                for doc, score, _snippet in hits
            ]
            logger.info("rag injected req_id=%s docs=%d", request_id_ctx.get(), len(hits))

    async def generate():
        full_response = []
        try:
            async for delta in provider.chat_stream(
                provider_messages,
                model=chat_req.model,
                temperature=chat_req.temperature,
                max_tokens=chat_req.max_tokens,
            ):
                full_response.append(delta)
                yield f'0:{json.dumps(delta, ensure_ascii=False)}\n'
        except ProviderError as e:
            logger.error("provider error: %s", e)
            yield f'2:{json.dumps(str(e), ensure_ascii=False)}\n'
            return
        except Exception as e:  # noqa: BLE001
            logger.exception("unexpected error")
            yield f'2:{json.dumps(f"内部错误: {e}", ensure_ascii=False)}\n'
            return

        # 持久化助手回复（附带本轮 RAG 引用来源）
        if conv and not conv.is_temporary:
            reply = "".join(full_response)
            if reply.strip():
                add_message(db, conv.id, "assistant", reply, sources=sources_meta or None)

    # 通过响应头回传会话 ID，前端据此激活新建会话
    resp_headers: dict = {}
    if conv:
        resp_headers["X-Conversation-Id"] = conv.id
        if auto_created:
            resp_headers["X-Conversation-Created"] = "1"
    # 通过响应头回传本轮 RAG 引用来源（ensure_ascii 保证响应头为 ASCII 安全）
    if sources_meta:
        resp_headers["X-RAG-Sources"] = json.dumps(sources_meta, ensure_ascii=True)
    return StreamingResponse(generate(), media_type="text/plain; charset=utf-8", headers=resp_headers)
