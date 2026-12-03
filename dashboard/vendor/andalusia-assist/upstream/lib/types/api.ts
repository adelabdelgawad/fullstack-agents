import type { Language } from "@/lib/i18n/dictionary";
import type { ApiTokenDto } from "./admin";
export type { ApiTokenDto } from "./admin";

export interface CreatedApiTokenDto {
  token: string;
  item: ApiTokenDto;
}

export interface PromptDto {
  id: string;
  title: string;
  body: string;
  shared: boolean;
  mine: boolean;
  ownerName: string;
  updatedAt: string;
}

export interface MemoryItemDto {
  id: string;
  text: string;
  source: "auto" | "user";
  updatedAt: string;
}

export interface MemoryDto {
  enabled: boolean;
  items: MemoryItemDto[];
  total: number;
}

export type UserRole = "user" | "admin";
export type UserStatus = "pending" | "active" | "rejected" | "deactivated";

export const USER_STATUSES: readonly UserStatus[] = [
  "pending",
  "active",
  "rejected",
  "deactivated",
];

export interface UserDto {
  id: string;
  username: string;
  email: string | null;
  title: string | null;
  displayName: string;
  role: UserRole;
  status: UserStatus;
  createdAt: string;
  lastLoginAt: string | null;
}

export interface ConversationDto {
  incognito: boolean;
  id: string;
  title: string;
  model: string;
  createdAt: string;
  updatedAt: string;
  groupId: string | null;
  projectId: string | null;
  pinned: boolean;
  pinnedAt: string | null;
}

export interface GroupDto {
  id: string;
  name: string;
  createdAt: string;
}

export interface ProjectDto {
  id: string;
  name: string;
  instructions: string;
  visibility: "private" | "organization";
  starters: string[];
  access: "owner" | "editor" | "viewer" | "organization";
  ownerName: string;
  createdAt: string;
  updatedAt: string;
}

export interface ProjectDetail {
  project: ProjectDto;
  files: AttachmentDto[];
}

export interface Page<T> {
  items: T[];
  total: number;
}

export interface WireError {
  code: string;
  message: string;
}

export interface ErrorEnvelope {
  error: WireError;
}

export interface LoginResponse {
  token: string;
  user: UserDto;
}

export interface AttachmentDto {
  id: string;
  name: string;
  sizeBytes: number;
  kind: "upload" | "generated";
}

export interface FeedbackDto {
  messageId: string;
  rating: "up" | "down";
  comment: string | null;
  updatedAt: string;
}

export interface SourceDto {
  index: number;
  documentId: string | null;
  documentName: string;
  collectionName: string;
}

export interface MessageDto {
  id: string;
  role: "user" | "assistant";
  content: string;
  model: string | null;
  createdAt: string;
  attachments: AttachmentDto[];
  parentId: string | null;
  siblingIds: string[];
  sources: SourceDto[];
}

export interface ModelDto {
  id: string;
  name: string;
  description: string;
  tier: "primary" | "more";
  efforts: string[];
  isDefault: boolean;
}

export interface SkillDto {
  name: string;
  description: string;
}

export interface UserConnectorDto {
  active: boolean;
  id: string;
  slug: string;
  name: string;
  auth: "none" | "entra" | "dcr";
  connected: boolean;
  status: "connected" | "needs_reconnect" | null;
  account: string;
}

export interface Approval {
  id: string;
  connectorId: string;
  connectorName: string;
  tool: string;
  input: unknown;
  description: string;
}

export type ApprovalDecision = "deny" | "once" | "always";

export interface ConversationDetail {
  turnRunning: boolean;
  conversation: ConversationDto;
  messages: MessageDto[];
  summarizedThrough: string | null;
}

export interface ResumeEvent {
  userMessageId: string;
  startedAt: string;
  elapsedMs: number;
  text: string;
  status: string | null;
  label: string | null;
  steps: number;
  sources: SourceDto[];
  summarizedThrough: string | null;
  approval: Approval | null;
}

export type ThemeChoice = "light" | "dark" | "system";

export interface SettingsDto {
  language: Language;
  theme: ThemeChoice;
  defaultModel: string | null;
  customInstructions: string;
}

export interface UsageRow {
  replies: number;
  promptTokens: number;
  completionTokens: number;
}

export interface UsageMonth extends UsageRow {
  month: string;
}

export interface UsageModel extends UsageRow {
  model: string;
}

export interface UsageDto {
  months: UsageMonth[];
  models: UsageModel[];
}

export type GeneralAccess = "restricted" | "org";

export interface ArtifactDto {
  id: string;
  title: string;
  html: string;
  ownerName: string;
  generalAccess: GeneralAccess;
  isOwner: boolean;
  createdAt: string;
}

export interface PersonDto {
  username: string;
  displayName: string;
  email: string | null;
}

export interface ProjectMembersDto {
  owner: PersonDto;
  people: (PersonDto & { role: "viewer" | "editor" })[];
}

export interface PeopleList {
  items: PersonDto[];
}

export interface ArtifactAccessDto {
  generalAccess: GeneralAccess;
  owner: PersonDto;
  people: PersonDto[];
}

export type LinkResolution =
  | { status: "ok"; title: string; connectorName: string }
  | { status: "reconnect"; connectorId: string; connectorName: string }
  | { status: "none" };
