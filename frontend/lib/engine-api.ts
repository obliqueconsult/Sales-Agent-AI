import { api } from "./api"
import type {
  FunnelStage,
  SLACompliance,
  BreachedSLALead,
  EngineDecision,
  Playbook,
  PlaybookStep,
  Handoff,
  Asset,
  AssetStats,
  QuietHours,
  AttemptLimit,
  RoutingRule,
  SLAConfig,
  PolicyCheck,
} from "@/types/engine"

export const engineApi = {
  // Engine Dashboard
  async getStats(days = 7) {
    const response = await api.get(`/api/leads/engine/stats?days=${days}`)
    // Backend returns { success: true, ...stats }
    return response.success ? response : null
  },

  async getFunnel(days = 30): Promise<FunnelStage[]> {
    const response = await api.get(`/api/leads/reports/funnel?days=${days}`)
    return response.data
  },

  async getSLACompliance(days = 30): Promise<SLACompliance> {
    const response = await api.get(`/api/leads/reports/sla-compliance?days=${days}`)
    return response.data
  },

  async getBreachedSLA(limit = 10): Promise<BreachedSLALead[]> {
    const response = await api.get(`/api/leads/sla/breached?limit=${limit}`)
    return response.data
  },

  async processLead(leadId: string): Promise<EngineDecision> {
    const response = await api.post(`/api/leads/engine/process/${leadId}`)
    return response.data
  },

  async executeLead(leadId: string): Promise<{ success: boolean }> {
    const response = await api.post(`/api/leads/engine/execute/${leadId}`)
    return response.data
  },

  // Playbooks
  async getPlaybooks() {
    const response = await api.get("/api/leads/playbooks")
    // Backend returns { success: true, items: [...], total: number }
    return response.success ? response.items : []
  },

  async createPlaybook(data: Partial<Playbook>): Promise<Playbook> {
    const response = await api.post("/api/leads/playbooks", data)
    return response.data
  },

  async updatePlaybook(id: string, data: Partial<Playbook>): Promise<Playbook> {
    const response = await api.patch(`/api/leads/playbooks/${id}`, data)
    return response.data
  },

  async deletePlaybook(id: string): Promise<void> {
    await api.delete(`/api/leads/playbooks/${id}`)
  },

  async addPlaybookStep(playbookId: string, step: Partial<PlaybookStep>): Promise<PlaybookStep> {
    const response = await api.post(`/api/leads/playbooks/${playbookId}/steps`, step)
    return response.data
  },

  async assignPlaybook(leadId: string, playbookId: string): Promise<void> {
    await api.post(`/api/leads/${leadId}/assign-playbook`, { playbook_id: playbookId })
  },

  // Handoffs
  async getHandoffStats() {
    const response = await api.get("/api/leads/handoffs/stats")
    // Backend returns { success: true, pending: number, ... }
    return response.success ? response : null
  },

  async getHandoffs(status?: string, priority?: string, limit = 50, offset = 0) {
    const params = new URLSearchParams()
    if (status) params.append("status", status)
    if (priority) params.append("priority", priority)
    params.append("limit", String(limit))
    params.append("offset", String(offset))

    const response = await api.get(`/api/leads/handoffs/inbox?${params.toString()}`)
    // Backend returns { success: true, items: [...], total: number }
    return response.success ? response.items : []
  },

  async createHandoff(data: {
    lead_id: string
    to_user_id?: string
    priority: string
    reason: string
    notes?: string
  }): Promise<Handoff> {
    const response = await api.post("/api/leads/handoffs", data)
    return response.data
  },

  async acceptHandoff(id: string): Promise<void> {
    await api.post(`/api/leads/handoffs/${id}/accept`)
  },

  async rejectHandoff(id: string, reason: string): Promise<void> {
    await api.post(`/api/leads/handoffs/${id}/reject`, { reason })
  },

  // Assets
  async getAssets(filters?: {
    asset_type?: string
    channel?: string
    language?: string
    search?: string
    is_active?: boolean
  }) {
    const params = new URLSearchParams()
    if (filters?.asset_type) params.append("asset_type", filters.asset_type)
    if (filters?.channel) params.append("channel", filters.channel)
    if (filters?.language) params.append("language", filters.language)
    if (filters?.search) params.append("search", filters.search)
    if (filters?.is_active !== undefined) params.append("is_active", String(filters.is_active))

    const response = await api.get(`/api/leads/assets?${params.toString()}`)
    // Backend returns { success: true, items: [...], total: number }
    return response.success ? response.items : []
  },

  async getAssetStats(): Promise<AssetStats> {
    const response = await api.get("/api/leads/assets/stats")
    return response.data
  },

  async createAsset(data: Partial<Asset>): Promise<Asset> {
    const response = await api.post("/api/leads/assets", data)
    return response.data
  },

  async updateAsset(id: string, data: Partial<Asset>): Promise<Asset> {
    const response = await api.patch(`/api/leads/assets/${id}`, data)
    return response.data
  },

  async deleteAsset(id: string): Promise<void> {
    await api.delete(`/api/leads/assets/${id}`)
  },

  async renderAsset(id: string, variables: Record<string, string>): Promise<{ rendered: string }> {
    const response = await api.post(`/api/leads/assets/${id}/render`, variables)
    return response.data
  },

  // Policies
  async getQuietHours() {
    const response = await api.get("/api/leads/policies/quiet-hours")
    // Backend returns { success: true, configs: [...] }
    return response.success ? response.configs : []
  },

  async createQuietHours(data: Partial<QuietHours>): Promise<QuietHours> {
    const response = await api.post("/api/leads/policies/quiet-hours", data)
    return response.data
  },

  async updateQuietHours(id: string, data: Partial<QuietHours>): Promise<QuietHours> {
    const response = await api.patch(`/api/leads/policies/quiet-hours/${id}`, data)
    return response.data
  },

  async deleteQuietHours(id: string): Promise<void> {
    await api.delete(`/api/leads/policies/quiet-hours/${id}`)
  },

  async getAttemptLimits() {
    const response = await api.get("/api/leads/policies/attempt-limits")
    // Backend returns { success: true, limits: [...] }
    return response.success ? response.limits : []
  },

  async createAttemptLimit(data: Partial<AttemptLimit>): Promise<AttemptLimit> {
    const response = await api.post("/api/leads/policies/attempt-limits", data)
    return response.data
  },

  async checkPolicies(
    leadId: string,
    channel: string,
  ): Promise<{
    can_contact: boolean
    checks: PolicyCheck[]
  }> {
    const response = await api.post(`/api/leads/${leadId}/check-policies?channel=${channel}`)
    return response.data
  },

  // Lead Scores & Consent
  async updateScores(
    leadId: string,
    scores: {
      maturity_score?: number
      engagement_score?: number
      intent_score?: number
      budget_score?: number
      authority_score?: number
      timing_score?: number
    },
  ): Promise<void> {
    await api.post(`/api/leads/${leadId}/scores`, scores)
  },

  async updateConsent(leadId: string, consent: "pending" | "opted_in" | "opted_out"): Promise<void> {
    await api.post(`/api/leads/${leadId}/consent`, { consent })
  },

  async addToDNC(leadId: string): Promise<void> {
    await api.post(`/api/leads/${leadId}/dnc`)
  },

  async removeFromDNC(leadId: string): Promise<void> {
    await api.delete(`/api/leads/${leadId}/dnc`)
  },

  // Routing Rules
  async getRoutingRules() {
    const response = await api.get("/api/leads/routing-rules")
    // Backend returns { success: true, items: [...], total: number }
    return response.success ? response.items : []
  },

  async createRoutingRule(data: Partial<RoutingRule>): Promise<RoutingRule> {
    const response = await api.post("/api/leads/routing-rules", data)
    return response.data
  },

  async updateRoutingRule(id: string, data: Partial<RoutingRule>): Promise<RoutingRule> {
    const response = await api.patch(`/api/leads/routing-rules/${id}`, data)
    return response.data
  },

  async deleteRoutingRule(id: string): Promise<void> {
    await api.delete(`/api/leads/routing-rules/${id}`)
  },

  // SLA Configs
  async getSLAConfigs() {
    const response = await api.get("/api/leads/sla-configs")
    // Backend returns { success: true, items: [...], total: number }
    return response.success ? response.items : []
  },

  async createSLAConfig(data: Partial<SLAConfig>): Promise<SLAConfig> {
    const response = await api.post("/api/leads/sla-configs", data)
    return response.data
  },

  async updateSLAConfig(id: string, data: Partial<SLAConfig>): Promise<SLAConfig> {
    const response = await api.patch(`/api/leads/sla-configs/${id}`, data)
    return response.data
  },

  async deleteSLAConfig(id: string): Promise<void> {
    await api.delete(`/api/leads/sla-configs/${id}`)
  },
}
