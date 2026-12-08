/** `guest` is the stand-in user while no account exists (AgentX opened on this machine without login). */
export interface User { id: number; username: string; display_name: string; guest?: boolean; two_factor?: boolean; backup_left?: number }

export interface ToolTrace { id: string; name: string; args: Record<string, unknown>; ok?: boolean; result?: string }

export interface ChatMessage {
  id: number
  role: 'user' | 'assistant'
  content: string
  created_at: number
  meta: { agent?: string; agent_name?: string; tools?: ToolTrace[]; provider?: string; model?: string; routed?: string; error?: boolean; attachments?: string[]; voice?: boolean; code?: import('../code/api').CodeTurn; usage?: { input_tokens: number; output_tokens: number } }
  pinned?: boolean
  reaction?: Reaction | null
}

export type ReactionValue = 'like' | 'love' | 'haha' | 'wow' | 'sad' | 'angry'
export interface Reaction { value: ReactionValue | null; reasons: string[]; comment: string }

export interface ChatSession {
  id: string
  title: string
  agent: string | null
  model: string | null
  effort?: string
  brain: string
  pinned: boolean
  created_at: number
  updated_at: number
  project_id?: string | null
  compact_summary?: string
  compact_count?: number
  message_count?: number
  running?: boolean
  members?: string[]
}

export interface Agent {
  slug: string; name: string; role: string; model: string; color: string; skills: string[]; prompt: string
  avatar: string
  budget: { daily_tokens: number; monthly_usd: number }
  judge: { enabled: boolean; min_score: number; retry: boolean; auto_approve: boolean }
  auto?: { enabled: boolean; every_hours: number; focus: string }
  status?: AgentStatus
  stats?: { runs: number; failed?: number; avg_score?: number | null; scored?: number; last_at?: number | null }
  spend?: { tokens_today: number; tokens_month: number; cost_month: number }
}
export type AgentState = 'working' | 'over_budget' | 'needs_you' | 'waiting' | 'error' | 'idle'
export interface AgentStatus { state: AgentState; detail: string; running: number; review: number; queued: number }
export interface AgentRun {
  id: number; agent: string; source: string; ref: string; title: string; status: 'running' | 'done' | 'failed'; error: string
  provider: string; model: string; input_tokens: number; output_tokens: number; cost_usd: number
  score: number | null; judge_note: string; started_at: number; finished_at: number | null
}
export interface Lesson { id: number; text: string; source: 'owner' | 'judge' | 'feedback'; date: string }
export interface Workflow { slug: string; name: string; description: string; steps: { agent: string; prompt: string }[]; notes: string }
export interface Skill { slug: string; name: string; description: string; enabled: boolean; body: string; path: string }
export interface Memory { slug: string; title: string; type: string; body: string; created: string; modified: number }
export interface FileEntry { name: string; path: string; type: 'dir' | 'file'; size: number; modified: number }

export type TaskStatus = 'backlog' | 'queued' | 'running' | 'review' | 'done' | 'failed'
export interface Task {
  id: number; title: string; goal: string; status: TaskStatus; priority: 'low' | 'normal' | 'high'; agent: string | null
  result: string; error: string; brain: string; created_at: number; started_at: number | null; finished_at: number | null
}
export interface Schedule {
  id: number; name: string; cron: string; human: string; prompt: string; agent: string | null; enabled: boolean
  brain: string; last_run_at: number | null; next_run_at: number | null; last_status: string
  kind: 'agent' | 'notify'; once: boolean
}

export type WatchMode = 'change' | 'contains' | 'below'
export interface Watch {
  id: number; name: string; url: string; mode: WatchMode; target: string; interval_min: number; enabled: boolean
  preview: string; last_value: number | null; last_checked_at: number | null; next_check_at: number | null
  last_change_at: number | null; last_status: string | null; fails: number; matched: number; created_at: number
}
export interface ShareLink { token: string; kind: 'chat' | 'note'; source_id: string; title: string; created_at: number; expires_at: number | null; views: number; expired?: boolean }
export interface PlanWindow { name: string; used: number; minutes: number; resets_at: number; expired?: boolean }
export type PlanMeters = Record<string, { provider: string; at: number; windows: PlanWindow[] }>

export interface Provider {
  id: string; name: string; kind: 'cli' | 'api' | 'local'; models: string[]; base_url: string; needs_key: boolean
  key_url: string; description: string; ready: boolean; status: string; configured_base_url: string; custom_models: string[]
  installed?: boolean; logged_in?: boolean | null; login_detail?: string; models_at?: number; models_error?: string
  efforts?: string[]
}
export interface ModelChoice { provider: string; model: string }

export interface Tool { name: string; description: string; summary?: string; level: 'read' | 'write' | 'danger'; group: string; enabled: boolean }
export interface Connection {
  id: number; name: string; template: string; url: string; perm: 'readonly' | 'safe' | 'full'; enabled: boolean
  tools: { name: string; description: string; read_only: boolean }[]; status: string; headers: Record<string, string>
  signed_in: boolean
}
export interface CatalogItem {
  id: string; name: string; category: string; auth: 'header' | 'oauth' | 'none'; url: string; description: string
  key_url?: string; key_label?: string; help?: string; login?: boolean; manual_client?: boolean
}
export interface InboxItem { id: number; kind: string; title: string; body: string; link: string; read: boolean; created_at: number }
export interface UsageDay { day: string; input_tokens: number; output_tokens: number; cost_usd: number; turns: number }

export interface GraphNode { id: string; label: string; group: string; degree: number; size: number }
export interface GraphData { brain: string; nodes: GraphNode[]; links: { source: string; target: string }[]; stats: Record<string, number> }

export interface Overview {
  assistant_name: string
  brain: { name: string; notes: number; wiki: number; sources: number; memories: number }
  chat: { sessions: number; messages: number }
  tasks: Record<TaskStatus, number>
  schedules: number
  usage: { input_tokens: number; output_tokens: number; cost_usd: number; turns: number }
  usage_by_day: UsageDay[]
  model: ModelChoice
  model_name: string
  recent_sessions: ChatSession[]
  recent_tasks: Task[]
  inbox_unread: number
  connections: number
  tools: number
}

// ---- teams ---------------------------------------------------------------------------------------
export type TeamMode = 'suggest' | 'auto' | 'full'
export interface Team {
  slug: string; name: string; description: string; lead: string
  members: { agent: string; duty: string }[]
  approve_plan: boolean; parallel: boolean; mode: TeamMode; max_steps: number
  review: { enabled: boolean; min_score: number; retries: number }
  notes: string; active?: number
}
export type TeamRunStatus = 'planning' | 'approval' | 'running' | 'review' | 'done' | 'failed' | 'cancelled' | 'interrupted'
export type TeamStepStatus = 'pending' | 'running' | 'done' | 'weak' | 'failed' | 'skipped'
export interface TeamStep {
  id: number; idx: number; title: string; instructions: string; agent: string; after: number[]; status: TeamStepStatus
  output: string; error: string; score: number | null; review_note: string; attempts: number
  started_at: number | null; finished_at: number | null
}
export interface TeamRun {
  id: number; brain: string; team: string; team_name: string; title: string; goal: string; status: TeamRunStatus
  result: string; error: string; note: string; created_at: number; started_at: number | null; finished_at: number | null
  steps?: TeamStep[]; steps_total?: number; steps_done?: number
}

// ---- customer inbox ------------------------------------------------------------------------------
export type ConvStatus = 'open' | 'pending' | 'resolved'
export type ConvMode = 'ai' | 'draft' | 'human'
export interface BotConfig {
  mode: 'ai' | 'draft'; greeting: string; instructions: string; knowledge: string[]; banned_topics: string[]
  handoff_keywords: string[]; handoff_message: string
  hours: { enabled: boolean; from: string; to: string; away_message: string }
  max_chars: number; quiet_seconds: number; yield_minutes: number; rate_per_hour: number
}
export interface Chatbot {
  id: number; name: string; brain: string; agent: string; enabled: boolean; config: BotConfig; accounts?: number
}
export interface ChannelField { key: string; label: string; help: string; secret: boolean; required: boolean; options: string[] }
export interface ChannelDef {
  id: string; name: string; kind: 'web' | 'listen' | 'webhook'; limit: number; color: string; window_hours: number
  setup: string[]; fields: ChannelField[]
}
export interface ChannelAccount {
  id: number; channel: string; name: string; bot_id: number | null; enabled: boolean; secrets: Record<string, string>
  config: Record<string, string | boolean | number>; status: string; webhook_url?: string; chat_url?: string; hook_key?: string
}
export interface CustomerProfile { summary?: string; needs?: string[]; stage?: string; next_step?: string; language?: string }
export interface Customer {
  id: number; name: string; phone: string; email: string; tags: string[]; note: string; profile: CustomerProfile
  profile_at: number; created_at: number; last_seen_at: number; channels?: string[]; conversations?: number
  identities?: { account_id: number; external_user_id: string; display_name: string; channel: string; account_name: string }[]
}
export interface Conversation {
  id: number; account_id: number; customer_id: number; external_chat_id: string; title: string; status: ConvStatus
  mode: ConvMode; draft: string; unread: number; last_at: number; last_text: string; last_sender: string
  last_customer_at: number; human_until: number; note: string; meta: { merge_hint?: number; [k: string]: unknown }
  customer_name: string; customer_phone: string; channel: string; account_name: string; bot_id: number | null
  bot_name: string | null; bot_enabled: boolean; typing?: boolean; is_owner?: boolean
}
export interface ConvMessage {
  id: number; sender: 'customer' | 'ai' | 'human' | 'system' | 'note' | 'draft'; text: string; status: string; error: string
  created_at: number; meta?: { t?: string; v?: Record<string, string> }
}
export interface ConversationDetail extends Conversation {
  messages: ConvMessage[]; customer: Customer; window_closes_at: number | null
}
