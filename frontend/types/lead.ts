export type LeadSource =
  | "website_form"
  | "whatsapp"
  | "call"
  | "cold_call"
  | "referral"
  | "partner"
  | "ad"
  | "event"
  | "social_media"
  | "import_crm"
  | "csv"
  | "manual"
  | "api"

export type LeadStatus = "new" | "contacted" | "in_progress" | "qualified" | "scheduled" | "converted" | "dead" | "dnc"

export type LeadTimeline = "this_week" | "this_month" | "later" | "unknown"

export type DecisionMaker = "yes" | "no" | "unknown"

export interface Lead {
  id: string // UUID string, backend uses "id" not "lead_id"
  full_name: string | null
  phone: string
  phone_normalized: string // Backend includes normalized phone
  whatsapp_enabled: boolean // Backend includes whatsapp flag
  email: string | null
  company: string | null
  city: string | null
  country: string | null // Backend includes country
  source: LeadSource
  campaign: string | null // Backend includes campaign
  tags: string[] // Array, not comma-separated string
  notes: string | null

  // Lifecycle
  status: LeadStatus
  stage_reason: string | null
  owner_id: number | null // Backend uses number ID
  owner_name: string | null
  last_contacted_at: string | null
  next_followup_at: string | null // Backend uses "next_followup_at" not "next_follow_up"
  created_at: string
  updated_at: string

  // Qualification
  use_case: string | null
  timeline: LeadTimeline
  budget_range: string | null // Backend uses "budget_range" not "budget"
  decision_maker: DecisionMaker // "yes"/"no"/"unknown", not boolean
  score: number | null

  // Backend includes activity count
  activity_count: number
}

export type ImportSourceType = "csv" | "crm"

export type ImportJobStatus = "processing" | "completed" | "failed"

export interface ImportJob {
  job_id: string
  source_type: ImportSourceType
  created_at: string
  total_rows: number
  imported: number
  updated: number
  skipped_duplicates: number
  failed: number
  status: ImportJobStatus
  downloadable_error_report: boolean
}

export interface ActivityTimelineItem {
  id: string
  type: "created" | "imported" | "status_changed" | "note_added" | "followup_set" | "assigned"
  description: string
  timestamp: string
  user_name?: string
}
