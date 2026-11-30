/**
 * 前端只持有后端网关地址，绝不接触模型 API Key。
 * 所有模型调用通过后端中转。
 */
export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export const CHAT_API = `${API_BASE_URL}/api/chat`;
export const PROVIDERS_API = `${API_BASE_URL}/api/providers/detail`;
export const HEALTH_API = `${API_BASE_URL}/health`;

// 会话管理
export const CONVERSATIONS_API = `${API_BASE_URL}/api/conversations`;
export const conversationApi = (id: string) => `${CONVERSATIONS_API}/${id}`;
export const conversationMessagesApi = (id: string) =>
  `${CONVERSATIONS_API}/${id}/messages`;
export const conversationExportApi = (id: string, format: "markdown" | "json" = "markdown") =>
  `${CONVERSATIONS_API}/${id}/export?format=${format}`;
export const messageApi = (convId: string, msgId: string) =>
  `${CONVERSATIONS_API}/${convId}/messages/${msgId}`;
export const regenerateApi = (id: string) => `${CONVERSATIONS_API}/${id}/regenerate`;
export const SEARCH_API = `${API_BASE_URL}/api/search`;
export const UPLOAD_API = `${API_BASE_URL}/api/upload`;
export const DOCUMENTS_API = `${API_BASE_URL}/api/documents`;
export const documentApi = (id: string) => `${DOCUMENTS_API}/${id}`;
export const KNOWLEDGE_SEARCH_API = `${API_BASE_URL}/api/knowledge/search`;

export interface ProviderOption {
  name: string;
  default_model: string;
  models: string[];
  configured: boolean;
}

export interface Conversation {
  id: string;
  title: string;
  provider: string;
  system_prompt: string;
  is_temporary: boolean;
  created_at: string;
  updated_at: string;
}

export interface SourceRef {
  id: string;
  filename: string;
  score: number;
}

export interface ConversationMessage {
  id: string;
  conversation_id: string;
  role: string;
  content: string;
  created_at: string;
  sources?: SourceRef[];
}

export interface KnowledgeDocument {
  id: string;
  filename: string;
  content: string;
  conversation_id: string | null;
  created_at: string;
}
