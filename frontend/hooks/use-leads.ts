"use client"

import useSWR from "swr"
import type { Lead, LeadStatus, LeadSource } from "@/types/lead"
import { api } from "@/lib/api"

export interface LeadsListParams {
  page?: number
  perPage?: number
  q?: string
  status?: LeadStatus
  source?: LeadSource
  ownerId?: number
  tags?: string[]
  createdFrom?: string
  createdTo?: string
  lastContactedFrom?: string
  lastContactedTo?: string
  scoreMin?: number
  scoreMax?: number
  sortBy?: string
  sortOrder?: "asc" | "desc"
}

export interface LeadsListResponse {
  leads: Lead[]
  total: number
  hasMore: boolean
  limit: number
  offset: number
}

export function useLeads(params: LeadsListParams = {}) {
  const queryKey = ["leads", params]

  return useSWR<LeadsListResponse>(
    queryKey,
    async () => {
      console.log("[v0] useLeads: Fetching leads with params:", params)

      try {
        const offset = ((params.page || 1) - 1) * (params.perPage || 50)
        const limit = params.perPage || 50

        const queryParams = new URLSearchParams({
          offset: offset.toString(),
          limit: limit.toString(),
          ...(params.q && { q: params.q }),
          ...(params.status && { status: params.status }),
          ...(params.source && { source: params.source }),
          ...(params.ownerId && { owner_id: params.ownerId.toString() }),
          ...(params.sortBy && { sort_by: params.sortBy }),
          ...(params.sortOrder && { sort_order: params.sortOrder }),
        })

        const url = `/api/leads?${queryParams}`
        console.log("[v0] useLeads: Calling API:", url)

        const response = await api.get<{
          success: boolean
          items: Lead[]
          total: number
          limit: number
          offset: number
          has_more: boolean
        }>(url)

        console.log("[v0] useLeads: API response:", {
          itemsCount: response.items?.length,
          total: response.total,
          success: response.success,
        })

        return {
          leads: response.items,
          total: response.total,
          hasMore: response.has_more,
          limit: response.limit,
          offset: response.offset,
        }
      } catch (error) {
        console.error("[v0] useLeads: Error fetching leads:", error)
        throw error
      }
    },
    {
      refreshInterval: 30000,
      revalidateOnFocus: true,
      dedupingInterval: 5000,
      onError: (err) => {
        console.error("[v0] useLeads: SWR error:", err)
      },
    },
  )
}

export function useLead(leadId: string | null) {
  return useSWR<Lead>(
    leadId ? ["lead", leadId] : null,
    async () => {
      const response = await api.get<{ success: boolean; lead: Lead }>(`/api/leads/${leadId}`)
      return response.lead
    },
    {
      revalidateOnFocus: true,
    },
  )
}

export interface LeadActivity {
  id: number
  lead_id: string
  activity_type: string
  payload: Record<string, any> | null
  created_at: string
  created_by: number | null
  created_by_name: string | null
}

export function useLeadActivities(leadId: string | null) {
  return useSWR<LeadActivity[]>(leadId ? ["lead-activities", leadId] : null, async () => {
    const response = await api.get<{
      success: boolean
      items: LeadActivity[]
      total: number
    }>(`/api/leads/${leadId}/activities`)
    return response.items
  })
}

export interface EngineStats {
  period_days: number
  total_runs: number
  avg_execution_time_ms: number
  hot_leads_count: number
  sla_compliance: number
  decisions_by_action: Record<string, number>
  maturity_stages: Record<string, number>
  conversion_funnel: Array<{
    stage: string
    count: number
    rate: number
  }>
  breached_slas: Array<{
    lead_id: string
    name: string
    owner: number | null
    breach_time: string
    severity: "low" | "medium" | "high"
  }>
}

export function useEngineStats(days = 7) {
  return useSWR<EngineStats>(
    ["engine-stats", days],
    async () => {
      const response = await api.get<{ success: boolean } & EngineStats>(`/api/leads/engine/stats?days=${days}`)
      return response
    },
    {
      refreshInterval: 60000,
    },
  )
}
