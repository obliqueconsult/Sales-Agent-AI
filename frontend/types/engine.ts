export interface EngineStats {
  total_runs: number
  decisions_by_type: {
    call: number
    sms: number
    whatsapp: number
    email: number
    wait: number
    no_action: number
  }
  avg_execution_time_ms: number
  leads_by_maturity: {
    cold: number
    warming: number
    warm: number
    hot: number
    converted: number
  }
}

export interface FunnelStage {
  stage: "cold" | "warming" | "warm" | "hot" | "converted"
  count: number
  conversion_rate: number
}

export interface SLACompliance {
  compliance_rate: number
  within_sla: number
  breached: number
}

export interface BreachedSLALead {
  id: string
  name: string
  phone: string
  owner: string | null
  deadline: string
  overdue_hours: number
}

export interface EngineDecision {
  action: "call" | "sms" | "whatsapp" | "email" | "wait" | "no_action"
  channel: string | null
  reason: string
  confidence: number
  policy_checks: PolicyCheck[]
  suggested_template_id: string | null
}

export interface PolicyCheck {
  check: string
  passed: boolean
  reason: string | null
}

export interface Playbook {
  id: string
  name: string
  description: string
  priority: number
  trigger_type: "manual" | "auto"
  trigger_conditions: TriggerConditions
  steps: PlaybookStep[]
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface TriggerConditions {
  sources?: string[]
  tags?: string[]
  min_score?: number
  stages?: string[]
  countries?: string[]
}

export interface PlaybookStep {
  id: string
  order: number
  action_type: "call" | "sms" | "whatsapp" | "email" | "wait"
  channel: string | null
  template_id: string | null
  delay_minutes: number
}

export interface Handoff {
  id: string
  lead_id: string
  lead_name: string
  company: string | null
  from_user_id: string | null
  to_user_id: string | null
  priority: "urgent" | "high" | "medium" | "low"
  reason: string
  notes: string | null
  status: "pending" | "accepted" | "rejected"
  context: Record<string, any>
  sla_deadline: string | null
  created_at: string
  accepted_at: string | null
  rejected_at: string | null
}

export interface HandoffStats {
  pending_count: number
  overdue_count: number
  accepted_today: number
  avg_response_time_minutes: number
  priority_breakdown: {
    urgent: number
    high: number
    medium: number
    low: number
  }
}

export interface Asset {
  id: string
  asset_type: "template" | "objection" | "script" | "snippet"
  name: string
  description: string | null
  content: string
  language: string
  channel: "call" | "sms" | "whatsapp" | "email" | null
  tags: string[]
  variables: string[]
  usage_count: number
  created_at: string
  updated_at: string
}

export interface AssetStats {
  total_by_type: {
    template: number
    objection: number
    script: number
    snippet: number
  }
  most_used: Array<{
    id: string
    name: string
    usage_count: number
  }>
}

export interface QuietHours {
  id: string
  name: string
  country: string | null
  timezone: string
  start_time: string
  end_time: string
  days_of_week: number[]
  is_active: boolean
}

export interface AttemptLimit {
  id: string
  channel: "call" | "sms" | "whatsapp" | "email"
  max_attempts_per_day: number
  max_attempts_total: number
  cooldown_minutes: number
}

export interface RoutingRule {
  id: string
  name: string
  description: string | null
  priority: number
  conditions: TriggerConditions
  action_type: "assign_user" | "assign_pool" | "round_robin" | "least_loaded"
  action_params: Record<string, any>
  is_active: boolean
  created_at: string
}

export interface SLAConfig {
  id: string
  name: string
  description: string | null
  conditions: TriggerConditions | null
  response_time_minutes: number
  escalation_time_minutes: number | null
  auto_reassign: boolean
  is_active: boolean
}
