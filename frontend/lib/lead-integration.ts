import type { Lead, LeadStatus } from "@/types/lead"
import type { CallSummary } from "@/components/call-summary-card"
import { mockLeads } from "@/lib/mock-leads"

export interface LeadUpdateFromCall {
  leadId: string
  status?: LeadStatus
  score?: number
  notes?: string
  nextFollowUp?: Date
  tags?: string[]
}

export async function updateLeadFromCallSummary(
  phone: string,
  callSummary: CallSummary,
  callDuration: number,
): Promise<LeadUpdateFromCall | null> {
  console.log("[v0] Updating lead from call summary for phone:", phone)

  // Find lead by phone number
  const lead = mockLeads.find((l) => l.phone === phone)

  if (!lead) {
    console.log("[v0] No lead found for phone:", phone)
    return null
  }

  // Determine new status based on call summary
  let newStatus: LeadStatus = lead.status
  let newScore = lead.score || 50
  const newTags = [...(lead.tags || [])]

  // Update based on interest level
  if (callSummary.interest_level === "hot") {
    newStatus = "qualified"
    newScore = Math.max(newScore, 80)
    if (!newTags.includes("hot-lead")) newTags.push("hot-lead")
  } else if (callSummary.interest_level === "warm") {
    if (lead.status === "new" || lead.status === "contacted") {
      newStatus = "nurturing"
    }
    newScore = Math.max(newScore, 60)
  } else if (callSummary.interest_level === "cold") {
    if (callDuration < 60) {
      // Very short call, likely not interested
      newStatus = "unqualified"
      newScore = Math.min(newScore, 30)
    }
  }

  // Update based on sentiment
  if (callSummary.sentiment_summary === "positive") {
    newScore += 10
    if (callSummary.next_steps && callSummary.next_steps.length > 0) {
      newStatus = "qualified"
    }
  } else if (callSummary.sentiment_summary === "negative") {
    newScore -= 15
    if (callSummary.objections && callSummary.objections.length > 2) {
      newStatus = "unqualified"
    }
  }

  // Cap score between 0-100
  newScore = Math.max(0, Math.min(100, newScore))

  // Determine next follow-up
  let nextFollowUp: Date | undefined
  if (callSummary.next_steps && callSummary.next_steps.length > 0) {
    // If there are next steps, follow up in 2-3 days
    nextFollowUp = new Date(Date.now() + (2 + Math.random()) * 24 * 60 * 60 * 1000)
  } else if (callSummary.interest_level === "warm" || callSummary.interest_level === "hot") {
    // Follow up in a week for warm/hot leads
    nextFollowUp = new Date(Date.now() + 7 * 24 * 60 * 60 * 1000)
  }

  // Generate notes from summary
  const notes = generateNotesFromSummary(callSummary, callDuration)

  const update: LeadUpdateFromCall = {
    leadId: lead.id,
    status: newStatus,
    score: newScore,
    notes,
    nextFollowUp,
    tags: newTags,
  }

  console.log("[v0] Lead update payload:", update)

  // TODO: Call backend API to update lead
  // await api.patch(`/leads/${lead.id}`, update)

  return update
}

function generateNotesFromSummary(summary: CallSummary, duration: number): string {
  const parts: string[] = []

  parts.push(`Call completed (${Math.floor(duration / 60)}m ${duration % 60}s)`)
  parts.push(`Interest: ${summary.interest_level}, Sentiment: ${summary.sentiment_summary}`)

  if (summary.key_points && summary.key_points.length > 0) {
    parts.push(`\nKey Points:\n${summary.key_points.map((p) => `- ${p}`).join("\n")}`)
  }

  if (summary.customer_needs && summary.customer_needs.length > 0) {
    parts.push(`\nNeeds:\n${summary.customer_needs.map((n) => `- ${n}`).join("\n")}`)
  }

  if (summary.objections && summary.objections.length > 0) {
    parts.push(`\nObjections:\n${summary.objections.map((o) => `- ${o}`).join("\n")}`)
  }

  if (summary.next_steps && summary.next_steps.length > 0) {
    parts.push(`\nNext Steps:\n${summary.next_steps.map((s) => `- ${s}`).join("\n")}`)
  }

  return parts.join("\n")
}

export function findLeadByPhone(phone: string): Lead | undefined {
  return mockLeads.find((lead) => lead.phone === phone)
}
