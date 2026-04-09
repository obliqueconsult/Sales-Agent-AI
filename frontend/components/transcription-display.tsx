"use client"

import { useEffect, useRef } from "react"
import { Card } from "@/components/ui/card"

interface Message {
  speaker: string
  text: string
  timestamp: string
}

interface TranscriptionDisplayProps {
  transcription: string
  messages: Message[]
}

export function TranscriptionDisplay({ transcription, messages }: TranscriptionDisplayProps) {
  const scrollRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight
    }
  }, [messages, transcription])

  return (
    <Card className="p-4 backdrop-blur-xl bg-white/80 border-green-500/30 h-80 overflow-hidden">
      <div className="space-y-3 h-full flex flex-col">
        <div className="flex items-center gap-2">
          <div className="h-2 w-2 rounded-full bg-green-500"></div>
          <h3 className="text-sm font-semibold text-gray-900">Customer Transcription</h3>
        </div>

        <div ref={scrollRef} className="flex-1 pr-4 overflow-y-auto">
          <div className="space-y-3 pb-2">
            {messages.length === 0 ? (
              <div className="flex items-center justify-center h-full text-gray-500 text-sm">
                Waiting for customer speech...
              </div>
            ) : (
              messages.map((msg, index) => (
                <div key={index} className="p-3 rounded-lg backdrop-blur-sm bg-white/60 border border-green-500/20">
                  <p className="text-sm text-gray-900">{msg.text}</p>
                  <p className="text-xs text-gray-500 mt-1">{new Date(msg.timestamp).toLocaleTimeString()}</p>
                </div>
              ))
            )}
          </div>
        </div>

        {transcription && (
          <div className="p-3 rounded-lg bg-green-50 border border-green-500/30 animate-pulse">
            <p className="text-xs text-green-700 font-medium mb-1">Current:</p>
            <p className="text-sm text-gray-900">{transcription}</p>
          </div>
        )}
      </div>
    </Card>
  )
}
