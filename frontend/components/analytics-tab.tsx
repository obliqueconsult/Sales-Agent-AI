"use client"

import { useState } from "react"
import { Card } from "@/components/ui/card"
import { useAnalytics } from "@/hooks/use-analytics"
import {
  Phone,
  PhoneCall,
  Clock,
  TrendingUp,
  DollarSign,
  Zap,
  BarChart3,
  RefreshCw,
  HelpCircle,
  Activity,
  Mic,
  Cpu,
  Volume2,
} from "lucide-react"
import {
  LineChart,
  Line,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
  Legend,
} from "recharts"

interface AnalyticsTabProps {
  backendUrl: string
}

export function AnalyticsTab({ backendUrl }: AnalyticsTabProps) {
  const { summary, chartData, funnel, costs, questions, stages, performance, isLoading, error, refresh } =
    useAnalytics(backendUrl)

  const [isRefreshing, setIsRefreshing] = useState(false)

  console.log("[v0] Funnel data:", funnel)

  const handleRefresh = async () => {
    setIsRefreshing(true)
    await refresh()
    setTimeout(() => setIsRefreshing(false), 500)
  }

  const funnelStages = funnel
    ? [
        { name: "Total Calls", value: funnel.funnel?.total_calls || 0, rate: 100 },
        {
          name: "Identity",
          value: funnel.funnel?.reached_identity || 0,
          rate: Number(funnel.percentages?.identity_rate) || 0,
        },
        {
          name: "Permission",
          value: funnel.funnel?.reached_permission || 0,
          rate: Number(funnel.percentages?.permission_rate) || 0,
        },
        {
          name: "Qualification",
          value: funnel.funnel?.reached_qualification || 0,
          rate: Number(funnel.percentages?.qualification_rate) || 0,
        },
        {
          name: "Conversion",
          value: funnel.funnel?.reached_conversion || 0,
          rate: Number(funnel.percentages?.conversion_rate) || 0,
        },
        {
          name: "Closing",
          value: funnel.funnel?.reached_closing || 0,
          rate: Number(funnel.percentages?.closing_rate) || 0,
        },
      ]
    : []

  const formatDuration = (seconds: number) => {
    const mins = Math.floor(seconds / 60)
    const secs = Math.floor(seconds % 60)
    return mins > 0 ? `${mins}m ${secs}s` : `${secs}s`
  }

  const COST_COLORS = ["#6366f1", "#10b981", "#f59e0b"]

  const costPieData = costs
    ? [
        { name: "Whisper (STT)", value: costs.breakdown.whisper, color: "#6366f1" },
        { name: "GPT (LLM)", value: costs.breakdown.gpt, color: "#10b981" },
        { name: "TTS (Voice)", value: costs.breakdown.tts, color: "#f59e0b" },
      ]
    : []

  if (isLoading) {
    return (
      <div className="flex items-center justify-center min-h-[400px]">
        <div className="text-center space-y-4">
          <div className="inline-block w-12 h-12 border-4 border-indigo-500 border-t-transparent rounded-full animate-spin" />
          <p className="text-slate-600">Loading analytics...</p>
        </div>
      </div>
    )
  }

  if (error) {
    return (
      <div className="flex items-center justify-center min-h-[400px]">
        <Card className="p-8 bg-white border-red-200 shadow-lg max-w-md">
          <div className="text-center space-y-4">
            <div className="inline-flex items-center justify-center w-16 h-16 rounded-full bg-red-50 mb-4">
              <svg className="w-8 h-8 text-red-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"
                />
              </svg>
            </div>
            <h3 className="text-xl font-semibold text-slate-900">Failed to Load Analytics</h3>
            <p className="text-slate-600 text-sm">{error}</p>
            <button
              onClick={handleRefresh}
              className="mt-4 px-4 py-2 bg-gradient-to-r from-indigo-600 to-blue-600 text-white rounded-lg hover:from-indigo-700 hover:to-blue-700 transition-colors shadow-md"
            >
              Retry
            </button>
          </div>
        </Card>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      {/* Header with Refresh */}
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-2xl font-bold text-slate-900">Analytics Dashboard</h2>
          <p className="text-sm text-slate-500">Real-time voice bot performance metrics</p>
        </div>
        <button
          onClick={handleRefresh}
          disabled={isRefreshing}
          className="flex items-center gap-2 px-4 py-2 bg-white border border-slate-200 rounded-lg hover:bg-slate-50 transition-colors text-slate-700 shadow-sm"
        >
          <RefreshCw className={`w-4 h-4 ${isRefreshing ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {/* KPI Cards */}
      {summary && (
        <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-4">
          <Card className="p-4 bg-white border-slate-200 shadow-sm hover:shadow-md transition-all">
            <div className="flex items-start justify-between">
              <div className="space-y-1">
                <p className="text-xs font-medium text-slate-500 uppercase tracking-wide">Total Calls</p>
                <p className="text-2xl font-bold text-slate-900">{summary.total_calls.toLocaleString()}</p>
                <p className="text-xs text-slate-500">Today: {summary.today_calls}</p>
              </div>
              <div className="p-2 rounded-lg bg-gradient-to-br from-indigo-500 to-indigo-600 shadow-sm">
                <Phone className="w-4 h-4 text-white" />
              </div>
            </div>
          </Card>

          <Card
            className={`p-4 border-slate-200 shadow-sm hover:shadow-md transition-all ${summary.active_calls > 0 ? "bg-emerald-50 border-emerald-200" : "bg-white"}`}
          >
            <div className="flex items-start justify-between">
              <div className="space-y-1">
                <p className="text-xs font-medium text-slate-500 uppercase tracking-wide">Active Calls</p>
                <div className="flex items-center gap-2">
                  <p
                    className={`text-2xl font-bold ${summary.active_calls > 0 ? "text-emerald-600" : "text-slate-900"}`}
                  >
                    {summary.active_calls}
                  </p>
                  {summary.active_calls > 0 && (
                    <span className="relative flex h-3 w-3">
                      <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
                      <span className="relative inline-flex rounded-full h-3 w-3 bg-emerald-500"></span>
                    </span>
                  )}
                </div>
                <p className="text-xs text-slate-500">Live now</p>
              </div>
              <div
                className={`p-2 rounded-lg shadow-sm ${summary.active_calls > 0 ? "bg-gradient-to-br from-emerald-500 to-emerald-600" : "bg-gradient-to-br from-slate-400 to-slate-500"}`}
              >
                <PhoneCall className="w-4 h-4 text-white" />
              </div>
            </div>
          </Card>

          <Card className="p-4 bg-white border-slate-200 shadow-sm hover:shadow-md transition-all">
            <div className="flex items-start justify-between">
              <div className="space-y-1">
                <p className="text-xs font-medium text-slate-500 uppercase tracking-wide">Avg Duration</p>
                <p className="text-2xl font-bold text-slate-900">{formatDuration(summary.avg_duration_seconds)}</p>
                <p className="text-xs text-slate-500">Total: {summary.total_duration_minutes}m</p>
              </div>
              <div className="p-2 rounded-lg bg-gradient-to-br from-amber-500 to-amber-600 shadow-sm">
                <Clock className="w-4 h-4 text-white" />
              </div>
            </div>
          </Card>

          <Card className="p-4 bg-white border-slate-200 shadow-sm hover:shadow-md transition-all">
            <div className="flex items-start justify-between">
              <div className="space-y-1">
                <p className="text-xs font-medium text-slate-500 uppercase tracking-wide">Success Rate</p>
                <p className="text-2xl font-bold text-emerald-600">{summary.success_rate.toFixed(1)}%</p>
                <div className="w-full h-1.5 bg-slate-200 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-gradient-to-r from-emerald-500 to-emerald-400 rounded-full transition-all"
                    style={{ width: `${summary.success_rate}%` }}
                  />
                </div>
              </div>
              <div className="p-2 rounded-lg bg-gradient-to-br from-emerald-500 to-emerald-600 shadow-sm">
                <TrendingUp className="w-4 h-4 text-white" />
              </div>
            </div>
          </Card>

          <Card className="p-4 bg-white border-slate-200 shadow-sm hover:shadow-md transition-all">
            <div className="flex items-start justify-between">
              <div className="space-y-1">
                <p className="text-xs font-medium text-slate-500 uppercase tracking-wide">Total Cost</p>
                <p className="text-2xl font-bold text-slate-900">${summary.total_cost.toFixed(2)}</p>
                <p className="text-xs text-slate-500">Today: ${summary.today_cost.toFixed(2)}</p>
              </div>
              <div className="p-2 rounded-lg bg-gradient-to-br from-violet-500 to-violet-600 shadow-sm">
                <DollarSign className="w-4 h-4 text-white" />
              </div>
            </div>
          </Card>
        </div>
      )}

      {/* Charts Row */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Calls Over Time Line Chart */}
        {chartData && chartData.calls_by_day && (
          <Card className="p-6 bg-white border-slate-200 shadow-sm">
            <div className="flex items-center gap-2 mb-4">
              <BarChart3 className="w-5 h-5 text-indigo-600" />
              <h3 className="text-lg font-semibold text-slate-900">Calls Over Last 7 Days</h3>
            </div>
            <div className="h-[280px]">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={chartData.calls_by_day}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis
                    dataKey="date"
                    tickFormatter={(date) => new Date(date).toLocaleDateString("en-US", { weekday: "short" })}
                    stroke="#64748b"
                    fontSize={12}
                  />
                  <YAxis stroke="#64748b" fontSize={12} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#fff",
                      border: "1px solid #e2e8f0",
                      borderRadius: "8px",
                      boxShadow: "0 4px 6px -1px rgb(0 0 0 / 0.1)",
                    }}
                    labelFormatter={(date) => new Date(date).toLocaleDateString()}
                  />
                  <Line
                    type="monotone"
                    dataKey="count"
                    stroke="#6366f1"
                    strokeWidth={3}
                    dot={{ fill: "#6366f1", strokeWidth: 2, r: 4 }}
                    activeDot={{ r: 6, fill: "#4f46e5" }}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </Card>
        )}

        {/* Success vs Failed Stacked Bar Chart */}
        {chartData && chartData.success_by_day && (
          <Card className="p-6 bg-white border-slate-200 shadow-sm">
            <div className="flex items-center gap-2 mb-4">
              <TrendingUp className="w-5 h-5 text-emerald-600" />
              <h3 className="text-lg font-semibold text-slate-900">Success vs Failed</h3>
            </div>
            <div className="h-[280px]">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData.success_by_day}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis
                    dataKey="date"
                    tickFormatter={(date) => new Date(date).toLocaleDateString("en-US", { weekday: "short" })}
                    stroke="#64748b"
                    fontSize={12}
                  />
                  <YAxis stroke="#64748b" fontSize={12} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#fff",
                      border: "1px solid #e2e8f0",
                      borderRadius: "8px",
                      boxShadow: "0 4px 6px -1px rgb(0 0 0 / 0.1)",
                    }}
                    labelFormatter={(date) => new Date(date).toLocaleDateString()}
                  />
                  <Legend />
                  <Bar dataKey="success" stackId="a" fill="#10b981" radius={[0, 0, 0, 0]} name="Success" />
                  <Bar dataKey="failed" stackId="a" fill="#ef4444" radius={[4, 4, 0, 0]} name="Failed" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Card>
        )}
      </div>

      {/* Funnel & Cost Breakdown Row */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Conversion Funnel */}
        {funnel && (
          <Card className="p-6 bg-white border-slate-200 shadow-sm lg:col-span-2">
            <div className="flex items-center gap-2 mb-4">
              <Activity className="w-5 h-5 text-indigo-600" />
              <h3 className="text-lg font-semibold text-slate-900">Conversion Funnel</h3>
            </div>
            <div className="space-y-3">
              {funnelStages.map((stage, index) => {
                const widthPercent = Math.max(stage.rate, 5)
                const gradientIntensity = 100 - index * 15
                return (
                  <div key={stage.name} className="space-y-1">
                    <div className="flex items-center justify-between text-sm">
                      <span className="text-slate-700 font-medium">{stage.name}</span>
                      <span className="text-slate-500">
                        <span className="font-bold text-slate-900">{stage.value}</span> ({(stage.rate || 0).toFixed(1)}
                        %)
                      </span>
                    </div>
                    <div className="h-8 bg-slate-100 rounded-lg overflow-hidden">
                      <div
                        className="h-full flex items-center justify-end pr-3 transition-all duration-500"
                        style={{
                          width: `${widthPercent}%`,
                          background: `linear-gradient(90deg, hsl(240, 80%, ${gradientIntensity}%) 0%, hsl(200, 80%, ${gradientIntensity - 10}%) 100%)`,
                        }}
                      >
                        {widthPercent > 15 && <span className="text-xs font-medium text-white">{stage.value}</span>}
                      </div>
                    </div>
                  </div>
                )
              })}
            </div>
          </Card>
        )}

        {/* Cost Breakdown Donut */}
        {costs && (
          <Card className="p-6 bg-white border-slate-200 shadow-sm">
            <div className="flex items-center gap-2 mb-4">
              <DollarSign className="w-5 h-5 text-violet-600" />
              <h3 className="text-lg font-semibold text-slate-900">Cost Breakdown</h3>
            </div>
            <div className="h-[200px] relative">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={costPieData}
                    cx="50%"
                    cy="50%"
                    innerRadius={50}
                    outerRadius={80}
                    paddingAngle={3}
                    dataKey="value"
                  >
                    {costPieData.map((entry, index) => (
                      <Cell key={`cell-${index}`} fill={entry.color} />
                    ))}
                  </Pie>
                  <Tooltip
                    formatter={(value: number) => `$${value.toFixed(4)}`}
                    contentStyle={{
                      backgroundColor: "#fff",
                      border: "1px solid #e2e8f0",
                      borderRadius: "8px",
                    }}
                  />
                </PieChart>
              </ResponsiveContainer>
              <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
                <div className="text-center">
                  <p className="text-2xl font-bold text-slate-900">${costs.total.toFixed(2)}</p>
                  <p className="text-xs text-slate-500">Total</p>
                </div>
              </div>
            </div>
            <div className="mt-4 space-y-2">
              <div className="flex items-center justify-between text-sm">
                <div className="flex items-center gap-2">
                  <Mic className="w-4 h-4 text-indigo-500" />
                  <span className="text-slate-600">Whisper (STT)</span>
                </div>
                <span className="font-medium text-slate-900">${costs.breakdown.whisper.toFixed(4)}</span>
              </div>
              <div className="flex items-center justify-between text-sm">
                <div className="flex items-center gap-2">
                  <Cpu className="w-4 h-4 text-emerald-500" />
                  <span className="text-slate-600">GPT (LLM)</span>
                </div>
                <span className="font-medium text-slate-900">${costs.breakdown.gpt.toFixed(4)}</span>
              </div>
              <div className="flex items-center justify-between text-sm">
                <div className="flex items-center gap-2">
                  <Volume2 className="w-4 h-4 text-amber-500" />
                  <span className="text-slate-600">TTS (Voice)</span>
                </div>
                <span className="font-medium text-slate-900">${costs.breakdown.tts.toFixed(4)}</span>
              </div>
              <div className="pt-2 border-t border-slate-100">
                <div className="flex items-center justify-between text-sm">
                  <span className="text-slate-600">Avg per call</span>
                  <span className="font-bold text-indigo-600">${costs.per_call_avg.toFixed(4)}</span>
                </div>
              </div>
            </div>
          </Card>
        )}
      </div>

      {/* Performance & Stage Distribution Row */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Performance Metrics */}
        {performance && (
          <Card className="p-6 bg-white border-slate-200 shadow-sm">
            <div className="flex items-center gap-2 mb-4">
              <Zap className="w-5 h-5 text-amber-600" />
              <h3 className="text-lg font-semibold text-slate-900">Performance Metrics</h3>
            </div>
            <div className="grid grid-cols-3 gap-4">
              <div className="text-center p-4 bg-slate-50 rounded-xl">
                <p className="text-2xl font-bold text-slate-900">{performance.avg_latency_seconds.toFixed(2)}s</p>
                <p className="text-xs text-slate-500 mt-1">Avg Latency</p>
              </div>
              <div className="text-center p-4 bg-slate-50 rounded-xl">
                <p className="text-2xl font-bold text-slate-900">{performance.avg_turns_per_call.toFixed(1)}</p>
                <p className="text-xs text-slate-500 mt-1">Avg Turns</p>
              </div>
              <div className="text-center p-4 bg-slate-50 rounded-xl">
                <p className="text-2xl font-bold text-slate-900">{performance.avg_questions_per_call.toFixed(1)}</p>
                <p className="text-xs text-slate-500 mt-1">Avg Questions</p>
              </div>
            </div>
            {performance.success_rate_by_script && performance.success_rate_by_script.length > 0 && (
              <div className="mt-4">
                <p className="text-sm font-medium text-slate-700 mb-2">Success Rate by Script</p>
                <div className="space-y-2">
                  {performance.success_rate_by_script.map((script) => (
                    <div
                      key={script.script_id}
                      className="flex items-center justify-between text-sm p-2 bg-slate-50 rounded-lg"
                    >
                      <span className="text-slate-600 font-medium truncate max-w-[150px]">{script.script_id}</span>
                      <div className="flex items-center gap-2">
                        <span className="text-xs text-slate-400">{script.total_calls} calls</span>
                        <span
                          className={`font-bold ${script.success_rate >= 50 ? "text-emerald-600" : "text-amber-600"}`}
                        >
                          {script.success_rate.toFixed(1)}%
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </Card>
        )}

        {/* Stage Distribution */}
        {stages && stages.stages && (
          <Card className="p-6 bg-white border-slate-200 shadow-sm">
            <div className="flex items-center gap-2 mb-4">
              <BarChart3 className="w-5 h-5 text-cyan-600" />
              <h3 className="text-lg font-semibold text-slate-900">Call Distribution by Stage</h3>
            </div>
            <div className="h-[280px]">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={stages.stages} layout="vertical">
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis type="number" stroke="#64748b" fontSize={12} />
                  <YAxis
                    dataKey="stage"
                    type="category"
                    stroke="#64748b"
                    fontSize={12}
                    width={100}
                    tickFormatter={(value) => value.charAt(0).toUpperCase() + value.slice(1)}
                  />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#fff",
                      border: "1px solid #e2e8f0",
                      borderRadius: "8px",
                    }}
                    formatter={(value: number, name: string, props: { payload: { percentage: number } }) => [
                      `${value} (${props.payload.percentage.toFixed(1)}%)`,
                      "Calls",
                    ]}
                  />
                  <Bar dataKey="count" fill="#06b6d4" radius={[0, 4, 4, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Card>
        )}
      </div>

      {/* Common Questions */}
      {questions && questions.questions && (
        <Card className="p-6 bg-white border-slate-200 shadow-sm">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-2">
              <HelpCircle className="w-5 h-5 text-indigo-600" />
              <h3 className="text-lg font-semibold text-slate-900">Top Customer Questions</h3>
            </div>
            <span className="text-sm text-slate-500">{questions.total_questions} total questions</span>
          </div>
          <div className="space-y-2">
            {questions.questions.slice(0, 10).map((q, index) => (
              <div
                key={index}
                className="flex items-center justify-between p-3 bg-slate-50 rounded-lg hover:bg-slate-100 transition-colors"
              >
                <div className="flex items-center gap-3 flex-1 min-w-0">
                  <span className="flex-shrink-0 w-6 h-6 rounded-full bg-indigo-100 text-indigo-600 text-xs font-bold flex items-center justify-center">
                    {index + 1}
                  </span>
                  <span className="text-sm text-slate-700 truncate">{q.question}</span>
                </div>
                <div className="flex items-center gap-3 flex-shrink-0 ml-4">
                  <span className="text-sm font-medium text-slate-900">{q.count}</span>
                  <span className="text-xs text-slate-500 w-12 text-right">{q.percentage.toFixed(1)}%</span>
                </div>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  )
}
