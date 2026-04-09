import type { LeadStatus } from "@/types/lead"

export interface CallAnalysisResult {
  success: boolean
  sentiment: "positive" | "neutral" | "negative"
  keyPoints: string[]
  suggestedStatus: LeadStatus
  suggestedScore: number
  followUpRequired: boolean
  followUpDate?: Date
  notes: string
}

export async function analyzeCallAndUpdateLead(
  leadId: string,
  callId: string,
  transcript: string,
  duration: number,
): Promise<CallAnalysisResult> {
  console.log("[v0] Analyzing call for lead:", leadId)

  // This would call your AI backend for analysis
  // For now, using mock analysis based on keywords

  const transcriptLower = transcript.toLowerCase()

  // Sentiment analysis
  const positiveKeywords = ["interested", "yes", "definitely", "sounds good", "tell me more"]
  const negativeKeywords = ["not interested", "no", "busy", "don't call", "remove me"]

  const positiveCount = positiveKeywords.filter((kw) => transcriptLower.includes(kw)).length
  const negativeCount = negativeKeywords.filter((kw) => transcriptLower.includes(kw)).length

  let sentiment: CallAnalysisResult["sentiment"] = "neutral"
  if (positiveCount > negativeCount) sentiment = "positive"
  else if (negativeCount > positiveCount) sentiment = "negative"

  // Extract key points
  const keyPoints: string[] = []
  if (transcriptLower.includes("budget")) keyPoints.push("Discussed budget")
  if (transcriptLower.includes("timeline")) keyPoints.push("Discussed timeline")
  if (transcriptLower.includes("decision maker")) keyPoints.push("Identified decision maker")
  if (transcriptLower.includes("competitor")) keyPoints.push("Mentioned competitor")

  // Determine suggested status
  let suggestedStatus: LeadStatus = "contacted"
  let suggestedScore = 50
  let followUpRequired = false
  let followUpDate: Date | undefined

  if (sentiment === "positive") {
    if (transcriptLower.includes("meeting") || transcriptLower.includes("demo")) {
      suggestedStatus = "qualified"
      suggestedScore = 75
      followUpRequired = true
      followUpDate = new Date(Date.now() + 2 * 24 * 60 * 60 * 1000) // 2 days
    } else {
      suggestedStatus = "nurturing"
      suggestedScore = 60
      followUpRequired = true
      followUpDate = new Date(Date.now() + 7 * 24 * 60 * 60 * 1000) // 1 week
    }
  } else if (sentiment === "negative") {
    if (transcriptLower.includes("never") || transcriptLower.includes("remove")) {
      suggestedStatus = "disqualified"
      suggestedScore = 10
    } else {
      suggestedStatus = "unqualified"
      suggestedScore = 25
      followUpRequired = true
      followUpDate = new Date(Date.now() + 30 * 24 * 60 * 60 * 1000) // 30 days
    }
  }

  // Generate notes
  const notes = `Call completed (${Math.floor(duration / 60)}m ${duration % 60}s). Sentiment: ${sentiment}. ${keyPoints.join(". ")}`

  const result: CallAnalysisResult = {
    success: duration > 30, // Consider successful if call lasted > 30 seconds
    sentiment,
    keyPoints,
    suggestedStatus,
    suggestedScore,
    followUpRequired,
    followUpDate,
    notes,
  }

  console.log("[v0] Call analysis result:", result)

  // Update lead in backend
  await updateLeadFromCallAnalysis(leadId, result)

  return result
}

async function updateLeadFromCallAnalysis(leadId: string, analysis: CallAnalysisResult): Promise<void> {
  console.log("[v0] Updating lead from call analysis:", leadId)

  // This would call your backend API
  // For now, just logging

  const updatePayload = {
    status: analysis.suggestedStatus,
    score: analysis.suggestedScore,
    last_contacted: new Date().toISOString(),
    notes: analysis.notes,
  }

  console.log("[v0] Lead update payload:", updatePayload)

  // TODO: Implement actual API call
  // await api.patch(`/leads/${leadId}`, updatePayload)
}
