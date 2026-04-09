"use client"

import { useState, useEffect, useCallback, useRef } from "react"
import { apiFetch } from "@/lib/api"
import { getSocket } from "@/lib/socket"

export interface AnalyticsSummary {
  total_calls: number
  total_duration_minutes: number
  avg_duration_seconds: number
  success_rate: number
  total_cost: number
  today_calls: number
  today_cost: number
  active_calls: number
}

export interface ChartData {
  calls_by_day: Array<{ date: string; count: number }>
  success_by_day: Array<{ date: string; success: number; failed: number }>
}

export interface FunnelData {
  funnel: {
    total_calls: number
    reached_identity: number
    reached_permission: number
    reached_qualification: number
    reached_conversion: number
    reached_closing: number
  }
  percentages: {
    identity_rate: number
    permission_rate: number
    qualification_rate: number
    conversion_rate: number
    closing_rate: number
  }
}

export interface CostBreakdown {
  total: number
  breakdown: {
    whisper: number
    gpt: number
    tts: number
  }
  per_call_avg: number
}

export interface QuestionData {
  total_questions: number
  questions: Array<{
    question: string
    count: number
    percentage: number
  }>
}

export interface StageData {
  stages: Array<{
    stage: string
    count: number
    percentage: number
  }>
}

export interface PerformanceData {
  avg_latency_seconds: number
  avg_turns_per_call: number
  avg_questions_per_call: number
  success_rate_by_script: Array<{
    script_id: string
    success_rate: number
    total_calls: number
  }>
}

export function useAnalytics(backendUrl: string) {
  const [summary, setSummary] = useState<AnalyticsSummary | null>(null)
  const [chartData, setChartData] = useState<ChartData | null>(null)
  const [funnel, setFunnel] = useState<FunnelData | null>(null)
  const [costs, setCosts] = useState<CostBreakdown | null>(null)
  const [questions, setQuestions] = useState<QuestionData | null>(null)
  const [stages, setStages] = useState<StageData | null>(null)
  const [performance, setPerformance] = useState<PerformanceData | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const isMounted = useRef(true)

  const safeFetch = async (url: string) => {
    try {
      const res = await apiFetch(url)
      if (res.ok) {
        return await res.json()
      }
      console.log(`[v0] Endpoint ${url} returned status ${res.status}`)
      return null
    } catch (err) {
      console.log(`[v0] Endpoint ${url} failed:`, err)
      return null
    }
  }

  const fetchAll = useCallback(async () => {
    if (!backendUrl) {
      setError("Backend URL not configured")
      setIsLoading(false)
      return
    }

    try {
      setError(null)

      console.log("[v0] Fetching analytics from:", backendUrl)

      const [summaryData, chartRes, funnelData, costsData, questionsData, stagesData, performanceData] =
        await Promise.all([
          safeFetch(`${backendUrl}/api/analytics/summary`),
          safeFetch(`${backendUrl}/api/analytics/chart-data`),
          safeFetch(`${backendUrl}/api/analytics/funnel`),
          safeFetch(`${backendUrl}/api/analytics/costs`),
          safeFetch(`${backendUrl}/api/analytics/questions`),
          safeFetch(`${backendUrl}/api/analytics/stages`),
          safeFetch(`${backendUrl}/api/analytics/performance`),
        ])

      if (!isMounted.current) return

      console.log("[v0] Analytics data loaded:", {
        summary: !!summaryData,
        chart: !!chartRes,
        funnel: !!funnelData,
        costs: !!costsData,
        questions: !!questionsData,
        stages: !!stagesData,
        performance: !!performanceData,
      })

      setSummary(summaryData)
      setChartData(chartRes)
      setFunnel(funnelData)
      setCosts(costsData)
      setQuestions(questionsData)
      setStages(stagesData)
      setPerformance(performanceData)
      setIsLoading(false)

      if (!summaryData && !chartRes && !funnelData && !costsData && !questionsData && !stagesData && !performanceData) {
        setError(
          "Unable to load analytics data. Please check if the analytics API endpoints are available on your backend.",
        )
      }
    } catch (err) {
      if (!isMounted.current) return
      console.error("[v0] Error loading analytics:", err)
      setError(err instanceof Error ? err.message : "Failed to load analytics")
      setIsLoading(false)
    }
  }, [backendUrl])

  useEffect(() => {
    isMounted.current = true

    if (backendUrl) {
      fetchAll()
      const interval = setInterval(fetchAll, 30000)

      // Socket.IO integration for real-time updates
      const socket = getSocket(backendUrl)

      const handleCallStarted = () => {
        fetchAll()
      }

      const handleCallEnded = () => {
        fetchAll()
      }

      socket.on("call_started", handleCallStarted)
      socket.on("call_ended", handleCallEnded)

      return () => {
        isMounted.current = false
        clearInterval(interval)
        socket.off("call_started", handleCallStarted)
        socket.off("call_ended", handleCallEnded)
      }
    }

    return () => {
      isMounted.current = false
    }
  }, [backendUrl, fetchAll])

  return {
    summary,
    chartData,
    funnel,
    costs,
    questions,
    stages,
    performance,
    isLoading,
    error,
    refresh: fetchAll,
  }
}
