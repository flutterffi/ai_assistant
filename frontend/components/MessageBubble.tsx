"use client";

import { useState } from "react";
import type { Message } from "ai/react";
import Markdown from "./Markdown";
import type { SourceRef } from "@/lib/api";

interface Props {
  message: Message;
  sources?: SourceRef[];
  canRegenerate?: boolean;
  onRegenerate?: () => void;
  onEdit?: (content: string) => void;
  onDelete?: () => void;
}

export default function MessageBubble({
  message,
  sources,
  canRegenerate,
  onRegenerate,
  onEdit,
  onDelete,
}: Props) {
  const isUser = message.role === "user";
  const [copied, setCopied] = useState(false);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      /* 剪贴板不可用时静默失败 */
    }
  };

  return (
    <div className={`group flex animate-fade-in gap-3 ${isUser ? "flex-row-reverse" : "flex-row"}`}>
      <div
        className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-sm font-semibold ${
          isUser
            ? "bg-brand-600 text-white"
            : "bg-slate-200 text-slate-700 dark:bg-slate-700 dark:text-slate-200"
        }`}
      >
        {isUser ? "我" : "AI"}
      </div>

      <div className={`flex max-w-[75%] flex-col ${isUser ? "items-end" : "items-start"}`}>
        <div
          className={`break-words rounded-2xl px-4 py-2.5 text-sm leading-relaxed ${
            isUser
              ? "bg-brand-600 text-white"
              : "bg-white text-slate-800 shadow-sm ring-1 ring-slate-100 dark:bg-slate-800 dark:text-slate-100 dark:ring-slate-700"
          }`}
        >
          {message.content ? (
            isUser ? (
              <span className="whitespace-pre-wrap">{message.content}</span>
            ) : (
              <Markdown content={message.content} />
            )
          ) : (
            <span className="inline-block h-4 w-4 animate-pulse rounded-full bg-slate-300 dark:bg-slate-600" />
          )}
        </div>

        {!isUser && sources && sources.length > 0 && (
          <div className="mt-2 flex flex-wrap items-center gap-1">
            <span className="text-xs text-slate-400">参考来源</span>
            {sources.map((s) => (
              <span
                key={s.id}
                title={`匹配度 ${s.score}`}
                className="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-500 dark:bg-slate-700 dark:text-slate-300"
              >
                📄 {s.filename}
              </span>
            ))}
          </div>
        )}

        {message.content && (
          <div className="mt-1 flex gap-2 text-xs text-slate-400 opacity-0 transition group-hover:opacity-100">
            <button onClick={copy} className="hover:text-slate-600 dark:hover:text-slate-200">
              {copied ? "✓ 已复制" : "复制"}
            </button>
            {isUser ? (
              onEdit && (
                <button
                  onClick={() => onEdit(message.content)}
                  className="hover:text-slate-600 dark:hover:text-slate-200"
                >
                  编辑
                </button>
              )
            ) : (
              canRegenerate &&
              onRegenerate && (
                <button
                  onClick={onRegenerate}
                  className="hover:text-slate-600 dark:hover:text-slate-200"
                >
                  重新生成
                </button>
              )
            )}
            {onDelete && (
              <button onClick={onDelete} className="hover:text-red-500">
                删除
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
