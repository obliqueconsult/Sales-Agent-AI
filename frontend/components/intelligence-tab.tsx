"use client"

import type React from "react"

import { useState, useEffect, useCallback } from "react"
import { Card } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Progress } from "@/components/ui/progress"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { apiFetch } from "@/lib/api"
import { useToast } from "@/hooks/use-toast"
import {
  Brain,
  MessageSquare,
  AlertTriangle,
  CheckCircle,
  XCircle,
  Lightbulb,
  Target,
  BarChart3,
  ArrowRight,
  ChevronRight,
  RefreshCw,
  Volume2,
} from "lucide-react"
import { cn } from "@/lib/utils"

// Types
interface AggregateMetrics {
  period_days: number
  calls_analyzed: number
  successful_calls: number
  failed_calls: number
  overall_metrics: {
    avg_turns: number
    avg_talk_ratio: number
    avg_customer_message_length: number
    avg_questions_by_customer: number
    avg_questions_by_bot: number
    avg_objections: number
    avg_positive_signals: number
    avg_negative_signals: number
  }
  successful_call_patterns: {
    avg_turns: number
    avg_talk_ratio: number
    avg_customer_message_length: number
    avg_questions_by_customer: number
    avg_positive_signals: number
  }
  failed_call_patterns: {
    avg_turns: number
    avg_talk_ratio: number
    avg_customer_message_length: number
    avg_objections: number
    avg_negative_signals: number
  }
  insights: Array<string | { type: string; title: string; description: string }>
}

interface ObjectionData {
  type: string
  display_name: string
  count: number
  handled_successfully: number
  handling_rate: number
  examples: string[]
}

interface ObjectionAnalysis {
  period_days: number
  total_objections: number
  successfully_handled: number
  overall_handling_rate: number
  objection_breakdown: ObjectionData[]
  recommendations: string[]
}

interface PerformanceScore {
  total_calls: number
  avg_talk_ratio: number
  conversion_rate: number
  objection_handling_rate: number
  questions_per_call: number
  top_objections: Array<string | { type: string; count: number }>
  strengths: Array<string | { title: string; description: string }>
  improvements: Array<string | { title: string; description: string }>
}

interface CoachingRecommendation {
  category: string
  priority: "high" | "medium" | "low"
  recommendation: string
  current_value: number
  target_value: number
  improvement_tip: string
}

interface IntelligenceTabProps {
  backendUrl: string
}

// Priority colors
const PRIORITY_COLORS = {
  high: "bg-red-100 text-red-700 border-red-200",
  medium: "bg-amber-100 text-amber-700 border-amber-200",
  low: "bg-emerald-100 text-emerald-700 border-emerald-200",
}

// Category icons
const CATEGORY_ICONS: Record<string, React.ElementType> = {
  Listening: Volume2,
  "Objection Handling": AlertTriangle,
  Engagement: MessageSquare,
  Conversion: Target,
  default: Brain,
}

export function IntelligenceTab({ backendUrl }: IntelligenceTabProps) {
  const [periodDays, setPeriodDays] = useState("30")
  const [aggregateMetrics, setAggregateMetrics] = useState<AggregateMetrics | null>(null)
  const [objectionAnalysis, setObjectionAnalysis] = useState<ObjectionAnalysis | null>(null)
  const [performanceScore, setPerformanceScore] = useState<PerformanceScore | null>(null)
  const [coachingRecommendations, setCoachingRecommendations] = useState<CoachingRecommendation[]>([])
  const [loading, setLoading] = useState(true)
  const [activeTab, setActiveTab] = useState("overview")

  const { toast } = useToast()

  // Load all data
  const loadData = useCallback(async () => {
    if (!backendUrl) {
      console.log("[v0] Intelligence: No backend URL provided")
      return
    }

    console.log("[v0] Intelligence: Loading data for period:", periodDays, "days")
    setLoading(true)

    try {
      console.log("[v0] Intelligence: Fetching from:", backendUrl)

      const [aggregateRes, objectionsRes, performanceRes, coachingRes] = await Promise.all([
        apiFetch(`${backendUrl}/api/intelligence/aggregate?days=${periodDays}`)
          .then((r) => {
            console.log("[v0] Intelligence: Aggregate response status:", r.status)
            return r.json()
          })
          .catch((e) => {
            console.error("[v0] Intelligence: Aggregate fetch failed:", e)
            return null
          }),
        apiFetch(`${backendUrl}/api/intelligence/objections?days=${periodDays}`)
          .then((r) => {
            console.log("[v0] Intelligence: Objections response status:", r.status)
            return r.json()
          })
          .catch((e) => {
            console.error("[v0] Intelligence: Objections fetch failed:", e)
            return null
          }),
        apiFetch(`${backendUrl}/api/intelligence/performance?days=${periodDays}`)
          .then((r) => {
            console.log("[v0] Intelligence: Performance response status:", r.status)
            return r.json()
          })
          .catch((e) => {
            console.error("[v0] Intelligence: Performance fetch failed:", e)
            return null
          }),
        apiFetch(`${backendUrl}/api/intelligence/coaching?days=${periodDays}`)
          .then((r) => {
            console.log("[v0] Intelligence: Coaching response status:", r.status)
            return r.json()
          })
          .catch((e) => {
            console.error("[v0] Intelligence: Coaching fetch failed:", e)
            return null
          }),
      ])

      console.log("[v0] Intelligence: Aggregate data:", aggregateRes)
      console.log("[v0] Intelligence: Objections data:", objectionsRes)
      console.log("[v0] Intelligence: Performance data:", performanceRes)
      console.log("[v0] Intelligence: Coaching data:", coachingRes)

      setAggregateMetrics(aggregateRes)
      setObjectionAnalysis(objectionsRes)
      setPerformanceScore(performanceRes)
      setCoachingRecommendations(coachingRes?.recommendations || [])

      console.log("[v0] Intelligence: Data loaded successfully")
    } catch (error) {
      console.error("[v0] Intelligence: Failed to load data:", error)
    } finally {
      setLoading(false)
    }
  }, [backendUrl, periodDays])

  useEffect(() => {
    loadData()
  }, [loadData])

  const formatPercent = (value: number | undefined): string => {
    if (value === undefined || isNaN(value)) return "0%"
    return `${Math.round(value * 100)}%`
  }

  const formatNumber = (value: number | null | undefined): string => {
    if (value === null || value === undefined || isNaN(value)) return "0"
    return value.toFixed(1)
  }

  // Talk Ratio Gauge Component
  const TalkRatioGauge = ({ ratio, label }: { ratio: number; label: string }) => {
    const percent = Math.round((ratio || 0) * 100)
    const isIdeal = percent >= 40 && percent <= 50
    const isTooHigh = percent > 50

    return (
      <div className="text-center">
        <div className="relative w-24 h-24 mx-auto mb-2">
          <svg className="w-24 h-24 transform -rotate-90">
            <circle cx="48" cy="48" r="40" fill="none" stroke="#e2e8f0" strokeWidth="8" />
            <circle
              cx="48"
              cy="48"
              r="40"
              fill="none"
              stroke={isIdeal ? "#10b981" : isTooHigh ? "#f59e0b" : "#6366f1"}
              strokeWidth="8"
              strokeLinecap="round"
              strokeDasharray={`${percent * 2.51} 251`}
            />
          </svg>
          <div className="absolute inset-0 flex items-center justify-center">
            <span className="text-xl font-bold text-slate-900">{percent}%</span>
          </div>
        </div>
        <p className="text-xs text-slate-500">{label}</p>
        <p
          className={cn(
            "text-[10px] font-medium mt-0.5",
            isIdeal ? "text-emerald-600" : isTooHigh ? "text-amber-600" : "text-indigo-600",
          )}
        >
          {isIdeal ? "Ideal Range" : isTooHigh ? "Too High" : "Could Improve"}
        </p>
      </div>
    )
  }

  // Metric Comparison Card
  const MetricComparison = ({
    label,
    successValue,
    failedValue,
    unit = "",
    higherIsBetter = true,
  }: {
    label: string
    successValue: number
    failedValue: number
    unit?: string
    higherIsBetter?: boolean
  }) => {
    const diff = successValue - failedValue
    const isPositive = higherIsBetter ? diff > 0 : diff < 0

    return (
      <div className="flex items-center justify-between py-2 border-b border-slate-100 last:border-0">
        <span className="text-sm text-slate-600">{label}</span>
        <div className="flex items-center gap-4">
          <span className="text-sm font-medium text-emerald-600">
            {formatNumber(successValue)}
            {unit}
          </span>
          <ArrowRight className={cn("w-4 h-4", isPositive ? "text-emerald-500" : "text-red-500")} />
          <span className="text-sm font-medium text-red-600">
            {formatNumber(failedValue)}
            {unit}
          </span>
        </div>
      </div>
    )
  }

  // Objection Bar Chart
  const ObjectionBar = ({ objection }: { objection: ObjectionData }) => {
    const rate = objection.handling_rate || 0
    const barColor = rate >= 50 ? "bg-emerald-500" : rate >= 30 ? "bg-amber-500" : "bg-red-500"

    return (
      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <span className="text-sm font-medium text-slate-700">{objection.display_name}</span>
          <div className="flex items-center gap-2">
            <span className="text-xs text-slate-500">{objection.count} occurrences</span>
            <Badge
              variant="outline"
              className={cn(
                "text-[10px]",
                rate >= 50
                  ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                  : rate >= 30
                    ? "bg-amber-50 text-amber-700 border-amber-200"
                    : "bg-red-50 text-red-700 border-red-200",
              )}
            >
              {rate.toFixed(1)}% handled
            </Badge>
          </div>
        </div>
        <div className="h-2 bg-slate-100 rounded-full overflow-hidden">
          <div
            className={cn("h-full rounded-full transition-all", barColor)}
            style={{ width: `${Math.min(rate, 100)}%` }}
          />
        </div>
      </div>
    )
  }

  // Coaching Card
  const CoachingCard = ({ recommendation }: { recommendation: CoachingRecommendation }) => {
    const Icon = CATEGORY_ICONS[recommendation.category] || CATEGORY_ICONS.default
    const progress =
      recommendation.target_value > 0 ? (recommendation.current_value / recommendation.target_value) * 100 : 0

    return (
      <Card className="p-4 border-slate-200">
        <div className="flex items-start gap-3 mb-3">
          <div
            className={cn(
              "w-10 h-10 rounded-xl flex items-center justify-center",
              recommendation.priority === "high"
                ? "bg-red-100"
                : recommendation.priority === "medium"
                  ? "bg-amber-100"
                  : "bg-emerald-100",
            )}
          >
            <Icon
              className={cn(
                "w-5 h-5",
                recommendation.priority === "high"
                  ? "text-red-600"
                  : recommendation.priority === "medium"
                    ? "text-amber-600"
                    : "text-emerald-600",
              )}
            />
          </div>
          <div className="flex-1">
            <div className="flex items-center gap-2 mb-1">
              <Badge variant="outline" className="text-[10px]">
                {recommendation.category}
              </Badge>
              <Badge className={cn("text-[10px]", PRIORITY_COLORS[recommendation.priority])}>
                {recommendation.priority}
              </Badge>
            </div>
            <p className="text-sm font-medium text-slate-900">{recommendation.recommendation}</p>
          </div>
        </div>

        <div className="space-y-2 mb-3">
          <div className="flex items-center justify-between text-xs">
            <span className="text-slate-500">Current: {formatNumber(recommendation.current_value)}</span>
            <span className="text-slate-500">Target: {formatNumber(recommendation.target_value)}</span>
          </div>
          <Progress value={Math.min(progress, 100)} className="h-1.5" />
        </div>

        <div className="bg-slate-50 rounded-lg p-3">
          <div className="flex items-start gap-2">
            <Lightbulb className="w-4 h-4 text-amber-500 flex-shrink-0 mt-0.5" />
            <p className="text-xs text-slate-600">{recommendation.improvement_tip}</p>
          </div>
        </div>
      </Card>
    )
  }

  const renderTextItem = (item: string | { title?: string; description?: string; type?: string }): string => {
    if (typeof item === "string") {
      return item
    }
    return item.title || item.description || item.type || "N/A"
  }

  if (loading) {
    return (
      <div className="space-y-6">
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          {[1, 2, 3, 4].map((i) => (
            <Card key={i} className="p-4 animate-pulse">
              <div className="h-4 bg-slate-200 rounded w-20 mb-2" />
              <div className="h-8 bg-slate-200 rounded w-16" />
            </Card>
          ))}
        </div>
        <Card className="p-6 animate-pulse">
          <div className="h-64 bg-slate-200 rounded" />
        </Card>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-lg font-semibold text-slate-900">Conversation Intelligence</h3>
          <p className="text-sm text-slate-500">Deep analysis of conversation patterns and performance</p>
        </div>
        <div className="flex items-center gap-3">
          <Select value={periodDays} onValueChange={setPeriodDays}>
            <SelectTrigger className="w-32 h-9">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="7">Last 7 days</SelectItem>
              <SelectItem value="14">Last 14 days</SelectItem>
              <SelectItem value="30">Last 30 days</SelectItem>
              <SelectItem value="60">Last 60 days</SelectItem>
              <SelectItem value="90">Last 90 days</SelectItem>
            </SelectContent>
          </Select>
          <Button variant="outline" size="sm" onClick={loadData}>
            <RefreshCw className="w-4 h-4 mr-1" />
            Refresh
          </Button>
        </div>
      </div>

      {/* Key Metrics Row */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <Card className="p-4 bg-gradient-to-br from-indigo-50 to-white border-indigo-100">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-indigo-600">Calls Analyzed</p>
              <p className="text-2xl font-bold text-indigo-700">{aggregateMetrics?.calls_analyzed || 0}</p>
            </div>
            <div className="w-10 h-10 rounded-xl bg-indigo-100 flex items-center justify-center">
              <BarChart3 className="w-5 h-5 text-indigo-600" />
            </div>
          </div>
        </Card>

        <Card className="p-4 bg-gradient-to-br from-emerald-50 to-white border-emerald-100">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-emerald-600">Conversion Rate</p>
              <p className="text-2xl font-bold text-emerald-700">
                {(performanceScore?.conversion_rate || 0).toFixed(1)}%
              </p>
            </div>
            <div className="w-10 h-10 rounded-xl bg-emerald-100 flex items-center justify-center">
              <Target className="w-5 h-5 text-emerald-600" />
            </div>
          </div>
        </Card>

        <Card className="p-4 bg-gradient-to-br from-amber-50 to-white border-amber-100">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-amber-600">Objection Handling</p>
              <p className="text-2xl font-bold text-amber-700">
                {(objectionAnalysis?.overall_handling_rate || 0).toFixed(1)}%
              </p>
            </div>
            <div className="w-10 h-10 rounded-xl bg-amber-100 flex items-center justify-center">
              <AlertTriangle className="w-5 h-5 text-amber-600" />
            </div>
          </div>
        </Card>

        <Card className="p-4 bg-gradient-to-br from-purple-50 to-white border-purple-100">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-purple-600">Questions/Call</p>
              <p className="text-2xl font-bold text-purple-700">{formatNumber(performanceScore?.questions_per_call)}</p>
            </div>
            <div className="w-10 h-10 rounded-xl bg-purple-100 flex items-center justify-center">
              <MessageSquare className="w-5 h-5 text-purple-600" />
            </div>
          </div>
        </Card>
      </div>

      {/* Main Content Tabs */}
      <Tabs value={activeTab} onValueChange={setActiveTab}>
        <TabsList className="bg-slate-100">
          <TabsTrigger value="overview">Overview</TabsTrigger>
          <TabsTrigger value="patterns">Success Patterns</TabsTrigger>
          <TabsTrigger value="objections">Objections</TabsTrigger>
          <TabsTrigger value="coaching">Coaching</TabsTrigger>
        </TabsList>

        {/* Overview Tab */}
        <TabsContent value="overview" className="mt-4 space-y-6">
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            {/* Talk Ratio Gauges */}
            <Card className="p-6">
              <h4 className="text-sm font-semibold text-slate-900 mb-4">Talk Ratio Analysis</h4>
              <div className="grid grid-cols-3 gap-4">
                <TalkRatioGauge ratio={aggregateMetrics?.overall_metrics?.avg_talk_ratio || 0} label="Overall" />
                <TalkRatioGauge
                  ratio={aggregateMetrics?.successful_call_patterns?.avg_talk_ratio || 0}
                  label="Successful"
                />
                <TalkRatioGauge ratio={aggregateMetrics?.failed_call_patterns?.avg_talk_ratio || 0} label="Failed" />
              </div>
              <p className="text-xs text-slate-500 text-center mt-4">
                Ideal talk ratio: 40-50% (let customers talk more)
              </p>
            </Card>

            {/* Performance Score */}
            <Card className="p-6">
              <h4 className="text-sm font-semibold text-slate-900 mb-4">Performance Score</h4>
              <div className="space-y-3">
                <div>
                  <p className="text-xs text-slate-500 mb-1">Strengths</p>
                  {performanceScore?.strengths?.map((strength, idx) => (
                    <div key={idx} className="flex items-center gap-2 py-1">
                      <CheckCircle className="w-4 h-4 text-emerald-500" />
                      <span className="text-sm text-slate-700">{renderTextItem(strength)}</span>
                    </div>
                  )) || <p className="text-sm text-slate-400">No data available</p>}
                </div>
                <div>
                  <p className="text-xs text-slate-500 mb-1">Areas to Improve</p>
                  {performanceScore?.improvements?.map((improvement, idx) => (
                    <div key={idx} className="flex items-center gap-2 py-1">
                      <XCircle className="w-4 h-4 text-amber-500" />
                      <span className="text-sm text-slate-700">{renderTextItem(improvement)}</span>
                    </div>
                  )) || <p className="text-sm text-slate-400">No data available</p>}
                </div>
              </div>
            </Card>

            {/* AI Insights */}
            <Card className="p-6">
              <h4 className="text-sm font-semibold text-slate-900 mb-4">AI Insights</h4>
              <div className="space-y-3">
                {aggregateMetrics?.insights?.map((insight, idx) => (
                  <div key={idx} className="flex items-start gap-2 p-3 bg-slate-50 rounded-lg">
                    <Lightbulb className="w-4 h-4 text-amber-500 flex-shrink-0 mt-0.5" />
                    <p className="text-sm text-slate-700">{renderTextItem(insight)}</p>
                  </div>
                )) || <p className="text-sm text-slate-400">No insights available</p>}
              </div>
            </Card>
          </div>
        </TabsContent>

        {/* Success Patterns Tab */}
        <TabsContent value="patterns" className="mt-4">
          <Card className="p-6">
            <div className="flex items-center justify-between mb-6">
              <div>
                <h4 className="text-sm font-semibold text-slate-900">Success vs Failure Patterns</h4>
                <p className="text-xs text-slate-500">Compare metrics between successful and failed calls</p>
              </div>
              <div className="flex items-center gap-4 text-xs">
                <div className="flex items-center gap-1.5">
                  <div className="w-3 h-3 rounded-full bg-emerald-500" />
                  <span className="text-slate-600">Successful ({aggregateMetrics?.successful_calls || 0})</span>
                </div>
                <div className="flex items-center gap-1.5">
                  <div className="w-3 h-3 rounded-full bg-red-500" />
                  <span className="text-slate-600">Failed ({aggregateMetrics?.failed_calls || 0})</span>
                </div>
              </div>
            </div>

            <div className="space-y-1">
              <MetricComparison
                label="Average Turns"
                successValue={aggregateMetrics?.successful_call_patterns?.avg_turns || 0}
                failedValue={aggregateMetrics?.failed_call_patterns?.avg_turns || 0}
                higherIsBetter={true}
              />
              <MetricComparison
                label="Talk Ratio"
                successValue={aggregateMetrics?.successful_call_patterns?.avg_talk_ratio || 0}
                failedValue={aggregateMetrics?.failed_call_patterns?.avg_talk_ratio || 0}
                higherIsBetter={false}
              />
              <MetricComparison
                label="Customer Message Length"
                successValue={aggregateMetrics?.successful_call_patterns?.avg_customer_message_length || 0}
                failedValue={aggregateMetrics?.failed_call_patterns?.avg_customer_message_length || 0}
                unit=" words"
                higherIsBetter={true}
              />
              <MetricComparison
                label="Customer Questions"
                successValue={aggregateMetrics?.successful_call_patterns?.avg_questions_by_customer || 0}
                failedValue={aggregateMetrics?.overall_metrics?.avg_questions_by_customer || 0}
                higherIsBetter={true}
              />
              <MetricComparison
                label="Positive Signals"
                successValue={aggregateMetrics?.successful_call_patterns?.avg_positive_signals || 0}
                failedValue={aggregateMetrics?.failed_call_patterns?.avg_negative_signals || 0}
                higherIsBetter={true}
              />
            </div>
          </Card>
        </TabsContent>

        {/* Objections Tab */}
        <TabsContent value="objections" className="mt-4 space-y-6">
          {/* Summary */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <Card className="p-4">
              <p className="text-xs text-slate-500 mb-1">Total Objections</p>
              <p className="text-2xl font-bold text-slate-900">{objectionAnalysis?.total_objections || 0}</p>
            </Card>
            <Card className="p-4">
              <p className="text-xs text-slate-500 mb-1">Successfully Handled</p>
              <p className="text-2xl font-bold text-emerald-600">{objectionAnalysis?.successfully_handled || 0}</p>
            </Card>
            <Card className="p-4">
              <p className="text-xs text-slate-500 mb-1">Overall Handling Rate</p>
              <p className="text-2xl font-bold text-amber-600">
                {(objectionAnalysis?.overall_handling_rate || 0).toFixed(1)}%
              </p>
            </Card>
          </div>

          {/* Breakdown */}
          <Card className="p-6">
            <h4 className="text-sm font-semibold text-slate-900 mb-4">Objection Breakdown</h4>
            <div className="space-y-4">
              {objectionAnalysis?.objection_breakdown?.map((objection, idx) => (
                <ObjectionBar key={idx} objection={objection} />
              )) || <p className="text-sm text-slate-400">No objection data available</p>}
            </div>
          </Card>

          {/* Recommendations */}
          {objectionAnalysis?.recommendations && objectionAnalysis.recommendations.length > 0 && (
            <Card className="p-6 bg-amber-50 border-amber-200">
              <h4 className="text-sm font-semibold text-amber-900 mb-3">Recommendations</h4>
              <div className="space-y-2">
                {objectionAnalysis.recommendations.map((rec, idx) => (
                  <div key={idx} className="flex items-start gap-2">
                    <ChevronRight className="w-4 h-4 text-amber-600 flex-shrink-0 mt-0.5" />
                    <p className="text-sm text-amber-800">{rec}</p>
                  </div>
                ))}
              </div>
            </Card>
          )}
        </TabsContent>

        {/* Coaching Tab */}
        <TabsContent value="coaching" className="mt-4">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {coachingRecommendations.length > 0 ? (
              coachingRecommendations.map((rec, idx) => <CoachingCard key={idx} recommendation={rec} />)
            ) : (
              <Card className="col-span-2 p-12 text-center">
                <Brain className="w-12 h-12 text-slate-300 mx-auto mb-4" />
                <h4 className="text-lg font-medium text-slate-900 mb-1">No Coaching Data</h4>
                <p className="text-sm text-slate-500">
                  Coaching recommendations will appear once enough call data is analyzed.
                </p>
              </Card>
            )}
          </div>
        </TabsContent>
      </Tabs>
    </div>
  )
}
