"use client";

import type { ProviderOption } from "@/lib/api";

interface Props {
  providers: ProviderOption[];
  provider: string;
  model: string | null;
  onModelChange: (model: string) => void;
}

/** 根据当前供应商展示可用模型下拉。模型不在列表时回退到默认模型。 */
export default function ModelSelector({ providers, provider, model, onModelChange }: Props) {
  const current = providers.find((p) => p.name === provider);
  const models = current?.models ?? [];
  if (models.length === 0) return null;

  const value =
    model && models.includes(model) ? model : current?.default_model ?? models[0];

  return (
    <select
      value={value}
      onChange={(e) => onModelChange(e.target.value)}
      className="input-base h-9 cursor-pointer py-1.5"
      title="选择模型"
    >
      {models.map((m) => (
        <option key={m} value={m}>
          {m}
        </option>
      ))}
    </select>
  );
}
