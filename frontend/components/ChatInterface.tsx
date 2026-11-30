"use client";

import { useEffect, useRef, useState } from "react";
import { useChat } from "ai/react";
import MessageBubble from "./MessageBubble";
import ProviderSelector, { type ProviderOption } from "./ProviderSelector";
import ModelSelector from "./ModelSelector";
import SettingsPanel from "./SettingsPanel";
import KnowledgePanel from "./KnowledgePanel";
import ConversationSidebar from "./ConversationSidebar";
import ThemeToggle from "./ThemeToggle";
import { useConversations } from "@/lib/useConversations";
import { useLocalStorage } from "@/lib/useLocalStorage";
import {
  CHAT_API,
  PROVIDERS_API,
  UPLOAD_API,
  conversationApi,
  conversationExportApi,
  messageApi,
  regenerateApi,
  type Conversation,
  type ConversationMessage,
  type SourceRef,
} from "@/lib/api";

interface ChatSettings {
  temperature: number;
  maxTokens: number | null;
  systemPrompt: string;
  isTemporary: boolean;
}

export default function ChatInterface() {
  const { conversations, createConversation, renameConversation, deleteConversation, refresh } =
    useConversations();
  const [providers, setProviders] = useState<ProviderOption[]>([]);
  const [provider, setProvider] = useState<string>("kimi");
  const [model, setModel] = useState<string | null>(null);
  const [activeConv, setActiveConv] = useState<Conversation | null>(null);
  const [showSettings, setShowSettings] = useState(false);
  const [showKnowledge, setShowKnowledge] = useState(false);
  const [knowledgeKey, setKnowledgeKey] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  // 本轮 RAG 引用来源（来自响应头）与按消息 ID 归档的历史来源（来自数据库）
  const [ragSources, setRagSources] = useState<SourceRef[]>([]);
  const [sourcesByMsgId, setSourcesByMsgId] = useState<Record<string, SourceRef[]>>({});
  const [settings, setSettings] = useLocalStorage<ChatSettings>(
    "ai_assistant_settings",
    { temperature: 0.7, maxTokens: null, systemPrompt: "", isTemporary: false },
  );
  const scrollRef = useRef<HTMLDivElement>(null);
  const taRef = useRef<HTMLTextAreaElement>(null);

  // 构建发送给后端的消息：若有系统提示词则作为首条 system 消息
  const buildMessages = (msgs: { role: string; content: string }[]) => {
    const list = [...msgs];
    if (settings.systemPrompt.trim()) {
      list.unshift({ role: "system", content: settings.systemPrompt.trim() });
    }
    return list;
  };

  const { messages, input, handleInputChange, handleSubmit, isLoading, error, setMessages, stop, setInput, reload } =
    useChat({
      api: CHAT_API,
      body: {
        provider,
        model,
        temperature: settings.temperature,
        max_tokens: settings.maxTokens,
        conversation_id: activeConv?.id ?? null,
      },
      // 发送前注入系统提示词，并把会话设置传给后端（用于自动建会话）
      experimental_prepareRequestBody: ({ messages: msgs, requestBody }) => {
        return {
          ...(requestBody as object),
          messages: buildMessages(msgs as { role: string; content: string }[]),
          system_prompt: settings.systemPrompt.trim(),
          is_temporary: settings.isTemporary,
        };
      },
      // 后端自动创建会话时，通过响应头回传 ID，前端激活并刷新列表
      onResponse: async (response) => {
        const convId = response.headers.get("x-conversation-id");
        const created = response.headers.get("x-conversation-created") === "1";
        // 读取后端回传的本轮 RAG 引用来源
        const rawSources = response.headers.get("x-rag-sources");
        let parsed: SourceRef[] = [];
        if (rawSources) {
          try {
            const data = JSON.parse(rawSources);
            if (Array.isArray(data)) parsed = data as SourceRef[];
          } catch {
            /* 忽略解析失败 */
          }
        }
        setRagSources(parsed);
        if (!convId) return;
        if (created || !activeConv) {
          await refresh();
          try {
            const res = await fetch(conversationApi(convId));
            if (res.ok) setActiveConv(await res.json());
          } catch {
            /* 忽略，会话列表已刷新，用户可手动点选 */
          }
        }
      },
      onFinish: () => {
        if (activeConv) {
          const firstUser = messages.find((m) => m.role === "user");
          if (firstUser && activeConv.title === "新对话") {
            renameConversation(activeConv.id, firstUser.content.slice(0, 30));
          }
        }
      },
    });

  // 拉取供应商
  useEffect(() => {
    fetch(PROVIDERS_API)
      .then((r) => r.json())
      .then((data) => {
        const list: ProviderOption[] = data.providers ?? [];
        setProviders(list);
        const firstReady = list.find((p) => p.configured) ?? list[0];
        if (firstReady) {
          setProvider(firstReady.name);
          setModel(firstReady.default_model);
        }
      })
      .catch((e) => console.error("fetch providers failed:", e));
  }, []);

  // 切换供应商时，将模型重置为该供应商的默认模型（若当前模型不属于它）
  useEffect(() => {
    const p = providers.find((x) => x.name === provider);
    if (p && (!model || !p.models.includes(model))) {
      setModel(p.default_model);
    }
  }, [provider, providers, model]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages]);

  // 轻量提示（如“已加入知识库”）3 秒后自动消失
  useEffect(() => {
    if (!notice) return;
    const t = setTimeout(() => setNotice(null), 3000);
    return () => clearTimeout(t);
  }, [notice]);

  // 输入框随内容自动增高（上限 200px）
  useEffect(() => {
    const el = taRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [input]);

  const loadConversation = async (conv: Conversation) => {
    setActiveConv(conv);
    setProvider(conv.provider);
    setSettings((s) => ({ ...s, systemPrompt: conv.system_prompt ?? "" }));
    try {
      const res = await fetch(conversationApi(conv.id));
      if (res.ok) {
        const data = await res.json();
        const msgs: ConversationMessage[] = data.messages ?? [];
        setMessages(
          msgs.map((m) => ({
            id: m.id,
            role: m.role as "user" | "assistant",
            content: m.content,
          })),
        );
        const srcMap: Record<string, SourceRef[]> = {};
        msgs.forEach((m) => {
          if (m.sources && m.sources.length) srcMap[m.id] = m.sources;
        });
        setSourcesByMsgId(srcMap);
        setRagSources([]);
      }
    } catch (e) {
      console.error("load conversation failed:", e);
    }
  };

  const handleCreate = async () => {
    const conv = await createConversation({
      provider,
      system_prompt: settings.systemPrompt,
      is_temporary: settings.isTemporary,
    });
    if (conv) {
      setActiveConv(conv);
      setMessages([]);
    }
  };

  const handleDelete = async (id: string) => {
    await deleteConversation(id);
    if (activeConv?.id === id) {
      setActiveConv(null);
      setMessages([]);
    }
  };

  const handleClear = () => {
    setMessages([]);
    setActiveConv(null);
    setRagSources([]);
    setSourcesByMsgId({});
  };

  // textarea：Enter 发送，Shift+Enter 换行
  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !isLoading) {
      e.preventDefault();
      handleSubmit();
    }
  };

  // 文件上传：提取文本并插入到输入框
  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    try {
      const url = activeConv
        ? `${UPLOAD_API}?conversation_id=${activeConv.id}`
        : UPLOAD_API;
      const res = await fetch(url, { method: "POST", body: form });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        alert(err.detail ?? "上传失败");
        return;
      }
      const data = await res.json();
      const snippet = data.content.slice(0, settings.maxTokens ? 4000 : 8000);
      setInput(input ? `${input}\n\n${snippet}` : snippet);
      if (data.persisted) {
        setNotice(`已加入知识库：${data.filename}`);
        setKnowledgeKey((k) => k + 1);
      }
    } catch (err) {
      console.error("upload failed:", err);
      alert("上传失败");
    } finally {
      e.target.value = "";
    }
  };

  // 搜索结果跳转到对应会话
  const handleJumpToMessage = (conversationId: string) => {
    const conv = conversations.find((c) => c.id === conversationId);
    if (conv) loadConversation(conv);
  };

  // 导出当前会话为 Markdown 文件
  const handleExport = () => {
    if (!activeConv) return;
    const a = document.createElement("a");
    a.href = conversationExportApi(activeConv.id, "markdown");
    a.download = `${activeConv.title || "conversation"}.md`;
    a.click();
  };

  // 从服务端重新同步消息（确保消息 ID 与数据库一致）
  const syncMessages = async (convId: string) => {
    const res = await fetch(conversationApi(convId));
    if (!res.ok) return;
    const data = await res.json();
    const msgs: ConversationMessage[] = data.messages ?? [];
    setMessages(
      msgs.map((m) => ({
        id: m.id,
        role: m.role as "user" | "assistant",
        content: m.content,
      })),
    );
    const srcMap: Record<string, SourceRef[]> = {};
    msgs.forEach((m) => {
      if (m.sources && m.sources.length) srcMap[m.id] = m.sources;
    });
    setSourcesByMsgId(srcMap);
  };

  const baseBody = (extra: Record<string, unknown> = {}) => ({
    provider,
    model,
    temperature: settings.temperature,
    max_tokens: settings.maxTokens,
    conversation_id: activeConv?.id ?? null,
    ...extra,
  });

  // 重新生成最后一条回复
  const handleRegenerate = async () => {
    if (!activeConv || isLoading) return;
    await fetch(regenerateApi(activeConv.id), { method: "POST" });
    await syncMessages(activeConv.id);
    reload({ body: baseBody({ is_regenerate: true }) });
  };

  // 编辑用户消息：截断该消息及其之后的回复，回填输入框
  const handleEditMessage = async (id: string, content: string) => {
    if (!activeConv) {
      setInput(content);
      return;
    }
    const res = await fetch(`${messageApi(activeConv.id, id)}?truncate=true`, {
      method: "DELETE",
    });
    if (res.ok) {
      await syncMessages(activeConv.id);
    } else {
      setMessages((prev) => {
        const idx = prev.findIndex((m) => m.id === id);
        return idx >= 0 ? prev.slice(0, idx) : prev;
      });
    }
    setInput(content);
  };

  // 删除单条消息
  const handleDeleteMessage = async (id: string) => {
    if (!activeConv) {
      setMessages((prev) => prev.filter((m) => m.id !== id));
      return;
    }
    const res = await fetch(messageApi(activeConv.id, id), { method: "DELETE" });
    if (!res.ok) {
      // 本轮新生成的消息尚未映射到数据库 ID，退化为移除末尾回复
      await fetch(regenerateApi(activeConv.id), { method: "POST" });
    }
    await syncMessages(activeConv.id);
  };

  // 最后一条助手消息：用于展示本轮流式回复的引用来源
  const lastAssistantId = [...messages].reverse().find((m) => m.role === "assistant")?.id;

  return (
    <div className="flex h-screen bg-slate-50 dark:bg-slate-950">
      <ConversationSidebar
        conversations={conversations}
        activeId={activeConv?.id ?? null}
        onSelect={loadConversation}
        onCreate={handleCreate}
        onRename={renameConversation}
        onDelete={handleDelete}
        onJumpToMessage={handleJumpToMessage}
      />

      <div className="flex flex-1 flex-col">
        <header className="flex items-center justify-between border-b border-slate-200 bg-white px-6 py-3 dark:border-slate-800 dark:bg-slate-900">
          <div>
            <h1 className="text-lg font-semibold text-slate-800 dark:text-slate-100">
              {activeConv?.title ?? "AI Assistant"}
            </h1>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              安全网关架构 · 密钥不出后端
            </p>
          </div>
          <div className="flex items-center gap-2">
            <ProviderSelector providers={providers} value={provider} onChange={setProvider} />
            <ModelSelector providers={providers} provider={provider} model={model} onModelChange={setModel} />
            {activeConv && (
              <button onClick={handleExport} className="btn-ghost" title="导出为 Markdown">
                ⬇ 导出
              </button>
            )}
            <ThemeToggle />
            <button
              onClick={() => {
                setShowKnowledge((s) => !s);
                setShowSettings(false);
              }}
              className={`btn-ghost ${showKnowledge ? "font-semibold" : ""}`}
            >
              📚 知识库
            </button>
            <button
              onClick={() => {
                setShowSettings((s) => !s);
                setShowKnowledge(false);
              }}
              className="btn-ghost"
            >
              ⚙ 设置
            </button>
          </div>
        </header>

        <div
          ref={scrollRef}
          className="flex-1 space-y-4 overflow-y-auto p-6"
        >
          {notice && (
            <div className="rounded-lg bg-green-50 px-4 py-2 text-sm text-green-700 dark:bg-green-900/30 dark:text-green-300">
              ✓ {notice}
            </div>
          )}
          {messages.length === 0 ? (
            <div className="flex h-full flex-col items-center justify-center gap-4 text-slate-400 dark:text-slate-500">
              <div className="text-4xl">💬</div>
              <p>开始一段对话吧，输入消息后按 Enter 发送。</p>
              <div className="flex flex-wrap justify-center gap-2">
                {["用 Python 写一个快速排序", "帮我总结这段文字的要点", "解释一下什么是闭包"].map((q) => (
                  <button
                    key={q}
                    onClick={() => setInput(q)}
                    className="rounded-full border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-600 transition hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300 dark:hover:bg-slate-700"
                  >
                    {q}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((m, idx) => (
              <MessageBubble
                key={m.id}
                message={m}
                canRegenerate={!isLoading && idx === messages.length - 1 && m.role === "assistant"}
                onRegenerate={handleRegenerate}
                onEdit={m.role === "user" ? (content) => handleEditMessage(m.id, content) : undefined}
                onDelete={() => handleDeleteMessage(m.id)}
                sources={
                  sourcesByMsgId[m.id] ??
                  (m.id === lastAssistantId ? ragSources : undefined)
                }
              />
            ))
          )}
          {error && (
            <div className="flex items-center justify-between gap-2 rounded-lg bg-red-50 px-4 py-2 text-sm text-red-600 dark:bg-red-900/30 dark:text-red-300">
              <span>请求失败：{error.message}</span>
              {!isLoading && (
                <button
                  onClick={() => reload({ body: baseBody() })}
                  className="shrink-0 underline hover:text-red-700"
                >
                  重试
                </button>
              )}
            </div>
          )}
        </div>

        <form
          onSubmit={handleSubmit}
          className="border-t border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
        >
          <div className="mx-auto flex max-w-3xl items-center gap-2">
            <label className="btn-ghost flex h-10 w-10 cursor-pointer items-center justify-center p-0" title="上传文本文件">
              📎
              <input type="file" className="hidden" accept=".txt,.md,.json,.csv,.log,.py,.js,.ts,.html,.css" onChange={handleFileUpload} />
            </label>
            <textarea
              ref={taRef}
              className="input-base max-h-[200px] flex-1 resize-none py-2.5 leading-relaxed"
              placeholder="输入消息…（Enter 发送，Shift+Enter 换行）"
              value={input}
              onChange={handleInputChange}
              onKeyDown={handleKeyDown}
              disabled={isLoading}
              rows={1}
            />
            {isLoading ? (
              <button type="button" onClick={() => stop()} className="btn-ghost">
                ⏹ 停止
              </button>
            ) : (
              <button type="submit" disabled={!input.trim()} className="btn-primary">
                发送
              </button>
            )}
          </div>
        </form>
      </div>

      {(showSettings || showKnowledge) && (
        <aside className="w-72 shrink-0 overflow-y-auto border-l border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
          {showSettings ? (
            <SettingsPanel settings={settings} onChange={setSettings} onClear={handleClear} />
          ) : (
            <KnowledgePanel refreshKey={knowledgeKey} />
          )}
        </aside>
      )}
    </div>
  );
}
