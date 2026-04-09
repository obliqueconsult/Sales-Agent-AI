"use client"

import { useState, useEffect } from "react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Badge } from "@/components/ui/badge"
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog"
import { Switch } from "@/components/ui/switch"
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs"
import {
  Webhook,
  Plus,
  MoreVertical,
  CheckCircle2,
  XCircle,
  AlertCircle,
  Clock,
  RefreshCw,
  Trash2,
  Edit2,
  Copy,
  Play,
  Eye,
  EyeOff,
  Send,
  Activity,
  TrendingUp,
  Zap,
} from "lucide-react"
import { useToast } from "@/hooks/use-toast"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"

interface WebhookConfig {
  id: string
  name: string
  url: string
  events: string[]
  is_active: boolean
  secret?: string
  headers?: Record<string, string>
  created_at: string
  last_triggered?: string
  success_count: number
  failure_count: number
}

interface WebhookLog {
  id: string
  webhook_id: string
  event: string
  status: "success" | "failed" | "pending"
  status_code?: number
  response_time?: number
  payload: any
  response?: string
  error?: string
  timestamp: string
}

interface WebhookStats {
  total_webhooks: number
  active_webhooks: number
  total_deliveries: number
  success_rate: number
  avg_response_time: number
}

const AVAILABLE_EVENTS = [
  { id: "call.started", label: "Call Started", description: "When a new call begins" },
  { id: "call.ended", label: "Call Ended", description: "When a call completes" },
  { id: "call.failed", label: "Call Failed", description: "When a call fails to connect" },
  { id: "transcript.ready", label: "Transcript Ready", description: "When call transcript is processed" },
  { id: "sentiment.detected", label: "Sentiment Detected", description: "When sentiment analysis completes" },
  { id: "action.created", label: "Action Created", description: "When an action item is generated" },
  { id: "batch.started", label: "Batch Started", description: "When a batch call begins" },
  { id: "batch.completed", label: "Batch Completed", description: "When a batch call finishes" },
]

interface WebhooksTabProps {
  backendUrl: string
}

export function WebhooksTab({ backendUrl }: WebhooksTabProps) {
  const { toast } = useToast()
  const [webhooks, setWebhooks] = useState<WebhookConfig[]>([])
  const [logs, setLogs] = useState<WebhookLog[]>([])
  const [stats, setStats] = useState<WebhookStats | null>(null)
  const [loading, setLoading] = useState(true)
  const [showCreateDialog, setShowCreateDialog] = useState(false)
  const [editingWebhook, setEditingWebhook] = useState<WebhookConfig | null>(null)
  const [selectedWebhook, setSelectedWebhook] = useState<WebhookConfig | null>(null)
  const [showSecret, setShowSecret] = useState<Record<string, boolean>>({})
  const [testingWebhook, setTestingWebhook] = useState<string | null>(null)

  const [formData, setFormData] = useState({
    name: "",
    url: "",
    events: [] as string[],
    headers: {} as Record<string, string>,
    newHeaderKey: "",
    newHeaderValue: "",
  })

  useEffect(() => {
    loadWebhooks()
    loadStats()
  }, [backendUrl])

  useEffect(() => {
    if (selectedWebhook) {
      loadLogs(selectedWebhook.id)
    }
  }, [selectedWebhook])

  const loadWebhooks = async () => {
    if (!backendUrl) return
    setLoading(true)
    try {
      const response = await fetch(`${backendUrl}/api/webhooks`)
      const contentType = response.headers.get("content-type")
      if (response.ok && contentType?.includes("application/json")) {
        const data = await response.json()
        setWebhooks(data.webhooks || [])
      }
    } catch (error: any) {
      if (!error.message?.includes("Failed to fetch")) {
        console.error("Failed to load webhooks:", error)
      }
    } finally {
      setLoading(false)
    }
  }

  const loadStats = async () => {
    if (!backendUrl) return
    try {
      const response = await fetch(`${backendUrl}/api/webhooks/stats`)
      const contentType = response.headers.get("content-type")
      if (response.ok && contentType?.includes("application/json")) {
        const data = await response.json()
        setStats(data)
      }
    } catch (error: any) {
      if (!error.message?.includes("Failed to fetch")) {
        console.error("Failed to load stats:", error)
      }
    }
  }

  const loadLogs = async (webhookId: string) => {
    if (!backendUrl) return
    try {
      const response = await fetch(`${backendUrl}/api/webhooks/${webhookId}/logs`)
      if (response.ok) {
        const data = await response.json()
        setLogs(data.logs || [])
      }
    } catch (error) {
      console.error("Failed to load logs:", error)
    }
  }

  const handleCreateWebhook = async () => {
    if (!backendUrl || !formData.name || !formData.url || formData.events.length === 0) {
      toast({ title: "Missing fields", description: "Please fill in all required fields", variant: "destructive" })
      return
    }

    try {
      const response = await fetch(`${backendUrl}/api/webhooks`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: formData.name,
          url: formData.url,
          events: formData.events,
          headers: Object.keys(formData.headers).length > 0 ? formData.headers : undefined,
        }),
      })

      if (response.ok) {
        toast({ title: "Webhook created", description: "Your webhook has been created successfully" })
        setShowCreateDialog(false)
        resetForm()
        loadWebhooks()
        loadStats()
      } else {
        throw new Error("Failed to create webhook")
      }
    } catch (error) {
      toast({ title: "Error", description: "Failed to create webhook", variant: "destructive" })
    }
  }

  const handleUpdateWebhook = async () => {
    if (!backendUrl || !editingWebhook) return

    try {
      const response = await fetch(`${backendUrl}/api/webhooks/${editingWebhook.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: formData.name,
          url: formData.url,
          events: formData.events,
          headers: Object.keys(formData.headers).length > 0 ? formData.headers : undefined,
        }),
      })

      if (response.ok) {
        toast({ title: "Webhook updated" })
        setEditingWebhook(null)
        resetForm()
        loadWebhooks()
      } else {
        throw new Error("Failed to update webhook")
      }
    } catch (error) {
      toast({ title: "Error", description: "Failed to update webhook", variant: "destructive" })
    }
  }

  const handleDeleteWebhook = async (id: string) => {
    if (!backendUrl) return
    try {
      const response = await fetch(`${backendUrl}/api/webhooks/${id}`, { method: "DELETE" })
      if (response.ok) {
        toast({ title: "Webhook deleted" })
        if (selectedWebhook?.id === id) setSelectedWebhook(null)
        loadWebhooks()
        loadStats()
      }
    } catch (error) {
      toast({ title: "Error", description: "Failed to delete webhook", variant: "destructive" })
    }
  }

  const handleToggleWebhook = async (id: string, isActive: boolean) => {
    if (!backendUrl) return
    try {
      const response = await fetch(`${backendUrl}/api/webhooks/${id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ is_active: isActive }),
      })
      if (response.ok) {
        toast({ title: isActive ? "Webhook enabled" : "Webhook disabled" })
        loadWebhooks()
      }
    } catch (error) {
      toast({ title: "Error", description: "Failed to toggle webhook", variant: "destructive" })
    }
  }

  const handleTestWebhook = async (id: string) => {
    if (!backendUrl) return
    setTestingWebhook(id)
    try {
      const response = await fetch(`${backendUrl}/api/webhooks/${id}/test`, { method: "POST" })
      if (response.ok) {
        const data = await response.json()
        toast({
          title: data.success ? "Test successful" : "Test failed",
          description: data.success ? `Response: ${data.status_code}` : data.error,
          variant: data.success ? "default" : "destructive",
        })
        if (selectedWebhook?.id === id) loadLogs(id)
      }
    } catch (error) {
      toast({ title: "Error", description: "Failed to test webhook", variant: "destructive" })
    } finally {
      setTestingWebhook(null)
    }
  }

  const resetForm = () => {
    setFormData({
      name: "",
      url: "",
      events: [],
      headers: {},
      newHeaderKey: "",
      newHeaderValue: "",
    })
  }

  const openEditDialog = (webhook: WebhookConfig) => {
    setEditingWebhook(webhook)
    setFormData({
      name: webhook.name,
      url: webhook.url,
      events: webhook.events,
      headers: webhook.headers || {},
      newHeaderKey: "",
      newHeaderValue: "",
    })
  }

  const toggleEvent = (eventId: string) => {
    setFormData((prev) => ({
      ...prev,
      events: prev.events.includes(eventId) ? prev.events.filter((e) => e !== eventId) : [...prev.events, eventId],
    }))
  }

  const addHeader = () => {
    if (formData.newHeaderKey && formData.newHeaderValue) {
      setFormData((prev) => ({
        ...prev,
        headers: { ...prev.headers, [prev.newHeaderKey]: prev.newHeaderValue },
        newHeaderKey: "",
        newHeaderValue: "",
      }))
    }
  }

  const removeHeader = (key: string) => {
    setFormData((prev) => {
      const newHeaders = { ...prev.headers }
      delete newHeaders[key]
      return { ...prev, headers: newHeaders }
    })
  }

  const copyToClipboard = (text: string) => {
    navigator.clipboard.writeText(text)
    toast({ title: "Copied to clipboard" })
  }

  const getStatusColor = (status: string) => {
    switch (status) {
      case "success":
        return "bg-emerald-100 text-emerald-700"
      case "failed":
        return "bg-red-100 text-red-700"
      case "pending":
        return "bg-amber-100 text-amber-700"
      default:
        return "bg-slate-100 text-slate-600"
    }
  }

  return (
    <div className="space-y-4">
      {/* Stats Row */}
      <div className="grid grid-cols-5 gap-3">
        <Card className="bg-white border-slate-200 shadow-sm">
          <CardContent className="p-3">
            <div className="flex items-center gap-2">
              <div className="w-8 h-8 rounded-lg bg-indigo-100 flex items-center justify-center">
                <Webhook className="w-4 h-4 text-indigo-600" />
              </div>
              <div>
                <p className="text-xs text-slate-500">Total Webhooks</p>
                <p className="text-lg font-semibold text-slate-900">{stats?.total_webhooks || 0}</p>
              </div>
            </div>
          </CardContent>
        </Card>
        <Card className="bg-white border-slate-200 shadow-sm">
          <CardContent className="p-3">
            <div className="flex items-center gap-2">
              <div className="w-8 h-8 rounded-lg bg-emerald-100 flex items-center justify-center">
                <Zap className="w-4 h-4 text-emerald-600" />
              </div>
              <div>
                <p className="text-xs text-slate-500">Active</p>
                <p className="text-lg font-semibold text-slate-900">{stats?.active_webhooks || 0}</p>
              </div>
            </div>
          </CardContent>
        </Card>
        <Card className="bg-white border-slate-200 shadow-sm">
          <CardContent className="p-3">
            <div className="flex items-center gap-2">
              <div className="w-8 h-8 rounded-lg bg-blue-100 flex items-center justify-center">
                <Send className="w-4 h-4 text-blue-600" />
              </div>
              <div>
                <p className="text-xs text-slate-500">Total Deliveries</p>
                <p className="text-lg font-semibold text-slate-900">{stats?.total_deliveries || 0}</p>
              </div>
            </div>
          </CardContent>
        </Card>
        <Card className="bg-white border-slate-200 shadow-sm">
          <CardContent className="p-3">
            <div className="flex items-center gap-2">
              <div className="w-8 h-8 rounded-lg bg-amber-100 flex items-center justify-center">
                <TrendingUp className="w-4 h-4 text-amber-600" />
              </div>
              <div>
                <p className="text-xs text-slate-500">Success Rate</p>
                <p className="text-lg font-semibold text-slate-900">{(stats?.success_rate || 0).toFixed(1)}%</p>
              </div>
            </div>
          </CardContent>
        </Card>
        <Card className="bg-white border-slate-200 shadow-sm">
          <CardContent className="p-3">
            <div className="flex items-center gap-2">
              <div className="w-8 h-8 rounded-lg bg-purple-100 flex items-center justify-center">
                <Activity className="w-4 h-4 text-purple-600" />
              </div>
              <div>
                <p className="text-xs text-slate-500">Avg Response</p>
                <p className="text-lg font-semibold text-slate-900">{stats?.avg_response_time || 0}ms</p>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Main Content */}
      <div className="flex gap-4">
        {/* Webhooks List */}
        <Card className="flex-1 bg-white border-slate-200 shadow-sm overflow-hidden">
          <CardHeader className="py-3 px-4 border-b border-slate-100 flex flex-row items-center justify-between">
            <CardTitle className="text-sm font-medium text-slate-700">Webhooks</CardTitle>
            <Button size="sm" onClick={() => setShowCreateDialog(true)}>
              <Plus className="w-4 h-4 mr-1" />
              Add Webhook
            </Button>
          </CardHeader>
          <CardContent className="p-0 max-h-[500px] overflow-y-auto">
            {webhooks.length === 0 ? (
              <div className="p-8 text-center text-slate-500">
                <Webhook className="w-12 h-12 mx-auto mb-3 text-slate-300" />
                <p className="font-medium">No webhooks configured</p>
                <p className="text-sm">Add a webhook to receive real-time notifications</p>
              </div>
            ) : (
              <div className="divide-y divide-slate-100">
                {webhooks.map((webhook) => (
                  <div
                    key={webhook.id}
                    className={`p-3 flex items-center justify-between hover:bg-slate-50 cursor-pointer transition-colors ${
                      selectedWebhook?.id === webhook.id ? "bg-indigo-50" : ""
                    }`}
                    onClick={() => setSelectedWebhook(webhook)}
                  >
                    <div className="flex items-center gap-3">
                      <div
                        className={`w-10 h-10 rounded-lg flex items-center justify-center ${
                          webhook.is_active ? "bg-emerald-100" : "bg-slate-100"
                        }`}
                      >
                        <Webhook className={`w-5 h-5 ${webhook.is_active ? "text-emerald-600" : "text-slate-400"}`} />
                      </div>
                      <div>
                        <div className="flex items-center gap-2">
                          <p className="font-medium text-sm text-slate-900">{webhook.name}</p>
                          <Badge variant="outline" className="text-[10px]">
                            {webhook.events.length} events
                          </Badge>
                        </div>
                        <p className="text-xs text-slate-500 truncate max-w-[200px]">{webhook.url}</p>
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <div className="text-right mr-2">
                        <p className="text-xs text-emerald-600">{webhook.success_count} ok</p>
                        <p className="text-xs text-red-500">{webhook.failure_count} fail</p>
                      </div>
                      <Switch
                        checked={webhook.is_active}
                        onCheckedChange={(checked) => {
                          handleToggleWebhook(webhook.id, checked)
                        }}
                        onClick={(e) => e.stopPropagation()}
                      />
                      <DropdownMenu>
                        <DropdownMenuTrigger asChild onClick={(e) => e.stopPropagation()}>
                          <Button variant="ghost" size="icon" className="h-8 w-8">
                            <MoreVertical className="w-4 h-4" />
                          </Button>
                        </DropdownMenuTrigger>
                        <DropdownMenuContent align="end">
                          <DropdownMenuItem
                            onClick={(e) => {
                              e.stopPropagation()
                              handleTestWebhook(webhook.id)
                            }}
                          >
                            <Play className="w-4 h-4 mr-2" />
                            Test Webhook
                          </DropdownMenuItem>
                          <DropdownMenuItem
                            onClick={(e) => {
                              e.stopPropagation()
                              openEditDialog(webhook)
                            }}
                          >
                            <Edit2 className="w-4 h-4 mr-2" />
                            Edit
                          </DropdownMenuItem>
                          <DropdownMenuItem
                            onClick={(e) => {
                              e.stopPropagation()
                              copyToClipboard(webhook.url)
                            }}
                          >
                            <Copy className="w-4 h-4 mr-2" />
                            Copy URL
                          </DropdownMenuItem>
                          <DropdownMenuSeparator />
                          <DropdownMenuItem
                            className="text-red-600"
                            onClick={(e) => {
                              e.stopPropagation()
                              handleDeleteWebhook(webhook.id)
                            }}
                          >
                            <Trash2 className="w-4 h-4 mr-2" />
                            Delete
                          </DropdownMenuItem>
                        </DropdownMenuContent>
                      </DropdownMenu>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        {/* Webhook Details / Logs */}
        <Card className="w-[400px] bg-white border-slate-200 shadow-sm overflow-hidden">
          {selectedWebhook ? (
            <>
              <CardHeader className="py-3 px-4 border-b border-slate-100">
                <div className="flex items-center justify-between">
                  <CardTitle className="text-sm font-medium text-slate-700">{selectedWebhook.name}</CardTitle>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => handleTestWebhook(selectedWebhook.id)}
                    disabled={testingWebhook === selectedWebhook.id}
                  >
                    {testingWebhook === selectedWebhook.id ? (
                      <RefreshCw className="w-3 h-3 mr-1 animate-spin" />
                    ) : (
                      <Play className="w-3 h-3 mr-1" />
                    )}
                    Test
                  </Button>
                </div>
              </CardHeader>
              <Tabs defaultValue="details" className="flex-1">
                <TabsList className="w-full justify-start border-b border-slate-100 rounded-none bg-transparent px-4">
                  <TabsTrigger value="details" className="text-xs">
                    Details
                  </TabsTrigger>
                  <TabsTrigger value="logs" className="text-xs">
                    Delivery Logs
                  </TabsTrigger>
                </TabsList>
                <TabsContent value="details" className="p-4 space-y-4 mt-0">
                  <div className="space-y-1">
                    <Label className="text-xs text-slate-500">Endpoint URL</Label>
                    <div className="flex items-center gap-2">
                      <code className="flex-1 text-xs bg-slate-100 p-2 rounded truncate">{selectedWebhook.url}</code>
                      <Button
                        size="icon"
                        variant="ghost"
                        className="h-7 w-7"
                        onClick={() => copyToClipboard(selectedWebhook.url)}
                      >
                        <Copy className="w-3 h-3" />
                      </Button>
                    </div>
                  </div>

                  {selectedWebhook.secret && (
                    <div className="space-y-1">
                      <Label className="text-xs text-slate-500">Signing Secret</Label>
                      <div className="flex items-center gap-2">
                        <code className="flex-1 text-xs bg-slate-100 p-2 rounded font-mono">
                          {showSecret[selectedWebhook.id] ? selectedWebhook.secret : "••••••••••••••••"}
                        </code>
                        <Button
                          size="icon"
                          variant="ghost"
                          className="h-7 w-7"
                          onClick={() =>
                            setShowSecret((prev) => ({ ...prev, [selectedWebhook.id]: !prev[selectedWebhook.id] }))
                          }
                        >
                          {showSecret[selectedWebhook.id] ? (
                            <EyeOff className="w-3 h-3" />
                          ) : (
                            <Eye className="w-3 h-3" />
                          )}
                        </Button>
                      </div>
                    </div>
                  )}

                  <div className="space-y-1">
                    <Label className="text-xs text-slate-500">Events</Label>
                    <div className="flex flex-wrap gap-1">
                      {selectedWebhook.events.map((event) => (
                        <Badge key={event} variant="outline" className="text-xs">
                          {event}
                        </Badge>
                      ))}
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-3">
                    <div className="p-2 bg-emerald-50 rounded-lg text-center">
                      <CheckCircle2 className="w-4 h-4 text-emerald-600 mx-auto mb-1" />
                      <p className="text-lg font-semibold text-emerald-700">{selectedWebhook.success_count}</p>
                      <p className="text-xs text-emerald-600">Successful</p>
                    </div>
                    <div className="p-2 bg-red-50 rounded-lg text-center">
                      <XCircle className="w-4 h-4 text-red-600 mx-auto mb-1" />
                      <p className="text-lg font-semibold text-red-700">{selectedWebhook.failure_count}</p>
                      <p className="text-xs text-red-600">Failed</p>
                    </div>
                  </div>

                  {selectedWebhook.last_triggered && (
                    <div className="flex items-center gap-2 text-xs text-slate-500">
                      <Clock className="w-3 h-3" />
                      Last triggered: {new Date(selectedWebhook.last_triggered).toLocaleString()}
                    </div>
                  )}
                </TabsContent>
                <TabsContent value="logs" className="mt-0 max-h-[350px] overflow-y-auto">
                  {logs.length === 0 ? (
                    <div className="p-8 text-center text-slate-500">
                      <Activity className="w-8 h-8 mx-auto mb-2 text-slate-300" />
                      <p className="text-sm">No delivery logs yet</p>
                    </div>
                  ) : (
                    <div className="divide-y divide-slate-100">
                      {logs.map((log) => (
                        <div key={log.id} className="p-3 hover:bg-slate-50">
                          <div className="flex items-center justify-between mb-1">
                            <div className="flex items-center gap-2">
                              {log.status === "success" ? (
                                <CheckCircle2 className="w-4 h-4 text-emerald-500" />
                              ) : log.status === "failed" ? (
                                <XCircle className="w-4 h-4 text-red-500" />
                              ) : (
                                <AlertCircle className="w-4 h-4 text-amber-500" />
                              )}
                              <Badge variant="outline" className="text-[10px]">
                                {log.event}
                              </Badge>
                            </div>
                            <span className="text-[10px] text-slate-400">
                              {new Date(log.timestamp).toLocaleString()}
                            </span>
                          </div>
                          <div className="flex items-center gap-3 text-xs text-slate-500">
                            {log.status_code && <span>Status: {log.status_code}</span>}
                            {log.response_time && <span>{log.response_time}ms</span>}
                          </div>
                          {log.error && <p className="text-xs text-red-500 mt-1">{log.error}</p>}
                        </div>
                      ))}
                    </div>
                  )}
                </TabsContent>
              </Tabs>
            </>
          ) : (
            <div className="h-full flex items-center justify-center text-slate-400">
              <div className="text-center">
                <Webhook className="w-12 h-12 mx-auto mb-3 opacity-50" />
                <p className="text-sm">Select a webhook to view details</p>
              </div>
            </div>
          )}
        </Card>
      </div>

      {/* Create/Edit Webhook Dialog */}
      <Dialog
        open={showCreateDialog || !!editingWebhook}
        onOpenChange={(open) => {
          if (!open) {
            setShowCreateDialog(false)
            setEditingWebhook(null)
            resetForm()
          }
        }}
      >
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>{editingWebhook ? "Edit Webhook" : "Create Webhook"}</DialogTitle>
          </DialogHeader>
          <div className="space-y-4 py-4">
            <div className="space-y-1.5">
              <Label className="text-xs">Name</Label>
              <Input
                placeholder="e.g., CRM Integration"
                value={formData.name}
                onChange={(e) => setFormData({ ...formData, name: e.target.value })}
              />
            </div>
            <div className="space-y-1.5">
              <Label className="text-xs">Endpoint URL</Label>
              <Input
                placeholder="https://your-server.com/webhook"
                value={formData.url}
                onChange={(e) => setFormData({ ...formData, url: e.target.value })}
              />
            </div>

            <div className="space-y-1.5">
              <Label className="text-xs">Events to Subscribe</Label>
              <div className="grid grid-cols-2 gap-2 p-3 bg-slate-50 rounded-lg max-h-[200px] overflow-y-auto">
                {AVAILABLE_EVENTS.map((event) => (
                  <button
                    key={event.id}
                    type="button"
                    className={`p-2 text-left rounded-lg border transition-colors ${
                      formData.events.includes(event.id)
                        ? "border-indigo-500 bg-indigo-50"
                        : "border-slate-200 bg-white hover:border-slate-300"
                    }`}
                    onClick={() => toggleEvent(event.id)}
                  >
                    <p className="text-xs font-medium text-slate-900">{event.label}</p>
                    <p className="text-[10px] text-slate-500">{event.description}</p>
                  </button>
                ))}
              </div>
            </div>

            <div className="space-y-1.5">
              <Label className="text-xs">Custom Headers (Optional)</Label>
              <div className="space-y-2">
                {Object.entries(formData.headers).map(([key, value]) => (
                  <div key={key} className="flex items-center gap-2">
                    <code className="flex-1 text-xs bg-slate-100 p-2 rounded">
                      {key}: {value}
                    </code>
                    <Button size="icon" variant="ghost" className="h-7 w-7" onClick={() => removeHeader(key)}>
                      <Trash2 className="w-3 h-3 text-red-500" />
                    </Button>
                  </div>
                ))}
                <div className="flex gap-2">
                  <Input
                    placeholder="Header name"
                    value={formData.newHeaderKey}
                    onChange={(e) => setFormData({ ...formData, newHeaderKey: e.target.value })}
                    className="text-xs"
                  />
                  <Input
                    placeholder="Value"
                    value={formData.newHeaderValue}
                    onChange={(e) => setFormData({ ...formData, newHeaderValue: e.target.value })}
                    className="text-xs"
                  />
                  <Button size="sm" variant="outline" onClick={addHeader}>
                    <Plus className="w-3 h-3" />
                  </Button>
                </div>
              </div>
            </div>
          </div>
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => {
                setShowCreateDialog(false)
                setEditingWebhook(null)
                resetForm()
              }}
            >
              Cancel
            </Button>
            <Button onClick={editingWebhook ? handleUpdateWebhook : handleCreateWebhook}>
              {editingWebhook ? "Update" : "Create"} Webhook
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
