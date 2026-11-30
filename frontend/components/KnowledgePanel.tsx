"use client";

import { useCallback, useEffect, useState } from "react";
import { DOCUMENTS_API, documentApi, type KnowledgeDocument } from "@/lib/api";

interface Props {
  /** 上传成功后递增，触发列表刷新 */
  refreshKey: number;
}

/** 知识库面板：列出已持久化的文档，支持删除。 */
export default function KnowledgePanel({ refreshKey }: Props) {
  const [docs, setDocs] = useState<KnowledgeDocument[]>([]);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch(DOCUMENTS_API);
      if (res.ok) setDocs(await res.json());
    } catch {
      /* 静默失败 */
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load, refreshKey]);

  const remove = async (id: string) => {
    const res = await fetch(documentApi(id), { method: "DELETE" });
    if (res.ok) setDocs((prev) => prev.filter((d) => d.id !== id));
  };

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3 dark:border-slate-800">
        <h2 className="text-sm font-semibold text-slate-800 dark:text-slate-100">📚 知识库</h2>
        <span className="text-xs text-slate-400">{docs.length} 个文档</span>
      </div>
      <div className="flex-1 space-y-2 overflow-y-auto p-3">
        {loading && docs.length === 0 ? (
          <p className="text-sm text-slate-400">加载中…</p>
        ) : docs.length === 0 ? (
          <p className="text-sm text-slate-400">
            暂无文档。在对话中上传文本文件，内容会自动加入知识库，后续提问将自动检索相关片段。
          </p>
        ) : (
          docs.map((d) => (
            <div
              key={d.id}
              className="group rounded-lg border border-slate-200 bg-white p-2.5 dark:border-slate-700 dark:bg-slate-800"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="truncate text-sm font-medium text-slate-700 dark:text-slate-200" title={d.filename}>
                  📄 {d.filename}
                </span>
                {d.conversation_id && (
                  <span className="shrink-0 rounded-full bg-brand-50 px-1.5 py-0.5 text-[10px] text-brand-600 dark:bg-brand-900/30 dark:text-brand-300">
                    会话专属
                  </span>
                )}
                <button
                  onClick={() => remove(d.id)}
                  className="shrink-0 text-xs text-red-500 opacity-0 transition hover:text-red-600 group-hover:opacity-100"
                >
                  删除
                </button>
              </div>
              <div className="mt-1 text-xs text-slate-400">
                {(d.content.length / 1024).toFixed(1)} KB · {new Date(d.created_at).toLocaleDateString()}
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
