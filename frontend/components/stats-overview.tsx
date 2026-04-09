"use client"

import { useState, useEffect } from "react"
import { Card } from "@/components/ui/card"
import { Phone, TrendingUp, Clock, Timer } from "lucide-react"
import { apiFetch } from "@/lib/api"

interface StatsOverviewProps {
  backendUrl: string
}

interface Stats {
  total_calls: number
  total_duration_minutes: number
  avg_duration_seconds: number
  success_rate: number
}

export function StatsOverview({ backendUrl }: StatsOverviewProps) {
  const [stats, setStats] = useState<Stats>({
    total_calls: 0,
    total_duration_minutes: 0,
    avg_duration_seconds: 0,
    success_rate: 0,
  })

  useEffect(() => {
    const fetchStats = async () => {
      if (!backendUrl) return

      try {
        const response = await apiFetch(`${backendUrl}/api/analytics/summary`)
        if (response.ok) {
          const data = await response.json()
          setStats({
            total_calls: data.total_calls ?? 0,
            total_duration_minutes:
              data.total_duration_minutes ?? (data.total_duration ? data.total_duration / 60 : 0),
            avg_duration_seconds: data.avg_duration_seconds ?? data.avg_duration ?? 0,
            success_rate: data.success_rate ?? 0,
          })
        }
      } catch (error) {
        // Network failures are expected when backend is temporarily unavailable
      }
    }

    fetchStats()
    const interval = setInterval(fetchStats, 30000)

    return () => clearInterval(interval)
  }, [backendUrl])

  const formatDuration = (seconds: number) => {
    const safeSeconds = seconds || 0
    const mins = Math.floor(safeSeconds / 60)
    return `${mins}m ${Math.floor(safeSeconds % 60)}s`
  }

  const statCards = [
    {
      label: "Total Calls",
      value: (stats.total_calls || 0).toLocaleString(),
      icon: Phone,
      color: "from-indigo-500 to-indigo-600",
    },
    {
      label: "Success Rate",
      value: `${(stats.success_rate || 0).toFixed(1)}%`,
      icon: TrendingUp,
      color: "from-emerald-500 to-emerald-600",
    },
    {
      label: "Avg Duration",
      value: formatDuration(stats.avg_duration_seconds || 0),
      icon: Clock,
      color: "from-amber-500 to-amber-600",
    },
    {
      label: "Total Duration",
      value: formatDuration((stats.total_duration_minutes || 0) * 60),
      icon: Timer,
      color: "from-cyan-500 to-cyan-600",
    },
  ]

  return (
    <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
      {statCards.map((stat) => (
        <Card
          key={stat.label}
          className="p-4 bg-white border-slate-200/80 shadow-sm hover:shadow-md transition-all rounded-xl"
        >
          <div className="flex items-start justify-between">
            <div className="space-y-1">
              <p className="text-xs font-medium text-slate-500 uppercase tracking-wide">{stat.label}</p>
              <p className="text-2xl font-bold text-slate-900">{stat.value}</p>
            </div>
            <div className={`p-2 rounded-lg bg-gradient-to-br ${stat.color} shadow-sm`}>
              <stat.icon className="w-4 h-4 text-white" />
            </div>
          </div>
        </Card>
      ))}
    </div>
  )
}
