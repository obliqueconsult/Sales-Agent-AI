"use client"

import { useState, useEffect, useCallback, Fragment } from "react"
import { Card } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Badge } from "@/components/ui/badge"
import { Progress } from "@/components/ui/progress"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { apiFetch } from "@/lib/api"
import {
  Phone,
  ThumbsUp,
  ThumbsDown,
  TrendingUp,
  Clock,
  DollarSign,
  Download,
  RefreshCw,
  Search,
  Calendar,
  ChevronDown,
  ChevronRight,
  Mail,
  MessageSquare,
  Edit,
  CalendarClock,
  Eye,
  Ban,
  Clipboard,
  RotateCcw,
  AlertCircle,
  Copy,
  CheckCircle,
  Filter,
  FileText,
  X,
} from "lucide-react"
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, PieChart, Pie, Cell } from "recharts"
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog" // Added Dialog components

interface ReportsTabProps {
  backendUrl: string
}

interface CallReport {
  call_id: number
  call_sid: string
  date_time: string
  duration_formatted: string
  customer: {
    name: string
    phone: string
  }
  agent?: {
    script_id: string
  }
  outcome: string
  interested: boolean
  sentiment: {
    label: string
    score: number
  }
  conversation: {
    message_count: number
    last_stage: string
    services_discussed?: string[]
    cargo_type?: string
    timeline?: string
    route_discussed?: boolean
    objections_raised?: string[]
    key_points?: string[]
    customer_questions?: string[]
  }
  costs?: {
    whisper: number
    gpt: number
    tts: number
    total: number
  }
  recommended_actions: Array<{
    action: string
    priority: string
    description: string
  }>
}

interface ReportSummary {
  totals: {
    calls: number
    interested: number
    not_interested: number
    conversion_rate: number
    total_duration_formatted: string
    total_cost: number
  }
  breakdown: {
    by_outcome: Record<string, number>
    by_sentiment: Record<string, number>
    by_day: Array<{ date: string; count: number }>
  }
  action_summary: {
    high_priority_followups: number
    callbacks_needed: number
    retry_calls_needed: number
  }
}

interface ActionItem {
  action: string
  priority: string
  description: string
  customer_name: string
  customer_phone: string
  call_date: string
  call_id: number
}

interface Message {
  speaker: string
  message_text: string
  timestamp: string
}

interface CallDetail {
  call_sid: string
  customer_name?: string
  customer_phone?: string
  script_id?: string
  sentiment?: string
  sentiment_score?: number
  interested?: boolean | number | null
  started_at?: string
  start_time?: string
  duration_seconds?: number
  duration?: number
  costs?: {
    whisper?: number
    gpt?: number
    tts?: number
    total?: number
  }
}

const OUTCOME_CONFIG: Record<string, { label: string; color: string; bgColor: string; borderColor: string }> = {
  interested: {
    label: "Interested",
    color: "text-emerald-700",
    bgColor: "bg-emerald-50",
    borderColor: "border-emerald-200",
  },
  not_interested: {
    label: "Not Interested",
    color: "text-red-700",
    bgColor: "bg-red-50",
    borderColor: "border-red-200",
  },
  notinterested: {
    // Added variation
    label: "Not Interested",
    color: "text-red-700",
    bgColor: "bg-red-50",
    borderColor: "border-red-200",
  },
  wrong_person: {
    label: "Wrong Person",
    color: "text-amber-700",
    bgColor: "bg-amber-50",
    borderColor: "border-amber-200",
  },
  wrongperson: {
    // Added variation
    label: "Wrong Person",
    color: "text-amber-700",
    bgColor: "bg-amber-50",
    borderColor: "border-amber-200",
  },
  callback_requested: {
    label: "Callback",
    color: "text-blue-700",
    bgColor: "bg-blue-50",
    borderColor: "border-blue-200",
  },
  callback: {
    // Added variation
    label: "Callback",
    color: "text-blue-700",
    bgColor: "bg-blue-50",
    borderColor: "border-blue-200",
  },
  voicemail: { label: "Voicemail", color: "text-slate-600", bgColor: "bg-slate-100", borderColor: "border-slate-200" },
  no_answer: { label: "No Answer", color: "text-slate-500", bgColor: "bg-slate-50", borderColor: "border-slate-200" },
  noanswer: {
    // Added variation
    label: "No Answer",
    color: "text-slate-500",
    bgColor: "bg-slate-50",
    borderColor: "border-slate-200",
  },
  busy: { label: "Busy", color: "text-orange-600", bgColor: "bg-orange-50", borderColor: "border-orange-200" }, // Added new outcome
  failed: { label: "Failed", color: "text-red-600", bgColor: "bg-red-50", borderColor: "border-red-200" }, // Added new outcome
  completed: {
    label: "Completed",
    color: "text-emerald-600",
    bgColor: "bg-emerald-50",
    borderColor: "border-emerald-200",
  }, // Added new outcome
  success: { label: "Success", color: "text-emerald-600", bgColor: "bg-emerald-50", borderColor: "border-emerald-200" }, // Added new outcome
  pending: { label: "Pending", color: "text-amber-600", bgColor: "bg-amber-50", borderColor: "border-amber-200" }, // Added new outcome
  in_progress: { label: "In Progress", color: "text-blue-600", bgColor: "bg-blue-50", borderColor: "border-blue-200" }, // Added new outcome
  unknown: { label: "Unknown", color: "text-slate-500", bgColor: "bg-slate-50", borderColor: "border-slate-200" }, // Added new outcome
  null: { label: "Pending", color: "text-amber-600", bgColor: "bg-amber-50", borderColor: "border-amber-200" }, // Handling null outcome
}

const SENTIMENT_CONFIG: Record<string, { emoji: string; label: string; color: string; bgColor: string }> = {
  positive: { emoji: "😊", label: "Positive", color: "text-emerald-700", bgColor: "bg-emerald-50" },
  neutral: { emoji: "😐", label: "Neutral", color: "text-slate-600", bgColor: "bg-slate-100" },
  negative: { emoji: "😟", label: "Negative", color: "text-red-700", bgColor: "bg-red-50" },
  frustrated: { emoji: "😤", label: "Frustrated", color: "text-orange-700", bgColor: "bg-orange-50" },
}

const ACTION_ICONS: Record<string, typeof Phone> = {
  schedule_followup_call: Phone,
  send_proposal_email: Mail,
  send_thankyou_email: Mail,
  add_to_crm: Clipboard,
  retry_call: RotateCcw,
  send_sms: MessageSquare,
  update_contact: Edit,
  schedule_callback: CalendarClock,
  manager_review: Eye,
  do_not_call: Ban,
}

const PRIORITY_CONFIG: Record<string, { label: string; color: string; bgColor: string; borderColor: string }> = {
  high: { label: "High", color: "text-red-700", bgColor: "bg-red-50", borderColor: "border-red-200" },
  medium: { label: "Medium", color: "text-amber-700", bgColor: "bg-amber-50", borderColor: "border-amber-200" },
  low: { label: "Low", color: "text-slate-600", bgColor: "bg-slate-100", borderColor: "border-slate-200" },
}

const OUTCOME_COLORS = ["#22c55e", "#ef4444", "#f59e0b", "#3b82f6", "#6b7280", "#94a3b8"]

export function ReportsTab({ backendUrl }: ReportsTabProps) {
  const [startDate, setStartDate] = useState(() => {
    const date = new Date()
    date.setDate(date.getDate() - 7)
    return date.toISOString().split("T")[0]
  })
  const [endDate, setEndDate] = useState(() => new Date().toISOString().split("T")[0])
  const [reports, setReports] = useState<CallReport[]>([])
  const [summary, setSummary] = useState<ReportSummary | null>(null)
  const [actions, setActions] = useState<ActionItem[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [isRefreshing, setIsRefreshing] = useState(false)
  const [expandedRows, setExpandedRows] = useState<Set<number>>(new Set())
  const [searchQuery, setSearchQuery] = useState("")
  const [outcomeFilter, setOutcomeFilter] = useState<string>("all")
  const [sentimentFilter, setSentimentFilter] = useState<string>("all")
  const [currentPage, setCurrentPage] = useState(1)
  const [itemsPerPage, setItemsPerPage] = useState(10)
  const [activeTab, setActiveTab] = useState("reports")
  const [copiedPhone, setCopiedPhone] = useState<string | null>(null)

  const [transcriptModalOpen, setTranscriptModalOpen] = useState(false)
  const [selectedCallForTranscript, setSelectedCallForTranscript] = useState<CallDetail | null>(null)
  const [transcriptMessages, setTranscriptMessages] = useState<Message[]>([])
  const [loadingTranscript, setLoadingTranscript] = useState(false)

  const loadData = useCallback(async () => {
    try {
      const [reportsRes, summaryRes, actionsRes] = await Promise.all([
        apiFetch(`${backendUrl}/api/reports/calls?start_date=${startDate}&end_date=${endDate}`),
        apiFetch(`${backendUrl}/api/reports/summary?start_date=${startDate}&end_date=${endDate}`),
        apiFetch(`${backendUrl}/api/reports/actions?start_date=${startDate}&end_date=${endDate}`),
      ])

      const [reportsData, summaryData, actionsData] = await Promise.all([
        reportsRes.json(),
        summaryRes.json(),
        actionsRes.json(),
      ])

      const normalizedActions = (() => {
        if (Array.isArray(actionsData?.actions)) {
          return actionsData.actions
        }
        if (Array.isArray(actionsData)) {
          return actionsData
        }
        if (actionsData?.actions && typeof actionsData.actions === "object") {
          const groups = actionsData.actions as Record<string, ActionItem[]>
          return ["high", "medium", "low"].flatMap((priority) => {
            const items = groups[priority] || []
            return items.map((item) => ({
              ...item,
              priority: item.priority || priority,
            }))
          })
        }
        return []
      })()

      setReports(
        Array.isArray(reportsData.reports) ? reportsData.reports : Array.isArray(reportsData) ? reportsData : [],
      )
      setSummary(summaryData.summary || summaryData || null)
      setActions(normalizedActions)
    } catch (error) {
      console.error("Error loading reports:", error)
    } finally {
      setIsLoading(false)
      setIsRefreshing(false)
    }
  }, [backendUrl, startDate, endDate])

  useEffect(() => {
    loadData()
  }, [loadData])

  const handleRefresh = () => {
    setIsRefreshing(true)
    loadData()
  }

  const handleQuickFilter = (days: number) => {
    const end = new Date()
    const start = new Date()
    if (days === 0) {
      // Today
      setStartDate(end.toISOString().split("T")[0])
    } else if (days === -1) {
      // Yesterday
      start.setDate(start.getDate() - 1)
      end.setDate(end.getDate() - 1)
      setStartDate(start.toISOString().split("T")[0])
    } else {
      start.setDate(start.getDate() - days)
      setStartDate(start.toISOString().split("T")[0])
    }
    setEndDate(end.toISOString().split("T")[0])
  }

  const exportCSV = async () => {
    try {
      const res = await apiFetch(`${backendUrl}/api/reports/export?start_date=${startDate}&end_date=${endDate}`)
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement("a")
      a.href = url
      a.download = `call_reports_${startDate}_to_${endDate}.csv`
      a.click()
      URL.revokeObjectURL(url)
    } catch (error) {
      console.error("Error exporting CSV:", error)
    }
  }

  const copyPhone = (phone: string) => {
    if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(phone)
      setCopiedPhone(phone)
      setTimeout(() => setCopiedPhone(null), 2000)
      return
    }
    if (typeof window !== "undefined") {
      window.prompt("Copy phone number:", phone)
    }
  }

  const toggleRowExpansion = (callId: number) => {
    setExpandedRows((prev) => {
      const newSet = new Set(prev)
      if (newSet.has(callId)) {
        newSet.delete(callId)
      } else {
        newSet.add(callId)
      }
      return newSet
    })
  }

  const viewTranscript = async (report: CallReport) => {
    setLoadingTranscript(true)
    setTranscriptModalOpen(true)
    try {
      const response = await apiFetch(`${backendUrl}/calls/${report.call_sid}`)
      const data = await response.json()

      const fullCallDetails = data.call || {}
      let metadata = fullCallDetails.metadata || {}
      if (typeof metadata === "string") {
        try {
          metadata = JSON.parse(metadata)
        } catch {
          metadata = {}
        }
      }

      setSelectedCallForTranscript({
        ...fullCallDetails,
        customer_name: report.customer.name,
        customer_phone: report.customer.phone,
        script_id: report.agent?.script_id,
        costs: metadata.costs || report.costs,
      })
      setTranscriptMessages(data.messages || [])
    } catch (error) {
      console.error("Error loading transcript:", error)
      setTranscriptMessages([])
    } finally {
      setLoadingTranscript(false)
    }
  }

  const getOutcomeConfig = (outcome: string | null | undefined) => {
    if (!outcome) {
      return {
        label: "Pending",
        color: "text-amber-600",
        bgColor: "bg-amber-50",
        borderColor: "border-amber-200",
      }
    }

    const normalizedOutcome = outcome.toLowerCase().trim()

    return (
      OUTCOME_CONFIG[normalizedOutcome] || {
        label: outcome.charAt(0).toUpperCase() + outcome.slice(1).replace(/_/g, " "),
        color: "text-slate-600",
        bgColor: "bg-slate-100",
        borderColor: "border-slate-200",
      }
    )
  }

  const getSentimentConfig = (sentiment: string | null | undefined) => {
    if (!sentiment) {
      return { emoji: "😐", label: "Unknown", color: "text-slate-500", bgColor: "bg-slate-50" }
    }
    const normalizedSentiment = sentiment.toLowerCase().trim()
    return (
      SENTIMENT_CONFIG[normalizedSentiment] || {
        emoji: "😐",
        label: sentiment,
        color: "text-slate-600",
        bgColor: "bg-slate-100",
      }
    )
  }

  const filteredReports = reports.filter((report) => {
    const matchesSearch =
      searchQuery === "" ||
      report.customer.name.toLowerCase().includes(searchQuery.toLowerCase()) ||
      report.customer.phone.includes(searchQuery)
    const matchesOutcome = outcomeFilter === "all" || report.outcome === outcomeFilter
    const matchesSentiment = sentimentFilter === "all" || report.sentiment?.label === sentimentFilter
    return matchesSearch && matchesOutcome && matchesSentiment
  })

  const totalPages = Math.ceil(filteredReports.length / itemsPerPage)
  const paginatedReports = filteredReports.slice((currentPage - 1) * itemsPerPage, currentPage * itemsPerPage)

  const outcomeChartData = summary?.breakdown?.by_outcome
    ? Object.entries(summary.breakdown.by_outcome).map(([key, value], index) => ({
        name: getOutcomeConfig(key).label,
        value,
        color: OUTCOME_COLORS[index % OUTCOME_COLORS.length],
      }))
    : []

  if (isLoading) {
    return (
      <div className="flex items-center justify-center min-h-[400px]">
        <div className="text-center space-y-4">
          <div className="inline-block w-12 h-12 border-4 border-indigo-500 border-t-transparent rounded-full animate-spin" />
          <p className="text-slate-600">Loading reports...</p>
        </div>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      {/* Header with Date Range */}
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold text-slate-900">Call Reports</h2>
          <p className="text-sm text-slate-500">Detailed call analytics and performance insights</p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {/* Quick Filter Buttons */}
          <div className="flex items-center gap-1 p-1 bg-slate-100 rounded-lg">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => handleQuickFilter(0)}
              className="h-8 px-3 text-xs hover:bg-white hover:shadow-sm rounded-md"
            >
              Today
            </Button>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => handleQuickFilter(-1)}
              className="h-8 px-3 text-xs hover:bg-white hover:shadow-sm rounded-md"
            >
              Yesterday
            </Button>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => handleQuickFilter(7)}
              className="h-8 px-3 text-xs hover:bg-white hover:shadow-sm rounded-md"
            >
              7 Days
            </Button>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => handleQuickFilter(30)}
              className="h-8 px-3 text-xs hover:bg-white hover:shadow-sm rounded-md"
            >
              30 Days
            </Button>
          </div>

          {/* Date Inputs */}
          <div className="flex items-center gap-2">
            <div className="relative">
              <Calendar className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
              <Input
                type="date"
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
                className="pl-10 h-9 w-36 bg-white border-slate-200 text-slate-900 text-sm"
              />
            </div>
            <span className="text-slate-400">→</span>
            <div className="relative">
              <Calendar className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
              <Input
                type="date"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
                className="pl-10 h-9 w-36 bg-white border-slate-200 text-slate-900 text-sm"
              />
            </div>
          </div>

          <Button
            onClick={handleRefresh}
            variant="outline"
            size="sm"
            disabled={isRefreshing}
            className="h-9 border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className={`w-4 h-4 mr-2 ${isRefreshing ? "animate-spin" : ""}`} />
            Refresh
          </Button>
        </div>
      </div>

      {/* Summary KPI Cards */}
      {summary && (
        <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4">
          <Card className="p-4 bg-white border-slate-200 shadow-sm hover:shadow-md transition-shadow">
            <div className="flex items-start justify-between">
              <div className="space-y-1">
                <p className="text-xs font-medium text-slate-500 uppercase tracking-wide">Total Calls</p>
                <p className="text-2xl font-bold text-slate-900">{summary.totals.calls.toLocaleString()}</p>
              </div>
              <div className="p-2 rounded-lg bg-gradient-to-br from-indigo-500 to-indigo-600 shadow-sm">
                <Phone className="w-4 h-4 text-white" />
              </div>
            </div>
          </Card>

          <Card className="p-4 bg-white border-slate-200 shadow-sm hover:shadow-md transition-shadow">
            <div className="flex items-start justify-between">
              <div className="space-y-1">
                <p className="text-xs font-medium text-slate-500 uppercase tracking-wide">Interested</p>
                <p className="text-2xl font-bold text-emerald-600">{summary.totals.interested}</p>
                <p className="text-xs text-slate-500">
                  {summary.totals.calls > 0 ? ((summary.totals.interested / summary.totals.calls) * 100).toFixed(1) : 0}
                  %
                </p>
              </div>
              <div className="p-2 rounded-lg bg-gradient-to-br from-emerald-500 to-emerald-600 shadow-sm">
                <ThumbsUp className="w-4 h-4 text-white" />
              </div>
            </div>
          </Card>

          <Card className="p-4 bg-white border-slate-200 shadow-sm hover:shadow-md transition-shadow">
            <div className="flex items-start justify-between">
              <div className="space-y-1">
                <p className="text-xs font-medium text-slate-500 uppercase tracking-wide">Not Interested</p>
                <p className="text-2xl font-bold text-red-600">{summary.totals.not_interested}</p>
              </div>
              <div className="p-2 rounded-lg bg-gradient-to-br from-red-500 to-red-600 shadow-sm">
                <ThumbsDown className="w-4 h-4 text-white" />
              </div>
            </div>
          </Card>

          <Card className="p-4 bg-white border-slate-200 shadow-sm hover:shadow-md transition-shadow">
            <div className="flex items-start justify-between">
              <div className="space-y-1">
                <p className="text-xs font-medium text-slate-500 uppercase tracking-wide">Conversion</p>
                <p className="text-2xl font-bold text-indigo-600">{summary.totals.conversion_rate.toFixed(1)}%</p>
                <Progress value={summary.totals.conversion_rate} className="h-1.5 mt-2" />
              </div>
              <div className="p-2 rounded-lg bg-gradient-to-br from-indigo-500 to-indigo-600 shadow-sm">
                <TrendingUp className="w-4 h-4 text-white" />
              </div>
            </div>
          </Card>

          <Card className="p-4 bg-white border-slate-200 shadow-sm hover:shadow-md transition-shadow">
            <div className="flex items-start justify-between">
              <div className="space-y-1">
                <p className="text-xs font-medium text-slate-500 uppercase tracking-wide">Duration</p>
                <p className="text-2xl font-bold text-slate-900">{summary.totals.total_duration_formatted}</p>
              </div>
              <div className="p-2 rounded-lg bg-gradient-to-br from-amber-500 to-amber-600 shadow-sm">
                <Clock className="w-4 h-4 text-white" />
              </div>
            </div>
          </Card>

          <Card className="p-4 bg-white border-slate-200 shadow-sm hover:shadow-md transition-shadow">
            <div className="flex items-start justify-between">
              <div className="space-y-1">
                <p className="text-xs font-medium text-slate-500 uppercase tracking-wide">Total Cost</p>
                <p className="text-2xl font-bold text-slate-900">${summary.totals.total_cost.toFixed(2)}</p>
              </div>
              <div className="p-2 rounded-lg bg-gradient-to-br from-violet-500 to-violet-600 shadow-sm">
                <DollarSign className="w-4 h-4 text-white" />
              </div>
            </div>
          </Card>
        </div>
      )}

      {/* Charts Row */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Calls by Day Chart */}
        {summary?.breakdown?.by_day && summary.breakdown.by_day.length > 0 && (
          <Card className="p-6 bg-white border-slate-200 shadow-sm">
            <h3 className="text-lg font-semibold text-slate-900 mb-4">Calls by Day</h3>
            <div className="h-[280px]">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={summary.breakdown.by_day}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis
                    dataKey="date"
                    tickFormatter={(date) =>
                      new Date(date).toLocaleDateString("en-US", { month: "short", day: "numeric" })
                    }
                    stroke="#64748b"
                    fontSize={12}
                  />
                  <YAxis stroke="#64748b" fontSize={12} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#fff",
                      border: "1px solid #e2e8f0",
                      borderRadius: "8px",
                      boxShadow: "0 4px 6px -1px rgb(0 0 0 / 0.1)",
                    }}
                    labelFormatter={(date) => new Date(date).toLocaleDateString()}
                  />
                  <Bar dataKey="count" fill="#6366f1" radius={[4, 4, 0, 0]} name="Calls" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Card>
        )}

        {/* Outcome Distribution Pie Chart */}
        {outcomeChartData.length > 0 && (
          <Card className="p-6 bg-white border-slate-200 shadow-sm">
            <h3 className="text-lg font-semibold text-slate-900 mb-4">Outcome Distribution</h3>
            <div className="h-[280px]">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={outcomeChartData}
                    cx="50%"
                    cy="50%"
                    innerRadius={60}
                    outerRadius={100}
                    paddingAngle={3}
                    dataKey="value"
                    label={({ name, percent }) => `${name} ${(percent * 100).toFixed(0)}%`}
                    labelLine={false}
                  >
                    {outcomeChartData.map((entry, index) => (
                      <Cell key={`cell-${index}`} fill={entry.color} />
                    ))}
                  </Pie>
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#fff",
                      border: "1px solid #e2e8f0",
                      borderRadius: "8px",
                    }}
                  />
                </PieChart>
              </ResponsiveContainer>
            </div>
          </Card>
        )}
      </div>

      {/* Action Summary Cards */}
      {summary?.action_summary && (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <Card className="p-4 bg-gradient-to-br from-red-50 to-white border-red-200 shadow-sm">
            <div className="flex items-center gap-3">
              <div className="p-3 rounded-xl bg-red-100">
                <AlertCircle className="w-6 h-6 text-red-600" />
              </div>
              <div>
                <p className="text-2xl font-bold text-red-700">{summary.action_summary.high_priority_followups}</p>
                <p className="text-sm text-red-600">High Priority Follow-ups</p>
              </div>
            </div>
          </Card>

          <Card className="p-4 bg-gradient-to-br from-amber-50 to-white border-amber-200 shadow-sm">
            <div className="flex items-center gap-3">
              <div className="p-3 rounded-xl bg-amber-100">
                <Phone className="w-6 h-6 text-amber-600" />
              </div>
              <div>
                <p className="text-2xl font-bold text-amber-700">{summary.action_summary.callbacks_needed}</p>
                <p className="text-sm text-amber-600">Callbacks Needed</p>
              </div>
            </div>
          </Card>

          <Card className="p-4 bg-gradient-to-br from-orange-50 to-white border-orange-200 shadow-sm">
            <div className="flex items-center gap-3">
              <div className="p-3 rounded-xl bg-orange-100">
                <RotateCcw className="w-6 h-6 text-orange-600" />
              </div>
              <div>
                <p className="text-2xl font-bold text-orange-700">{summary.action_summary.retry_calls_needed}</p>
                <p className="text-sm text-orange-600">Retry Calls Needed</p>
              </div>
            </div>
          </Card>
        </div>
      )}

      {/* Tabs for Reports and Actions */}
      <Tabs value={activeTab} onValueChange={setActiveTab}>
        <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4 mb-4">
          <TabsList className="bg-slate-100 p-1 rounded-lg w-fit">
            <TabsTrigger
              value="reports"
              className="rounded-md data-[state=active]:bg-white data-[state=active]:shadow-sm"
            >
              Call Reports
            </TabsTrigger>
            <TabsTrigger
              value="actions"
              className="rounded-md data-[state=active]:bg-white data-[state=active]:shadow-sm"
            >
              Actions ({actions.length})
            </TabsTrigger>
          </TabsList>

          {activeTab === "reports" && (
            <div className="flex flex-wrap items-center gap-3">
              <div className="relative">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
                <Input
                  placeholder="Search by name or phone..."
                  value={searchQuery}
                  onChange={(e) => {
                    setSearchQuery(e.target.value)
                    setCurrentPage(1)
                  }}
                  className="pl-10 h-9 w-64 bg-white border-slate-200 text-slate-900 placeholder:text-slate-400"
                />
              </div>

              <Select
                value={outcomeFilter}
                onValueChange={(v) => {
                  setOutcomeFilter(v)
                  setCurrentPage(1)
                }}
              >
                <SelectTrigger className="h-9 w-40 bg-white border-slate-200 text-slate-700">
                  <Filter className="w-4 h-4 mr-2 text-slate-400" />
                  <SelectValue placeholder="Outcome" />
                </SelectTrigger>
                <SelectContent className="bg-white border-slate-200">
                  <SelectItem value="all">All Outcomes</SelectItem>
                  <SelectItem value="interested">Interested</SelectItem>
                  <SelectItem value="not_interested">Not Interested</SelectItem>
                  <SelectItem value="notinterested">Not Interested (alt)</SelectItem> {/* Added for new config */}
                  <SelectItem value="wrong_person">Wrong Person</SelectItem>
                  <SelectItem value="wrongperson">Wrong Person (alt)</SelectItem> {/* Added for new config */}
                  <SelectItem value="callback_requested">Callback</SelectItem>
                  <SelectItem value="callback">Callback (alt)</SelectItem> {/* Added for new config */}
                  <SelectItem value="voicemail">Voicemail</SelectItem>
                  <SelectItem value="no_answer">No Answer</SelectItem>
                  <SelectItem value="noanswer">No Answer (alt)</SelectItem> {/* Added for new config */}
                  <SelectItem value="busy">Busy</SelectItem> {/* Added new outcome option */}
                  <SelectItem value="failed">Failed</SelectItem> {/* Added new outcome option */}
                  <SelectItem value="completed">Completed</SelectItem> {/* Added new outcome option */}
                  <SelectItem value="success">Success</SelectItem> {/* Added new outcome option */}
                  <SelectItem value="pending">Pending</SelectItem> {/* Added new outcome option */}
                  <SelectItem value="in_progress">In Progress</SelectItem> {/* Added new outcome option */}
                  <SelectItem value="unknown">Unknown</SelectItem> {/* Added new outcome option */}
                  <SelectItem value="null">Pending (null)</SelectItem> {/* Added for null config */}
                </SelectContent>
              </Select>

              <Select
                value={sentimentFilter}
                onValueChange={(v) => {
                  setSentimentFilter(v)
                  setCurrentPage(1)
                }}
              >
                <SelectTrigger className="h-9 w-40 bg-white border-slate-200 text-slate-700">
                  <SelectValue placeholder="Sentiment" />
                </SelectTrigger>
                <SelectContent className="bg-white border-slate-200">
                  <SelectItem value="all">All Sentiments</SelectItem>
                  <SelectItem value="positive">😊 Positive</SelectItem>
                  <SelectItem value="neutral">😐 Neutral</SelectItem>
                  <SelectItem value="negative">😟 Negative</SelectItem>
                  <SelectItem value="frustrated">😤 Frustrated</SelectItem>
                </SelectContent>
              </Select>

              <Button
                onClick={exportCSV}
                variant="outline"
                size="sm"
                className="h-9 border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
              >
                <Download className="w-4 h-4 mr-2" />
                Export CSV
              </Button>
            </div>
          )}
        </div>

        {/* Call Reports Table */}
        <TabsContent value="reports" className="mt-0">
          <Card className="bg-white border-slate-200 shadow-sm overflow-hidden max-h-[calc(100vh-280px)]">
            <div className="overflow-x-auto overflow-y-auto max-h-[calc(100vh-330px)]">
              <Table className="min-w-[1000px]">
                <TableHeader>
                  <TableRow className="bg-slate-50 border-b border-slate-200">
                    <TableHead className="w-10 text-slate-600"></TableHead>
                    <TableHead className="text-slate-600 font-semibold">Date/Time</TableHead>
                    <TableHead className="text-slate-600 font-semibold">Customer</TableHead>
                    <TableHead className="text-slate-600 font-semibold">Phone</TableHead>
                    <TableHead className="text-slate-600 font-semibold">Script</TableHead>
                    <TableHead className="text-slate-600 font-semibold">Duration</TableHead>
                    <TableHead className="text-slate-600 font-semibold">Outcome</TableHead>
                    <TableHead className="text-slate-600 font-semibold">Sentiment</TableHead>
                    <TableHead className="text-slate-600 font-semibold">Cost</TableHead>
                    <TableHead className="text-slate-600 font-semibold">Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {paginatedReports.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={10} className="text-center py-12 text-slate-500">
                        <div className="flex flex-col items-center gap-2">
                          <Phone className="w-12 h-12 text-slate-300" />
                          <p>No calls found for selected date range</p>
                        </div>
                      </TableCell>
                    </TableRow>
                  ) : (
                    paginatedReports.map((report) => {
                      const outcomeConfig = getOutcomeConfig(report.outcome)
                      const sentimentConfig = getSentimentConfig(report.sentiment?.label)
                      const isExpanded = expandedRows.has(report.call_id)

                      return (
                        <Fragment key={report.call_id}>
                          <TableRow
                            className="border-b border-slate-100 hover:bg-slate-50/50 cursor-pointer transition-colors"
                            onClick={() => toggleRowExpansion(report.call_id)}
                          >
                            <TableCell className="text-slate-400">
                              {isExpanded ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
                            </TableCell>
                            <TableCell className="text-slate-700 text-sm">
                              {new Date(report.date_time).toLocaleDateString("en-US", {
                                month: "short",
                                day: "numeric",
                              })}
                              <br />
                              <span className="text-slate-500 text-xs">
                                {new Date(report.date_time).toLocaleTimeString("en-US", {
                                  hour: "2-digit",
                                  minute: "2-digit",
                                })}
                              </span>
                            </TableCell>
                            <TableCell className="font-medium text-slate-900">{report.customer.name}</TableCell>
                            <TableCell>
                              <button
                                onClick={(e) => {
                                  e.stopPropagation()
                                  copyPhone(report.customer.phone)
                                }}
                                className="flex items-center gap-1 text-slate-600 hover:text-indigo-600 transition-colors"
                              >
                                {report.customer.phone}
                                {copiedPhone === report.customer.phone ? (
                                  <CheckCircle className="w-3 h-3 text-emerald-500" />
                                ) : (
                                  <Copy className="w-3 h-3 opacity-50" />
                                )}
                              </button>
                            </TableCell>
                            <TableCell>
                              <Badge
                                variant="outline"
                                className="bg-indigo-50 text-indigo-700 border-indigo-200 font-medium"
                              >
                                {report.agent?.script_id}
                              </Badge>
                            </TableCell>
                            <TableCell className="text-slate-700 font-medium">{report.duration_formatted}</TableCell>
                            <TableCell>
                              <Badge
                                className={`${outcomeConfig.bgColor} ${outcomeConfig.color} ${outcomeConfig.borderColor} border font-medium`}
                              >
                                {outcomeConfig.label}
                              </Badge>
                            </TableCell>
                            <TableCell>
                              <span
                                className={`inline-flex items-center gap-1 px-2 py-1 rounded-full text-sm ${sentimentConfig.bgColor} ${sentimentConfig.color}`}
                              >
                                <span>{sentimentConfig.emoji}</span>
                                <span>{sentimentConfig.label}</span>
                              </span>
                            </TableCell>
                            <TableCell className="text-slate-700 font-medium">
                              ${report.costs?.total.toFixed(2) || 0}
                            </TableCell>
                            <TableCell>
                              <div className="flex items-center gap-2">
                                <Badge variant="outline" className="bg-slate-50 text-slate-600 border-slate-200">
                                  {report.recommended_actions?.length || 0} actions
                                </Badge>
                                <Button
                                  variant="outline"
                                  size="icon"
                                  className="h-7 w-7 border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                                  onClick={() => viewTranscript(report)} // Add onClick handler
                                >
                                  <FileText className="w-4 h-4" />
                                </Button>
                              </div>
                            </TableCell>
                          </TableRow>

                          {isExpanded && (
                            <TableRow className="bg-slate-50/50">
                              <TableCell colSpan={10} className="p-4">
                                <div className="space-y-4">
                                  {/* Conversation Context Section */}
                                  {report.conversation && (
                                    <div className="space-y-3">
                                      <p className="text-sm font-semibold text-slate-700">Conversation Context</p>

                                      {/* Tags Row */}
                                      <div className="flex flex-wrap gap-2">
                                        {/* Services Discussed - Blue badges */}
                                        {report.conversation.services_discussed?.map((service, idx) => (
                                          <Badge
                                            key={`service-${idx}`}
                                            className="bg-blue-100 text-blue-700 border-blue-200 border"
                                          >
                                            {service}
                                          </Badge>
                                        ))}

                                        {/* Cargo Type - Orange badge */}
                                        {report.conversation.cargo_type && (
                                          <Badge className="bg-orange-100 text-orange-700 border-orange-200 border">
                                            📦 {report.conversation.cargo_type}
                                          </Badge>
                                        )}

                                        {/* Timeline - Red URGENT badge if urgent */}
                                        {report.conversation.timeline && (
                                          <Badge
                                            className={
                                              report.conversation.timeline.toLowerCase() === "urgent" ||
                                              report.conversation.timeline.toLowerCase() === "asap"
                                                ? "bg-red-100 text-red-700 border-red-200 border font-bold"
                                                : "bg-gray-100 text-gray-700 border-gray-200 border"
                                            }
                                          >
                                            ⏰ {report.conversation.timeline.toUpperCase()}
                                          </Badge>
                                        )}

                                        {/* Route Discussed */}
                                        {report.conversation.route_discussed && (
                                          <Badge className="bg-purple-100 text-purple-700 border-purple-200 border">
                                            🗺️ Route Discussed
                                          </Badge>
                                        )}

                                        {/* Last Stage */}
                                        {report.conversation.last_stage && (
                                          <Badge
                                            variant="outline"
                                            className="bg-slate-50 text-slate-600 border-slate-200"
                                          >
                                            Stage: {report.conversation.last_stage.replace(/_/g, " ")}
                                          </Badge>
                                        )}
                                      </div>

                                      {/* Objections - Yellow warning badges */}
                                      {report.conversation.objections_raised &&
                                        report.conversation.objections_raised.length > 0 && (
                                          <div className="flex flex-wrap gap-2 items-center">
                                            <span className="text-xs font-medium text-slate-500">Objections:</span>
                                            {report.conversation.objections_raised.map((objection, idx) => (
                                              <Badge
                                                key={`objection-${idx}`}
                                                className="bg-yellow-100 text-yellow-800 border-yellow-300 border"
                                              >
                                                ⚠️ {objection}
                                              </Badge>
                                            ))}
                                          </div>
                                        )}

                                      {/* Key Points - Bullet list */}
                                      {report.conversation.key_points && report.conversation.key_points.length > 0 && (
                                        <div className="bg-white rounded-lg border border-slate-200 p-3">
                                          <p className="text-xs font-semibold text-slate-600 mb-2">Key Points</p>
                                          <ul className="space-y-1">
                                            {report.conversation.key_points.map((point, idx) => (
                                              <li
                                                key={`point-${idx}`}
                                                className="text-sm text-slate-700 flex items-start gap-2"
                                              >
                                                <span className="text-indigo-500 mt-1">•</span>
                                                <span>{point}</span>
                                              </li>
                                            ))}
                                          </ul>
                                        </div>
                                      )}

                                      {/* Customer Questions - Collapsible list */}
                                      {report.conversation.customer_questions &&
                                        report.conversation.customer_questions.length > 0 && (
                                          <details className="bg-white rounded-lg border border-slate-200 p-3">
                                            <summary className="text-xs font-semibold text-slate-600 cursor-pointer hover:text-slate-800">
                                              Customer Questions ({report.conversation.customer_questions.length})
                                            </summary>
                                            <ul className="mt-2 space-y-1">
                                              {report.conversation.customer_questions.map((question, idx) => (
                                                <li
                                                  key={`question-${idx}`}
                                                  className="text-sm text-slate-700 flex items-start gap-2"
                                                >
                                                  <MessageSquare className="w-3 h-3 text-indigo-400 mt-1 flex-shrink-0" />
                                                  <span>{question}</span>
                                                </li>
                                              ))}
                                            </ul>
                                          </details>
                                        )}
                                    </div>
                                  )}

                                  {/* Recommended Actions Section */}
                                  {report.recommended_actions && report.recommended_actions.length > 0 && (
                                    <div className="space-y-2">
                                      <p className="text-sm font-semibold text-slate-700">Recommended Actions</p>
                                      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                                        {/* Sort by priority: urgent > high > medium > low */}
                                        {[...report.recommended_actions]
                                          .sort((a, b) => {
                                            const priorityOrder: Record<string, number> = {
                                              urgent: 0,
                                              high: 1,
                                              medium: 2,
                                              low: 3,
                                            }
                                            return (priorityOrder[a.priority] ?? 4) - (priorityOrder[b.priority] ?? 4)
                                          })
                                          .map((action, idx) => {
                                            const ActionIcon = ACTION_ICONS[action.action] || AlertCircle
                                            const priorityConfig =
                                              PRIORITY_CONFIG[action.priority] || PRIORITY_CONFIG.low

                                            return (
                                              <div
                                                key={idx}
                                                className="flex items-start gap-3 p-3 bg-white rounded-lg border border-slate-200"
                                              >
                                                <div className={`p-2 rounded-lg ${priorityConfig.bgColor}`}>
                                                  <ActionIcon className={`w-4 h-4 ${priorityConfig.color}`} />
                                                </div>
                                                <div className="flex-1 min-w-0">
                                                  <div className="flex items-center gap-2 mb-1">
                                                    <span className="text-sm font-medium text-slate-900 capitalize">
                                                      {action.action.replace(/_/g, " ")}
                                                    </span>
                                                    <Badge
                                                      className={`text-[10px] px-1.5 py-0 ${priorityConfig.bgColor} ${priorityConfig.color} border ${priorityConfig.borderColor}`}
                                                    >
                                                      {action.priority.toUpperCase()}
                                                    </Badge>
                                                  </div>
                                                  <p className="text-xs text-slate-500 line-clamp-2">
                                                    {action.description}
                                                  </p>
                                                </div>
                                              </div>
                                            )
                                          })}
                                      </div>
                                    </div>
                                  )}

                                  {/* Show message if no data */}
                                  {(!report.conversation ||
                                    (!report.conversation.services_discussed?.length &&
                                      !report.conversation.key_points?.length &&
                                      !report.conversation.customer_questions?.length &&
                                      !report.conversation.cargo_type &&
                                      !report.conversation.timeline &&
                                      !report.conversation.route_discussed &&
                                      !report.conversation.last_stage)) &&
                                    (!report.recommended_actions || report.recommended_actions.length === 0) && (
                                      <p className="text-sm text-slate-500 text-center py-4">
                                        No additional context available for this call
                                      </p>
                                    )}
                                </div>
                              </TableCell>
                            </TableRow>
                          )}
                        </Fragment>
                      )
                    })
                  )}
                </TableBody>
              </Table>
            </div>

            {/* Pagination */}
            {filteredReports.length > 0 && (
              <div className="flex items-center justify-between px-4 py-3 border-t border-slate-200 bg-slate-50/50">
                <div className="flex items-center gap-2 text-sm text-slate-600">
                  <span>Show</span>
                  <Select
                    value={String(itemsPerPage)}
                    onValueChange={(v) => {
                      setItemsPerPage(Number(v))
                      setCurrentPage(1)
                    }}
                  >
                    <SelectTrigger className="h-8 w-16 bg-white border-slate-200">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent className="bg-white border-slate-200">
                      <SelectItem value="10">10</SelectItem>
                      <SelectItem value="25">25</SelectItem>
                      <SelectItem value="50">50</SelectItem>
                    </SelectContent>
                  </Select>
                  <span>of {filteredReports.length} calls</span>
                </div>

                <div className="flex items-center gap-1">
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={currentPage === 1}
                    onClick={() => setCurrentPage((p) => p - 1)}
                    className="h-8 px-3 bg-white border-slate-200 text-slate-600 hover:bg-slate-50 disabled:opacity-50"
                  >
                    Previous
                  </Button>
                  {Array.from({ length: Math.min(5, totalPages) }, (_, i) => {
                    let page: number
                    if (totalPages <= 5) {
                      page = i + 1
                    } else if (currentPage <= 3) {
                      page = i + 1
                    } else if (currentPage >= totalPages - 2) {
                      page = totalPages - 4 + i
                    } else {
                      page = currentPage - 2 + i
                    }
                    return (
                      <Button
                        key={page}
                        variant={currentPage === page ? "default" : "outline"}
                        size="sm"
                        onClick={() => setCurrentPage(page)}
                        className={`h-8 w-8 p-0 ${
                          currentPage === page
                            ? "bg-indigo-600 text-white hover:bg-indigo-700"
                            : "bg-white border-slate-200 text-slate-600 hover:bg-slate-50"
                        }`}
                      >
                        {page}
                      </Button>
                    )
                  })}
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={currentPage === totalPages}
                    onClick={() => setCurrentPage((p) => p + 1)}
                    className="h-8 px-3 bg-white border-slate-200 text-slate-600 hover:bg-slate-50 disabled:opacity-50"
                  >
                    Next
                  </Button>
                </div>
              </div>
            )}
          </Card>
        </TabsContent>

        {/* Actions Tab */}
        <TabsContent value="actions" className="mt-0">
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            {/* High Priority */}
            <Card className="bg-white border-slate-200 shadow-sm">
              <div className="p-4 border-b border-slate-200 bg-red-50">
                <h3 className="font-semibold text-red-700 flex items-center gap-2">
                  <AlertCircle className="w-5 h-5" />
                  High Priority
                </h3>
              </div>
              <div className="p-4 space-y-3 max-h-[500px] overflow-y-auto">
                {actions.filter((a) => a.priority === "high").length === 0 ? (
                  <p className="text-sm text-slate-500 text-center py-4">No high priority actions</p>
                ) : (
                  actions
                    .filter((a) => a.priority === "high")
                    .map((action, idx) => {
                      const ActionIcon = ACTION_ICONS[action.action] || AlertCircle
                      return (
                        <div key={idx} className="p-3 bg-slate-50 rounded-lg border border-slate-200">
                          <div className="flex items-start gap-3">
                            <div className="p-2 rounded-lg bg-red-100">
                              <ActionIcon className="w-4 h-4 text-red-600" />
                            </div>
                            <div className="flex-1 min-w-0">
                              <p className="text-sm font-medium text-slate-900">{action.customer_name}</p>
                              <p className="text-xs text-slate-500">{action.customer_phone}</p>
                              <p className="text-xs text-slate-600 mt-1 capitalize">
                                {action.action.replace(/_/g, " ")}
                              </p>
                              <p className="text-xs text-slate-400 mt-1">
                                {new Date(action.call_date).toLocaleDateString()}
                              </p>
                            </div>
                          </div>
                        </div>
                      )
                    })
                )}
              </div>
            </Card>

            {/* Medium Priority */}
            <Card className="bg-white border-slate-200 shadow-sm">
              <div className="p-4 border-b border-slate-200 bg-amber-50">
                <h3 className="font-semibold text-amber-700 flex items-center gap-2">
                  <CalendarClock className="w-5 h-5" />
                  Medium Priority
                </h3>
              </div>
              <div className="p-4 space-y-3 max-h-[500px] overflow-y-auto">
                {actions.filter((a) => a.priority === "medium").length === 0 ? (
                  <p className="text-sm text-slate-500 text-center py-4">No medium priority actions</p>
                ) : (
                  actions
                    .filter((a) => a.priority === "medium")
                    .map((action, idx) => {
                      const ActionIcon = ACTION_ICONS[action.action] || AlertCircle
                      return (
                        <div key={idx} className="p-3 bg-slate-50 rounded-lg border border-slate-200">
                          <div className="flex items-start gap-3">
                            <div className="p-2 rounded-lg bg-amber-100">
                              <ActionIcon className="w-4 h-4 text-amber-600" />
                            </div>
                            <div className="flex-1 min-w-0">
                              <p className="text-sm font-medium text-slate-900">{action.customer_name}</p>
                              <p className="text-xs text-slate-500">{action.customer_phone}</p>
                              <p className="text-xs text-slate-600 mt-1 capitalize">
                                {action.action.replace(/_/g, " ")}
                              </p>
                              <p className="text-xs text-slate-400 mt-1">
                                {new Date(action.call_date).toLocaleDateString()}
                              </p>
                            </div>
                          </div>
                        </div>
                      )
                    })
                )}
              </div>
            </Card>

            {/* Low Priority */}
            <Card className="bg-white border-slate-200 shadow-sm">
              <div className="p-4 border-b border-slate-200 bg-slate-100">
                <h3 className="font-semibold text-slate-700 flex items-center gap-2">
                  <Clipboard className="w-5 h-5" />
                  Low Priority
                </h3>
              </div>
              <div className="p-4 space-y-3 max-h-[500px] overflow-y-auto">
                {actions.filter((a) => a.priority === "low").length === 0 ? (
                  <p className="text-sm text-slate-500 text-center py-4">No low priority actions</p>
                ) : (
                  actions
                    .filter((a) => a.priority === "low")
                    .map((action, idx) => {
                      const ActionIcon = ACTION_ICONS[action.action] || AlertCircle
                      return (
                        <div key={idx} className="p-3 bg-slate-50 rounded-lg border border-slate-200">
                          <div className="flex items-start gap-3">
                            <div className="p-2 rounded-lg bg-slate-200">
                              <ActionIcon className="w-4 h-4 text-slate-600" />
                            </div>
                            <div className="flex-1 min-w-0">
                              <p className="text-sm font-medium text-slate-900">{action.customer_name}</p>
                              <p className="text-xs text-slate-500">{action.customer_phone}</p>
                              <p className="text-xs text-slate-600 mt-1 capitalize">
                                {action.action.replace(/_/g, " ")}
                              </p>
                              <p className="text-xs text-slate-400 mt-1">
                                {new Date(action.call_date).toLocaleDateString()}
                              </p>
                            </div>
                          </div>
                        </div>
                      )
                    })
                )}
              </div>
            </Card>
          </div>
        </TabsContent>
      </Tabs>

      {/* Transcript Modal */}
      <Dialog open={transcriptModalOpen} onOpenChange={setTranscriptModalOpen}>
        <DialogContent className="!max-w-4xl w-[95vw] !bg-white border-slate-200 shadow-2xl p-0 gap-0 h-[85vh] flex flex-col rounded-xl">
          <DialogTitle className="sr-only">Conversation Transcript</DialogTitle>
          {loadingTranscript ? (
            <div className="flex-1 flex items-center justify-center">
              <RefreshCw className="w-8 h-8 animate-spin text-indigo-600" />
            </div>
          ) : (
            <>
              {/* Header */}
              <div className="px-6 py-4 border-b border-slate-200 bg-slate-50 flex-shrink-0 rounded-t-xl">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <div className="w-10 h-10 rounded-full bg-gradient-to-br from-indigo-500 to-blue-600 flex items-center justify-center flex-shrink-0 shadow-md">
                      <span className="text-white font-bold text-sm">
                        {(selectedCallForTranscript?.customer_name ||
                          selectedCallForTranscript?.customer_phone ||
                          "U")[0].toUpperCase()}
                      </span>
                    </div>
                    <div>
                      <div className="font-semibold text-slate-900">
                        {selectedCallForTranscript?.customer_name ||
                          selectedCallForTranscript?.customer_phone ||
                          "Unknown"}
                      </div>
                      <div className="text-sm text-slate-500">{selectedCallForTranscript?.customer_phone}</div>
                    </div>
                  </div>

                  <div className="flex items-center gap-2">
                    {selectedCallForTranscript?.script_id && (
                      <Badge className="bg-indigo-50 text-indigo-700 border-indigo-200">
                        {selectedCallForTranscript.script_id}
                      </Badge>
                    )}
                    <button
                      onClick={() => setTranscriptModalOpen(false)}
                      className="w-8 h-8 rounded-lg bg-slate-100 hover:bg-slate-200 flex items-center justify-center text-slate-500 hover:text-slate-700 transition-colors"
                    >
                      <X className="w-5 h-5" />
                    </button>
                  </div>
                </div>
              </div>

              {/* Conversation Header */}
              <div className="px-6 py-3 border-b border-slate-100 bg-white flex items-center justify-between flex-shrink-0">
                <span className="text-base font-semibold text-slate-800">Conversation Transcript</span>
                <span className="text-sm text-slate-500 bg-slate-100 px-3 py-1 rounded-full font-medium">
                  {transcriptMessages.length} messages
                </span>
              </div>

              {/* Messages */}
              <div className="flex-1 overflow-y-auto bg-slate-50/50">
                <div className="p-6">
                  <div className="space-y-4 max-w-3xl mx-auto">
                    {transcriptMessages.length === 0 ? (
                      <div className="text-center py-20 text-slate-400">
                        <MessageSquare className="w-16 h-16 mx-auto mb-4 text-slate-200" />
                        <p className="text-base">No conversation data available</p>
                      </div>
                    ) : (
                      transcriptMessages.map((msg, idx) => {
                        const isBot = msg.speaker === "bot" || msg.speaker === "assistant" || msg.speaker === "ai"
                        return (
                          <div key={idx} className={`flex ${isBot ? "justify-start" : "justify-end"}`}>
                            <div
                              className={`max-w-[75%] px-5 py-4 rounded-2xl shadow-sm ${
                                isBot
                                  ? "bg-white border border-slate-200 rounded-bl-md"
                                  : "bg-gradient-to-r from-indigo-600 to-blue-600 text-white rounded-br-md shadow-md"
                              }`}
                            >
                              <p className={`text-sm leading-relaxed ${isBot ? "text-slate-800" : "text-white"}`}>
                                {msg.message_text}
                              </p>
                              <p className={`text-xs mt-2 ${isBot ? "text-slate-400" : "text-indigo-200"}`}>
                                {isBot ? "AI Agent" : "Customer"} •{" "}
                                {new Date(msg.timestamp).toLocaleTimeString("en-US", {
                                  hour: "2-digit",
                                  minute: "2-digit",
                                  second: "2-digit",
                                })}
                              </p>
                            </div>
                          </div>
                        )
                      })
                    )}
                  </div>
                </div>
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  )
}
