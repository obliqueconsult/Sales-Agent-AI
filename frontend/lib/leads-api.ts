import { api } from "./api"
import type { Lead, LeadStatus } from "@/types/lead"
import type { PaginatedResponse } from "./pagination-utils"

export type LeadsResponse = PaginatedResponse<Lead>

export const leadsApi = {
  async getLeads(params?: {
    page?: number
    page_size?: number
    status?: LeadStatus
    source?: string
    search?: string
  }): Promise<LeadsResponse> {
    const queryParams = new URLSearchParams()
    if (params?.page) queryParams.set("page", params.page.toString())
    if (params?.page_size) queryParams.set("page_size", params.page_size.toString())
    if (params?.status) queryParams.set("status", params.status)
    if (params?.source) queryParams.set("source", params.source)
    if (params?.search) queryParams.set("search", params.search)

    const url = `/api/leads${queryParams.toString() ? `?${queryParams.toString()}` : ""}`
    console.log("[v0] Fetching leads from:", url)

    const response = await api.get<LeadsResponse>(url)
    console.log("[v0] Leads response:", response)
    return response
  },

  // Get single lead by ID
  async getLead(id: string): Promise<Lead> {
    console.log("[v0] Fetching lead:", id)
    const response = await api.get<{ success: boolean; lead: Lead }>(`/api/leads/${id}`)
    console.log("[v0] Lead detail response:", response)

    // Extract lead from the wrapper object
    if (response && typeof response === "object" && "lead" in response) {
      return response.lead
    }

    // Fallback: if response is already a lead object
    return response as Lead
  },

  // Create new lead
  async createLead(data: Partial<Lead>): Promise<Lead> {
    return api.post<Lead>("/api/leads", data)
  },

  // Update lead
  async updateLead(id: string, data: Partial<Lead>): Promise<Lead> {
    return api.put<Lead>(`/api/leads/${id}`, data)
  },

  // Delete lead
  async deleteLead(id: string): Promise<void> {
    return api.delete(`/api/leads/${id}`)
  },

  // Bulk delete leads
  async bulkDeleteLeads(ids: string[]): Promise<void> {
    return api.post("/api/leads/bulk-delete", { ids })
  },

  // Import leads
  async importLeads(file: File): Promise<{ imported: number; failed: number }> {
    const formData = new FormData()
    formData.append("file", file)
    return api.post("/api/leads/import", formData)
  },
}
