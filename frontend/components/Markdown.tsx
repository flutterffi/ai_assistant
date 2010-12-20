"use client";

import { useState } from "react";

/**
 * 轻量 Markdown 渲染器（零依赖）：
 * 支持标题、粗体/斜体、行内代码、代码块（带复制）、列表、引用、分割线、链接。
 * 面向聊天场景，避免引入体积较大的第三方依赖。
 */

function inline(text: string, keyPrefix: string): React.ReactNode[] {
  const nodes: React.ReactNode[] = [];
  const pattern = /(`[^`]+`)|(\*\*[^*]+\*\*)|(\*[^*]+\*)|(\[[^\]]+\]\([^)]+\))/g;
  let last = 0;
  let match: RegExpExecArray | null;
  let i = 0;

  while ((match = pattern.exec(text)) !== null) {
    if (match.index > last) nodes.push(text.slice(last, match.index));
    const token = match[0];
    const key = `${keyPrefix}-i${i++}`;

    if (token.startsWith("`")) {
      nodes.push(
        <code
          key={key}
          className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[0.85em] text-pink-600 dark:bg-slate-700 dark:text-pink-300"
        >
          {token.slice(1, -1)}
        </code>,
      );
    } else if (token.startsWith("**")) {
      nodes.push(<strong key={key}>{token.slice(2, -2)}</strong>);
    } else if (token.startsWith("*")) {
      nodes.push(<em key={key}>{token.slice(1, -1)}</em>);
    } else {
      const m = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(token);
      if (m) {
        nodes.push(
          <a
            key={key}
            href={m[2]}
            target="_blank"
            rel="noreferrer"
            className="text-brand-600 underline hover:text-brand-700 dark:text-brand-400"
          >
            {m[1]}
          </a>,
        );
      } else {
        nodes.push(token);
      }
    }
    last = match.index + token.length;
  }
  if (last < text.length) nodes.push(text.slice(last));
  return nodes;
}

function CodeBlock({ code, lang }: { code: string; lang: string }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      /* 剪贴板不可用时静默失败 */
    }
  };

  return (
    <div className="my-2 overflow-hidden rounded-lg border border-slate-200 dark:border-slate-700">
      <div className="flex items-center justify-between bg-slate-100 px-3 py-1 text-xs text-slate-500 dark:bg-slate-800 dark:text-slate-400">
        <span>{lang || "text"}</span>
        <button onClick={copy} className="hover:text-slate-700 dark:hover:text-slate-200">
          {copied ? "✓ 已复制" : "复制"}
        </button>
      </div>
      <pre className="overflow-x-auto bg-slate-50 p-3 dark:bg-slate-900">
        <code className="font-mono text-xs leading-relaxed">{code}</code>
      </pre>
    </div>
  );
}

export default function Markdown({ content }: { content: string }) {
  const lines = content.split("\n");
  const blocks: React.ReactNode[] = [];
  let i = 0;
  let key = 0;

  while (i < lines.length) {
    const line = lines[i];

    // 代码块
    if (line.trimStart().startsWith("```")) {
      const lang = line.trim().slice(3).trim();
      const buf: string[] = [];
      i++;
      while (i < lines.length && !lines[i].trimStart().startsWith("```")) {
        buf.push(lines[i]);
        i++;
      }
      i++; // 跳过结束 ```
      blocks.push(<CodeBlock key={`b${key++}`} code={buf.join("\n")} lang={lang} />);
      continue;
    }

    // 标题
    const heading = /^(#{1,3})\s+(.*)$/.exec(line);
    if (heading) {
      const level = heading[1].length;
      const cls =
        level === 1
          ? "mt-3 mb-1.5 text-lg font-semibold"
          : level === 2
            ? "mt-3 mb-1.5 text-base font-semibold"
            : "mt-2 mb-1 text-sm font-semibold";
      blocks.push(
        <div key={`b${key++}`} className={cls}>
          {inline(heading[2], `h${key}`)}
        </div>,
      );
      i++;
      continue;
    }

    // 分割线
    if (/^(-{3,}|\*{3,})$/.test(line.trim())) {
      blocks.push(<hr key={`b${key++}`} className="my-3 border-slate-200 dark:border-slate-700" />);
      i++;
      continue;
    }

    // 引用
    if (line.startsWith(">")) {
      const buf: string[] = [];
      while (i < lines.length && lines[i].startsWith(">")) {
        buf.push(lines[i].replace(/^>\s?/, ""));
        i++;
      }
      blocks.push(
        <blockquote
          key={`b${key++}`}
          className="my-2 border-l-4 border-slate-300 pl-3 text-slate-500 dark:border-slate-600 dark:text-slate-400"
        >
          {inline(buf.join(" "), `q${key}`)}
        </blockquote>,
      );
      continue;
    }

    // 有序列表
    if (/^\d+\.\s/.test(line)) {
      const items: string[] = [];
      while (i < lines.length && /^\d+\.\s/.test(lines[i])) {
        items.push(lines[i].replace(/^\d+\.\s/, ""));
        i++;
      }
      blocks.push(
        <ol key={`b${key++}`} className="my-1.5 list-decimal space-y-1 pl-5">
          {items.map((t, n) => (
            <li key={n}>{inline(t, `ol${key}-${n}`)}</li>
          ))}
        </ol>,
      );
      continue;
    }

    // 无序列表
    if (/^[-*+]\s/.test(line)) {
      const items: string[] = [];
      while (i < lines.length && /^[-*+]\s/.test(lines[i])) {
        items.push(lines[i].replace(/^[-*+]\s/, ""));
        i++;
      }
      blocks.push(
        <ul key={`b${key++}`} className="my-1.5 list-disc space-y-1 pl-5">
          {items.map((t, n) => (
            <li key={n}>{inline(t, `ul${key}-${n}`)}</li>
          ))}
        </ul>,
      );
      continue;
    }

    // 空行
    if (!line.trim()) {
      i++;
      continue;
    }

    // 普通段落（合并连续行）
    const buf: string[] = [];
    while (
      i < lines.length &&
      lines[i].trim() &&
      !lines[i].trimStart().startsWith("```") &&
      !/^(#{1,3})\s/.test(lines[i]) &&
      !/^\d+\.\s/.test(lines[i]) &&
      !/^[-*+]\s/.test(lines[i]) &&
      !lines[i].startsWith(">") &&
      !/^(-{3,}|\*{3,})$/.test(lines[i].trim())
    ) {
      buf.push(lines[i]);
      i++;
    }
    blocks.push(
      <p key={`b${key++}`} className="my-1 leading-relaxed">
        {inline(buf.join("\n"), `p${key}`)}
      </p>,
    );
  }

  return <div className="markdown-body">{blocks}</div>;
}
