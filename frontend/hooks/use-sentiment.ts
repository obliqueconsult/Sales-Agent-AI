"use client"

import { useState, useEffect, useCallback } from "react"
import { getSocket } from "@/lib/socket"

export interface SentimentData {
  call_sid: string
  sentiment: "positive" | "neutral" | "negative" | "frustrated"
  score: number // 0.0 to 1.0
  label: string
  emoji: string
  customer_text: string
  stage: string
  history_count: number
}

export interface FinalSentiment {
  sentiment: string
  score: number
  label: string
  emoji: string
  history_count: number
}

export interface SentimentHistory {
  timestamp: Date
  score: number
  sentiment: string
}

export function useSentiment(backendUrl: string) {
  const [currentSentiment, setCurrentSentiment] = useState<Map<string, SentimentData>>(new Map())
  const [sentimentHistory, setSentimentHistory] = useState<Map<string, SentimentHistory[]>>(new Map())
  const [finalSentiments, setFinalSentiments] = useState<Map<string, FinalSentiment>>(new Map())

  useEffect(() => {
    if (!backendUrl) return

    const socket = getSocket(backendUrl)

    const handleSentimentUpdate = (data: SentimentData) => {
      // Update current sentiment for the call
      setCurrentSentiment((prev) => {
        const updated = new Map(prev)
        updated.set(data.call_sid, data)
        return updated
      })

      // Add to history
      setSentimentHistory((prev) => {
        const updated = new Map(prev)
        const history = updated.get(data.call_sid) || []
        updated.set(data.call_sid, [
          ...history,
          {
            timestamp: new Date(),
            score: data.score,
            sentiment: data.sentiment,
          },
        ])
        return updated
      })
    }

    const handleCallEnded = (data: { call_sid: string; final_sentiment?: FinalSentiment }) => {
      // Store final sentiment
      if (data.final_sentiment) {
        setFinalSentiments((prev) => {
          const updated = new Map(prev)
          updated.set(data.call_sid, data.final_sentiment!)
          return updated
        })
      }

      // Clear current sentiment for ended call
      setCurrentSentiment((prev) => {
        const updated = new Map(prev)
        updated.delete(data.call_sid)
        return updated
      })
    }

    socket.on("sentiment_update", handleSentimentUpdate)
    socket.on("call_ended", handleCallEnded)

    return () => {
      socket.off("sentiment_update", handleSentimentUpdate)
      socket.off("call_ended", handleCallEnded)
    }
  }, [backendUrl])

  const getSentiment = useCallback(
    (callSid: string) => {
      return currentSentiment.get(callSid) || null
    },
    [currentSentiment],
  )

  const getHistory = useCallback(
    (callSid: string) => {
      return sentimentHistory.get(callSid) || []
    },
    [sentimentHistory],
  )

  const getFinalSentiment = useCallback(
    (callSid: string) => {
      return finalSentiments.get(callSid) || null
    },
    [finalSentiments],
  )

  return {
    currentSentiment,
    sentimentHistory,
    finalSentiments,
    getSentiment,
    getHistory,
    getFinalSentiment,
  }
}
