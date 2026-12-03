import type { FeedbackDto, UsageDto, UserDto } from "./api";

export type UserSetupInput = { dailyLimitUsd: number; claudeProfileId: string | null };

export interface TitleRefreshResult {
  updated: number;
  unchanged: number;
  notFound: number;
}

export interface CollectionDto {
  id: string;
  name: string;
  description: string;
  documentCount: number;
  createdAt: string;
  updatedAt: string;
}

export interface DocumentDto {
  id: string;
  collectionId: string;
  name: string;
  mimeType: string;
  sizeBytes: number;
  chunkCount: number;
  uploadedBy: string;
  createdAt: string;
}

export interface RetentionDto {
  retentionDays: number | null;
}

export interface FeedbackEntryDto extends FeedbackDto {
  username: string;
  conversationId: string;
  excerpt: string;
}

export interface AnalyticsDto {
  days: number;
  daily: { day: string; activeUsers: number; messages: number; up: number; down: number }[];
  models: { model: string; replies: number }[];
}

export type { UsageDto, UserDto };

export interface AuditEntryDto {
  id: string;
  at: string;
  actorId: string | null;
  actorName: string;
  action: string;
  targetType: string | null;
  targetId: string | null;
  targetLabel: string | null;
  details: Record<string, unknown>;
  ip: string | null;
}

export interface AuditFacetsDto {
  action: { value: string; count: number }[];
}

export interface UserFacets {
  role: { value: string; count: number }[];
  status: { value: string; count: number }[];
  profile: { value: string; label: string; count: number }[];
}

export type AdminUserListItem = UserDto & {
  claudeProfileName: string | null;
  dailyLimitUsd: number | null;
  usedTodayUsd: number;
};

export type EmailKind = "signup_received" | "access_approved" | "user_added";
export interface SmtpSettings {
  enabled: boolean;
  vendor: "custom" | "gmail" | "outlook365";
  host: string;
  port: number;
  security: "none" | "starttls" | "tls" | "ews";
  username: string | null;
  passwordSet: boolean;
  fromEmail: string;
  fromName: string;
  appUrl: string;
  updatedAt: string | null;
}
export interface EmailTemplate {
  kind: EmailKind;
  subject: string;
  html: string;
  enabled: boolean;
  isDefault: boolean;
  updatedAt: string | null;
}
export interface SmtpTestResult { ok: boolean; error: string | null }

export interface ModelAdminItem {
  id: string;
  name: string;
  available: boolean;
  enabled: boolean;
  defaultAccess: boolean;
  tier: ModelTier;
  description: string;
  sort: number;
  isDefault: boolean;
}

export type ModelTier = "primary" | "more";

export interface ClaudeProfileInput {
  apiKey?: string;
  clearApiKey?: boolean;
  slug: string;
  name: string;
  baseUrl: string;
  sort: number;
  isDefault: boolean;
  isManual: boolean;
  enabled: boolean;
}

export interface ProfileUsageWindow {
  percent: number;
  resetsAt: string | null;
}

export interface ApiTokenDto {
  id: string;
  name: string;
  prefix: string;
  createdAt: string;
  lastUsedAt: string | null;
}

export interface ClaudeProfileAdminItem extends Omit<ClaudeProfileInput, "apiKey" | "clearApiKey"> {
  apiKeyLast4: string | null;
  id: string;
  accountName: string | null;
  users: number;
  status: "ok" | "down";
  usage: { fiveHour: ProfileUsageWindow | null; sevenDay: ProfileUsageWindow | null } | null;
  createdAt: string;
  updatedAt: string;
}

export interface UserClaudeProfileDto {
  claudeProfileId: string | null;
}

export type ConnectorAuth = "none" | "entra" | "dcr";

export interface ConnectorInput {
  slug: string;
  name: string;
  url: string;
  auth: ConnectorAuth;
  scope: string;
  allowedTools: string[] | null;
  enabled: boolean;
  sort: number;
}

export interface ConnectorAdminItem extends ConnectorInput {
  origin: "manual" | "claude_ai";
  id: string;
}

export interface PullConnectorsResult {
  added: ConnectorAdminItem[];
  skipped: number;
}

export interface UserModelItem {
  id: string;
  name: string;
  allowed: boolean;
  overridden: boolean;
}

export interface AdminUsageItem {
  claudeProfileId: string | null;
  claudeProfileName: string | null;
  cliCostUsd: number;
  userId: string;
  username: string;
  displayName: string;
  replies: number;
  promptTokens: number;
  completionTokens: number;
  costUsd: number;
  unpricedReplies: number;
}

export interface AdminUsageDto {
  from: string;
  to: string;
  pricesUpdatedAt: string | null;
  total: number;
  items: AdminUsageItem[];
}

export interface UserDailyUsageItem {
  day: string;
  replies: number;
  promptTokens: number;
  completionTokens: number;
  costUsd: number;
}

export interface UserDailyUsageDto {
  from: string;
  to: string;
  total: number;
  items: UserDailyUsageItem[];
}

export interface UserLimitDto {
  dailyLimitUsd: number | null;
  todayUsd: number;
}
