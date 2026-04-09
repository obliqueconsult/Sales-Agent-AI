"use client"

import type React from "react"

import { useState, useEffect, useCallback } from "react"
import { Card } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Badge } from "@/components/ui/badge"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Checkbox } from "@/components/ui/checkbox"
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { useToast } from "@/hooks/use-toast"
import { apiFetch } from "@/lib/api"
import { cn } from "@/lib/utils"
import {
  Mail,
  FileText,
  Phone,
  AlertTriangle,
  CheckSquare,
  MoreHorizontal,
  Search,
  Clock,
  Play,
  X,
  AlertCircle,
  CheckCircle2,
  Circle,
  Loader2,
  RefreshCw,
  ListTodo,
  LayoutGrid,
  LayoutList,
  TrendingUp,
  TrendingDown,
  Minus,
  BarChart3,
  Activity,
  Zap,
} from "lucide-react"

import { ExecuteActionDialog } from "@/components/execute-action-dialog"

// Types
type ActionType = "SEND_EMAIL" | "SEND_DOCUMENT" | "FOLLOWUP_CALL" | "ESCALATE" | "CREATE_TASK" | "OTHER"
type ActionPriority = "LOW" | "MEDIUM" | "HIGH"
type ActionStatus = "OPEN" | "IN_PROGRESS" | "DONE" | "CANCELED"

interface SentimentPoint {
  timestamp: string
  score: number
  label: string
}

interface CallAnalysis {
  call_sid: string
  outcome: string
  outcome_confidence: number
  interest_level: "high" | "medium" | "low" | "none"
  sentiment: {
    overall: "positive" | "neutral" | "negative" | "mixed"
    score: number
    trend: "improving" | "stable" | "declining"
    history: SentimentPoint[]
  }
  confidence: {
    score: number
    factors: string[]
  }
  conversation: {
    total_turns: number
    customer_questions: number
    objections_raised: number
    topics_discussed: string[]
  }
  summary: string
  analysis_status: "complete" | "partial" | "failed"
  analyzed_at: string
}

interface Action {
  id: string
  action_type: ActionType
  title: string
  description?: string
  priority: ActionPriority
  status: ActionStatus
  due_date?: string
  owner_id?: string
  confidence: number
  customer_phone?: string
  customer_name?: string
  call_count: number
  evidence_quotes?: string[]
  call_sid?: string
  notes?: string
  created_at: string
  updated_at: string
}

interface ActionStats {
  total: number
  by_status: { OPEN: number; IN_PROGRESS: number; DONE: number; CANCELED: number }
  by_type: Record<ActionType, number>
  by_priority: { LOW: number; MEDIUM: number; HIGH: number }
  overdue: number
}

interface ActionsTabProps {
  backendUrl: string
  socket: any
}

const normalizeAction = (item: any): Action => {
  const callSid =
    item.call_sid || (Array.isArray(item.call_sids) && item.call_sids.length > 0 ? item.call_sids[0] : undefined)
  return {
    id: String(item.id),
    action_type: item.action_type || item.type,
    title: item.title,
    description: item.description,
    priority: item.priority,
    status: item.status,
    due_date: item.due_date || item.due_at,
    owner_id: item.owner_id,
    confidence: item.confidence ?? 1,
    customer_phone: item.customer_phone,
    customer_name: item.customer_name,
    call_count: item.call_count ?? (Array.isArray(item.call_sids) ? item.call_sids.length : 0),
    evidence_quotes: item.evidence_quotes,
    call_sid: callSid,
    notes: item.notes,
    created_at: item.created_at,
    updated_at: item.updated_at,
  }
}

// Action type configuration
const TYPE_CONFIG: Record<ActionType, { icon: React.ElementType; label: string; color: string; bgColor: string }> = {
  SEND_EMAIL: { icon: Mail, label: "Send Email", color: "text-blue-600", bgColor: "bg-blue-100" },
  SEND_DOCUMENT: { icon: FileText, label: "Send Document", color: "text-purple-600", bgColor: "bg-purple-100" },
  FOLLOWUP_CALL: { icon: Phone, label: "Follow-up Call", color: "text-emerald-600", bgColor: "bg-emerald-100" },
  ESCALATE: { icon: AlertTriangle, label: "Escalate", color: "text-red-600", bgColor: "bg-red-100" },
  CREATE_TASK: { icon: CheckSquare, label: "Create Task", color: "text-amber-600", bgColor: "bg-amber-100" },
  OTHER: { icon: MoreHorizontal, label: "Other", color: "text-slate-600", bgColor: "bg-slate-100" },
}

const PRIORITY_CONFIG: Record<ActionPriority, { label: string; color: string; bgColor: string; borderColor: string }> =
  {
    HIGH: { label: "High", color: "text-red-700", bgColor: "bg-red-50", borderColor: "border-red-200" },
    MEDIUM: { label: "Medium", color: "text-amber-700", bgColor: "bg-amber-50", borderColor: "border-amber-200" },
    LOW: { label: "Low", color: "text-emerald-700", bgColor: "bg-emerald-50", borderColor: "border-emerald-200" },
  }

const STATUS_CONFIG: Record<ActionStatus, { label: string; icon: React.ElementType; color: string; bgColor: string }> =
  {
    OPEN: { label: "Open", icon: Circle, color: "text-slate-600", bgColor: "bg-slate-100" },
    IN_PROGRESS: { label: "In Progress", icon: Loader2, color: "text-blue-600", bgColor: "bg-blue-100" },
    DONE: { label: "Done", icon: CheckCircle2, color: "text-emerald-600", bgColor: "bg-emerald-100" },
    CANCELED: { label: "Canceled", icon: X, color: "text-slate-400", bgColor: "bg-slate-100" },
  }

function SentimentTrend({
  history,
  trend,
  overall,
}: {
  history: SentimentPoint[]
  trend: "improving" | "stable" | "declining"
  overall: string
}) {
  const maxScore = Math.max(...history.map((h) => h.score), 1)
  const minScore = Math.min(...history.map((h) => h.score), 0)
  const range = maxScore - minScore || 1

  const trendConfig = {
    improving: { icon: TrendingUp, color: "text-emerald-500", label: "Improving" },
    stable: { icon: Minus, color: "text-slate-500", label: "Stable" },
    declining: { icon: TrendingDown, color: "text-red-500", label: "Declining" },
  }

  const sentimentConfig: Record<string, { color: string; bgColor: string }> = {
    positive: { color: "text-emerald-700", bgColor: "bg-emerald-100" },
    neutral: { color: "text-slate-700", bgColor: "bg-slate-100" },
    negative: { color: "text-red-700", bgColor: "bg-red-100" },
    mixed: { color: "text-amber-700", bgColor: "bg-amber-100" },
  }

  const TrendIcon = trendConfig[trend]?.icon || Minus
  const config = sentimentConfig[overall] || sentimentConfig.neutral

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <Badge className={cn(config.bgColor, config.color, "capitalize")}>{overall}</Badge>
        <div className={cn("flex items-center gap-1 text-xs", trendConfig[trend]?.color)}>
          <TrendIcon className="w-3 h-3" />
          <span>{trendConfig[trend]?.label}</span>
        </div>
      </div>

      {/* Sparkline */}
      <div className="flex items-end gap-0.5 h-8">
        {history.slice(-20).map((point, i) => {
          const height = ((point.score - minScore) / range) * 100
          const color = point.score >= 0.6 ? "bg-emerald-400" : point.score >= 0.4 ? "bg-amber-400" : "bg-red-400"
          return (
            <div
              key={i}
              className={cn("flex-1 rounded-sm transition-all", color)}
              style={{ height: `${Math.max(height, 10)}%` }}
              title={`${point.label}: ${(point.score * 100).toFixed(0)}%`}
            />
          )
        })}
      </div>
    </div>
  )
}

function ConfidenceBadge({
  score,
  factors,
}: {
  score: number
  factors: string[]
}) {
  const percentage = Math.round(score * 100)
  const color = percentage >= 80 ? "text-emerald-600" : percentage >= 60 ? "text-amber-600" : "text-red-600"
  const bgColor = percentage >= 80 ? "bg-emerald-50" : percentage >= 60 ? "bg-amber-50" : "bg-red-50"

  return (
    <div className={cn("p-3 rounded-lg", bgColor)}>
      <div className="flex items-center justify-between mb-2">
        <span className="text-xs font-medium text-slate-600">AI Confidence</span>
        <span className={cn("text-lg font-bold", color)}>{percentage}%</span>
      </div>
      <div className="h-2 bg-slate-200 rounded-full overflow-hidden mb-2">
        <div
          className={cn(
            "h-full rounded-full transition-all",
            percentage >= 80 ? "bg-emerald-500" : percentage >= 60 ? "bg-amber-500" : "bg-red-500",
          )}
          style={{ width: `${percentage}%` }}
        />
      </div>
      {factors.length > 0 && (
        <div className="space-y-1">
          <span className="text-xs text-slate-500">Contributing factors:</span>
          <div className="flex flex-wrap gap-1">
            {factors.map((factor, i) => (
              <Badge key={i} variant="outline" className="text-xs bg-white">
                {factor}
              </Badge>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

function AnalysisVerification({
  status,
  analyzedAt,
}: {
  status: "complete" | "partial" | "failed"
  analyzedAt?: string
}) {
  const statusConfig = {
    complete: {
      icon: CheckCircle2,
      color: "text-emerald-600",
      bgColor: "bg-emerald-50",
      label: "Analysis Complete",
      description: "All data processed successfully",
    },
    partial: {
      icon: AlertCircle,
      color: "text-amber-600",
      bgColor: "bg-amber-50",
      label: "Partial Analysis",
      description: "Some data could not be processed",
    },
    failed: {
      icon: X,
      color: "text-red-600",
      bgColor: "bg-red-50",
      label: "Analysis Failed",
      description: "Unable to analyze call data",
    },
  }

  const config = statusConfig[status]
  const Icon = config.icon

  return (
    <div className={cn("flex items-center gap-2 p-2 rounded-lg", config.bgColor)}>
      <Icon className={cn("w-4 h-4", config.color)} />
      <div className="flex-1">
        <span className={cn("text-sm font-medium", config.color)}>{config.label}</span>
        {analyzedAt && <p className="text-xs text-slate-500">{new Date(analyzedAt).toLocaleString()}</p>}
      </div>
    </div>
  )
}

export function ActionsTab({ backendUrl, socket }: ActionsTabProps) {
  const { toast } = useToast()
  const [actions, setActions] = useState<Action[]>([])
  const [stats, setStats] = useState<ActionStats | null>(null)
  const [loading, setLoading] = useState(true)
  const [searchTerm, setSearchTerm] = useState("")
  const [statusFilter, setStatusFilter] = useState<ActionStatus[]>([])
  const [typeFilter, setTypeFilter] = useState<ActionType | "">("")
  const [priorityFilter, setPriorityFilter] = useState<ActionPriority | "">("")
  const [sortBy, setSortBy] = useState<"due_date" | "priority" | "created_at">("due_date")
  const [viewMode, setViewMode] = useState<"list" | "kanban">("list")
  const [selectedActions, setSelectedActions] = useState<string[]>([])
  const [selectedAction, setSelectedAction] = useState<Action | null>(null)
  const [detailTab, setDetailTab] = useState("details")
  const [executeDialogOpen, setExecuteDialogOpen] = useState(false)
  const [actionToExecute, setActionToExecute] = useState<Action | null>(null)
  const [callAnalysis, setCallAnalysis] = useState<CallAnalysis | null>(null)

  // Load actions from API
  const loadActions = useCallback(async () => {
    if (!backendUrl) return
    setLoading(true)
    try {
      const params = new URLSearchParams()
      if (statusFilter.length === 1) params.set("status", statusFilter[0])
      if (typeFilter) params.set("action_type", typeFilter)
      if (priorityFilter) params.set("priority", priorityFilter)
      params.set("sort_by", sortBy)

      console.log("[v0] Fetching actions from:", `${backendUrl}/api/actions?${params.toString()}`)
      const response = await apiFetch(`${backendUrl}/api/actions?${params.toString()}`)
      const data = await response.json()
      console.log("[v0] Actions API response:", data)

      if (Array.isArray(data)) {
        setActions(data.map(normalizeAction))
      } else if (data.items && Array.isArray(data.items)) {
        setActions(data.items.map(normalizeAction))
      } else if (data.actions && Array.isArray(data.actions)) {
        setActions(data.actions.map(normalizeAction))
      } else {
        console.log("[v0] Unexpected response format, using empty array")
        setActions([])
      }
    } catch (error) {
      console.log("[v0] Actions fetch error:", error)
      setActions([])
    } finally {
      setLoading(false)
    }
  }, [backendUrl, statusFilter, typeFilter, priorityFilter, sortBy])

  // Load stats
  const loadStats = useCallback(async () => {
    if (!backendUrl) return
    try {
      console.log("[v0] Fetching action stats from:", `${backendUrl}/api/actions/stats`)
      const response = await apiFetch(`${backendUrl}/api/actions/stats`)
      const data = await response.json()
      console.log("[v0] Stats API response:", data)
      if (data) setStats(data)
    } catch (error) {
      console.log("[v0] Stats fetch error:", error)
      setStats(null)
    }
  }, [backendUrl])

  // Load call analysis for selected action
  const loadCallAnalysis = useCallback(
    async (callSid: string) => {
      if (!backendUrl || !callSid) return
      try {
        const data = await apiFetch(`${backendUrl}/api/calls/${callSid}/analysis`)
        setCallAnalysis(data)
      } catch (error) {
        setCallAnalysis(null)
      }
    },
    [backendUrl],
  )

  useEffect(() => {
    loadActions()
    loadStats()
  }, [loadActions, loadStats])

  useEffect(() => {
    if (selectedAction?.call_sid) {
      loadCallAnalysis(selectedAction.call_sid)
    } else {
      setCallAnalysis(null)
    }
  }, [selectedAction, loadCallAnalysis])

  // Filter actions
  const filteredActions = actions.filter((action) => {
    if (searchTerm) {
      const search = searchTerm.toLowerCase()
      if (!action.title.toLowerCase().includes(search) && !action.customer_name?.toLowerCase().includes(search)) {
        return false
      }
    }
    return true
  })

  // Sort actions
  const sortedActions = [...filteredActions].sort((a, b) => {
    if (sortBy === "due_date") {
      if (!a.due_date) return 1
      if (!b.due_date) return -1
      return new Date(a.due_date).getTime() - new Date(b.due_date).getTime()
    }
    if (sortBy === "priority") {
      const priorityOrder = { HIGH: 0, MEDIUM: 1, LOW: 2 }
      return priorityOrder[a.priority] - priorityOrder[b.priority]
    }
    return new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
  })

  // Update action status
  const updateActionStatus = async (actionId: string, status: ActionStatus) => {
    try {
      if (backendUrl) {
        await apiFetch(`${backendUrl}/api/actions/${actionId}`, {
          method: "PATCH",
          body: JSON.stringify({ status }),
        })
      }
      setActions((prev) => prev.map((a) => (a.id === actionId ? { ...a, status } : a)))
      toast({ title: "Status updated" })
    } catch (error) {
      toast({ title: "Failed to update status", variant: "destructive" })
    }
  }

  // Bulk update
  const bulkUpdateStatus = async (status: ActionStatus) => {
    for (const id of selectedActions) {
      await updateActionStatus(id, status)
    }
    setSelectedActions([])
  }

  // Execute action
  const handleExecuteAction = (action: Action) => {
    setActionToExecute(action)
    setExecuteDialogOpen(true)
  }

  // Get icon for action type
  const getTypeIcon = (type: ActionType) => {
    const config = TYPE_CONFIG[type]
    return config ? <config.icon className="w-4 h-4" /> : <Circle className="w-4 h-4" />
  }

  // Get priority badge color
  const getPriorityColor = (priority: ActionPriority) => {
    return (
      PRIORITY_CONFIG[priority].bgColor +
      " " +
      PRIORITY_CONFIG[priority].color +
      " " +
      PRIORITY_CONFIG[priority].borderColor
    )
  }

  // Get status badge
  const getStatusBadge = (status: ActionStatus) => {
    const config = STATUS_CONFIG[status]
    return config ? (
      <Badge variant="outline" className={cn(config.bgColor, config.color)}>
        {config.label}
      </Badge>
    ) : (
      <Badge variant="outline" className="bg-slate-50 text-slate-600 border-slate-200">
        Unknown
      </Badge>
    )
  }

  // Check if action is overdue
  const isOverdue = (action: Action) => {
    if (!action.due_date || action.status === "DONE" || action.status === "CANCELED") return false
    return new Date(action.due_date) < new Date()
  }

  return (
    <div className="space-y-4">
      {/* Stats Cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-4">
        <Card className="p-3 bg-white border-slate-200">
          <div className="flex items-center gap-2">
            <div className="p-1.5 bg-indigo-100 rounded-lg">
              <Zap className="h-4 w-4 text-indigo-600" />
            </div>
            <div>
              <p className="text-xs text-slate-500">Total Actions</p>
              <p className="text-lg font-semibold text-slate-900">{stats?.total || 0}</p>
            </div>
          </div>
        </Card>
        <Card className="p-3 bg-white border-slate-200">
          <div className="flex items-center gap-2">
            <div className="p-1.5 bg-red-100 rounded-lg">
              <AlertTriangle className="h-4 w-4 text-red-600" />
            </div>
            <div>
              <p className="text-xs text-slate-500">High Priority</p>
              <p className="text-lg font-semibold text-slate-900">{stats?.by_priority?.HIGH || 0}</p>
            </div>
          </div>
        </Card>
        <Card className="p-3 bg-white border-slate-200">
          <div className="flex items-center gap-2">
            <div className="p-1.5 bg-amber-100 rounded-lg">
              <Clock className="h-4 w-4 text-amber-600" />
            </div>
            <div>
              <p className="text-xs text-slate-500">Overdue</p>
              <p className="text-lg font-semibold text-slate-900">{stats?.overdue || 0}</p>
            </div>
          </div>
        </Card>
        <Card className="p-3 bg-white border-slate-200">
          <div className="flex items-center gap-2">
            <div className="p-1.5 bg-emerald-100 rounded-lg">
              <CheckCircle2 className="h-4 w-4 text-emerald-600" />
            </div>
            <div>
              <p className="text-xs text-slate-500">Completed</p>
              <p className="text-lg font-semibold text-slate-900">{stats?.by_status?.DONE || 0}</p>
            </div>
          </div>
        </Card>
      </div>

      {/* Filter Bar */}
      <Card className="p-3 bg-white border-slate-200">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
            <Input
              placeholder="Search actions..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              className="pl-8 h-8 text-sm bg-white border-slate-200"
            />
          </div>
          <Select
            value={typeFilter || "all"}
            onValueChange={(v) => setTypeFilter(v === "all" ? "" : (v as ActionType))}
          >
            <SelectTrigger className="w-[140px] h-8 text-sm bg-white border-slate-200">
              <SelectValue placeholder="All Types" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Types</SelectItem>
              <SelectItem value="SEND_EMAIL">Send Email</SelectItem>
              <SelectItem value="FOLLOWUP_CALL">Follow-up Call</SelectItem>
              <SelectItem value="SEND_DOCUMENT">Send Document</SelectItem>
              <SelectItem value="ESCALATE">Escalate</SelectItem>
              <SelectItem value="CREATE_TASK">Create Task</SelectItem>
              <SelectItem value="OTHER">Other</SelectItem>
            </SelectContent>
          </Select>
          <Select
            value={priorityFilter || "all"}
            onValueChange={(v) => setPriorityFilter(v === "all" ? "" : (v as ActionPriority))}
          >
            <SelectTrigger className="w-[130px] h-8 text-sm bg-white border-slate-200">
              <SelectValue placeholder="All Priority" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Priority</SelectItem>
              <SelectItem value="HIGH">High</SelectItem>
              <SelectItem value="MEDIUM">Medium</SelectItem>
              <SelectItem value="LOW">Low</SelectItem>
            </SelectContent>
          </Select>
          <Select value={sortBy} onValueChange={(v) => setSortBy(v as typeof sortBy)}>
            <SelectTrigger className="w-[130px] h-8 text-sm bg-white border-slate-200">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="due_date">Due Date</SelectItem>
              <SelectItem value="priority">Priority</SelectItem>
              <SelectItem value="created_at">Created</SelectItem>
            </SelectContent>
          </Select>
          <div className="flex items-center gap-1 border border-slate-200 rounded-md p-0.5">
            <Button
              variant="ghost"
              size="sm"
              className={cn("h-7 w-7 p-0", viewMode === "list" && "bg-slate-100")}
              onClick={() => setViewMode("list")}
            >
              <LayoutList className="w-4 h-4" />
            </Button>
            <Button
              variant="ghost"
              size="sm"
              className={cn("h-7 w-7 p-0", viewMode === "kanban" && "bg-slate-100")}
              onClick={() => setViewMode("kanban")}
            >
              <LayoutGrid className="w-4 h-4" />
            </Button>
          </div>
          <Button
            variant="outline"
            size="sm"
            className="h-8 bg-transparent"
            onClick={() => {
              loadActions()
              loadStats()
            }}
          >
            <RefreshCw className="w-3.5 h-3.5 mr-1" />
            Refresh
          </Button>
        </div>
      </Card>

      {/* Bulk Actions */}
      {selectedActions.length > 0 && (
        <Card className="p-2 bg-indigo-50 border-indigo-200">
          <div className="flex items-center gap-2">
            <span className="text-sm font-medium text-indigo-700">{selectedActions.length} selected</span>
            <Button
              size="sm"
              variant="outline"
              className="h-7 text-xs bg-transparent"
              onClick={() => bulkUpdateStatus("DONE")}
            >
              Mark Done
            </Button>
            <Button
              size="sm"
              variant="outline"
              className="h-7 text-xs bg-transparent"
              onClick={() => bulkUpdateStatus("CANCELED")}
            >
              Cancel
            </Button>
            <Button size="sm" variant="ghost" className="h-7 text-xs" onClick={() => setSelectedActions([])}>
              Clear
            </Button>
          </div>
        </Card>
      )}

      {/* Actions List */}
      {viewMode === "list" ? (
        <Card className="bg-white border-slate-200 overflow-hidden">
          <ScrollArea className="max-h-[calc(100vh-380px)]">
            <div className="divide-y divide-slate-100">
              {sortedActions.map((action) => (
                <div
                  key={action.id}
                  className={cn(
                    "flex items-center gap-3 p-3 hover:bg-slate-50 cursor-pointer transition-colors",
                    isOverdue(action) && "bg-red-50/50",
                  )}
                  onClick={() => setSelectedAction(action)}
                >
                  <Checkbox
                    checked={selectedActions.includes(action.id)}
                    onCheckedChange={(checked) => {
                      if (checked) {
                        setSelectedActions([...selectedActions, action.id])
                      } else {
                        setSelectedActions(selectedActions.filter((id) => id !== action.id))
                      }
                    }}
                    onClick={(e) => e.stopPropagation()}
                  />
                  <div
                    className={cn(
                      "w-8 h-8 rounded-lg flex items-center justify-center",
                      TYPE_CONFIG[action.action_type].bgColor + " " + TYPE_CONFIG[action.action_type].color,
                    )}
                  >
                    {getTypeIcon(action.action_type)}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="font-medium text-sm text-slate-900 truncate">{action.title}</span>
                      <Badge
                        variant="outline"
                        className={cn("text-[10px] px-1.5 py-0", getPriorityColor(action.priority))}
                      >
                        {action.priority}
                      </Badge>
                    </div>
                    <div className="flex items-center gap-2 text-xs text-slate-500">
                      {action.customer_name && <span>{action.customer_name}</span>}
                      {action.due_date && (
                        <span className={cn(isOverdue(action) && "text-red-600 font-medium")}>
                          Due: {new Date(action.due_date).toLocaleDateString()}
                        </span>
                      )}
                    </div>
                  </div>
                  {getStatusBadge(action.status)}
                  <Button
                    size="sm"
                    variant="outline"
                    className="h-7 text-xs bg-transparent"
                    onClick={(e) => {
                      e.stopPropagation()
                      handleExecuteAction(action)
                    }}
                  >
                    <Play className="w-3 h-3 mr-1" />
                    Execute
                  </Button>
                  <DropdownMenu>
                    <DropdownMenuTrigger asChild onClick={(e) => e.stopPropagation()}>
                      <Button variant="ghost" size="sm" className="h-7 w-7 p-0">
                        <MoreHorizontal className="w-4 h-4" />
                      </Button>
                    </DropdownMenuTrigger>
                    <DropdownMenuContent align="end">
                      <DropdownMenuItem onClick={() => updateActionStatus(action.id, "IN_PROGRESS")}>
                        Mark In Progress
                      </DropdownMenuItem>
                      <DropdownMenuItem onClick={() => updateActionStatus(action.id, "DONE")}>
                        Mark Done
                      </DropdownMenuItem>
                      <DropdownMenuSeparator />
                      <DropdownMenuItem
                        onClick={() => updateActionStatus(action.id, "CANCELED")}
                        className="text-red-600"
                      >
                        Cancel
                      </DropdownMenuItem>
                    </DropdownMenuContent>
                  </DropdownMenu>
                </div>
              ))}
              {sortedActions.length === 0 && (
                <div className="p-8 text-center text-slate-500">
                  <ListTodo className="w-10 h-10 mx-auto mb-2 text-slate-300" />
                  <p>No actions found</p>
                </div>
              )}
            </div>
          </ScrollArea>
        </Card>
      ) : (
        /* Kanban View */
        <div className="grid grid-cols-4 gap-3">
          {(["OPEN", "IN_PROGRESS", "DONE", "CANCELED"] as ActionStatus[]).map((status) => (
            <div key={status} className="space-y-2">
              <div className="flex items-center gap-2 px-2">
                <span className="text-sm font-medium text-slate-700">{status.replace("_", " ")}</span>
                <Badge variant="outline" className="text-xs">
                  {sortedActions.filter((a) => a.status === status).length}
                </Badge>
              </div>
              <div className="space-y-2 min-h-[200px] p-2 bg-slate-50 rounded-lg">
                {sortedActions
                  .filter((a) => a.status === status)
                  .map((action) => (
                    <Card
                      key={action.id}
                      className="p-2 bg-white cursor-pointer hover:shadow-md transition-shadow"
                      onClick={() => setSelectedAction(action)}
                    >
                      <div className="flex items-start gap-2">
                        <div
                          className={cn(
                            "w-6 h-6 rounded flex items-center justify-center flex-shrink-0",
                            TYPE_CONFIG[action.action_type].bgColor + " " + TYPE_CONFIG[action.action_type].color,
                          )}
                        >
                          {getTypeIcon(action.action_type)}
                        </div>
                        <div className="flex-1 min-w-0">
                          <p className="text-xs font-medium text-slate-900 truncate">{action.title}</p>
                          <p className="text-[10px] text-slate-500 truncate">{action.customer_name}</p>
                        </div>
                      </div>
                      <div className="flex items-center justify-between mt-2">
                        <Badge
                          variant="outline"
                          className={cn("text-[10px] px-1 py-0", getPriorityColor(action.priority))}
                        >
                          {action.priority}
                        </Badge>
                        {action.due_date && (
                          <span className={cn("text-[10px]", isOverdue(action) ? "text-red-600" : "text-slate-500")}>
                            {new Date(action.due_date).toLocaleDateString()}
                          </span>
                        )}
                      </div>
                    </Card>
                  ))}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Action Detail Slide-over */}
      {selectedAction && (
        <Dialog open={!!selectedAction} onOpenChange={() => setSelectedAction(null)}>
          <DialogContent className="max-w-lg">
            <DialogHeader>
              <DialogTitle className="flex items-center gap-2">
                {getTypeIcon(selectedAction.action_type)}
                <span>{selectedAction.title}</span>
              </DialogTitle>
            </DialogHeader>
            <Tabs value={detailTab} onValueChange={setDetailTab}>
              <TabsList className="grid grid-cols-3 w-full">
                <TabsTrigger value="details">Details</TabsTrigger>
                <TabsTrigger value="analysis">Analysis</TabsTrigger>
                <TabsTrigger value="activity">Activity</TabsTrigger>
              </TabsList>
              <TabsContent value="details" className="space-y-3 mt-3">
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <Label className="text-xs text-slate-500">Status</Label>
                    <div className="mt-1">{getStatusBadge(selectedAction.status)}</div>
                  </div>
                  <div>
                    <Label className="text-xs text-slate-500">Priority</Label>
                    <Badge variant="outline" className={cn("mt-1", getPriorityColor(selectedAction.priority))}>
                      {selectedAction.priority}
                    </Badge>
                  </div>
                  <div>
                    <Label className="text-xs text-slate-500">Customer</Label>
                    <p className="text-sm mt-1">{selectedAction.customer_name || "N/A"}</p>
                  </div>
                  <div>
                    <Label className="text-xs text-slate-500">Due Date</Label>
                    <p className="text-sm mt-1">
                      {selectedAction.due_date ? new Date(selectedAction.due_date).toLocaleDateString() : "N/A"}
                    </p>
                  </div>
                </div>
                {selectedAction.description && (
                  <div>
                    <Label className="text-xs text-slate-500">Description</Label>
                    <p className="text-sm mt-1 text-slate-700">{selectedAction.description}</p>
                  </div>
                )}
                {selectedAction.evidence_quotes && selectedAction.evidence_quotes.length > 0 && (
                  <div>
                    <Label className="text-xs text-slate-500">Evidence Quotes</Label>
                    <div className="mt-1 space-y-1">
                      {selectedAction.evidence_quotes.map((quote, i) => (
                        <p key={i} className="text-xs text-slate-600 bg-slate-50 p-2 rounded italic">
                          "{quote}"
                        </p>
                      ))}
                    </div>
                  </div>
                )}
              </TabsContent>
              <TabsContent value="analysis" className="space-y-3 mt-3">
                {callAnalysis ? (
                  <>
                    <div className="grid grid-cols-2 gap-3">
                      <Card className="p-2 bg-slate-50">
                        <Label className="text-xs text-slate-500">Outcome</Label>
                        <p className="text-sm font-medium">{callAnalysis.outcome}</p>
                      </Card>
                      <Card className="p-2 bg-slate-50">
                        <Label className="text-xs text-slate-500">Interest Level</Label>
                        <Badge
                          className={cn(
                            callAnalysis.interest_level === "high"
                              ? "bg-green-100 text-green-700"
                              : callAnalysis.interest_level === "medium"
                                ? "bg-amber-100 text-amber-700"
                                : "bg-slate-100 text-slate-600",
                          )}
                        >
                          {callAnalysis.interest_level}
                        </Badge>
                      </Card>
                    </div>
                    <Card className="p-2 bg-slate-50">
                      <Label className="text-xs text-slate-500">Sentiment</Label>
                      <div className="flex items-center gap-2 mt-1">
                        {callAnalysis?.sentiment?.trend === "improving" ? (
                          <TrendingUp className="w-4 h-4 text-green-500" />
                        ) : callAnalysis?.sentiment?.trend === "declining" ? (
                          <TrendingDown className="w-4 h-4 text-red-500" />
                        ) : (
                          <Minus className="w-4 h-4 text-slate-400" />
                        )}
                        <span className="text-sm capitalize">{callAnalysis?.sentiment?.overall || "unknown"}</span>
                        <span className="text-xs text-slate-500">
                          ({((callAnalysis?.sentiment?.score || 0) * 100).toFixed(0)}%)
                        </span>
                      </div>
                    </Card>
                    <Card className="p-2 bg-slate-50">
                      <Label className="text-xs text-slate-500">AI Confidence</Label>
                      <div className="mt-1">
                        <div className="flex items-center gap-2">
                          <div className="flex-1 h-2 bg-slate-200 rounded-full overflow-hidden">
                            <div
                              className="h-full bg-indigo-500 rounded-full"
                              style={{ width: `${(callAnalysis?.confidence?.score || 0) * 100}%` }}
                            />
                          </div>
                          <span className="text-sm font-medium">{(callAnalysis?.confidence?.score || 0) * 100}%</span>
                        </div>
                        {(callAnalysis?.confidence?.factors?.length || 0) > 0 && (
                          <div className="flex flex-wrap gap-1 mt-2">
                            {callAnalysis?.confidence?.factors?.map((factor, i) => (
                              <Badge key={i} variant="outline" className="text-[10px]">
                                {factor}
                              </Badge>
                            ))}
                          </div>
                        )}
                      </div>
                    </Card>
                  </>
                ) : (
                  <div className="text-center text-slate-500 py-4">
                    <BarChart3 className="w-8 h-8 mx-auto mb-2 text-slate-300" />
                    <p className="text-sm">No analysis available</p>
                  </div>
                )}
              </TabsContent>
              <TabsContent value="activity" className="mt-3">
                <div className="text-center text-slate-500 py-4">
                  <Activity className="w-8 h-8 mx-auto mb-2 text-slate-300" />
                  <p className="text-sm">Activity log coming soon</p>
                </div>
              </TabsContent>
            </Tabs>
            <DialogFooter>
              <Button variant="outline" onClick={() => setSelectedAction(null)}>
                Close
              </Button>
              <Button onClick={() => handleExecuteAction(selectedAction)}>
                <Play className="w-4 h-4 mr-1" />
                Execute
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}

      {/* Execute Action Dialog */}
      {actionToExecute && (
        <ExecuteActionDialog
          open={executeDialogOpen}
          onOpenChange={setExecuteDialogOpen}
          action={actionToExecute}
          backendUrl={backendUrl}
          onExecuted={() => {
            loadActions()
            loadStats()
            setActionToExecute(null)
          }}
        />
      )}
    </div>
  )
}
