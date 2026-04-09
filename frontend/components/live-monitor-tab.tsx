"use client"

import { useState, useEffect, useRef, useCallback } from "react"
import { Card } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { ScrollArea } from "@/components/ui/scroll-area"
import { apiFetch } from "@/lib/api"
import { useToast } from "@/hooks/use-toast"
import {
  Radio,
  Phone,
  Clock,
  MessageSquare,
  Eye,
  X,
  Bot,
  User,
  Activity,
  TrendingUp,
  TrendingDown,
  Minus,
  RefreshCw,
  Maximize2,
  Minimize2,
} from "lucide-react"
import { cn } from "@/lib/utils"

// Types
interface LiveCall {
  call_sid: string
  customer_name: string
  customer_phone: string
  script_id: string
  stage: string
  sentiment: "positive" | "neutral" | "negative" | "frustrated"
  start_time: string
  message_count: number
  viewer_count: number
  duration_seconds: number
}

interface TranscriptMessage {
  message_id: string
  speaker: "bot" | "customer"
  text: string
  timestamp: string
  is_final: boolean
  confidence?: number
  duration_ms?: number
}

interface LiveCallState {
  call_sid: string
  customer_name: string
  customer_phone: string
  script_id: string
  stage: string
  sentiment: string
  sentiment_score: number
  start_time: string
  is_active: boolean
  viewer_count: number
  duration_seconds: number
  messages: TranscriptMessage[]
}

interface LiveStats {
  active_calls: number
  total_tracked_calls: number
  total_viewers: number
  total_messages: number
}

interface LiveMonitorTabProps {
  backendUrl: string
}

// Sentiment config
const SENTIMENT_CONFIG = {
  positive: { color: "bg-emerald-100 text-emerald-700 border-emerald-200", icon: TrendingUp, label: "Positive" },
  neutral: { color: "bg-slate-100 text-slate-700 border-slate-200", icon: Minus, label: "Neutral" },
  negative: { color: "bg-red-100 text-red-700 border-red-200", icon: TrendingDown, label: "Negative" },
  frustrated: { color: "bg-orange-100 text-orange-700 border-orange-200", icon: TrendingDown, label: "Frustrated" },
}

// Stage colors
const STAGE_COLORS: Record<string, string> = {
  greeting: "bg-blue-100 text-blue-700",
  qualification: "bg-purple-100 text-purple-700",
  discovery: "bg-cyan-100 text-cyan-700",
  presentation: "bg-indigo-100 text-indigo-700",
  objection_handling: "bg-orange-100 text-orange-700",
  closing: "bg-emerald-100 text-emerald-700",
  follow_up: "bg-pink-100 text-pink-700",
}

export function LiveMonitorTab({ backendUrl }: LiveMonitorTabProps) {
  const [liveCalls, setLiveCalls] = useState<LiveCall[]>([])
  const [liveStats, setLiveStats] = useState<LiveStats | null>(null)
  const [selectedCall, setSelectedCall] = useState<LiveCallState | null>(null)
  const [isMonitoring, setIsMonitoring] = useState(false)
  const [isFullscreen, setIsFullscreen] = useState(false)
  const [loading, setLoading] = useState(true)

  const socketRef = useRef<{ on: any; off: any; emit: any; disconnect: any; connected: boolean } | null>(null)
  const scrollRef = useRef<HTMLDivElement>(null)
  const { toast } = useToast()

  // Load live calls
  const loadLiveCalls = useCallback(async () => {
    if (!backendUrl) return
    try {
      const response = await apiFetch(`${backendUrl}/api/live/calls`)
      const contentType = response.headers.get("content-type")
      if (!response.ok || !contentType?.includes("application/json")) {
        return // Silently fail if endpoint doesn't exist
      }
      const data = await response.json()
      setLiveCalls(data.calls || [])
    } catch (error) {
      if (error instanceof Error && error.message !== "Failed to fetch") {
        console.error("Failed to load live calls:", error)
      }
    }
  }, [backendUrl])

  // Load live stats
  const loadLiveStats = useCallback(async () => {
    if (!backendUrl) return
    try {
      const response = await apiFetch(`${backendUrl}/api/live/stats`)
      const contentType = response.headers.get("content-type")
      if (!response.ok || !contentType?.includes("application/json")) {
        return // Silently fail if endpoint doesn't exist
      }
      const data = await response.json()
      setLiveStats(data)
    } catch (error) {
      if (error instanceof Error && error.message !== "Failed to fetch") {
        console.error("Failed to load live stats:", error)
      }
    }
  }, [backendUrl])

  // Initial load and refresh interval
  useEffect(() => {
    if (!backendUrl) return

    const loadData = async () => {
      setLoading(true)
      await Promise.all([loadLiveCalls(), loadLiveStats()])
      setLoading(false)
    }

    loadData()
    const interval = setInterval(loadData, 10000) // Refresh every 10 seconds

    return () => clearInterval(interval)
  }, [backendUrl])

  // Socket connection for live monitoring
  useEffect(() => {
    if (!backendUrl || !isMonitoring || !selectedCall) return

    const importSocket = async () => {
      const { io } = await import("socket.io-client")
      const socket = io(backendUrl, {
        transports: ["websocket", "polling"],
        reconnection: true,
      })
      socketRef.current = socket

      socket.on("connect", () => {
        socket.emit("live_join", { call_sid: selectedCall.call_sid })
      })

      socket.on("live:joined", (data: { call_sid: string; call_state: LiveCallState }) => {
        setSelectedCall(data.call_state)
      })

      socket.on(
        "live:transcript",
        (data: { call_sid: string; speaker: string; text: string; is_final: boolean; timestamp: string }) => {
          if (data.call_sid === selectedCall?.call_sid) {
            setSelectedCall((prev) => {
              if (!prev) return prev
              const newMessage: TranscriptMessage = {
                message_id: `msg_${Date.now()}`,
                speaker: data.speaker as "bot" | "customer",
                text: data.text,
                timestamp: data.timestamp,
                is_final: data.is_final,
              }

              // If not final, update the last message of same speaker
              if (!data.is_final && prev.messages.length > 0) {
                const lastMsg = prev.messages[prev.messages.length - 1]
                if (lastMsg.speaker === data.speaker && !lastMsg.is_final) {
                  return {
                    ...prev,
                    messages: [...prev.messages.slice(0, -1), newMessage],
                  }
                }
              }

              return {
                ...prev,
                messages: [...prev.messages, newMessage],
              }
            })
          }
        },
      )

      socket.on(
        "live:sentiment",
        (data: { call_sid: string; sentiment: string; sentiment_score: number; stage: string }) => {
          if (data.call_sid === selectedCall?.call_sid) {
            setSelectedCall((prev) =>
              prev
                ? {
                    ...prev,
                    sentiment: data.sentiment,
                    sentiment_score: data.sentiment_score,
                    stage: data.stage,
                  }
                : prev,
            )
          }
        },
      )

      socket.on("live:stage_change", (data: { call_sid: string; old_stage: string; new_stage: string }) => {
        if (data.call_sid === selectedCall?.call_sid) {
          setSelectedCall((prev) => (prev ? { ...prev, stage: data.new_stage } : prev))
          toast({
            title: "Stage Changed",
            description: `${data.old_stage} → ${data.new_stage}`,
          })
        }
      })

      socket.on("live:call_ended", (data: { call_sid: string; outcome: string; duration_seconds: number }) => {
        if (data.call_sid === selectedCall?.call_sid) {
          setSelectedCall((prev) => (prev ? { ...prev, is_active: false } : prev))
          toast({
            title: "Call Ended",
            description: `Outcome: ${data.outcome}, Duration: ${formatDuration(data.duration_seconds)}`,
          })
          loadLiveCalls()
        }
      })

      return () => {
        if (socketRef.current) {
          socketRef.current.emit("live_leave", { call_sid: selectedCall.call_sid })
          socketRef.current.disconnect()
          socketRef.current = null
        }
      }
    }

    importSocket()

    return () => {
      if (socketRef.current) {
        socketRef.current.emit("live_leave", { call_sid: selectedCall.call_sid })
        socketRef.current.disconnect()
        socketRef.current = null
      }
    }
  }, [backendUrl, isMonitoring, selectedCall, toast, loadLiveCalls])

  // Auto-scroll transcript
  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight
    }
  }, [selectedCall?.messages])

  const formatDuration = (seconds: number): string => {
    const mins = Math.floor(seconds / 60)
    const secs = seconds % 60
    return `${mins}:${secs.toString().padStart(2, "0")}`
  }

  const formatTime = (timestamp: string): string => {
    return new Date(timestamp).toLocaleTimeString("en-US", {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    })
  }

  const joinCall = async (call: LiveCall) => {
    try {
      const response = await apiFetch(`${backendUrl}/api/live/calls/${call.call_sid}`)
      const data = await response.json()
      setSelectedCall(data)
      setIsMonitoring(true)
    } catch (error) {
      toast({
        title: "Failed to join call",
        description: "Could not connect to live feed",
        variant: "destructive",
      })
    }
  }

  const leaveCall = () => {
    if (socketRef.current && selectedCall) {
      socketRef.current.emit("live_leave", { call_sid: selectedCall.call_sid })
    }
    setIsMonitoring(false)
    setSelectedCall(null)
    setIsFullscreen(false)
  }

  const getSentimentConfig = (sentiment: string) => {
    return SENTIMENT_CONFIG[sentiment as keyof typeof SENTIMENT_CONFIG] || SENTIMENT_CONFIG.neutral
  }

  // Live Call Card Component
  const LiveCallCard = ({ call }: { call: LiveCall }) => {
    const sentimentConfig = getSentimentConfig(call.sentiment)
    const SentimentIcon = sentimentConfig.icon

    return (
      <Card
        className="p-4 hover:shadow-md transition-all cursor-pointer border-slate-200 bg-white group"
        onClick={() => joinCall(call)}
      >
        <div className="flex items-start justify-between mb-3">
          <div className="flex items-center gap-2">
            <div className="relative">
              <div className="w-10 h-10 rounded-full bg-indigo-100 flex items-center justify-center">
                <User className="w-5 h-5 text-indigo-600" />
              </div>
              <span className="absolute -top-0.5 -right-0.5 flex h-3 w-3">
                <span className="animate-ping absolute inline-flex h-3 w-3 rounded-full bg-emerald-400 opacity-75" />
                <span className="relative inline-flex rounded-full h-3 w-3 bg-emerald-500" />
              </span>
            </div>
            <div>
              <p className="font-medium text-slate-900 text-sm">{call.customer_name || "Unknown"}</p>
              <p className="text-xs text-slate-500">{call.customer_phone}</p>
            </div>
          </div>
          <Badge variant="outline" className={cn("text-[10px]", sentimentConfig.color)}>
            <SentimentIcon className="w-3 h-3 mr-1" />
            {sentimentConfig.label}
          </Badge>
        </div>

        <div className="flex items-center gap-4 text-xs text-slate-500 mb-3">
          <div className="flex items-center gap-1">
            <Clock className="w-3.5 h-3.5" />
            <span>{formatDuration(call.duration_seconds)}</span>
          </div>
          <div className="flex items-center gap-1">
            <MessageSquare className="w-3.5 h-3.5" />
            <span>{call.message_count} msgs</span>
          </div>
          <div className="flex items-center gap-1">
            <Eye className="w-3.5 h-3.5" />
            <span>{call.viewer_count}</span>
          </div>
        </div>

        <div className="flex items-center justify-between">
          <Badge className={cn("text-[10px]", STAGE_COLORS[call.stage] || "bg-slate-100 text-slate-700")}>
            {call.stage?.replace(/_/g, " ") || "unknown"}
          </Badge>
          <Button size="sm" className="h-7 text-xs opacity-0 group-hover:opacity-100 transition-opacity">
            <Radio className="w-3 h-3 mr-1" />
            Join
          </Button>
        </div>
      </Card>
    )
  }

  // Fullscreen monitor view
  if (isMonitoring && selectedCall && isFullscreen) {
    const sentimentConfig = getSentimentConfig(selectedCall.sentiment)
    const SentimentIcon = sentimentConfig.icon

    return (
      <div className="fixed inset-0 z-50 bg-slate-900 flex flex-col">
        {/* Header */}
        <div className="h-14 bg-slate-800 border-b border-slate-700 flex items-center justify-between px-4">
          <div className="flex items-center gap-4">
            <div className="flex items-center gap-2">
              <span className="flex h-2.5 w-2.5">
                <span className="animate-ping absolute inline-flex h-2.5 w-2.5 rounded-full bg-red-400 opacity-75" />
                <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-red-500" />
              </span>
              <span className="text-red-400 font-medium text-sm">LIVE</span>
            </div>
            <div className="h-6 w-px bg-slate-700" />
            <div>
              <p className="text-white font-medium text-sm">{selectedCall.customer_name}</p>
              <p className="text-slate-400 text-xs">{selectedCall.customer_phone}</p>
            </div>
          </div>

          <div className="flex items-center gap-4">
            <div className="flex items-center gap-6 text-sm">
              <div className="flex items-center gap-2 text-slate-300">
                <Clock className="w-4 h-4" />
                <span>{formatDuration(selectedCall.duration_seconds)}</span>
              </div>
              <Badge className={cn("text-xs", STAGE_COLORS[selectedCall.stage] || "bg-slate-700 text-slate-300")}>
                {selectedCall.stage?.replace(/_/g, " ")}
              </Badge>
              <Badge variant="outline" className={cn("text-xs", sentimentConfig.color)}>
                <SentimentIcon className="w-3 h-3 mr-1" />
                {sentimentConfig.label}
              </Badge>
            </div>
            <div className="h-6 w-px bg-slate-700" />
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setIsFullscreen(false)}
              className="text-slate-400 hover:text-white"
            >
              <Minimize2 className="w-4 h-4" />
            </Button>
            <Button
              variant="ghost"
              size="sm"
              onClick={leaveCall}
              className="text-red-400 hover:text-red-300 hover:bg-red-500/10"
            >
              <X className="w-4 h-4" />
            </Button>
          </div>
        </div>

        {/* Transcript */}
        <div className="flex-1 overflow-hidden p-6">
          <div ref={scrollRef} className="h-full overflow-y-auto space-y-3 pr-4">
            {selectedCall.messages.map((msg, idx) => (
              <div
                key={msg.message_id || idx}
                className={cn("flex gap-3 max-w-[70%]", msg.speaker === "bot" ? "ml-auto flex-row-reverse" : "")}
              >
                <div
                  className={cn(
                    "w-8 h-8 rounded-full flex items-center justify-center flex-shrink-0",
                    msg.speaker === "bot" ? "bg-indigo-500" : "bg-slate-600",
                  )}
                >
                  {msg.speaker === "bot" ? (
                    <Bot className="w-4 h-4 text-white" />
                  ) : (
                    <User className="w-4 h-4 text-white" />
                  )}
                </div>
                <div
                  className={cn(
                    "rounded-2xl px-4 py-2.5",
                    msg.speaker === "bot"
                      ? "bg-indigo-500 text-white rounded-tr-sm"
                      : "bg-slate-700 text-slate-100 rounded-tl-sm",
                    !msg.is_final && "opacity-60 italic",
                  )}
                >
                  <p className="text-sm">{msg.text}</p>
                  <p className={cn("text-[10px] mt-1", msg.speaker === "bot" ? "text-indigo-200" : "text-slate-400")}>
                    {formatTime(msg.timestamp)}
                  </p>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Sentiment Bar */}
        <div className="h-12 bg-slate-800 border-t border-slate-700 flex items-center px-6">
          <div className="flex items-center gap-4 flex-1">
            <span className="text-xs text-slate-400">Sentiment Score:</span>
            <div className="flex-1 max-w-xs h-2 bg-slate-700 rounded-full overflow-hidden">
              <div
                className={cn(
                  "h-full transition-all duration-500",
                  selectedCall.sentiment_score > 0.6
                    ? "bg-emerald-500"
                    : selectedCall.sentiment_score > 0.4
                      ? "bg-yellow-500"
                      : "bg-red-500",
                )}
                style={{ width: `${(selectedCall.sentiment_score || 0.5) * 100}%` }}
              />
            </div>
            <span className="text-sm font-medium text-white">
              {Math.round((selectedCall.sentiment_score || 0.5) * 100)}%
            </span>
          </div>
          <div className="flex items-center gap-2 text-slate-400 text-xs">
            <Eye className="w-4 h-4" />
            <span>{selectedCall.viewer_count} watching</span>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      {/* Stats Row */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <Card className="p-4 bg-gradient-to-br from-emerald-50 to-white border-emerald-100">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-emerald-600">Active Calls</p>
              <p className="text-2xl font-bold text-emerald-700">{liveStats?.active_calls || 0}</p>
            </div>
            <div className="w-10 h-10 rounded-xl bg-emerald-100 flex items-center justify-center">
              <Phone className="w-5 h-5 text-emerald-600" />
            </div>
          </div>
        </Card>

        <Card className="p-4 bg-gradient-to-br from-blue-50 to-white border-blue-100">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-blue-600">Total Tracked</p>
              <p className="text-2xl font-bold text-blue-700">{liveStats?.total_tracked_calls || 0}</p>
            </div>
            <div className="w-10 h-10 rounded-xl bg-blue-100 flex items-center justify-center">
              <Activity className="w-5 h-5 text-blue-600" />
            </div>
          </div>
        </Card>

        <Card className="p-4 bg-gradient-to-br from-purple-50 to-white border-purple-100">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-purple-600">Total Viewers</p>
              <p className="text-2xl font-bold text-purple-700">{liveStats?.total_viewers || 0}</p>
            </div>
            <div className="w-10 h-10 rounded-xl bg-purple-100 flex items-center justify-center">
              <Eye className="w-5 h-5 text-purple-600" />
            </div>
          </div>
        </Card>

        <Card className="p-4 bg-gradient-to-br from-amber-50 to-white border-amber-100">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-amber-600">Total Messages</p>
              <p className="text-2xl font-bold text-amber-700">{liveStats?.total_messages || 0}</p>
            </div>
            <div className="w-10 h-10 rounded-xl bg-amber-100 flex items-center justify-center">
              <MessageSquare className="w-5 h-5 text-amber-600" />
            </div>
          </div>
        </Card>
      </div>

      {/* Monitor Panel (if active) */}
      {isMonitoring && selectedCall && !isFullscreen && (
        <Card className="overflow-hidden border-indigo-200 shadow-lg">
          <div className="bg-gradient-to-r from-indigo-500 to-indigo-600 px-4 py-3 flex items-center justify-between">
            <div className="flex items-center gap-3">
              <div className="flex items-center gap-2">
                <span className="flex h-2 w-2">
                  <span className="animate-ping absolute inline-flex h-2 w-2 rounded-full bg-white opacity-75" />
                  <span className="relative inline-flex rounded-full h-2 w-2 bg-white" />
                </span>
                <span className="text-white font-medium text-sm">LIVE MONITORING</span>
              </div>
              <div className="h-4 w-px bg-white/30" />
              <span className="text-white/80 text-sm">
                {selectedCall.customer_name} - {selectedCall.customer_phone}
              </span>
            </div>
            <div className="flex items-center gap-2">
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setIsFullscreen(true)}
                className="text-white/80 hover:text-white hover:bg-white/10"
              >
                <Maximize2 className="w-4 h-4" />
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={leaveCall}
                className="text-white/80 hover:text-white hover:bg-white/10"
              >
                <X className="w-4 h-4" />
              </Button>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-0 divide-y lg:divide-y-0 lg:divide-x divide-slate-200">
            {/* Transcript */}
            <div className="lg:col-span-2 p-4">
              <div className="flex items-center justify-between mb-3">
                <h4 className="text-sm font-semibold text-slate-900">Live Transcript</h4>
                <Badge className={cn("text-xs", STAGE_COLORS[selectedCall.stage] || "bg-slate-100 text-slate-700")}>
                  {selectedCall.stage?.replace(/_/g, " ")}
                </Badge>
              </div>
              <ScrollArea className="h-[300px]">
                <div ref={scrollRef} className="space-y-3 pr-4">
                  {selectedCall.messages.map((msg, idx) => (
                    <div
                      key={msg.message_id || idx}
                      className={cn("flex gap-2 max-w-[85%]", msg.speaker === "bot" ? "ml-auto flex-row-reverse" : "")}
                    >
                      <div
                        className={cn(
                          "w-7 h-7 rounded-full flex items-center justify-center flex-shrink-0",
                          msg.speaker === "bot" ? "bg-indigo-100" : "bg-slate-100",
                        )}
                      >
                        {msg.speaker === "bot" ? (
                          <Bot className="w-3.5 h-3.5 text-indigo-600" />
                        ) : (
                          <User className="w-3.5 h-3.5 text-slate-600" />
                        )}
                      </div>
                      <div
                        className={cn(
                          "rounded-xl px-3 py-2",
                          msg.speaker === "bot"
                            ? "bg-indigo-50 text-indigo-900 rounded-tr-sm"
                            : "bg-slate-100 text-slate-900 rounded-tl-sm",
                          !msg.is_final && "opacity-60 italic",
                        )}
                      >
                        <p className="text-sm">{msg.text}</p>
                        <p className="text-[10px] text-slate-500 mt-0.5">{formatTime(msg.timestamp)}</p>
                      </div>
                    </div>
                  ))}
                </div>
              </ScrollArea>
            </div>

            {/* Metrics */}
            <div className="p-4 bg-slate-50">
              <h4 className="text-sm font-semibold text-slate-900 mb-4">Call Metrics</h4>
              <div className="space-y-4">
                <div>
                  <p className="text-xs text-slate-500 mb-1">Duration</p>
                  <p className="text-xl font-bold text-slate-900">{formatDuration(selectedCall.duration_seconds)}</p>
                </div>

                <div>
                  <p className="text-xs text-slate-500 mb-2">Sentiment</p>
                  <div className="flex items-center gap-2">
                    <div className="flex-1 h-2 bg-slate-200 rounded-full overflow-hidden">
                      <div
                        className={cn(
                          "h-full transition-all duration-500",
                          selectedCall.sentiment_score > 0.6
                            ? "bg-emerald-500"
                            : selectedCall.sentiment_score > 0.4
                              ? "bg-yellow-500"
                              : "bg-red-500",
                        )}
                        style={{ width: `${(selectedCall.sentiment_score || 0.5) * 100}%` }}
                      />
                    </div>
                    <span className="text-sm font-medium text-slate-700">
                      {Math.round((selectedCall.sentiment_score || 0.5) * 100)}%
                    </span>
                  </div>
                </div>

                <div>
                  <p className="text-xs text-slate-500 mb-1">Messages</p>
                  <p className="text-lg font-semibold text-slate-900">{selectedCall.messages.length}</p>
                </div>

                <div>
                  <p className="text-xs text-slate-500 mb-1">Viewers</p>
                  <div className="flex items-center gap-1.5">
                    <Eye className="w-4 h-4 text-slate-400" />
                    <span className="text-lg font-semibold text-slate-900">{selectedCall.viewer_count}</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </Card>
      )}

      {/* Live Calls Grid */}
      <div>
        <div className="flex items-center justify-between mb-4">
          <div className="flex items-center gap-2">
            <h3 className="text-lg font-semibold text-slate-900">Active Calls</h3>
            {liveCalls.length > 0 && (
              <Badge className="bg-emerald-100 text-emerald-700 border-emerald-200">{liveCalls.length} Live</Badge>
            )}
          </div>
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              loadLiveCalls()
              loadLiveStats()
            }}
          >
            <RefreshCw className="w-4 h-4 mr-1" />
            Refresh
          </Button>
        </div>

        {loading ? (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {[1, 2, 3].map((i) => (
              <Card key={i} className="p-4 animate-pulse">
                <div className="flex items-center gap-3 mb-3">
                  <div className="w-10 h-10 rounded-full bg-slate-200" />
                  <div className="flex-1">
                    <div className="h-4 bg-slate-200 rounded w-24 mb-1" />
                    <div className="h-3 bg-slate-200 rounded w-32" />
                  </div>
                </div>
                <div className="h-3 bg-slate-200 rounded w-full mb-2" />
                <div className="h-6 bg-slate-200 rounded w-20" />
              </Card>
            ))}
          </div>
        ) : liveCalls.length === 0 ? (
          <Card className="p-12 text-center bg-slate-50 border-dashed">
            <Radio className="w-12 h-12 text-slate-300 mx-auto mb-4" />
            <h4 className="text-lg font-medium text-slate-900 mb-1">No Active Calls</h4>
            <p className="text-sm text-slate-500">
              When calls are in progress, they'll appear here for live monitoring.
            </p>
          </Card>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {liveCalls.map((call) => (
              <LiveCallCard key={call.call_sid} call={call} />
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
