"use client"

import { useState, useEffect } from "react"
import { Card } from "@/components/ui/card"
import { TrendingUp, TrendingDown, Minus, MessageSquare, Activity } from "lucide-react"
import type { SentimentData, SentimentHistory } from "@/hooks/use-sentiment"

interface SentimentWidgetProps {
  sentiment: SentimentData | null
  history?: SentimentHistory[]
  compact?: boolean
}

export function SentimentWidget({ sentiment, history = [], compact = false }: SentimentWidgetProps) {
  const [isPulsing, setIsPulsing] = useState(false)
  const [prevScore, setPrevScore] = useState<number | null>(null)

  // Pulse animation when sentiment changes
  useEffect(() => {
    if (sentiment && prevScore !== null && sentiment.score !== prevScore) {
      setIsPulsing(true)
      const timer = setTimeout(() => setIsPulsing(false), 1000)
      return () => clearTimeout(timer)
    }
    if (sentiment) {
      setPrevScore(sentiment.score)
    }
  }, [sentiment]) // Updated to use the entire sentiment object

  if (!sentiment) {
    return (
      <Card className="p-4 bg-slate-50 border-slate-200 rounded-xl">
        <div className="flex items-center justify-center gap-2 text-slate-400">
          <Activity className="w-4 h-4" />
          <span className="text-sm">Waiting for sentiment data...</span>
        </div>
      </Card>
    )
  }

  const sentimentConfig = {
    positive: {
      bg: "bg-gradient-to-br from-emerald-50 to-green-50",
      border: "border-emerald-200",
      barColor: "from-emerald-500 to-green-500",
      textColor: "text-emerald-700",
      icon: TrendingUp,
      glow: "shadow-emerald-200/50",
    },
    neutral: {
      bg: "bg-gradient-to-br from-slate-50 to-gray-50",
      border: "border-slate-200",
      barColor: "from-slate-400 to-gray-400",
      textColor: "text-slate-700",
      icon: Minus,
      glow: "shadow-slate-200/50",
    },
    negative: {
      bg: "bg-gradient-to-br from-amber-50 to-yellow-50",
      border: "border-amber-200",
      barColor: "from-amber-500 to-yellow-500",
      textColor: "text-amber-700",
      icon: TrendingDown,
      glow: "shadow-amber-200/50",
    },
    frustrated: {
      bg: "bg-gradient-to-br from-red-50 to-rose-50",
      border: "border-red-200",
      barColor: "from-red-500 to-rose-500",
      textColor: "text-red-700",
      icon: TrendingDown,
      glow: "shadow-red-200/50",
    },
  }

  const config = sentimentConfig[sentiment.sentiment] || sentimentConfig.neutral
  const Icon = config.icon
  const scorePercent = Math.round(sentiment.score * 100)

  if (compact) {
    return (
      <div
        className={`flex items-center gap-2 px-3 py-2 rounded-lg border ${config.bg} ${config.border} ${isPulsing ? "animate-pulse" : ""}`}
      >
        <span className="text-2xl">{sentiment.emoji}</span>
        <div className="flex-1 min-w-0">
          <div className="text-xs font-medium text-slate-600 truncate">{sentiment.label}</div>
          <div className="h-1.5 w-full bg-slate-200 rounded-full overflow-hidden mt-1">
            <div
              className={`h-full bg-gradient-to-r ${config.barColor} transition-all duration-500`}
              style={{ width: `${scorePercent}%` }}
            />
          </div>
        </div>
        <span className={`text-sm font-bold ${config.textColor}`}>{scorePercent}%</span>
      </div>
    )
  }

  return (
    <Card
      className={`p-5 ${config.bg} border ${config.border} rounded-xl shadow-lg ${config.glow} ${isPulsing ? "animate-pulse" : ""} transition-all duration-300`}
    >
      {/* Header */}
      <div className="flex items-center justify-between mb-4">
        <div className="flex items-center gap-2">
          <Activity className={`w-4 h-4 ${config.textColor}`} />
          <span className="text-sm font-semibold text-slate-700">Live Sentiment</span>
        </div>
        <div className="flex items-center gap-1">
          <Icon className={`w-4 h-4 ${config.textColor}`} />
          <span className={`text-sm font-bold ${config.textColor}`}>{scorePercent}%</span>
        </div>
      </div>

      {/* Main Emoji Display */}
      <div className="flex flex-col items-center mb-4">
        <div className={`text-6xl mb-2 transition-transform duration-300 ${isPulsing ? "scale-110" : "scale-100"}`}>
          {sentiment.emoji}
        </div>
        <div className={`text-lg font-semibold ${config.textColor} text-center`}>{sentiment.label}</div>
      </div>

      {/* Score Gauge */}
      <div className="mb-4">
        <div className="flex justify-between text-xs text-slate-500 mb-1">
          <span>Negative</span>
          <span>Positive</span>
        </div>
        <div className="h-3 w-full bg-gradient-to-r from-red-200 via-yellow-200 via-50% to-emerald-200 rounded-full overflow-hidden relative">
          <div
            className="absolute top-0 h-full w-1 bg-slate-800 rounded-full shadow-md transition-all duration-500"
            style={{ left: `calc(${scorePercent}% - 2px)` }}
          />
        </div>
      </div>

      {/* Customer Message Preview */}
      {sentiment.customer_text && (
        <div className="bg-white/60 rounded-lg p-3 border border-slate-200/50">
          <div className="flex items-center gap-1.5 text-xs text-slate-500 mb-1">
            <MessageSquare className="w-3 h-3" />
            <span>Last customer message</span>
          </div>
          <p className="text-sm text-slate-700 italic line-clamp-2">"{sentiment.customer_text}"</p>
        </div>
      )}

      {/* History Mini Chart */}
      {history.length > 1 && (
        <div className="mt-4 pt-4 border-t border-slate-200/50">
          <div className="text-xs text-slate-500 mb-2">Sentiment Trend ({history.length} updates)</div>
          <div className="flex items-end gap-0.5 h-8">
            {history.slice(-20).map((h, i) => (
              <div
                key={i}
                className={`flex-1 rounded-t transition-all ${
                  h.sentiment === "positive"
                    ? "bg-emerald-400"
                    : h.sentiment === "neutral"
                      ? "bg-slate-400"
                      : h.sentiment === "negative"
                        ? "bg-amber-400"
                        : "bg-red-400"
                }`}
                style={{ height: `${Math.max(10, h.score * 100)}%` }}
              />
            ))}
          </div>
        </div>
      )}
    </Card>
  )
}

// Compact badge for call history
export function SentimentBadge({
  sentiment,
  score,
  emoji,
}: {
  sentiment: string
  score: number
  emoji: string
}) {
  const config = {
    positive: "bg-emerald-50 text-emerald-700 border-emerald-200",
    neutral: "bg-slate-50 text-slate-700 border-slate-200",
    negative: "bg-amber-50 text-amber-700 border-amber-200",
    frustrated: "bg-red-50 text-red-700 border-red-200",
  }

  return (
    <span
      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium border ${config[sentiment as keyof typeof config] || config.neutral}`}
    >
      <span>{emoji}</span>
      <span>{Math.round(score * 100)}%</span>
    </span>
  )
}
