"use client"

import { useState, useEffect, useRef } from "react"
import { Card } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { AudioVisualizer } from "@/components/audio-visualizer"
import { TranscriptionDisplay } from "@/components/transcription-display"
import { AIResponseDisplay } from "@/components/ai-response-display"
import { SentimentWidget } from "@/components/sentiment-widget"
import { ScrollArea } from "@/components/ui/scroll-area"
import { io, type Socket } from "socket.io-client"
import { Phone, PhoneOff, Mic, Users, Volume2 } from "lucide-react"
import { apiFetch } from "@/lib/api"
import type { SentimentData, SentimentHistory } from "@/hooks/use-sentiment"

interface CallInterfaceProps {
  backendUrl: string
  customerName: string
  customerPhone: string
  scriptId: string
}

interface Message {
  speaker: "customer" | "bot"
  text: string
  timestamp: string
}

interface ActiveCall {
  callSid: string
  customerName: string
  customerPhone: string
  scriptId: string
  startTime: Date
  messages: Message[]
  currentTranscription: string
  currentResponse: string
  audioLevel: number
  socket: Socket | null
  sentiment: SentimentData | null
  sentimentHistory: SentimentHistory[]
}

export function CallInterface({ backendUrl, customerName, customerPhone, scriptId }: CallInterfaceProps) {
  const [activeCalls, setActiveCalls] = useState<Map<string, ActiveCall>>(new Map())
  const [selectedCallSid, setSelectedCallSid] = useState<string | null>(null)
  const [isStartingCall, setIsStartingCall] = useState(false)
  const durationIntervalsRef = useRef<Map<string, NodeJS.Timeout>>(new Map())

  const selectedCall = selectedCallSid ? activeCalls.get(selectedCallSid) : null

  useEffect(() => {
    return () => {
      activeCalls.forEach((call) => {
        if (call.socket) call.socket.disconnect()
      })
      durationIntervalsRef.current.forEach((interval) => clearInterval(interval))
    }
  }, [])

  const startCall = async () => {
    if (!customerName || !customerPhone) {
      alert("Please enter customer name and phone")
      return
    }

    setIsStartingCall(true)

    try {
      const requestBody = {
        customer_name: customerName,
        customer_phone: customerPhone,
        script_id: scriptId || "oblique_sales_english",
      }

      console.log("[v0] Starting call with payload:", JSON.stringify(requestBody, null, 2))

      const response = await apiFetch(`${backendUrl}/start-call`, {
        method: "POST",
        body: JSON.stringify(requestBody),
      })

      const data = await response.json()

      console.log("[v0] Start call response:", JSON.stringify(data, null, 2))

      if (data.call_sid) {
        const callSid = data.call_sid

        const newCall: ActiveCall = {
          callSid,
          customerName,
          customerPhone,
          scriptId,
          startTime: new Date(),
          messages: [],
          currentTranscription: "",
          currentResponse: "",
          audioLevel: 0,
          socket: null,
          sentiment: null,
          sentimentHistory: [],
        }

        const socket = io(backendUrl, {
          transports: ["websocket"],
          extraHeaders: {
            "ngrok-skip-browser-warning": "true",
          },
        })

        newCall.socket = socket

        socket.on("transcription", (eventData: { text: string; call_sid?: string }) => {
          setActiveCalls((prev) => {
            const updated = new Map(prev)
            const call = updated.get(callSid)
            if (call) {
              call.currentTranscription = eventData.text
              call.messages = [
                ...call.messages,
                { speaker: "customer", text: eventData.text, timestamp: new Date().toISOString() },
              ]
            }
            return updated
          })
        })

        socket.on("ai_response", (eventData: { text: string; call_sid?: string }) => {
          setActiveCalls((prev) => {
            const updated = new Map(prev)
            const call = updated.get(callSid)
            if (call) {
              call.currentResponse = eventData.text
              call.messages = [
                ...call.messages,
                { speaker: "bot", text: eventData.text, timestamp: new Date().toISOString() },
              ]
            }
            return updated
          })
        })

        socket.on("audio_level", (eventData: { level: number }) => {
          setActiveCalls((prev) => {
            const updated = new Map(prev)
            const call = updated.get(callSid)
            if (call) {
              call.audioLevel = eventData.level
            }
            return updated
          })
        })

        socket.on("sentiment_update", (eventData: SentimentData) => {
          console.log("[v0] Sentiment update received:", eventData)
          setActiveCalls((prev) => {
            const updated = new Map(prev)
            const call = updated.get(callSid)
            if (call) {
              call.sentiment = eventData
              call.sentimentHistory = [
                ...call.sentimentHistory,
                {
                  timestamp: new Date(),
                  score: eventData.score,
                  sentiment: eventData.sentiment,
                },
              ]
            }
            return updated
          })
        })

        socket.on("call_ended", () => {
          endCall(callSid)
        })

        setActiveCalls((prev) => {
          const updated = new Map(prev)
          updated.set(callSid, newCall)
          return updated
        })

        setSelectedCallSid(callSid)
      } else {
        alert(data.error || "Failed to start call")
      }
    } catch (error) {
      console.error("Error starting call:", error)
      alert("Failed to start call. Check backend connection.")
    } finally {
      setIsStartingCall(false)
    }
  }

  const endCall = (callSid: string) => {
    setActiveCalls((prev) => {
      const updated = new Map(prev)
      const call = updated.get(callSid)
      if (call?.socket) {
        call.socket.disconnect()
      }
      updated.delete(callSid)
      return updated
    })

    const interval = durationIntervalsRef.current.get(callSid)
    if (interval) {
      clearInterval(interval)
      durationIntervalsRef.current.delete(callSid)
    }

    if (selectedCallSid === callSid) {
      const remaining = Array.from(activeCalls.keys()).filter((sid) => sid !== callSid)
      setSelectedCallSid(remaining.length > 0 ? remaining[0] : null)
    }
  }

  const formatDuration = (startTime: Date) => {
    const seconds = Math.floor((new Date().getTime() - startTime.getTime()) / 1000)
    const mins = Math.floor(seconds / 60)
    const secs = seconds % 60
    return `${mins.toString().padStart(2, "0")}:${secs.toString().padStart(2, "0")}`
  }

  const [, setTick] = useState(0)
  useEffect(() => {
    const interval = setInterval(() => setTick((t) => t + 1), 1000)
    return () => clearInterval(interval)
  }, [])

  const activeCallsCount = activeCalls.size

  const getSentimentColor = (sentiment: SentimentData | null) => {
    if (!sentiment) return "from-indigo-500 to-cyan-500"
    switch (sentiment.sentiment) {
      case "positive":
        return "from-emerald-500 to-green-500"
      case "neutral":
        return "from-slate-400 to-gray-400"
      case "negative":
        return "from-amber-500 to-yellow-500"
      case "frustrated":
        return "from-red-500 to-rose-500"
      default:
        return "from-indigo-500 to-cyan-500"
    }
  }

  return (
    <div className="space-y-4">
      {/* Active Calls Panel */}
      {activeCallsCount > 0 && (
        <Card className="p-4 bg-gradient-to-r from-slate-900 to-slate-800 border-slate-700 shadow-lg rounded-xl">
          <div className="flex items-center justify-between mb-3">
            <div className="flex items-center gap-2">
              <div className="p-1.5 rounded-lg bg-emerald-500/20">
                <Users className="w-4 h-4 text-emerald-400" />
              </div>
              <span className="text-sm font-semibold text-white">Active Calls</span>
              <span className="px-2 py-0.5 text-xs font-bold rounded-full bg-emerald-500 text-white">
                {activeCallsCount}
              </span>
            </div>
          </div>

          <ScrollArea className="max-h-32">
            <div className="space-y-2">
              {Array.from(activeCalls.values()).map((call) => (
                <div
                  key={call.callSid}
                  onClick={() => setSelectedCallSid(call.callSid)}
                  className={`flex items-center justify-between p-3 rounded-lg cursor-pointer transition-all ${
                    selectedCallSid === call.callSid
                      ? "bg-indigo-600/30 border border-indigo-500/50"
                      : "bg-slate-800/50 border border-slate-700/50 hover:bg-slate-700/50"
                  }`}
                >
                  <div className="flex items-center gap-3">
                    <div className="relative">
                      <div
                        className={`w-10 h-10 rounded-full bg-gradient-to-br ${getSentimentColor(call.sentiment)} flex items-center justify-center`}
                      >
                        {call.sentiment ? (
                          <span className="text-lg">{call.sentiment.emoji}</span>
                        ) : (
                          <span className="text-sm font-bold text-white">
                            {call.customerName.charAt(0).toUpperCase()}
                          </span>
                        )}
                      </div>
                      <span className="absolute -bottom-0.5 -right-0.5 flex h-3 w-3">
                        <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75" />
                        <span className="relative inline-flex rounded-full h-3 w-3 bg-emerald-500" />
                      </span>
                    </div>
                    <div>
                      <p className="text-sm font-semibold text-white">{call.customerName}</p>
                      <div className="flex items-center gap-2">
                        <span className="text-xs text-slate-400">{call.customerPhone}</span>
                        {call.sentiment && <span className="text-xs text-slate-300">{call.sentiment.label}</span>}
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center gap-3">
                    <div className="flex items-center gap-1">
                      <Volume2 className="w-3.5 h-3.5 text-slate-500" />
                      <div className="flex gap-0.5">
                        {[...Array(5)].map((_, i) => (
                          <div
                            key={i}
                            className={`w-1 rounded-full transition-all ${
                              call.audioLevel > i * 20 ? "bg-emerald-500" : "bg-slate-700"
                            }`}
                            style={{ height: 8 + i * 2 }}
                          />
                        ))}
                      </div>
                    </div>

                    <span className="font-mono text-sm font-semibold text-emerald-400">
                      {formatDuration(call.startTime)}
                    </span>

                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={(e) => {
                        e.stopPropagation()
                        endCall(call.callSid)
                      }}
                      className="h-8 w-8 p-0 rounded-full bg-red-500/20 hover:bg-red-500/40 text-red-400"
                    >
                      <PhoneOff className="w-4 h-4" />
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          </ScrollArea>
        </Card>
      )}

      {/* Main Call Interface Card */}
      <Card className="p-5 bg-white border-slate-200/80 shadow-sm rounded-xl">
        <div className="space-y-5">
          {/* Header */}
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <div
                className={`p-2.5 rounded-xl shadow-sm ${
                  selectedCall
                    ? "bg-gradient-to-br from-emerald-500 to-emerald-600"
                    : "bg-gradient-to-br from-indigo-500 to-cyan-500"
                }`}
              >
                {selectedCall ? <Mic className="w-5 h-5 text-white" /> : <Phone className="w-5 h-5 text-white" />}
              </div>
              <div>
                <h2 className="text-lg font-semibold text-slate-900">
                  {selectedCall ? `Call: ${selectedCall.customerName}` : "Live Call Interface"}
                </h2>
                {selectedCall ? (
                  <div className="flex items-center gap-2 text-sm text-slate-500">
                    <span className="relative flex h-2 w-2">
                      <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75" />
                      <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500" />
                    </span>
                    <span className="font-mono font-medium text-emerald-600">
                      {formatDuration(selectedCall.startTime)}
                    </span>
                    <span className="text-slate-400">|</span>
                    <span className="text-slate-500">{selectedCall.customerPhone}</span>
                  </div>
                ) : (
                  <p className="text-sm text-slate-500">
                    {activeCallsCount > 0
                      ? `${activeCallsCount} active call${activeCallsCount > 1 ? "s" : ""} - Select one above`
                      : "Configure and start a call"}
                  </p>
                )}
              </div>
            </div>

            <div className="flex items-center gap-2">
              {selectedCall && (
                <Button
                  onClick={() => endCall(selectedCall.callSid)}
                  className="h-10 px-5 bg-gradient-to-r from-red-600 to-red-500 hover:from-red-700 hover:to-red-600 text-white font-medium shadow-md shadow-red-500/20 transition-all duration-200"
                >
                  <PhoneOff className="w-4 h-4 mr-2" />
                  End Call
                </Button>
              )}
              <Button
                onClick={startCall}
                disabled={isStartingCall}
                className="h-10 px-5 bg-gradient-to-r from-indigo-600 to-indigo-500 hover:from-indigo-700 hover:to-indigo-600 text-white font-medium shadow-md shadow-indigo-500/20 transition-all duration-200 disabled:opacity-50"
              >
                <Phone className="w-4 h-4 mr-2" />
                {isStartingCall ? "Starting..." : "Start New Call"}
              </Button>
            </div>
          </div>

          {/* Audio Visualizer and Sentiment Widget for Selected Call */}
          {selectedCall && (
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
              <div className="lg:col-span-2">
                <AudioVisualizer audioLevel={selectedCall.audioLevel} isActive={true} />
              </div>
              <div>
                <SentimentWidget sentiment={selectedCall.sentiment} history={selectedCall.sentimentHistory} />
              </div>
            </div>
          )}

          {/* Transcription Areas for Selected Call */}
          {selectedCall ? (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <TranscriptionDisplay
                transcription={selectedCall.currentTranscription}
                messages={selectedCall.messages.filter((m) => m.speaker === "customer")}
              />
              <AIResponseDisplay
                response={selectedCall.currentResponse}
                messages={selectedCall.messages.filter((m) => m.speaker === "bot")}
              />
            </div>
          ) : (
            <div className="flex flex-col items-center justify-center py-16 text-center">
              <div className="w-16 h-16 rounded-full bg-slate-100 flex items-center justify-center mb-4">
                <Phone className="w-8 h-8 text-slate-400" />
              </div>
              <h3 className="text-lg font-semibold text-slate-700 mb-2">No Active Call Selected</h3>
              <p className="text-sm text-slate-500 max-w-sm">
                {activeCallsCount > 0
                  ? "Select a call from the panel above to view its conversation"
                  : "Fill in customer details and click 'Start New Call' to begin a conversation"}
              </p>
            </div>
          )}
        </div>
      </Card>
    </div>
  )
}
