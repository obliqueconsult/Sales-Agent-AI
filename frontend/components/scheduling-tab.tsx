"use client"

import type React from "react"

import { useState, useEffect, useMemo } from "react"
import { Card, CardContent } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Badge } from "@/components/ui/badge"
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Switch } from "@/components/ui/switch"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
import {
  Calendar,
  Clock,
  Play,
  Pause,
  Plus,
  ChevronLeft,
  ChevronRight,
  Users,
  CheckCircle2,
  Sun,
  Moon,
  Coffee,
  Sunset,
  CalendarDays,
  ListChecks,
  FileText,
  Timer,
  RotateCw,
} from "lucide-react"
import { useToast } from "@/hooks/use-toast"
import { apiFetch } from "@/lib/api"

interface ScheduledBatch {
  id: string
  name: string
  list_id: string
  list_name: string
  script_id: string
  scheduled_time: string
  status: "scheduled" | "running" | "completed" | "cancelled" | "failed" | "paused"
  total_calls: number
  completed_calls: number
  success_calls: number
  failed_calls: number
  recurrence?: {
    type: "daily" | "weekly" | "monthly"
    days?: number[]
    time: string
  }
  created_at: string
}

interface TimeSlot {
  hour: number
  batches: ScheduledBatch[]
}

interface SchedulingStats {
  total_scheduled: number
  today_scheduled: number
  this_week: number
  completion_rate: number
}

interface CustomerList {
  id: string
  name: string
  customer_count: number
}

interface Script {
  id: string
  script_id: string
  name: string
}

interface SchedulingTabProps {
  backendUrl: string
  lists: CustomerList[]
  scripts: Script[]
}

const DAYS_OF_WEEK = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
const FULL_DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]

const TIME_PERIODS = [
  { id: "morning", label: "Morning", icon: Coffee, range: "6 AM - 12 PM", hours: [6, 7, 8, 9, 10, 11] },
  { id: "afternoon", label: "Afternoon", icon: Sun, range: "12 PM - 5 PM", hours: [12, 13, 14, 15, 16] },
  { id: "evening", label: "Evening", icon: Sunset, range: "5 PM - 9 PM", hours: [17, 18, 19, 20] },
  { id: "night", label: "Night", icon: Moon, range: "9 PM - 6 AM", hours: [21, 22, 23, 0, 1, 2, 3, 4, 5] },
]

export function SchedulingTab({ backendUrl, lists: initialLists, scripts }: SchedulingTabProps) {
  const { toast } = useToast()
  const [view, setView] = useState<"calendar" | "timeline" | "list">("calendar")
  const [currentDate, setCurrentDate] = useState(new Date())
  const [scheduledBatches, setScheduledBatches] = useState<ScheduledBatch[]>([])
  const [stats, setStats] = useState<SchedulingStats | null>(null)
  const [loading, setLoading] = useState(true)
  const [isCreateDialogOpen, setIsCreateDialogOpen] = useState(false) // Renamed from showCreateDialog
  const [editingSchedule, setEditingSchedule] = useState<ScheduledBatch | null>(null)
  const [selectedBatch, setSelectedBatch] = useState<ScheduledBatch | null>(null)
  const [lists, setLists] = useState<CustomerList[]>([])
  const [listsLoading, setListsLoading] = useState(false)
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false)
  const [formData, setFormData] = useState({
    name: "",
    list_id: "",
    script_id: "",
    date: "", // Renamed from date
    time: "09:00", // Renamed from time
    recurring: false,
    recurrence: { type: "daily", days: [], time: "09:00" },
  })
  const [isRecurring, setIsRecurring] = useState(false) // New state variable
  const [recurrence, setRecurrence] = useState({ type: "daily" as const, days: [] as number[], time: "09:00" }) // New state variable

  useEffect(() => {
    loadScheduledBatches()
    loadLists()
  }, [backendUrl, currentDate])

  useEffect(() => {
    if (isCreateDialogOpen && lists.length === 0) {
      // Use isCreateDialogOpen
      loadLists()
    }
  }, [isCreateDialogOpen])

  const loadLists = async () => {
    if (!backendUrl) return
    setListsLoading(true)
    try {
      console.log("[v0] Loading lists from:", `${backendUrl}/api/customer-lists`)
      console.log("[v0] Backend URL:", backendUrl)

      if (backendUrl.includes(".de/") || backendUrl.endsWith(".de")) {
        console.error("[v0] ERROR: Backend URL has '.de' - should be '.dev' for ngrok!")
        toast({
          title: "Invalid Backend URL",
          description:
            "Your backend URL ends with '.de' but should be '.dev'. Please update NEXT_PUBLIC_BACKEND_URL in environment variables",
          variant: "destructive",
          duration: 10000,
        })
        setListsLoading(false)
        return
      }

      const response = await apiFetch(`${backendUrl}/api/customer-lists`)
      if (response.ok) {
        try {
          const text = await response.text()
          console.log("[v0] Lists API raw response:", text.substring(0, 200))
          if ((text && text.trim().startsWith("{")) || text.trim().startsWith("[")) {
            const data = JSON.parse(text)
            console.log("[v0] Lists API parsed data:", data)
            const loadedLists = data.lists || data || []
            console.log("[v0] Parsed lists:", loadedLists)
            setLists(Array.isArray(loadedLists) ? loadedLists : [])
          } else {
            console.log("[v0] Lists API response is not JSON")
          }
        } catch (parseError) {
          console.log("[v0] Failed to parse lists JSON:", parseError)
        }
      } else {
        console.log("[v0] Lists API error status:", response.status)
      }
    } catch (error) {
      console.log("[v0] Failed to load lists:", error)
      const errorMessage = error instanceof Error ? error.message : String(error)
      if (errorMessage.includes("Failed to fetch")) {
        toast({
          title: "Connection Failed",
          description: `Cannot reach ${backendUrl}. Verify: 1) Backend server is running, 2) URL ends with .dev (not .de), 3) CORS headers are set`,
          variant: "destructive",
          duration: 10000,
        })
      }
    } finally {
      setListsLoading(false)
    }
  }

  const loadScheduledBatches = async () => {
    try {
      setLoading(true)

      const startOfMonth = new Date(currentDate.getFullYear(), currentDate.getMonth(), 1)
      const endOfMonth = new Date(currentDate.getFullYear(), currentDate.getMonth() + 1, 0, 23, 59, 59, 999)

      console.log("[v0] Current date:", currentDate.toISOString())
      console.log("[v0] Start of month:", startOfMonth.toISOString())
      console.log("[v0] End of month:", endOfMonth.toISOString())
      console.log("[v0] Current month number:", currentDate.getMonth(), "(0=Jan, 11=Dec)")

      const startParam = startOfMonth.toISOString()
      const endParam = endOfMonth.toISOString()

      console.log("[v0] Loading schedules from:", startParam, "to:", endParam)
      console.log("[v0] Backend URL:", backendUrl)

      const url = `${backendUrl}/api/schedules?start=${encodeURIComponent(startParam)}&end=${encodeURIComponent(endParam)}`
      console.log("[v0] Full URL:", url)

      const data = await apiFetch(url)
      const contentType = data.headers.get("content-type")
      if (data.ok && contentType?.includes("application/json")) {
        const jsonData = await data.json()
        console.log("[v0] Loaded schedules:", jsonData.schedules?.length || 0, "batches")
        console.log("[v0] Schedule data:", jsonData.schedules)
        setScheduledBatches(jsonData.schedules || [])
      } else {
        console.log("[v0] Failed to load schedules, status:", data.status)
      }
    } catch (error) {
      console.error("[v0] Error loading schedules:", error)
      const errorMessage = error instanceof Error ? error.message : String(error)
      if (errorMessage.includes("Failed to fetch")) {
        toast({
          title: "Connection Failed",
          description: `Cannot reach ${backendUrl}. Check if: 1) Backend is running, 2) URL is correct (.dev not .de), 3) CORS is enabled`,
          variant: "destructive",
          duration: 10000,
        })
      }
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    if (scheduledBatches.length > 0) {
      console.log("[v0] Calculating stats from", scheduledBatches.length, "schedules")

      const now = new Date()
      const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
      const startOfWeek = new Date(today)
      startOfWeek.setDate(today.getDate() - today.getDay())

      const todayScheduled = scheduledBatches.filter((s) => {
        const schedDate = new Date(s.scheduled_time)
        return schedDate.toDateString() === today.toDateString()
      }).length

      const thisWeek = scheduledBatches.filter((s) => {
        const schedDate = new Date(s.scheduled_time)
        return schedDate >= startOfWeek && schedDate <= now
      }).length

      const completedCount = scheduledBatches.filter((s) => s.status === "COMPLETED").length
      const totalCount = scheduledBatches.length
      const completionRate = totalCount > 0 ? (completedCount / totalCount) * 100 : 0

      const calculatedStats = {
        total_scheduled: totalCount,
        today_scheduled: todayScheduled,
        this_week: thisWeek,
        completion_rate: completionRate,
      }

      console.log("[v0] Calculated stats:", calculatedStats)
      setStats(calculatedStats)
    } else {
      setStats({
        total_scheduled: 0,
        today_scheduled: 0,
        this_week: 0,
        completion_rate: 0,
      })
    }
  }, [scheduledBatches])

  const loadScripts = async () => {
    // Placeholder for loading scripts
  }

  const loadData = async () => {
    // Placeholder for loading data
  }

  const handleCreateSchedule = async () => {
    try {
      if (!formData.name || !formData.list_id || !formData.script_id || !formData.date || !formData.time) {
        toast({
          title: "Missing Information",
          description: "Please fill in all required fields",
          variant: "destructive",
        })
        return
      }

      const scheduledTime = new Date(`${formData.date}T${formData.time}:00`)

      const payload: any = {
        name: formData.name,
        list_id: Number.parseInt(formData.list_id),
        script_id: formData.script_id,
        scheduled_time: scheduledTime.toISOString(),
      }

      if (formData.recurring) {
        payload.recurrence = {
          type: recurrence.type, // Use recurrence state
          days: recurrence.days, // Use recurrence state
          time: recurrence.time, // Use recurrence state
        }

        // Only add days for weekly recurrence
        if (recurrence.type === "weekly") {
          // Use recurrence state
          payload.recurrence.days = recurrence.days || [] // Use recurrence state
        }

        console.log("[v0] Creating recurring schedule with recurrence:", payload.recurrence)
      }

      console.log("[v0] Creating schedule with payload:", payload)

      const response = await apiFetch(`/api/schedules`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      })

      if (!response.ok) {
        throw new Error("Failed to create schedule")
      }

      const data = await response.json()
      console.log("[v0] Schedule created:", data)

      toast({
        title: "Schedule Created",
        description: `${formData.name} has been scheduled successfully`,
      })

      setCurrentDate(scheduledTime)
      setIsCreateDialogOpen(false) // Use setIsCreateDialogOpen

      // Reset form
      setFormData({
        name: "",
        list_id: "",
        script_id: "",
        date: "",
        time: "09:00",
        recurring: false,
        recurrence: { type: "daily", days: [], time: "09:00" },
      })
      setIsRecurring(false) // Reset isRecurring
      setRecurrence({ type: "daily", days: [], time: "09:00" }) // Reset recurrence

      await loadScheduledBatches()
    } catch (error) {
      console.error("[v0] Error creating schedule:", error)
      toast({
        title: "Error",
        description: "Failed to create schedule. Please try again.",
        variant: "destructive",
      })
    }
  }

  const handleUpdateSchedule = async () => {
    if (
      !backendUrl ||
      !formData.list_id ||
      !formData.script_id ||
      !formData.date ||
      !formData.time ||
      !editingSchedule
    ) {
      toast({ title: "Missing fields", description: "Please fill in all required fields", variant: "destructive" })
      return
    }

    try {
      const scheduledTime = new Date(`${formData.date}T${formData.time}:00`)
      const payload: any = {
        name: formData.name || `Batch ${new Date().toLocaleDateString()}`,
        list_id: formData.list_id,
        script_id: formData.script_id,
        scheduled_time: scheduledTime.toISOString(),
      }

      if (isRecurring) {
        // Use isRecurring state
        payload.recurrence = {
          type: recurrence.type, // Use recurrence state
          days: recurrence.days, // Use recurrence state
          time: recurrence.time, // Use recurrence state
        }
      }

      console.log("[v0] Updating schedule with payload:", payload)

      const response = await apiFetch(`${backendUrl}/api/schedules/${editingSchedule.id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      })

      console.log("[v0] Schedule update response status:", response.status)

      if (response.ok) {
        const responseData = await response.json()
        console.log("[v0] Schedule updated successfully:", responseData)

        toast({ title: "Schedule updated", description: "Your batch has been updated successfully" })
        setIsCreateDialogOpen(false) // Use setIsCreateDialogOpen
        setFormData({
          name: "",
          list_id: "",
          script_id: "",
          date: "",
          time: "09:00",
          recurring: false,
          recurrence: { type: "daily", days: [], time: "09:00" },
        })
        setIsRecurring(false) // Reset isRecurring
        setRecurrence({ type: "daily", days: [], time: "09:00" }) // Reset recurrence

        const scheduledDate = new Date(formData.date)
        setCurrentDate(scheduledDate)

        await loadScheduledBatches()
      } else {
        const errorText = await response.text()
        console.log("[v0] Schedule update failed:", errorText)
        throw new Error("Failed to update schedule")
      }
    } catch (error) {
      console.error("[v0] Error updating schedule:", error)
      toast({ title: "Failed to update schedule", description: String(error), variant: "destructive" })
    }
  }

  const handleCancelSchedule = async (id: string) => {
    if (!backendUrl) return
    try {
      const response = await apiFetch(`${backendUrl}/api/schedules/${id}/cancel`, { method: "POST" })
      if (response.ok) {
        toast({ title: "Schedule canceled" })
        loadScheduledBatches()
      }
    } catch (error) {
      toast({ title: "Error", description: "Failed to cancel schedule", variant: "destructive" })
    }
  }

  const handleRunNow = async (id: string) => {
    if (!backendUrl) return
    try {
      const response = await apiFetch(`${backendUrl}/api/schedules/${id}/run-now`, { method: "POST" })
      if (response.ok) {
        toast({ title: "Batch started", description: "The batch is now running" })
        loadScheduledBatches()
      }
    } catch (error) {
      toast({ title: "Error", description: "Failed to start batch", variant: "destructive" })
    }
  }

  const handleDeleteSchedule = async () => {
    if (!editingSchedule || !backendUrl) return

    try {
      const response = await apiFetch(`${backendUrl}/api/schedules/${editingSchedule.id}`, {
        method: "DELETE",
      })

      if (response.ok) {
        toast({
          title: "Schedule deleted",
          description: "The schedule has been permanently removed",
        })
        setIsCreateDialogOpen(false) // Use setIsCreateDialogOpen
        setShowDeleteConfirm(false)
        setEditingSchedule(null)
        setFormData({
          name: "",
          list_id: "",
          script_id: "",
          date: "",
          time: "09:00",
          recurring: false,
          recurrence: { type: "daily", days: [], time: "09:00" },
        })
        setIsRecurring(false) // Reset isRecurring
        setRecurrence({ type: "daily", days: [], time: "09:00" }) // Reset recurrence
        await loadScheduledBatches()
      } else {
        throw new Error("Failed to delete schedule")
      }
    } catch (error) {
      console.error("[v0] Error deleting schedule:", error)
      toast({
        title: "Failed to delete",
        description: String(error),
        variant: "destructive",
      })
    }
  }

  const getDaysInMonth = (date: Date) => {
    const year = date.getFullYear()
    const month = date.getMonth()
    const firstDay = new Date(year, month, 1)
    const lastDay = new Date(year, month + 1, 0)
    const days: (Date | null)[] = []

    for (let i = 0; i < firstDay.getDay(); i++) {
      days.push(null)
    }

    for (let d = 1; d <= lastDay.getDate(); d++) {
      days.push(new Date(year, month, d))
    }

    return days
  }

  const getBatchesForDate = (date: Date) => {
    return scheduledBatches.filter((batch) => {
      const batchDate = new Date(batch.scheduled_time)
      return batchDate.toDateString() === date.toDateString()
    })
  }

  const getStatusColor = (status: string) => {
    const upperStatus = status?.toUpperCase() || ""
    switch (upperStatus) {
      case "SCHEDULED":
        return "bg-blue-100 text-blue-700 border-blue-200"
      case "RUNNING":
        return "bg-purple-100 text-purple-700 border-purple-200"
      case "COMPLETED":
        return "bg-emerald-100 text-emerald-700 border-emerald-200"
      case "CANCELLED":
      case "CANCELED":
        return "bg-slate-100 text-slate-600 border-slate-200"
      case "FAILED":
        return "bg-red-100 text-red-700 border-red-200"
      case "PAUSED":
        return "bg-amber-100 text-amber-700 border-amber-200"
      default:
        return "bg-slate-100 text-slate-600 border-slate-200"
    }
  }

  const days = getDaysInMonth(currentDate)
  const today = new Date()

  const timelineSlots = useMemo(() => {
    const selectedDateStr = currentDate.toDateString()
    const batchesForDay = scheduledBatches.filter((b) => new Date(b.scheduled_time).toDateString() === selectedDateStr)

    const slots: TimeSlot[] = []
    for (let hour = 6; hour <= 21; hour++) {
      slots.push({
        hour,
        batches: batchesForDay.filter((b) => new Date(b.scheduled_time).getHours() === hour),
      })
    }
    return slots
  }, [scheduledBatches, currentDate])

  const handleCellClick = (date: Date | null) => {
    if (!date) return

    const year = date.getFullYear()
    const month = String(date.getMonth() + 1).padStart(2, "0")
    const day = String(date.getDate()).padStart(2, "0")
    const localDateString = `${year}-${month}-${day}`

    setFormData({
      ...formData,
      date: localDateString, // Use 'date'
      time: "09:00",
    })
    setIsCreateDialogOpen(true) // Use setIsCreateDialogOpen
  }

  // FIX: Fixed event parameter handling to be optional
  const handleScheduleClick = (batch: ScheduledBatch, e?: React.MouseEvent) => {
    if (e && typeof e.stopPropagation === "function") {
      e.stopPropagation()
    }
    setEditingSchedule(batch)

    const scheduleDate = new Date(batch.scheduled_time)
    const year = scheduleDate.getFullYear()
    const month = String(scheduleDate.getMonth() + 1).padStart(2, "0")
    const day = String(scheduleDate.getDate()).padStart(2, "0")
    const localDateString = `${year}-${month}-${day}`

    const hours = String(scheduleDate.getHours()).padStart(2, "0")
    const minutes = String(scheduleDate.getMinutes()).padStart(2, "0")

    setFormData({
      name: batch.name,
      list_id: String(batch.list_id),
      script_id: batch.script_id,
      date: localDateString, // Use 'date'
      time: `${hours}:${minutes}`, // Use 'time'
    })

    setIsRecurring(!!batch.recurrence) // Use setIsRecurring
    if (batch.recurrence) {
      setRecurrence({
        // Use setRecurrence
        type: batch.recurrence.type,
        days: batch.recurrence.days || [],
        time: batch.recurrence.time || "09:00",
      })
    } else {
      setRecurrence({ type: "daily", days: [], time: "09:00" }) // Use setRecurrence
    }

    setIsCreateDialogOpen(true) // Use setIsCreateDialogOpen
  }

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        <Card className="bg-gradient-to-br from-indigo-500 to-indigo-600 border-0 shadow-lg">
          <CardContent className="p-6">
            <div className="flex items-center justify-between">
              <div className="space-y-1">
                <p className="text-sm font-medium text-indigo-100">Total Scheduled</p>
                <p className="text-3xl font-bold text-white">{stats?.total_scheduled || 0}</p>
              </div>
              <div className="w-12 h-12 rounded-xl bg-white/20 backdrop-blur-sm flex items-center justify-center">
                <Calendar className="w-6 h-6 text-white" />
              </div>
            </div>
          </CardContent>
        </Card>

        <Card className="bg-gradient-to-br from-emerald-500 to-emerald-600 border-0 shadow-lg">
          <CardContent className="p-6">
            <div className="flex items-center justify-between">
              <div className="space-y-1">
                <p className="text-sm font-medium text-emerald-100">Today</p>
                <p className="text-3xl font-bold text-white">{stats?.today_scheduled || 0}</p>
              </div>
              <div className="w-12 h-12 rounded-xl bg-white/20 backdrop-blur-sm flex items-center justify-center">
                <Clock className="w-6 h-6 text-white" />
              </div>
            </div>
          </CardContent>
        </Card>

        <Card className="bg-gradient-to-br from-violet-500 to-violet-600 border-0 shadow-lg">
          <CardContent className="p-6">
            <div className="flex items-center justify-between">
              <div className="space-y-1">
                <p className="text-sm font-medium text-violet-100">This Week</p>
                <p className="text-3xl font-bold text-white">{stats?.this_week || 0}</p>
              </div>
              <div className="w-12 h-12 rounded-xl bg-white/20 backdrop-blur-sm flex items-center justify-center">
                <Users className="w-6 h-6 text-white" />
              </div>
            </div>
          </CardContent>
        </Card>

        <Card className="bg-gradient-to-br from-amber-500 to-amber-600 border-0 shadow-lg">
          <CardContent className="p-6">
            <div className="flex items-center justify-between">
              <div className="space-y-1">
                <p className="text-sm font-medium text-amber-100">Success Rate</p>
                <p className="text-3xl font-bold text-white">{(stats?.completion_rate || 0).toFixed(0)}%</p>
              </div>
              <div className="w-12 h-12 rounded-xl bg-white/20 backdrop-blur-sm flex items-center justify-center">
                <CheckCircle2 className="w-6 h-6 text-white" />
              </div>
            </div>
          </CardContent>
        </Card>
      </div>

      <Card className="border-slate-200 shadow-sm">
        <CardContent className="p-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <Button
                onClick={() => setCurrentDate(new Date(currentDate.getFullYear(), currentDate.getMonth() - 1))}
                variant="outline"
                size="sm"
                className="h-9 w-9 p-0 hover:bg-slate-100 transition-colors"
              >
                <ChevronLeft className="w-4 h-4" />
              </Button>

              <div className="flex items-center gap-2">
                <h2 className="text-lg font-semibold text-slate-900">
                  {currentDate.toLocaleDateString("en-US", { month: "long", year: "numeric" })}
                </h2>
                <Button
                  onClick={() => setCurrentDate(new Date())}
                  variant="ghost"
                  size="sm"
                  className="h-8 text-xs text-indigo-600 hover:text-indigo-700 hover:bg-indigo-50"
                >
                  Today
                </Button>
              </div>

              <Button
                onClick={() => setCurrentDate(new Date(currentDate.getFullYear(), currentDate.getMonth() + 1))}
                variant="outline"
                size="sm"
                className="h-9 w-9 p-0 hover:bg-slate-100 transition-colors"
              >
                <ChevronRight className="w-4 h-4" />
              </Button>
            </div>

            <div className="flex items-center gap-2">
              <Tabs value={view} onValueChange={(v) => setView(v as any)} className="w-auto">
                <TabsList className="bg-slate-100">
                  <TabsTrigger value="calendar" className="data-[state=active]:bg-white">
                    Calendar
                  </TabsTrigger>
                  <TabsTrigger value="list" className="data-[state=active]:bg-white">
                    List
                  </TabsTrigger>
                </TabsList>
              </Tabs>

              <Button
                onClick={() => {
                  setEditingSchedule(null)
                  setFormData({
                    name: "",
                    list_id: "",
                    script_id: "",
                    date: "",
                    time: "09:00",
                    recurring: false,
                    recurrence: { type: "daily", days: [], time: "09:00" },
                  })
                  setIsRecurring(false) // Reset isRecurring
                  setRecurrence({ type: "daily", days: [], time: "09:00" }) // Reset recurrence
                  setIsCreateDialogOpen(true) // Use setIsCreateDialogOpen
                }}
                className="bg-indigo-600 hover:bg-indigo-700 text-white shadow-sm"
              >
                <Plus className="w-4 h-4 mr-2" />
                New Schedule
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>

      {view === "calendar" && (
        <Card className="border-slate-200 shadow-sm overflow-hidden">
          <CardContent className="p-0">
            <div className="grid grid-cols-7 border-b border-slate-200 bg-slate-50">
              {DAYS_OF_WEEK.map((day) => (
                <div
                  key={day}
                  className="py-3 text-center text-sm font-semibold text-slate-700 border-r border-slate-200 last:border-r-0"
                >
                  {day}
                </div>
              ))}
            </div>

            <div className="grid grid-cols-7">
              {days.map((date, index) => {
                const isToday = date && date.toDateString() === today.toDateString()
                const batches = date ? getBatchesForDate(date) : []
                const isPastMonth = !date

                return (
                  <div
                    key={index}
                    onClick={() => date && handleCellClick(date)}
                    className={`min-h-[120px] border-r border-b border-slate-200 last:border-r-0 p-3 transition-all ${
                      isPastMonth ? "bg-slate-50/50" : "bg-white hover:bg-indigo-50/30 cursor-pointer"
                    }`}
                  >
                    {date && (
                      <>
                        <div className="flex items-center justify-between mb-2">
                          <span
                            className={`text-sm font-medium ${
                              isToday
                                ? "w-7 h-7 rounded-full bg-indigo-600 text-white flex items-center justify-center"
                                : "text-slate-700"
                            }`}
                          >
                            {date.getDate()}
                          </span>
                          {batches.length > 0 && (
                            <Badge variant="secondary" className="h-5 text-xs px-1.5 bg-slate-100 text-slate-700">
                              {batches.length}
                            </Badge>
                          )}
                        </div>

                        <div className="space-y-1.5">
                          {batches.slice(0, 3).map((batch) => (
                            <div
                              key={batch.id}
                              onClick={(e) => handleScheduleClick(batch, e)}
                              className={`text-xs px-2 py-1.5 rounded-md border ${getStatusColor(
                                batch.status,
                              )} hover:shadow-sm transition-shadow cursor-pointer truncate`}
                            >
                              <div className="font-medium truncate">{batch.name}</div>
                              <div className="text-[10px] opacity-80">
                                {new Date(batch.scheduled_time).toLocaleTimeString("en-US", {
                                  hour: "numeric",
                                  minute: "2-digit",
                                })}
                              </div>
                            </div>
                          ))}
                          {batches.length > 3 && (
                            <div className="text-xs text-slate-500 pl-2">+{batches.length - 3} more</div>
                          )}
                        </div>
                      </>
                    )}
                  </div>
                )
              })}
            </div>
          </CardContent>
        </Card>
      )}

      {view === "list" && (
        <div className="space-y-3">
          {loading ? (
            <Card className="border-slate-200">
              <CardContent className="p-12 text-center">
                <div className="animate-spin w-8 h-8 border-4 border-indigo-600 border-t-transparent rounded-full mx-auto mb-4" />
                <p className="text-slate-600">Loading schedules...</p>
              </CardContent>
            </Card>
          ) : scheduledBatches.length === 0 ? (
            <Card className="border-slate-200">
              <CardContent className="p-12 text-center">
                <Calendar className="w-12 h-12 text-slate-300 mx-auto mb-4" />
                <h3 className="text-lg font-semibold text-slate-900 mb-2">No schedules found</h3>
                <p className="text-slate-600 mb-6">Create your first batch schedule to get started</p>
                <Button
                  onClick={() => {
                    setEditingSchedule(null)
                    setFormData({
                      name: "",
                      list_id: "",
                      script_id: "",
                      date: "",
                      time: "09:00",
                      recurring: false,
                      recurrence: { type: "daily", days: [], time: "09:00" },
                    })
                    setIsRecurring(false) // Reset isRecurring
                    setRecurrence({ type: "daily", days: [], time: "09:00" }) // Reset recurrence
                    setIsCreateDialogOpen(true) // Use setIsCreateDialogOpen
                  }}
                  className="bg-indigo-600 hover:bg-indigo-700"
                >
                  <Plus className="w-4 h-4 mr-2" />
                  Create Schedule
                </Button>
              </CardContent>
            </Card>
          ) : (
            scheduledBatches.map((batch) => (
              <Card
                key={batch.id}
                className="border-slate-200 hover:shadow-md transition-shadow cursor-pointer"
                onClick={() => handleScheduleClick(batch)}
              >
                <CardContent className="p-6">
                  <div className="flex items-start justify-between">
                    <div className="flex-1">
                      <div className="flex items-center gap-3 mb-3">
                        <h3 className="text-lg font-semibold text-slate-900">{batch.name}</h3>
                        <Badge className={`${getStatusColor(batch.status)} border`}>{batch.status}</Badge>
                      </div>

                      <div className="grid grid-cols-2 md:grid-cols-4 gap-4 text-sm">
                        <div>
                          <p className="text-slate-500 mb-1">Scheduled Time</p>
                          <p className="font-medium text-slate-900">
                            {new Date(batch.scheduled_time).toLocaleString("en-US", {
                              month: "short",
                              day: "numeric",
                              hour: "numeric",
                              minute: "2-digit",
                            })}
                          </p>
                        </div>
                        <div>
                          <p className="text-slate-500 mb-1">Customer List</p>
                          <p className="font-medium text-slate-900">{batch.list_name || "Unknown"}</p>
                        </div>
                        <div>
                          <p className="text-slate-500 mb-1">Progress</p>
                          <p className="font-medium text-slate-900">
                            {batch.completed_calls || 0} / {batch.total_calls || 0}
                          </p>
                        </div>
                        <div>
                          <p className="text-slate-500 mb-1">Success Rate</p>
                          <p className="font-medium text-emerald-600">
                            {batch.completed_calls > 0
                              ? ((batch.success_calls / batch.completed_calls) * 100).toFixed(0)
                              : 0}
                            %
                          </p>
                        </div>
                      </div>
                    </div>

                    <div className="flex gap-2 ml-4">
                      {batch.status === "scheduled" && (
                        <Button
                          size="sm"
                          onClick={(e) => {
                            e.stopPropagation()
                            handleRunNow(batch.id)
                          }}
                          className="bg-emerald-600 hover:bg-emerald-700"
                        >
                          <Play className="w-4 h-4" />
                        </Button>
                      )}
                      {batch.status === "running" && (
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={(e) => {
                            e.stopPropagation()
                            handleCancelSchedule(batch.id)
                          }}
                        >
                          <Pause className="w-4 h-4" />
                        </Button>
                      )}
                    </div>
                  </div>
                </CardContent>
              </Card>
            ))
          )}
        </div>
      )}

      <Dialog open={isCreateDialogOpen} onOpenChange={setIsCreateDialogOpen}>
        <DialogContent className="max-w-2xl max-h-[90vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle className="text-2xl font-bold bg-gradient-to-r from-indigo-600 to-purple-600 bg-clip-text text-transparent flex items-center gap-2">
              {editingSchedule ? (
                <>
                  <FileText className="w-6 h-6 text-indigo-600" />
                  Edit Schedule
                </>
              ) : (
                <>
                  <Plus className="w-6 h-6 text-indigo-600" />
                  Create New Schedule
                </>
              )}
            </DialogTitle>
            <p className="text-sm text-slate-500 mt-1">
              {editingSchedule
                ? "Update your scheduled batch call details"
                : "Schedule a new batch of calls to your customers"}
            </p>
          </DialogHeader>

          <div className="space-y-6 py-6">
            <div className="space-y-2">
              <Label htmlFor="name" className="text-sm font-semibold text-slate-700 flex items-center gap-2">
                <FileText className="w-4 h-4 text-indigo-600" />
                Batch Name
              </Label>
              <Input
                id="name"
                placeholder="e.g., Morning Outreach Campaign"
                value={formData.name}
                onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                className="h-12 border-slate-300 focus:border-indigo-500 focus:ring-indigo-500"
              />
            </div>

            <div className="grid grid-cols-2 gap-5">
              <div className="space-y-2">
                <Label htmlFor="list" className="text-sm font-semibold text-slate-700 flex items-center gap-2">
                  <ListChecks className="w-4 h-4 text-indigo-600" />
                  Customer List
                </Label>
                <Select
                  value={formData.list_id}
                  onValueChange={(value) => setFormData({ ...formData, list_id: value })}
                >
                  <SelectTrigger
                    id="list"
                    className="h-12 border-slate-300 focus:border-indigo-500 focus:ring-indigo-500"
                  >
                    <SelectValue placeholder={listsLoading ? "Loading..." : "Select customer list"} />
                  </SelectTrigger>
                  <SelectContent>
                    {lists.map((list) => (
                      <SelectItem key={list.id} value={String(list.id)}>
                        <div className="flex items-center gap-2">
                          <Users className="w-4 h-4 text-slate-400" />
                          <span>{list.name}</span>
                          <span className="text-xs text-slate-400">({list.customer_count} customers)</span>
                        </div>
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-2">
                <Label htmlFor="script" className="text-sm font-semibold text-slate-700 flex items-center gap-2">
                  <FileText className="w-4 h-4 text-indigo-600" />
                  Script
                </Label>
                <Select
                  value={formData.script_id}
                  onValueChange={(value) => setFormData({ ...formData, script_id: value })}
                >
                  <SelectTrigger
                    id="script"
                    className="h-12 border-slate-300 focus:border-indigo-500 focus:ring-indigo-500"
                  >
                    <SelectValue placeholder="Select AI script" />
                  </SelectTrigger>
                  <SelectContent>
                    {scripts.map((script) => (
                      <SelectItem key={script.script_id} value={script.script_id}>
                        <div className="flex items-center gap-2">
                          <FileText className="w-4 h-4 text-slate-400" />
                          <span>{script.name}</span>
                        </div>
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-5">
              <div className="space-y-2">
                <Label htmlFor="date" className="text-sm font-semibold text-slate-700 flex items-center gap-2">
                  <CalendarDays className="w-4 h-4 text-indigo-600" />
                  Date
                </Label>
                <Input
                  id="date"
                  type="date"
                  value={formData.date}
                  onChange={(e) => setFormData({ ...formData, date: e.target.value })}
                  className="h-12 border-slate-300 focus:border-indigo-500 focus:ring-indigo-500"
                />
              </div>

              <div className="space-y-2">
                <Label htmlFor="time" className="text-sm font-semibold text-slate-700 flex items-center gap-2">
                  <Timer className="w-4 h-4 text-indigo-600" />
                  Time
                </Label>
                <Input
                  id="time"
                  type="time"
                  value={formData.time}
                  onChange={(e) => setFormData({ ...formData, time: e.target.value })}
                  className="h-12 border-slate-300 focus:border-indigo-500 focus:ring-indigo-500"
                />
              </div>
            </div>

            <div className="flex items-center justify-between p-5 bg-gradient-to-r from-indigo-50 to-purple-50 rounded-xl border-2 border-indigo-200 hover:border-indigo-300 transition-colors">
              <div className="flex items-center gap-4">
                <div className="p-3 bg-white rounded-lg shadow-sm">
                  <RotateCw className="w-5 h-5 text-indigo-600" />
                </div>
                <div>
                  <p className="font-semibold text-slate-900">Recurring Schedule</p>
                  <p className="text-sm text-slate-600">Automatically repeat this batch</p>
                </div>
              </div>
              <Switch
                checked={isRecurring} // Use isRecurring state
                onCheckedChange={(checked) => {
                  setIsRecurring(checked) // Update isRecurring state
                  setFormData({ ...formData, recurring: checked }) // Also update formData for consistency if needed elsewhere
                  if (!checked) {
                    setRecurrence({ type: "daily", days: [], time: "09:00" }) // Reset recurrence when turned off
                  }
                }}
                className="data-[state=checked]:bg-indigo-600"
              />
            </div>

            {isRecurring && ( // Use isRecurring state
              <div className="p-6 bg-gradient-to-br from-indigo-50 to-purple-50 rounded-xl border-2 border-indigo-200 space-y-5 animate-in slide-in-from-top-2">
                <div className="space-y-3">
                  <Label className="text-sm font-semibold text-slate-700 flex items-center gap-2">
                    <RotateCw className="w-4 h-4 text-indigo-600" />
                    Frequency
                  </Label>
                  <Select
                    value={recurrence.type} // Use recurrence state
                    onValueChange={
                      (value: any) => setRecurrence({ ...recurrence, type: value }) // Update recurrence state
                    }
                  >
                    <SelectTrigger className="h-12 bg-white border-indigo-200 focus:border-indigo-500 focus:ring-indigo-500">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="daily">
                        <div className="flex items-center gap-2">
                          <Sun className="w-4 h-4 text-amber-500" />
                          <span>Daily</span>
                        </div>
                      </SelectItem>
                      <SelectItem value="weekly">
                        <div className="flex items-center gap-2">
                          <Calendar className="w-4 h-4 text-blue-500" />
                          <span>Weekly</span>
                        </div>
                      </SelectItem>
                      <SelectItem value="monthly">
                        <div className="flex items-center gap-2">
                          <CalendarDays className="w-4 h-4 text-purple-500" />
                          <span>Monthly</span>
                        </div>
                      </SelectItem>
                    </SelectContent>
                  </Select>
                </div>

                {recurrence.type === "weekly" && ( // Use recurrence state
                  <div className="space-y-3">
                    <Label className="text-sm font-semibold text-slate-700">Days of Week</Label>
                    <div className="flex flex-wrap gap-2">
                      {FULL_DAYS.map((day, index) => {
                        const isSelected = recurrence.days?.includes(index) // Use recurrence state
                        return (
                          <Button
                            key={day}
                            type="button"
                            variant={isSelected ? "default" : "outline"}
                            size="lg"
                            onClick={() => {
                              const days = recurrence.days || [] // Use recurrence state
                              const newDays = isSelected ? days.filter((d) => d !== index) : [...days, index]
                              setRecurrence({ ...recurrence, days: newDays }) // Update recurrence state
                            }}
                            className={`min-w-[60px] h-12 font-semibold transition-all ${
                              isSelected
                                ? "bg-indigo-600 hover:bg-indigo-700 shadow-md shadow-indigo-200"
                                : "hover:border-indigo-400 hover:text-indigo-600"
                            }`}
                          >
                            {day}
                          </Button>
                        )
                      })}
                    </div>
                  </div>
                )}

                <div className="flex items-start gap-3 p-4 bg-white rounded-lg border border-indigo-200">
                  <CheckCircle2 className="w-5 h-5 text-indigo-600 flex-shrink-0 mt-0.5" />
                  <div className="text-sm text-slate-600">
                    <p className="font-medium text-slate-700 mb-1">Recurring Schedule Tip</p>
                    <p>
                      {recurrence.type === "daily" && "This batch will run every day at the specified time."}
                      {recurrence.type === "weekly" &&
                        `This batch will run ${recurrence.days?.length || 0} ${
                          recurrence.days?.length === 1 ? "day" : "days"
                        } per week.`}
                      {recurrence.type === "monthly" && "This batch will run once per month on the same date."}
                    </p>
                  </div>
                </div>
              </div>
            )}
          </div>

          <DialogFooter className="gap-3 pt-4 border-t border-slate-200">
            {editingSchedule && (
              <Button
                type="button"
                variant="destructive"
                onClick={() => setShowDeleteConfirm(true)}
                className="mr-auto shadow-md hover:shadow-lg transition-shadow"
              >
                Delete Schedule
              </Button>
            )}
            <Button
              type="button"
              variant="outline"
              onClick={() => setIsCreateDialogOpen(false)} // Use setIsCreateDialogOpen
              className="h-11 px-6 border-slate-300 hover:bg-slate-50"
            >
              Cancel
            </Button>
            <Button
              type="button"
              onClick={editingSchedule ? handleUpdateSchedule : handleCreateSchedule}
              className="h-11 px-8 bg-gradient-to-r from-indigo-600 to-purple-600 hover:from-indigo-700 hover:to-purple-700 shadow-md hover:shadow-lg transition-all"
            >
              {editingSchedule ? "Update Schedule" : "Create Schedule"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={showDeleteConfirm} onOpenChange={setShowDeleteConfirm}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle className="text-xl font-semibold">Delete Schedule?</DialogTitle>
          </DialogHeader>
          <div className="py-4">
            <p className="text-slate-600">
              Are you sure you want to delete "{editingSchedule?.name}"? This action cannot be undone.
            </p>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setShowDeleteConfirm(false)}>
              Cancel
            </Button>
            <Button variant="destructive" onClick={handleDeleteSchedule}>
              Delete Schedule
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
