"""会话与消息的 CRUD 操作"""
import json
import re
from typing import List, Optional, Tuple

from sqlalchemy.orm import Session

from .models import Conversation, Document, Message


# ---- 会话 ----
def create_conversation(
    db: Session,
    title: str = "新对话",
    provider: str = "kimi",
    system_prompt: str = "",
    is_temporary: bool = False,
) -> Conversation:
    conv = Conversation(
        title=title,
        provider=provider,
        system_prompt=system_prompt,
        is_temporary=1 if is_temporary else 0,
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


def list_conversations(db: Session) -> list[Conversation]:
    return (
        db.query(Conversation)
        .order_by(Conversation.updated_at.desc())
        .all()
    )


def get_conversation(db: Session, conv_id: str) -> Optional[Conversation]:
    return db.query(Conversation).filter(Conversation.id == conv_id).first()


def update_conversation(
    db: Session, conv: Conversation, **fields
) -> Conversation:
    for key, value in fields.items():
        if hasattr(conv, key):
            setattr(conv, key, value)
    db.commit()
    db.refresh(conv)
    return conv


def delete_conversation(db: Session, conv: Conversation) -> None:
    db.delete(conv)
    db.commit()


# ---- 消息 ----
def add_message(
    db: Session,
    conversation_id: str,
    role: str,
    content: str,
    sources: Optional[List[dict]] = None,
) -> Message:
    sources_json = json.dumps(sources, ensure_ascii=False) if sources else ""
    msg = Message(
        conversation_id=conversation_id,
        role=role,
        content=content,
        sources=sources_json,
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return msg


def list_messages(db: Session, conversation_id: str) -> list[Message]:
    return (
        db.query(Message)
        .filter(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.asc())
        .all()
    )


def get_message(db: Session, conversation_id: str, message_id: str) -> Optional[Message]:
    return (
        db.query(Message)
        .filter(Message.conversation_id == conversation_id, Message.id == message_id)
        .first()
    )


def delete_message(db: Session, msg: Message) -> None:
    db.delete(msg)
    db.commit()


def truncate_messages_from(db: Session, conversation_id: str, message_id: str) -> int:
    """删除指定消息及其之后的所有消息，返回删除条数。"""
    msgs = list_messages(db, conversation_id)
    idx = next((i for i, m in enumerate(msgs) if m.id == message_id), None)
    if idx is None:
        return 0
    removed = msgs[idx:]
    for m in removed:
        db.delete(m)
    db.commit()
    return len(removed)


def delete_last_assistant_message(db: Session, conversation_id: str) -> int:
    """删除末尾的助手回复（可能连续多条），返回删除条数。"""
    msgs = list_messages(db, conversation_id)
    removed = 0
    for m in reversed(msgs):
        if m.role != "assistant":
            break
        db.delete(m)
        removed += 1
    if removed:
        db.commit()
    return removed


def search_messages(db: Session, keyword: str) -> list[Message]:
    """跨会话搜索消息（简单 LIKE 匹配）。"""
    return (
        db.query(Message)
        .filter(Message.content.like(f"%{keyword}%"))
        .order_by(Message.created_at.desc())
        .limit(50)
        .all()
    )


# ---- 知识库文档（RAG） ----
def add_document(
    db: Session, filename: str, content: str, conversation_id: Optional[str] = None
) -> Document:
    doc = Document(filename=filename, content=content, conversation_id=conversation_id)
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


def list_documents(db: Session) -> list[Document]:
    return db.query(Document).order_by(Document.created_at.desc()).all()


def get_document(db: Session, doc_id: str) -> Optional[Document]:
    return db.query(Document).filter(Document.id == doc_id).first()


def delete_document(db: Session, doc: Document) -> None:
    db.delete(doc)
    db.commit()


def _tokens(text: str) -> set[str]:
    """中英文混合分词：英文按单词，中文按 2-gram（单字时保留单字）。"""
    tokens: set[str] = set(re.findall(r"[a-zA-Z0-9]+", text.lower()))
    for seg in re.findall(r"[\u4e00-\u9fa5]+", text):
        if len(seg) == 1:
            tokens.add(seg)
        else:
            for i in range(len(seg) - 1):
                tokens.add(seg[i : i + 2])
    return tokens


def search_documents(
    db: Session,
    query: str,
    top_k: int = 3,
    snippet_len: int = 500,
    conversation_id: Optional[str] = None,
) -> List[Tuple[Document, float, str]]:
    """基于词项重叠的轻量检索，返回 (文档, 分数, 片段)，按分数倒序。

    传入 conversation_id 时只检索「全局文档」与该会话专属文档，
    避免其它会话的知识库内容串入当前对话。
    """
    q_tokens = _tokens(query)
    if not q_tokens:
        return []
    doc_query = db.query(Document)
    if conversation_id is not None:
        doc_query = doc_query.filter(
            (Document.conversation_id.is_(None)) | (Document.conversation_id == conversation_id)
        )
    docs = doc_query.all()
    scored: List[Tuple[Document, float, str]] = []
    for doc in docs:
        d_tokens = _tokens(doc.content)
        overlap = len(q_tokens & d_tokens)
        if overlap == 0:
            continue
        score = overlap / max(len(q_tokens), 1)
        # 以首个命中位置为中心截取片段
        text_lower = doc.content.lower()
        pos = -1
        for t in q_tokens:
            idx = text_lower.find(t)
            if idx != -1:
                pos = idx
                break
        snippet = doc.content
        if pos != -1:
            start = max(0, pos - 120)
            snippet = doc.content[start : start + snippet_len]
            if start > 0:
                snippet = "…" + snippet
            if start + snippet_len < len(doc.content):
                snippet += "…"
        scored.append((doc, score, snippet))
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored[:top_k]
