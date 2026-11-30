"""API 集成测试：健康检查、会话 CRUD、导出、搜索、聊天校验、限流、上传。"""
import io


# ============ 健康检查 ============
def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"
    assert "version" in data


def test_health_detail(client):
    r = client.get("/health/detail")
    assert r.status_code == 200
    assert "providers" in r.json()


def test_providers(client):
    r = client.get("/api/providers")
    assert r.status_code == 200
    assert isinstance(r.json()["providers"], list)


def test_providers_detail_includes_models(client):
    r = client.get("/api/providers/detail")
    assert r.status_code == 200
    providers = r.json()["providers"]
    assert len(providers) >= 2
    for p in providers:
        assert "models" in p
        assert isinstance(p["models"], list)
        assert len(p["models"]) > 0
        assert p["default_model"] in p["models"]


# ============ 会话 CRUD ============
def test_create_conversation(client):
    r = client.post("/api/conversations", json={"title": "测试会话", "provider": "kimi"})
    assert r.status_code == 201
    data = r.json()
    assert data["title"] == "测试会话"
    assert data["provider"] == "kimi"
    assert data["is_temporary"] is False
    assert len(data["id"]) == 32


def test_list_conversations(client):
    client.post("/api/conversations", json={"title": "列表项"})
    r = client.get("/api/conversations")
    assert r.status_code == 200
    assert isinstance(r.json(), list)
    assert len(r.json()) >= 1


def test_get_conversation_detail(client):
    cid = client.post("/api/conversations", json={"title": "详情"}).json()["id"]
    r = client.get(f"/api/conversations/{cid}")
    assert r.status_code == 200
    data = r.json()
    assert data["id"] == cid
    assert "messages" in data


def test_get_conversation_not_found(client):
    r = client.get("/api/conversations/nonexistent")
    assert r.status_code == 404


def test_update_conversation(client):
    cid = client.post("/api/conversations", json={"title": "旧标题"}).json()["id"]
    r = client.patch(f"/api/conversations/{cid}", json={"title": "新标题"})
    assert r.status_code == 200
    assert r.json()["title"] == "新标题"


def test_update_conversation_not_found(client):
    r = client.patch("/api/conversations/nonexistent", json={"title": "x"})
    assert r.status_code == 404


def test_delete_conversation(client):
    cid = client.post("/api/conversations", json={"title": "待删除"}).json()["id"]
    r = client.delete(f"/api/conversations/{cid}")
    assert r.status_code == 204
    assert client.get(f"/api/conversations/{cid}").status_code == 404


def test_delete_conversation_not_found(client):
    r = client.delete("/api/conversations/nonexistent")
    assert r.status_code == 404


def test_temporary_conversation(client):
    r = client.post("/api/conversations", json={"title": "临时", "is_temporary": True})
    assert r.json()["is_temporary"] is True


def test_system_prompt_persisted(client):
    r = client.post("/api/conversations", json={"title": "带提示词", "system_prompt": "你是助手"})
    assert r.json()["system_prompt"] == "你是助手"


# ============ 导出 ============
def test_export_markdown(client):
    cid = client.post("/api/conversations", json={"title": "导出MD", "system_prompt": "提示"}).json()["id"]
    r = client.get(f"/api/conversations/{cid}/export?format=markdown")
    assert r.status_code == 200
    assert "attachment" in r.headers["content-disposition"]
    assert "# 导出MD" in r.text


def test_export_json(client):
    cid = client.post("/api/conversations", json={"title": "导出JSON"}).json()["id"]
    r = client.get(f"/api/conversations/{cid}/export?format=json")
    assert r.status_code == 200
    data = r.json()
    assert data["title"] == "导出JSON"
    assert "messages" in data


def test_export_invalid_format(client):
    cid = client.post("/api/conversations", json={"title": "x"}).json()["id"]
    r = client.get(f"/api/conversations/{cid}/export?format=pdf")
    assert r.status_code == 400


def test_export_not_found(client):
    r = client.get("/api/conversations/nonexistent/export")
    assert r.status_code == 404


# ============ 搜索 ============
def test_search_empty_keyword(client):
    r = client.get("/api/search?keyword=   ")
    assert r.status_code == 200
    assert r.json()["results"] == []


def test_search_no_match(client):
    r = client.get("/api/search?keyword=绝不存在的关键词xyz")
    assert r.status_code == 200
    assert r.json()["results"] == []


# ============ 聊天校验 ============
def test_chat_invalid_json(client):
    r = client.post("/api/chat", content="not json", headers={"Content-Type": "application/json"})
    assert r.status_code == 400


def test_chat_invalid_role(client):
    r = client.post("/api/chat", json={"messages": [{"role": "hacker", "content": "hi"}], "provider": "kimi"})
    assert r.status_code == 422


def test_chat_message_too_long(client):
    r = client.post("/api/chat", json={"messages": [{"role": "user", "content": "x" * 9000}], "provider": "kimi"})
    assert r.status_code == 413


def test_chat_too_many_messages(client):
    msgs = [{"role": "user", "content": "hi"} for _ in range(60)]
    r = client.post("/api/chat", json={"messages": msgs, "provider": "kimi"})
    assert r.status_code == 413


def test_chat_unknown_provider(client):
    r = client.post("/api/chat", json={"messages": [{"role": "user", "content": "hi"}], "provider": "unknown"})
    assert r.status_code == 400


def test_chat_auto_creates_conversation(client):
    """未指定会话时自动创建，并通过响应头回传 ID。"""
    unique = "自动建会话测试消息 unique_xyz_123"
    before = client.get("/api/conversations").json()
    r = client.post(
        "/api/chat",
        json={"messages": [{"role": "user", "content": unique}], "provider": "kimi"},
    )
    assert r.status_code == 200
    conv_id = r.headers.get("x-conversation-id")
    assert conv_id is not None
    assert r.headers.get("x-conversation-created") == "1"

    after = client.get("/api/conversations").json()
    assert len(after) == len(before) + 1
    new_conv = next(c for c in after if c["id"] == conv_id)
    assert new_conv["title"] == unique[:30]

    msgs = client.get(f"/api/conversations/{conv_id}/messages").json()
    assert any(m["content"] == unique and m["role"] == "user" for m in msgs)


def test_chat_temporary_does_not_create(client):
    """临时对话不自动创建持久会话。"""
    before = client.get("/api/conversations").json()
    r = client.post(
        "/api/chat",
        json={
            "messages": [{"role": "user", "content": "临时消息"}],
            "provider": "kimi",
            "is_temporary": True,
        },
    )
    assert r.status_code == 200
    assert "x-conversation-id" not in r.headers
    after = client.get("/api/conversations").json()
    assert len(after) == len(before)


# ============ 消息操作 ============
def _seed_messages(conv_id: str):
    """向会话写入两条消息，返回 (user_id, assistant_id)。"""
    from app.crud import add_message
    from app.db import SessionLocal

    db = SessionLocal()
    try:
        u = add_message(db, conv_id, "user", "问题")
        a = add_message(db, conv_id, "assistant", "回答")
        return u.id, a.id
    finally:
        db.close()


def test_delete_single_message(client):
    cid = client.post("/api/conversations", json={"title": "删消息"}).json()["id"]
    uid, aid = _seed_messages(cid)
    r = client.delete(f"/api/conversations/{cid}/messages/{uid}")
    assert r.status_code == 204
    remaining = client.get(f"/api/conversations/{cid}/messages").json()
    assert [m["id"] for m in remaining] == [aid]


def test_delete_message_truncate(client):
    cid = client.post("/api/conversations", json={"title": "截断"}).json()["id"]
    uid, _ = _seed_messages(cid)
    r = client.delete(f"/api/conversations/{cid}/messages/{uid}?truncate=true")
    assert r.status_code == 204
    assert client.get(f"/api/conversations/{cid}/messages").json() == []


def test_delete_message_not_found(client):
    cid = client.post("/api/conversations", json={"title": "无消息"}).json()["id"]
    r = client.delete(f"/api/conversations/{cid}/messages/nope")
    assert r.status_code == 404


def test_delete_message_conversation_not_found(client):
    r = client.delete("/api/conversations/nope/messages/nope")
    assert r.status_code == 404


def test_regenerate_removes_trailing_assistant(client):
    cid = client.post("/api/conversations", json={"title": "重生成"}).json()["id"]
    uid, _ = _seed_messages(cid)
    r = client.post(f"/api/conversations/{cid}/regenerate")
    assert r.status_code == 200
    assert r.json()["deleted"] == 1
    remaining = client.get(f"/api/conversations/{cid}/messages").json()
    assert [m["id"] for m in remaining] == [uid]


def test_regenerate_no_assistant(client):
    cid = client.post("/api/conversations", json={"title": "空会话"}).json()["id"]
    r = client.post(f"/api/conversations/{cid}/regenerate")
    assert r.status_code == 200
    assert r.json()["deleted"] == 0


# ============ 上传 ============
def test_upload_text(client):
    files = {"file": ("note.txt", io.BytesIO("你好世界".encode("utf-8")), "text/plain")}
    r = client.post("/api/upload", files=files)
    assert r.status_code == 200
    data = r.json()
    assert data["filename"] == "note.txt"
    assert "你好世界" in data["content"]


def test_upload_unsupported_type(client):
    files = {"file": ("a.exe", io.BytesIO(b"binary"), "application/octet-stream")}
    r = client.post("/api/upload", files=files)
    assert r.status_code == 400


def test_upload_too_large(client):
    big = b"x" * (6 * 1024 * 1024)
    files = {"file": ("big.txt", io.BytesIO(big), "text/plain")}
    r = client.post("/api/upload", files=files)
    assert r.status_code == 413


# ============ 知识库（RAG） ============
def test_upload_persists_document(client):
    before = len(client.get("/api/documents").json())
    files = {"file": ("rag_note.txt", io.BytesIO("闭包是函数作用域的延伸".encode("utf-8")), "text/plain")}
    r = client.post("/api/upload", files=files)
    assert r.status_code == 200
    data = r.json()
    assert data["persisted"] is True
    assert data["document_id"] is not None
    after = client.get("/api/documents").json()
    assert len(after) == before + 1
    assert any(d["filename"] == "rag_note.txt" for d in after)


def test_upload_no_persist(client):
    before = len(client.get("/api/documents").json())
    files = {"file": ("temp.txt", io.BytesIO("临时内容".encode()), "text/plain")}
    r = client.post("/api/upload?persist=false", files=files)
    assert r.status_code == 200
    assert r.json()["document_id"] is None
    assert len(client.get("/api/documents").json()) == before


def test_delete_document(client):
    files = {"file": ("del.txt", io.BytesIO("待删除文档".encode()), "text/plain")}
    doc_id = client.post("/api/upload", files=files).json()["document_id"]
    assert client.delete(f"/api/documents/{doc_id}").status_code == 204
    ids = [d["id"] for d in client.get("/api/documents").json()]
    assert doc_id not in ids


def test_delete_document_not_found(client):
    assert client.delete("/api/documents/nope").status_code == 404


def test_knowledge_search_hit(client):
    files = {"file": ("search_target.txt", io.BytesIO("Python 装饰器是一种语法糖".encode()), "text/plain")}
    client.post("/api/upload", files=files)
    r = client.get("/api/knowledge/search?keyword=装饰器")
    assert r.status_code == 200
    results = r.json()
    assert len(results) >= 1
    assert any("装饰器" in res["snippet"] for res in results)


def test_knowledge_search_empty(client):
    assert client.get("/api/knowledge/search?keyword=   ").json() == []


# ============ v1.5.0：RAG 引用来源 + 会话级检索 ============
def test_upload_scoped_document(client):
    """上传时带 conversation_id，文档归属该会话。"""
    cid = client.post("/api/conversations", json={"title": "范围会话"}).json()["id"]
    files = {"file": ("scoped.txt", io.BytesIO("会话专属内容".encode("utf-8")), "text/plain")}
    r = client.post(f"/api/upload?conversation_id={cid}", files=files)
    assert r.status_code == 200
    doc_id = r.json()["document_id"]
    assert doc_id is not None
    doc = next(d for d in client.get("/api/documents").json() if d["id"] == doc_id)
    assert doc["conversation_id"] == cid


def test_knowledge_search_scoped(client):
    """会话级检索：只命中全局文档与目标会话文档。"""
    a = client.post("/api/conversations", json={"title": "A"}).json()["id"]
    b = client.post("/api/conversations", json={"title": "B"}).json()["id"]
    files = {"file": ("scope_token.txt", io.BytesIO("作用域检索 SCOPETOKEN42".encode("utf-8")), "text/plain")}
    client.post(f"/api/upload?conversation_id={a}", files=files)

    hit_a = client.get(f"/api/knowledge/search?keyword=SCOPETOKEN42&conversation_id={a}").json()
    assert any("SCOPETOKEN42" in res["snippet"] for res in hit_a)

    hit_b = client.get(f"/api/knowledge/search?keyword=SCOPETOKEN42&conversation_id={b}").json()
    assert hit_b == []

    # 不带 conversation_id 时为全库检索（保持向后兼容）
    assert len(client.get("/api/knowledge/search?keyword=SCOPETOKEN42").json()) >= 1


def test_message_sources_roundtrip(client):
    """助手消息的 sources 以 JSON 持久化，并在消息列表中原样解析返回。"""
    from app.crud import add_message
    from app.db import SessionLocal

    cid = client.post("/api/conversations", json={"title": "来源往返"}).json()["id"]
    db = SessionLocal()
    try:
        add_message(
            db,
            cid,
            "assistant",
            "回答内容",
            sources=[{"id": "d1", "filename": "a.txt", "score": 0.5}],
        )
    finally:
        db.close()

    msgs = client.get(f"/api/conversations/{cid}/messages").json()
    assert len(msgs) == 1
    assert msgs[0]["sources"] == [{"id": "d1", "filename": "a.txt", "score": 0.5}]


def test_message_sources_default_empty(client):
    """没有引用来源的消息，sources 默认为空列表。"""
    cid = client.post("/api/conversations", json={"title": "无来源"}).json()["id"]
    from app.crud import add_message
    from app.db import SessionLocal

    db = SessionLocal()
    try:
        add_message(db, cid, "user", "普通问题")
    finally:
        db.close()
    msgs = client.get(f"/api/conversations/{cid}/messages").json()
    assert msgs[0]["sources"] == []


def test_chat_returns_rag_sources_header(client):
    """聊天命中知识库时，通过 X-RAG-Sources 响应头回传引用来源。"""
    files = {"file": ("hdr_src.txt", io.BytesIO("接口响应头来源 RAGHDRTOKEN".encode("utf-8")), "text/plain")}
    client.post("/api/upload", files=files)
    r = client.post(
        "/api/chat",
        json={"messages": [{"role": "user", "content": "RAGHDRTOKEN 是什么"}], "provider": "kimi"},
    )
    assert r.status_code == 200
    raw = r.headers.get("x-rag-sources")
    assert raw is not None
    assert "hdr_src.txt" in raw
