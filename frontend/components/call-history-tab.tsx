"use client"

import { useState, useEffect, useRef } from "react"
import { Card } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Dialog, DialogContent } from "@/components/ui/dialog"
import { apiFetch } from "@/lib/api"
 
interface Call {
  call_sid: string
  customer_name?: string
  customer_phone?: string
  start_time?: string
  started_at?: string
  duration?: number
  duration_seconds?: number
  interested?: boolean | number | null
  outcome?: string
  status?: string
  script_id?: string
  metadata?: any
  sentiment?: "positive" | "neutral" | "negative" | "frustrated" | null
  sentiment_score?: number | null
}

interface Message {
  speaker: string
  message_text: string
  timestamp: string
  metadata?: any
}

interface CallDetail extends Call {
  costs?: {
    total?: number
    whisper?: number
    gpt?: number
    tts?: number
  }
}

interface CallHistoryTabProps {
  backendUrl: string
}

export function CallHistoryTab({ backendUrl }: CallHistoryTabProps) {
  const [calls, setCalls] = useState<Call[]>([])
  const [filteredCalls, setFilteredCalls] = useState<Call[]>([])
  const [searchQuery, setSearchQuery] = useState("")
  const [filter, setFilter] = useState<"all" | "interested" | "not-interested" | "today">("all")
  const [selectedCall, setSelectedCall] = useState<CallDetail | null>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [isDialogOpen, setIsDialogOpen] = useState(false)
  const [isLoading, setIsLoading] = useState(false)
  const [loadingDetails, setLoadingDetails] = useState(false)
  const [audioUrl, setAudioUrl] = useState<string | null>(null)
  const [audioLoading, setAudioLoading] = useState(false)
  const [audioError, setAudioError] = useState<string | null>(null)
  const [isPlaying, setIsPlaying] = useState(false)
  const [currentTime, setCurrentTime] = useState(0)
  const [duration, setDuration] = useState(0)
  const [audioLoaded, setAudioLoaded] = useState(false)
  const audioRef = useRef<HTMLAudioElement | null>(null)

  useEffect(() => {
    loadCalls()
    const interval = setInterval(loadCalls, 10000)
    return () => clearInterval(interval)
  }, [backendUrl])

  useEffect(() => {
    filterCalls()
  }, [calls, filter, searchQuery])

  const loadCalls = async () => {
    if (!backendUrl) {
      console.log("[v0] No backend URL, skipping loadCalls")
      return
    }
    try {
      const response = await apiFetch(`${backendUrl}/calls?limit=100`)
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`)
      }
      const data = await response.json()
      console.log("[v0] Calls loaded:", data.calls?.length, "First call sentiment:", data.calls?.[0]?.sentiment)
      setCalls(data.calls || [])
    } catch (error) {
      // Only log if it's not a network error (those are expected when backend is temporarily unavailable)
      if (error instanceof Error && !error.message.includes("Failed to fetch")) {
        console.error("Error loading calls:", error.message)
      }
    }
  }

  const filterCalls = () => {
    let filtered = calls

    if (filter === "interested") {
      filtered = filtered.filter((c) => c.interested === true || c.interested === 1)
    } else if (filter === "not-interested") {
      filtered = filtered.filter((c) => c.interested === false || c.interested === 0)
    } else if (filter === "today") {
      const today = new Date().toDateString()
      filtered = filtered.filter((c) => {
        const callDate = new Date(c.start_time || c.started_at || "").toDateString()
        return callDate === today
      })
    }

    if (searchQuery) {
      filtered = filtered.filter(
        (c) =>
          c.call_sid.toLowerCase().includes(searchQuery.toLowerCase()) ||
          c.customer_phone?.includes(searchQuery) ||
          c.customer_name?.toLowerCase().includes(searchQuery.toLowerCase()),
      )
    }

    setFilteredCalls(filtered)
  }

  const viewCallDetails = async (call: Call) => {
    setLoadingDetails(true)
    try {
      const response = await apiFetch(`${backendUrl}/calls/${call.call_sid}`)
      const data = await response.json()

      const fullCallDetails = data.call || call

      let metadata = fullCallDetails.metadata || {}
      if (typeof metadata === "string") {
        try {
          metadata = JSON.parse(metadata)
        } catch {
          metadata = {}
        }
      }

      setSelectedCall({
        ...fullCallDetails,
        costs: metadata.costs || {},
      })
      setMessages(data.messages || [])
      setIsDialogOpen(true)
    } catch (error) {
      console.error("Error loading call details:", error)
    } finally {
      setLoadingDetails(false)
    }
  }

  const exportCalls = () => {
    const csv = [
      ["Call SID", "Customer", "Phone", "Started", "Duration", "Interested", "Script"],
      ...filteredCalls.map((c) => [
        c.call_sid,
        c.customer_name || "N/A",
        c.customer_phone || "N/A",
        c.start_time || c.started_at || "N/A",
        `${c.duration || c.duration_seconds || 0}s`,
        c.interested ? "Yes" : "No",
        c.script_id || "N/A",
      ]),
    ]
      .map((row) => row.join(","))
      .join("\n")

    const blob = new Blob([csv], { type: "text/csv" })
    const url = URL.createObjectURL(blob)
    const a = document.createElement("a")
    a.href = url
    a.download = `calls_${Date.now()}.csv`
    a.click()
    URL.revokeObjectURL(url)
  }

  const exportSingleCall = () => {
    if (!selectedCall) return

    const callData = {
      call_sid: selectedCall.call_sid,
      customer_name: selectedCall.customer_name || "N/A",
      customer_phone: selectedCall.customer_phone || "N/A",
      script_id: selectedCall.script_id || "N/A",
      started_at: selectedCall.started_at || selectedCall.start_time || "N/A",
      duration_seconds: selectedCall.duration_seconds || selectedCall.duration || 0,
      status: selectedCall.status || "N/A",
      interested: selectedCall.interested ? "Yes" : "No",
      outcome: selectedCall.outcome || "N/A",
      messages: messages.map((m) => ({
        speaker: m.speaker,
        text: m.message_text,
        time: m.timestamp,
      })),
    }

    const blob = new Blob([JSON.stringify(callData, null, 2)], { type: "application/json" })
    const url = URL.createObjectURL(blob)
    const a = document.createElement("a")
    a.href = url
    a.download = `call_${selectedCall.call_sid}.json`
    a.click()
    URL.revokeObjectURL(url)
  }

  const getSentimentColor = (sentiment?: string | null, score?: number | null) => {
    if (!sentiment && score === null) return "bg-slate-50 border-slate-200"
    if (sentiment === "positive" || (score !== null && score >= 0.6)) return "bg-emerald-50/50 border-emerald-200"
    if (sentiment === "frustrated" || (score !== null && score < 0.3)) return "bg-red-50/50 border-red-200"
    if (sentiment === "negative" || (score !== null && score < 0.5)) return "bg-amber-50/50 border-amber-200"
    return "bg-slate-50 border-slate-200"
  }

  const getSentimentEmoji = (sentiment?: string | null, score?: number | null) => {
    if (!sentiment && score === null) return null
    if (sentiment === "positive" || (score !== null && score >= 0.6)) return "😊"
    if (sentiment === "frustrated" || (score !== null && score < 0.3)) return "😤"
    if (sentiment === "negative" || (score !== null && score < 0.5)) return "😕"
    return "😐"
  }

  const getInterestedDisplay = (interested: boolean | number | null | undefined) => {
    // Explicit true or 1
    if (interested === true || interested === 1) {
      return {
        label: "Interested",
        className: "bg-emerald-50 text-emerald-700 border-emerald-200",
      }
    }
    if (interested === false || interested === 0) {
      return {
        label: "Not Interested",
        className: "bg-red-50 text-red-700 border-red-200",
      }
    }
    return {
      label: "Unknown",
      className: "bg-slate-50 text-slate-700 border-slate-200",
    }
  }

  const getConversationId = (call?: CallDetail | null) => {
    if (!call) return null
    let metadata = call.metadata || {}
    if (typeof metadata === "string") {
      try {
        metadata = JSON.parse(metadata)
      } catch {
        metadata = {}
      }
    }

    return (
      metadata.conversation_id ||
      metadata.convai_conversation_id ||
      metadata.elevenlabs_conversation_id ||
      metadata?.convai?.conversation_id ||
      metadata?.elevenlabs?.conversation_id ||
      null
    )
  }

  const clearAudio = () => {
    if (audioRef.current) {
      audioRef.current.pause()
      audioRef.current.currentTime = 0
    }
    if (audioUrl) {
      URL.revokeObjectURL(audioUrl)
    }
    setAudioUrl(null)
    setIsPlaying(false)
    setCurrentTime(0)
    setDuration(0)
    setAudioLoaded(false)
  }

  const buildAudioHeaders = () => {
    const headers = new Headers()
    headers.set("ngrok-skip-browser-warning", "true")
    if (typeof window !== "undefined") {
      const token = localStorage.getItem("access_token")
      if (token) {
        headers.set("Authorization", `Bearer ${token}`)
      }
    }
    return headers
  }

  const loadConversationAudio = async () => {
    if (!selectedCall || !backendUrl) return

    const conversationId = getConversationId(selectedCall)
    if (!conversationId) {
      setAudioError("Conversation ID not found for this call.")
      return
    }

    setAudioLoading(true)
    setAudioError(null)
    try {
      clearAudio()
      const response = await fetch(
        `${backendUrl}/calls/${selectedCall.call_sid}/audio?conversation_id=${encodeURIComponent(conversationId)}`,
        {
          method: "GET",
          headers: buildAudioHeaders(),
          mode: "cors",
        },
      )
      if (!response.ok) {
        const errorText = await response.text()
        throw new Error(errorText || `HTTP ${response.status}`)
      }
      const blob = await response.blob()
      const url = URL.createObjectURL(blob)
      setAudioUrl(url)
      requestAnimationFrame(() => {
        audioRef.current?.play().catch(() => {})
      })
    } catch (error) {
      console.error("Error loading conversation audio:", error)
      setAudioError("Unable to load audio for this conversation.")
    } finally {
      setAudioLoading(false)
    }
  }

  const togglePlayback = async () => {
    if (!audioUrl) {
      await loadConversationAudio()
      return
    }

    if (!audioRef.current) return

    if (isPlaying) {
      audioRef.current.pause()
    } else {
      audioRef.current.play().catch(() => {})
    }
  }

  const formatTime = (seconds: number) => {
    if (!Number.isFinite(seconds) || seconds <= 0) return "0:00"
    const mins = Math.floor(seconds / 60)
    const secs = Math.floor(seconds % 60)
    return `${mins}:${String(secs).padStart(2, "0")}`
  }

  const handleSeek = (event: React.MouseEvent<HTMLDivElement>) => {
    if (!audioRef.current || !duration) return
    const rect = event.currentTarget.getBoundingClientRect()
    const ratio = Math.min(Math.max((event.clientX - rect.left) / rect.width, 0), 1)
    const nextTime = ratio * duration
    audioRef.current.currentTime = nextTime
    setCurrentTime(nextTime)
  }

  useEffect(() => {
    const audio = audioRef.current
    if (!audio) return

    const handleLoaded = () => {
      setDuration(Number.isFinite(audio.duration) ? audio.duration : 0)
      setAudioLoaded(true)
    }
    const handleTimeUpdate = () => setCurrentTime(audio.currentTime || 0)
    const handlePlay = () => setIsPlaying(true)
    const handlePause = () => setIsPlaying(false)
    const handleEnded = () => {
      setIsPlaying(false)
      setCurrentTime(0)
    }
    const handleError = () => {
      setAudioError("Unable to play audio for this conversation.")
      setIsPlaying(false)
    }

    audio.addEventListener("loadedmetadata", handleLoaded)
    audio.addEventListener("timeupdate", handleTimeUpdate)
    audio.addEventListener("play", handlePlay)
    audio.addEventListener("pause", handlePause)
    audio.addEventListener("ended", handleEnded)
    audio.addEventListener("error", handleError)

    return () => {
      audio.removeEventListener("loadedmetadata", handleLoaded)
      audio.removeEventListener("timeupdate", handleTimeUpdate)
      audio.removeEventListener("play", handlePlay)
      audio.removeEventListener("pause", handlePause)
      audio.removeEventListener("ended", handleEnded)
      audio.removeEventListener("error", handleError)
    }
  }, [audioUrl])

  const handleDialogChange = (open: boolean) => {
    setIsDialogOpen(open)
    if (!open) {
      clearAudio()
      setAudioError(null)
      setAudioLoading(false)
    }
  }

  useEffect(() => {
    clearAudio()
    setAudioError(null)
  }, [selectedCall?.call_sid])

  return (
    <>
      <Card className="p-6 bg-white/90 backdrop-blur-sm border-slate-200/80 shadow-sm">
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-2xl font-bold text-slate-900">Call History</h2>
            <Button
              onClick={exportCalls}
              variant="outline"
              size="sm"
              className="border-slate-200 hover:bg-slate-50 bg-transparent"
            >
              <svg className="w-4 h-4 mr-2" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M12 10v6m0 0l-3-3m3 3l3-3m2 8H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.493a1 1 0 01-.502 1.21l-2.257 1.13a11.042 11.042 0 005.516 5.516l1.13-2.257a1 1 0 011.21-.502l4.493 1.498a1 1 0 01.684.949V19a2 2 0 01-2 2z"
                />
              </svg>
              Export CSV
            </Button>
          </div>

          <Input
            placeholder="Search by Call SID, phone, or name..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="bg-white border-slate-200 text-slate-900 placeholder:text-slate-400"
          />

          <div className="flex gap-2 flex-wrap">
            <Button
              variant={filter === "all" ? "default" : "outline"}
              size="sm"
              onClick={() => setFilter("all")}
              className={
                filter === "all"
                  ? "bg-gradient-to-r from-indigo-600 to-indigo-500 text-white shadow-md"
                  : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
              }
            >
              All
            </Button>
            <Button
              variant={filter === "interested" ? "default" : "outline"}
              size="sm"
              onClick={() => setFilter("interested")}
              className={
                filter === "interested"
                  ? "bg-gradient-to-r from-indigo-600 to-indigo-500 text-white shadow-md"
                  : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
              }
            >
              Interested
            </Button>
            <Button
              variant={filter === "not-interested" ? "default" : "outline"}
              size="sm"
              onClick={() => setFilter("not-interested")}
              className={
                filter === "not-interested"
                  ? "bg-gradient-to-r from-indigo-600 to-indigo-500 text-white shadow-md"
                  : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
              }
            >
              Not Interested
            </Button>
            <Button
              variant={filter === "today" ? "default" : "outline"}
              size="sm"
              onClick={() => setFilter("today")}
              className={
                filter === "today"
                  ? "bg-gradient-to-r from-indigo-600 to-indigo-500 text-white shadow-md"
                  : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
              }
            >
              Today
            </Button>
          </div>

          <div className="h-[600px] overflow-y-auto pr-2">
            <div className="space-y-3">
              {filteredCalls.length === 0 ? (
                <div className="text-center py-12">
                  <div className="inline-flex items-center justify-center w-16 h-16 rounded-full bg-slate-100 mb-4">
                    <svg className="w-8 h-8 text-slate-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        strokeWidth={2}
                        d="M3 5a2 2 0 012-2h3.28a1 1 0 01.948.684l1.498 4.493a1 1 0 01-.502 1.21l-2.257 1.13a11.042 11.042 0 005.516 5.516l1.13-2.257a1 1 0 011.21-.502l4.493 1.498a1 1 0 01.684.949V19a2 2 0 01-2 2h-1C9.716 21 3 14.284 3 6V5z"
                      />
                    </svg>
                  </div>
                  <p className="text-slate-600">No calls found</p>
                </div>
              ) : (
                filteredCalls.map((call) => {
                  const interestedStatus = getInterestedDisplay(call.interested)
                  const sentimentEmoji = getSentimentEmoji(call.sentiment, call.sentiment_score)
                  const sentimentBgColor = getSentimentColor(call.sentiment, call.sentiment_score)

                  return (
                    <div
                      key={call.call_sid}
                      className={`p-4 rounded-lg cursor-pointer transition-all duration-200 border hover:shadow-md ${sentimentBgColor}`}
                      onClick={() => viewCallDetails(call)}
                    >
                      <div className="flex items-center justify-between">
                        <div className="space-y-1 flex-1">
                          <div className="flex items-center gap-2">
                            {sentimentEmoji && (
                              <span className="text-xl" title={`Sentiment: ${call.sentiment || "unknown"}`}>
                                {sentimentEmoji}
                              </span>
                            )}
                            {/* <span className="font-mono text-sm text-slate-900 font-medium">{call.call_sid}</span> */}
                            {call.script_id && (
                              <span className="text-xs px-2 py-1 rounded-full bg-indigo-50 text-indigo-700 font-medium">
                                {call.script_id}
                              </span>
                            )}
                          </div>
                          <div className="text-sm text-slate-700">
                            {call.customer_name && <span className="font-medium">{call.customer_name} - </span>}
                            {call.customer_phone || "Unknown"}
                          </div>
                          <div className="flex items-center gap-2 text-xs text-slate-500">
                            <span>
                              {new Date(call.start_time || call.started_at || "").toLocaleString()} -{" "}
                              {call.duration || call.duration_seconds || 0}s
                            </span>
                            {call.sentiment_score !== null && call.sentiment_score !== undefined && (
                              <span className="px-2 py-0.5 rounded-full bg-slate-200 text-slate-600">
                                Sentiment: {Math.round(call.sentiment_score * 100)}%
                              </span>
                            )}
                          </div>
                        </div>
                        <div className="flex items-center gap-2">
                          {call.sentiment && (
                            <span
                              className={`px-3 py-1 rounded-full text-sm font-medium border ${
                                call.sentiment === "positive"
                                  ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                                  : call.sentiment === "frustrated"
                                    ? "bg-red-50 text-red-700 border-red-200"
                                    : call.sentiment === "negative"
                                      ? "bg-amber-50 text-amber-700 border-amber-200"
                                      : "bg-slate-50 text-slate-700 border-slate-200"
                              }`}
                            >
                              {sentimentEmoji} {call.sentiment}
                            </span>
                          )}
                          <span
                            className={`px-3 py-1 rounded-full text-sm font-medium border ${interestedStatus.className}`}
                          >
                            {interestedStatus.label}
                          </span>
                        </div>
                      </div>
                    </div>
                  )
                })
              )}
            </div>
          </div>
        </div>
      </Card>

      <Dialog open={isDialogOpen} onOpenChange={handleDialogChange}>
        <DialogContent
          className="!max-w-6xl w-[98vw] !bg-white border-slate-200 shadow-2xl p-0 gap-0 h-[90vh] flex flex-col rounded-xl"
          showCloseButton={false}
        >
          {selectedCall && (
            <>
              {/* Compact Header */}
              <div className="px-6 py-4 border-b border-slate-200 bg-slate-50 flex-shrink-0 rounded-t-xl">
                <div className="flex items-center justify-between">
                  {/* Left: Avatar + Name */}
                  <div className="flex items-center gap-3">
                    <div className="w-10 h-10 rounded-full bg-gradient-to-br from-indigo-500 to-blue-600 flex items-center justify-center flex-shrink-0 shadow-md">
                      <span className="text-white font-bold text-sm">
                        {(selectedCall.customer_name || selectedCall.customer_phone || "U")[0].toUpperCase()}
                      </span>
                    </div>
                    <div>
                      <div className="font-semibold text-slate-900">
                        {selectedCall.customer_name || selectedCall.customer_phone || "Unknown"}
                      </div>
                    </div>
                  </div>

                  {/* Center: Stats Row */}
                  <div className="flex items-center gap-2 text-sm flex-wrap">
                    {selectedCall.sentiment && (
                      <span className="px-3 py-1.5 bg-white border border-slate-200 rounded-lg text-slate-700 whitespace-nowrap flex items-center gap-1.5">
                        <span className="text-lg">
                          {getSentimentEmoji(selectedCall.sentiment, selectedCall.sentiment_score)}
                        </span>
                        <span className="capitalize">{selectedCall.sentiment}</span>
                        {selectedCall.sentiment_score !== null && selectedCall.sentiment_score !== undefined && (
                          <span className="text-slate-500">({Math.round(selectedCall.sentiment_score * 100)}%)</span>
                        )}
                      </span>
                    )}
                    <span className="px-3 py-1.5 bg-white border border-slate-200 rounded-lg text-slate-700 whitespace-nowrap">
                      {new Date(selectedCall.started_at || selectedCall.start_time || "").toLocaleDateString("en-US", {
                        month: "short",
                        day: "numeric",
                        year: "numeric",
                      })}
                    </span>
                    <span className="px-3 py-1.5 bg-white border border-slate-200 rounded-lg text-slate-700 whitespace-nowrap">
                      {new Date(selectedCall.started_at || selectedCall.start_time || "").toLocaleTimeString("en-US", {
                        hour: "2-digit",
                        minute: "2-digit",
                      })}
                    </span>
                    <span className="px-3 py-1.5 bg-indigo-50 border border-indigo-200 rounded-lg text-indigo-700 font-semibold whitespace-nowrap">
                      {Math.floor((selectedCall.duration_seconds || selectedCall.duration || 0) / 60)}:
                      {String((selectedCall.duration_seconds || selectedCall.duration || 0) % 60).padStart(2, "0")}
                    </span>
                    {selectedCall.script_id && (
                      <span className="px-3 py-1.5 bg-blue-50 border border-blue-200 rounded-lg text-blue-700 font-medium whitespace-nowrap">
                        {selectedCall.script_id}
                      </span>
                    )}
                    {selectedCall.costs?.total !== undefined && (
                      <span className="px-3 py-1.5 bg-emerald-50 border border-emerald-200 rounded-lg text-emerald-700 font-semibold whitespace-nowrap">
                        ${selectedCall.costs.total?.toFixed(4)}
                      </span>
                    )}
                    {(() => {
                      const status = getInterestedDisplay(selectedCall.interested)
                      return (
                        <span
                          className={`px-3 py-1.5 rounded-lg font-semibold whitespace-nowrap border ${status.className}`}
                        >
                          {status.label}
                        </span>
                      )
                    })()}
                  </div>

                  {/* Right: Actions */}
                  <div className="flex items-center gap-2">
                    <Button
                      onClick={exportSingleCall}
                      size="sm"
                      className="bg-gradient-to-r from-indigo-600 to-indigo-500 text-white shadow-md hover:shadow-lg transition-shadow"
                    >
                      <svg className="w-4 h-4 mr-1.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path
                          strokeLinecap="round"
                          strokeLinejoin="round"
                          strokeWidth={2}
                          d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4"
                        />
                      </svg>
                      Export
                    </Button>
                    <button
                      onClick={() => setIsDialogOpen(false)}
                      className="w-8 h-8 rounded-lg bg-slate-100 hover:bg-slate-200 flex items-center justify-center text-slate-500 hover:text-slate-700 transition-colors"
                    >
                      <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                      </svg>
                    </button>
                  </div>
                </div>
              </div>

              {/* Conversation Section Header */}
              <div className="px-6 py-3 border-b border-slate-100 bg-white flex items-center justify-between flex-shrink-0">
                <span className="text-base font-semibold text-slate-800">Conversation</span>
                <div className="flex items-center gap-3">
                  <div className="flex items-center gap-3 rounded-full border border-slate-200 bg-white px-3 py-1.5 shadow-sm">
                    <span className="text-xs font-semibold text-slate-500 uppercase tracking-wide">
                      Listen Conversation
                    </span>
                    <button
                      onClick={togglePlayback}
                      disabled={!getConversationId(selectedCall) || audioLoading || !backendUrl}
                      className={`h-8 w-8 rounded-full flex items-center justify-center transition ${
                        audioLoading
                          ? "bg-slate-200 text-slate-400"
                          : "bg-indigo-600 text-white hover:bg-indigo-700"
                      }`}
                    >
                      {audioLoading ? (
                        <svg className="w-4 h-4 animate-spin" viewBox="0 0 24 24" fill="none">
                          <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="2" opacity="0.25" />
                          <path
                            d="M21 12a9 9 0 00-9-9"
                            stroke="currentColor"
                            strokeWidth="2"
                            strokeLinecap="round"
                          />
                        </svg>
                      ) : isPlaying ? (
                        <svg className="w-4 h-4" fill="currentColor" viewBox="0 0 24 24">
                          <path d="M6 5h4v14H6zM14 5h4v14h-4z" />
                        </svg>
                      ) : (
                        <svg className="w-4 h-4 ml-0.5" fill="currentColor" viewBox="0 0 24 24">
                          <path d="M8 5v14l11-7z" />
                        </svg>
                      )}
                    </button>
                    <div className="flex items-center gap-2 min-w-[220px]">
                      <span className="text-xs text-slate-500 tabular-nums">{formatTime(currentTime)}</span>
                      <div
                        className="relative h-2 flex-1 cursor-pointer rounded-full bg-slate-100"
                        onClick={handleSeek}
                      >
                        <div
                          className="absolute left-0 top-0 h-2 rounded-full bg-indigo-500 transition-all"
                          style={{
                            width: duration ? `${Math.min((currentTime / duration) * 100, 100)}%` : "0%",
                          }}
                        />
                        <div
                          className="absolute right-0 top-0 h-2 w-full rounded-full bg-gradient-to-r from-transparent via-indigo-200/40 to-transparent"
                          style={{ opacity: audioLoaded ? 0.7 : 0 }}
                        />
                      </div>
                      <span className="text-xs text-slate-500 tabular-nums">{formatTime(duration)}</span>
                    </div>
                    <button
                      onClick={clearAudio}
                      disabled={!audioUrl}
                      className="text-xs font-medium text-slate-500 hover:text-slate-700 disabled:text-slate-300"
                    >
                      Clear
                    </button>
                  </div>
                  {audioError && <span className="text-xs text-red-600">{audioError}</span>}
                  <span className="text-sm text-slate-500 bg-slate-100 px-3 py-1 rounded-full font-medium">
                    {messages.length} messages
                  </span>
                </div>
              </div>

              {/* Conversation Messages - Scrollable */}
              <div className="flex-1 overflow-y-auto bg-slate-50/50">
                <div className="p-6">
                  <div className="space-y-4 max-w-5xl mx-auto">
                    {messages.length === 0 ? (
                      <div className="text-center py-20 text-slate-400">
                        <svg
                          className="w-16 h-16 mx-auto mb-4 text-slate-200"
                          fill="none"
                          stroke="currentColor"
                          viewBox="0 0 24 24"
                        >
                          <path
                            strokeLinecap="round"
                            strokeLinejoin="round"
                            strokeWidth={1.5}
                            d="M8 12h.01M12 12h.01M16 12h.01M21 12c0 4.418-4.03 8-9 8a9.863 9.863 0 01-4.255-.949L3 20l1.395-3.72C3.512 15.042 3 13.574 3 12c0-4.418 4.03-8 9-8s9 3.582 9 8z"
                          />
                        </svg>
                        <p className="text-base">No conversation data available</p>
                      </div>
                    ) : (
                      messages.map((msg, idx) => {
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
                                {isBot ? "AI" : "Customer"} •{" "}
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
              <audio ref={audioRef} src={audioUrl || undefined} />
            </>
          )}
        </DialogContent>
      </Dialog>
    </>
  )
}
