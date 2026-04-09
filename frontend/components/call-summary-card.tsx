"use client"

import type React from "react"

import { useState } from "react"
import { Card } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { apiFetch } from "@/lib/api"
import { useToast } from "@/hooks/use-toast"
import {
  FileText,
  ChevronDown,
  ChevronRight,
  Copy,
  RefreshCw,
  Sparkles,
  Target,
  AlertTriangle,
  ListChecks,
  MessageSquare,
  HelpCircle,
  Handshake,
  Flame,
  ThermometerSun,
  Snowflake,
  HelpCircleIcon,
  TrendingUp,
  TrendingDown,
  Minus,
} from "lucide-react"
import { cn } from "@/lib/utils"

// Types
interface CallSummary {
  call_sid: string
  has_summary: boolean
  summary: string
  key_points: string[]
  customer_needs: string[]
  objections: string[]
  next_steps: string[]
  sentiment_summary: "positive" | "neutral" | "negative"
  interest_level: "hot" | "warm" | "cold" | "unknown"
  topics_discussed: string[]
  customer_questions: string[]
  commitments_made: string[]
  generated_at: string
}

interface CallSummaryCardProps {
  callSid: string
  backendUrl: string
  initialSummary?: CallSummary | null
  onSummaryGenerated?: (summary: CallSummary) => void
}

// Interest level config
const INTEREST_CONFIG = {
  hot: { color: "bg-red-100 text-red-700 border-red-200", icon: Flame, label: "Hot Lead" },
  warm: { color: "bg-orange-100 text-orange-700 border-orange-200", icon: ThermometerSun, label: "Warm" },
  cold: { color: "bg-blue-100 text-blue-700 border-blue-200", icon: Snowflake, label: "Cold" },
  unknown: { color: "bg-slate-100 text-slate-700 border-slate-200", icon: HelpCircleIcon, label: "Unknown" },
}

// Sentiment config
const SENTIMENT_CONFIG = {
  positive: { color: "bg-emerald-100 text-emerald-700", icon: TrendingUp, label: "Positive" },
  neutral: { color: "bg-slate-100 text-slate-700", icon: Minus, label: "Neutral" },
  negative: { color: "bg-red-100 text-red-700", icon: TrendingDown, label: "Negative" },
}

export function CallSummaryCard({ callSid, backendUrl, initialSummary, onSummaryGenerated }: CallSummaryCardProps) {
  const [summary, setSummary] = useState<CallSummary | null>(initialSummary || null)
  const [loading, setLoading] = useState(false)
  const [generating, setGenerating] = useState(false)
  const [expandedSections, setExpandedSections] = useState<string[]>(["summary"])

  const { toast } = useToast()

  const loadSummary = async () => {
    if (!backendUrl || !callSid) return
    setLoading(true)
    try {
      const response = await apiFetch(`${backendUrl}/api/calls/${callSid}/summary`)
      const data = await response.json()
      if (data.has_summary) {
        setSummary(data)
      }
    } catch (error) {
      console.error("Failed to load summary:", error)
    } finally {
      setLoading(false)
    }
  }

  const generateSummary = async () => {
    if (!backendUrl || !callSid) return
    setGenerating(true)
    try {
      const response = await apiFetch(`${backendUrl}/api/calls/${callSid}/summary`, {
        method: "POST",
      })
      const data = await response.json()
      setSummary(data)
      onSummaryGenerated?.(data)
      toast({
        title: "Summary Generated",
        description: "AI summary has been created for this call.",
      })
    } catch (error) {
      toast({
        title: "Generation Failed",
        description: "Could not generate summary. Please try again.",
        variant: "destructive",
      })
    } finally {
      setGenerating(false)
    }
  }

  const copyToClipboard = () => {
    if (!summary) return
    const text = `
Call Summary
============
${summary.summary}

Key Points:
${summary.key_points?.map((p) => `- ${p}`).join("\n") || "None"}

Customer Needs:
${summary.customer_needs?.map((n) => `- ${n}`).join("\n") || "None"}

Objections:
${summary.objections?.map((o) => `- ${o}`).join("\n") || "None"}

Next Steps:
${summary.next_steps?.map((s) => `- ${s}`).join("\n") || "None"}

Interest Level: ${summary.interest_level || "Unknown"}
Sentiment: ${summary.sentiment_summary || "Unknown"}
    `.trim()

    navigator.clipboard.writeText(text)
    toast({
      title: "Copied to Clipboard",
      description: "Summary has been copied to your clipboard.",
    })
  }

  const toggleSection = (section: string) => {
    setExpandedSections((prev) => (prev.includes(section) ? prev.filter((s) => s !== section) : [...prev, section]))
  }

  const SectionHeader = ({
    section,
    icon: Icon,
    title,
    count,
  }: {
    section: string
    icon: React.ElementType
    title: string
    count?: number
  }) => (
    <CollapsibleTrigger
      className="flex items-center justify-between w-full py-2 px-3 rounded-lg hover:bg-slate-50 transition-colors"
      onClick={() => toggleSection(section)}
    >
      <div className="flex items-center gap-2">
        <Icon className="w-4 h-4 text-slate-500" />
        <span className="text-sm font-medium text-slate-700">{title}</span>
        {count !== undefined && count > 0 && (
          <Badge variant="secondary" className="text-[10px] h-5">
            {count}
          </Badge>
        )}
      </div>
      {expandedSections.includes(section) ? (
        <ChevronDown className="w-4 h-4 text-slate-400" />
      ) : (
        <ChevronRight className="w-4 h-4 text-slate-400" />
      )}
    </CollapsibleTrigger>
  )

  // No summary yet
  if (!summary && !loading) {
    return (
      <Card className="p-6 border-dashed border-slate-300 bg-slate-50/50">
        <div className="text-center">
          <FileText className="w-10 h-10 text-slate-300 mx-auto mb-3" />
          <h4 className="text-sm font-medium text-slate-900 mb-1">No Summary Available</h4>
          <p className="text-xs text-slate-500 mb-4">Generate an AI-powered summary for this call</p>
          <Button onClick={generateSummary} disabled={generating} size="sm">
            {generating ? (
              <>
                <RefreshCw className="w-4 h-4 mr-1 animate-spin" />
                Generating...
              </>
            ) : (
              <>
                <Sparkles className="w-4 h-4 mr-1" />
                Generate Summary
              </>
            )}
          </Button>
        </div>
      </Card>
    )
  }

  if (loading) {
    return (
      <Card className="p-6 animate-pulse">
        <div className="h-4 bg-slate-200 rounded w-32 mb-4" />
        <div className="h-20 bg-slate-200 rounded mb-4" />
        <div className="h-4 bg-slate-200 rounded w-48" />
      </Card>
    )
  }

  const interestConfig = INTEREST_CONFIG[summary?.interest_level || "unknown"]
  const sentimentConfig = SENTIMENT_CONFIG[summary?.sentiment_summary || "neutral"]
  const InterestIcon = interestConfig.icon
  const SentimentIcon = sentimentConfig.icon

  return (
    <Card className="overflow-hidden border-slate-200">
      {/* Header */}
      <div className="px-4 py-3 bg-gradient-to-r from-indigo-50 to-purple-50 border-b border-slate-100">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-indigo-500" />
            <h4 className="text-sm font-semibold text-slate-900">AI Summary</h4>
          </div>
          <div className="flex items-center gap-2">
            <Badge variant="outline" className={cn("text-[10px]", interestConfig.color)}>
              <InterestIcon className="w-3 h-3 mr-1" />
              {interestConfig.label}
            </Badge>
            <Badge variant="outline" className={cn("text-[10px]", sentimentConfig.color)}>
              <SentimentIcon className="w-3 h-3 mr-1" />
              {sentimentConfig.label}
            </Badge>
          </div>
        </div>
      </div>

      {/* Content */}
      <div className="p-4 space-y-2">
        {/* Executive Summary */}
        <Collapsible open={expandedSections.includes("summary")}>
          <SectionHeader section="summary" icon={FileText} title="Executive Summary" />
          <CollapsibleContent className="px-3 pb-3">
            <p className="text-sm text-slate-600 leading-relaxed">{summary?.summary || "No summary available"}</p>
          </CollapsibleContent>
        </Collapsible>

        {/* Key Points */}
        {summary?.key_points && summary.key_points.length > 0 && (
          <Collapsible open={expandedSections.includes("key_points")}>
            <SectionHeader section="key_points" icon={Target} title="Key Points" count={summary.key_points.length} />
            <CollapsibleContent className="px-3 pb-3">
              <ul className="space-y-1.5">
                {summary.key_points.map((point, idx) => (
                  <li key={idx} className="flex items-start gap-2 text-sm text-slate-600">
                    <span className="w-1.5 h-1.5 rounded-full bg-indigo-400 mt-1.5 flex-shrink-0" />
                    {point}
                  </li>
                ))}
              </ul>
            </CollapsibleContent>
          </Collapsible>
        )}

        {/* Customer Needs */}
        {summary?.customer_needs && summary.customer_needs.length > 0 && (
          <Collapsible open={expandedSections.includes("needs")}>
            <SectionHeader section="needs" icon={Target} title="Customer Needs" count={summary.customer_needs.length} />
            <CollapsibleContent className="px-3 pb-3">
              <ul className="space-y-1.5">
                {summary.customer_needs.map((need, idx) => (
                  <li key={idx} className="flex items-start gap-2 text-sm text-slate-600">
                    <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 mt-1.5 flex-shrink-0" />
                    {need}
                  </li>
                ))}
              </ul>
            </CollapsibleContent>
          </Collapsible>
        )}

        {/* Objections */}
        {summary?.objections && summary.objections.length > 0 && (
          <Collapsible open={expandedSections.includes("objections")}>
            <SectionHeader
              section="objections"
              icon={AlertTriangle}
              title="Objections"
              count={summary.objections.length}
            />
            <CollapsibleContent className="px-3 pb-3">
              <ul className="space-y-1.5">
                {summary.objections.map((objection, idx) => (
                  <li key={idx} className="flex items-start gap-2 text-sm text-slate-600">
                    <span className="w-1.5 h-1.5 rounded-full bg-amber-400 mt-1.5 flex-shrink-0" />
                    {objection}
                  </li>
                ))}
              </ul>
            </CollapsibleContent>
          </Collapsible>
        )}

        {/* Next Steps */}
        {summary?.next_steps && summary.next_steps.length > 0 && (
          <Collapsible open={expandedSections.includes("next_steps")}>
            <SectionHeader
              section="next_steps"
              icon={ListChecks}
              title="Next Steps"
              count={summary.next_steps.length}
            />
            <CollapsibleContent className="px-3 pb-3">
              <ul className="space-y-1.5">
                {summary.next_steps.map((step, idx) => (
                  <li key={idx} className="flex items-start gap-2 text-sm text-slate-600">
                    <span className="w-5 h-5 rounded-full bg-indigo-100 text-indigo-600 flex items-center justify-center text-[10px] font-bold flex-shrink-0">
                      {idx + 1}
                    </span>
                    {step}
                  </li>
                ))}
              </ul>
            </CollapsibleContent>
          </Collapsible>
        )}

        {/* Customer Questions */}
        {summary?.customer_questions && summary.customer_questions.length > 0 && (
          <Collapsible open={expandedSections.includes("questions")}>
            <SectionHeader
              section="questions"
              icon={HelpCircle}
              title="Customer Questions"
              count={summary.customer_questions.length}
            />
            <CollapsibleContent className="px-3 pb-3">
              <ul className="space-y-1.5">
                {summary.customer_questions.map((question, idx) => (
                  <li key={idx} className="flex items-start gap-2 text-sm text-slate-600">
                    <HelpCircle className="w-4 h-4 text-purple-400 flex-shrink-0 mt-0.5" />
                    {question}
                  </li>
                ))}
              </ul>
            </CollapsibleContent>
          </Collapsible>
        )}

        {/* Commitments Made */}
        {summary?.commitments_made && summary.commitments_made.length > 0 && (
          <Collapsible open={expandedSections.includes("commitments")}>
            <SectionHeader
              section="commitments"
              icon={Handshake}
              title="Commitments Made"
              count={summary.commitments_made.length}
            />
            <CollapsibleContent className="px-3 pb-3">
              <ul className="space-y-1.5">
                {summary.commitments_made.map((commitment, idx) => (
                  <li key={idx} className="flex items-start gap-2 text-sm text-slate-600">
                    <Handshake className="w-4 h-4 text-emerald-400 flex-shrink-0 mt-0.5" />
                    {commitment}
                  </li>
                ))}
              </ul>
            </CollapsibleContent>
          </Collapsible>
        )}

        {/* Topics */}
        {summary?.topics_discussed && summary.topics_discussed.length > 0 && (
          <Collapsible open={expandedSections.includes("topics")}>
            <SectionHeader
              section="topics"
              icon={MessageSquare}
              title="Topics Discussed"
              count={summary.topics_discussed.length}
            />
            <CollapsibleContent className="px-3 pb-3">
              <div className="flex flex-wrap gap-1.5">
                {summary.topics_discussed.map((topic, idx) => (
                  <Badge key={idx} variant="secondary" className="text-xs">
                    {topic}
                  </Badge>
                ))}
              </div>
            </CollapsibleContent>
          </Collapsible>
        )}
      </div>

      {/* Footer Actions */}
      <div className="px-4 py-3 bg-slate-50 border-t border-slate-100 flex items-center justify-between">
        <p className="text-[10px] text-slate-400">
          Generated {summary?.generated_at ? new Date(summary.generated_at).toLocaleString() : "N/A"}
        </p>
        <div className="flex items-center gap-2">
          <Button variant="ghost" size="sm" onClick={copyToClipboard} className="h-7 text-xs">
            <Copy className="w-3 h-3 mr-1" />
            Copy
          </Button>
          <Button variant="ghost" size="sm" onClick={generateSummary} disabled={generating} className="h-7 text-xs">
            <RefreshCw className={cn("w-3 h-3 mr-1", generating && "animate-spin")} />
            Regenerate
          </Button>
        </div>
      </div>
    </Card>
  )
}

// Summary Insights Badges Component
export function SummaryInsightsBadges({
  interestLevel,
  sentiment,
  objectionCount,
}: {
  interestLevel?: string
  sentiment?: string
  objectionCount?: number
}) {
  const interestConfig = INTEREST_CONFIG[(interestLevel as keyof typeof INTEREST_CONFIG) || "unknown"]
  const sentimentConfig = SENTIMENT_CONFIG[(sentiment as keyof typeof SENTIMENT_CONFIG) || "neutral"]
  const InterestIcon = interestConfig.icon
  const SentimentIcon = sentimentConfig.icon

  return (
    <div className="flex items-center gap-2">
      <Badge variant="outline" className={cn("text-[10px]", interestConfig.color)}>
        <InterestIcon className="w-3 h-3 mr-1" />
        {interestConfig.label}
      </Badge>
      <Badge variant="outline" className={cn("text-[10px]", sentimentConfig.color)}>
        <SentimentIcon className="w-3 h-3 mr-1" />
        {sentimentConfig.label}
      </Badge>
      {objectionCount !== undefined && objectionCount > 0 && (
        <Badge variant="outline" className="text-[10px] bg-amber-50 text-amber-700 border-amber-200">
          <AlertTriangle className="w-3 h-3 mr-1" />
          {objectionCount} objection{objectionCount > 1 ? "s" : ""}
        </Badge>
      )}
    </div>
  )
}

// Batch Summarize Button Component
export function BatchSummarizeButton({ backendUrl, onComplete }: { backendUrl: string; onComplete?: () => void }) {
  const [loading, setLoading] = useState(false)
  const { toast } = useToast()

  const handleBatchSummarize = async () => {
    setLoading(true)
    try {
      const response = await apiFetch(`${backendUrl}/api/calls/batch-summarize?limit=20`, {
        method: "POST",
      })
      const data = await response.json()
      toast({
        title: "Batch Processing Complete",
        description: data.message || `Processed ${data.processed} calls, ${data.successful} successful`,
      })
      onComplete?.()
    } catch (error) {
      toast({
        title: "Batch Processing Failed",
        description: "Could not process summaries. Please try again.",
        variant: "destructive",
      })
    } finally {
      setLoading(false)
    }
  }

  return (
    <Button onClick={handleBatchSummarize} disabled={loading} variant="outline" size="sm">
      {loading ? (
        <>
          <RefreshCw className="w-4 h-4 mr-1 animate-spin" />
          Processing...
        </>
      ) : (
        <>
          <Sparkles className="w-4 h-4 mr-1" />
          Batch Generate Summaries
        </>
      )}
    </Button>
  )
}
