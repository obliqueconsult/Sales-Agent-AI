"use client"

import { useState, useEffect } from "react"
import { Card } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import { apiFetch } from "@/lib/api"
import {
  FileText,
  User,
  Mic2,
  Globe,
  MessageSquare,
  Phone,
  TrendingUp,
  Loader2,
  Sparkles,
  Copy,
  Check,
  ChevronRight,
  Wrench,
  Building2,
  BadgeCheck,
  Edit3,
  Save,
  X,
  Code,
  Eye,
} from "lucide-react"

interface ScriptsTabProps {
  backendUrl: string
}

interface ScriptBasic {
  id: string
  name: string
  description: string
  language: string | { primary?: string; code?: string }
  total_calls: number
  success_rate: number
  last_used?: string
}

interface ScriptDetail {
  script_id?: string
  agent_name?: string
  language?: {
    primary: string
    code: string
  }
  agent?: {
    name: string
    company: string
    role?: string
    personality?: string
  }
  voice?: {
    voice_id: string
    voice_name: string
    provider?: string
  }
  opening_message?: string
  system_prompt?: string
  tools?: any[]
  [key: string]: any
}

const getLanguageDisplay = (language: string | { primary?: string; code?: string } | undefined): string => {
  if (!language) return "EN"
  if (typeof language === "string") return language.toUpperCase()
  return language.code?.toUpperCase() || language.primary?.toUpperCase() || "EN"
}

export function ScriptsTab({ backendUrl }: ScriptsTabProps) {
  const [scripts, setScripts] = useState<ScriptBasic[]>([])
  const [selectedScriptId, setSelectedScriptId] = useState<string | null>(null)
  const [scriptDetail, setScriptDetail] = useState<ScriptDetail | null>(null)
  const [loading, setLoading] = useState(false)
  const [detailLoading, setDetailLoading] = useState(false)
  const [copiedField, setCopiedField] = useState<string | null>(null)

  const [isEditing, setIsEditing] = useState(false)
  const [editMode, setEditMode] = useState<"visual" | "json">("visual")
  const [saving, setSaving] = useState(false)
  const [editedScript, setEditedScript] = useState<ScriptDetail | null>(null)
  const [jsonText, setJsonText] = useState("")
  const [jsonError, setJsonError] = useState<string | null>(null)

  useEffect(() => {
    if (backendUrl) {
      loadScripts()
    }
  }, [backendUrl])

  const loadScripts = async () => {
    setLoading(true)
    try {
      const response = await apiFetch(`${backendUrl}/api/scripts`)
      const data = await response.json()
      setScripts(data.scripts || [])
    } catch (error) {
      console.error("Error loading scripts:", error)
    } finally {
      setLoading(false)
    }
  }

  const loadScriptDetail = async (scriptId: string) => {
    setDetailLoading(true)
    setSelectedScriptId(scriptId)
    setIsEditing(false)
    try {
      const response = await apiFetch(`${backendUrl}/api/scripts/${scriptId}`)
      const data = await response.json()
      setScriptDetail(data)
      setEditedScript(data)
      setJsonText(JSON.stringify(data, null, 2))
    } catch (error) {
      console.error("Error loading script detail:", error)
      setScriptDetail(null)
    } finally {
      setDetailLoading(false)
    }
  }

  const saveScript = async () => {
    if (!selectedScriptId || !editedScript) return

    setSaving(true)
    try {
      let dataToSave = editedScript

      if (editMode === "json") {
        try {
          dataToSave = JSON.parse(jsonText)
          setJsonError(null)
        } catch (e) {
          setJsonError("Invalid JSON format")
          setSaving(false)
          return
        }
      }

      const response = await apiFetch(`${backendUrl}/api/scripts/${selectedScriptId}`, {
        method: "PUT",
        body: JSON.stringify(dataToSave),
      })

      if (response.ok) {
        const result = await response.json()
        setScriptDetail(result.script || dataToSave)
        setEditedScript(result.script || dataToSave)
        setJsonText(JSON.stringify(result.script || dataToSave, null, 2))
        setIsEditing(false)
        loadScripts() // Refresh list
      } else {
        console.error("Failed to save script")
      }
    } catch (error) {
      console.error("Error saving script:", error)
    } finally {
      setSaving(false)
    }
  }

  const updateField = (path: string, value: any) => {
    if (!editedScript) return

    const keys = path.split(".")
    const updated = { ...editedScript }
    let current: any = updated

    for (let i = 0; i < keys.length - 1; i++) {
      if (!current[keys[i]]) {
        current[keys[i]] = {}
      }
      current[keys[i]] = { ...current[keys[i]] }
      current = current[keys[i]]
    }

    current[keys[keys.length - 1]] = value
    setEditedScript(updated)
    setJsonText(JSON.stringify(updated, null, 2))
  }

  const startEditing = () => {
    setEditedScript(scriptDetail)
    setJsonText(JSON.stringify(scriptDetail, null, 2))
    setIsEditing(true)
    setJsonError(null)
  }

  const cancelEditing = () => {
    setEditedScript(scriptDetail)
    setJsonText(JSON.stringify(scriptDetail, null, 2))
    setIsEditing(false)
    setJsonError(null)
  }

  const copyToClipboard = (text: string, field: string) => {
    navigator.clipboard.writeText(text)
    setCopiedField(field)
    setTimeout(() => setCopiedField(null), 2000)
  }

  if (!backendUrl) {
    return (
      <Card className="p-16 bg-white border-slate-200 shadow-sm text-center">
        <div className="inline-flex items-center justify-center w-20 h-20 rounded-2xl bg-gradient-to-br from-indigo-100 to-indigo-50 mb-6">
          <FileText className="w-10 h-10 text-indigo-500" />
        </div>
        <h3 className="text-xl font-semibold text-slate-900 mb-2">Connect to Backend</h3>
        <p className="text-slate-500 max-w-sm mx-auto">Enter your backend URL to view and manage your call scripts</p>
      </Card>
    )
  }

  return (
    <div className="flex gap-6 h-[calc(100vh-180px)]">
      {/* Scripts List - Left Panel */}
      <div className="w-80 flex-shrink-0">
        <Card className="h-full flex flex-col bg-white border-slate-200 shadow-sm overflow-hidden">
          {/* Header */}
          <div className="p-4 border-b border-slate-100 bg-gradient-to-r from-slate-50 to-white flex-shrink-0">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-base font-semibold text-slate-900">Scripts Library</h2>
                <p className="text-xs text-slate-500 mt-0.5">{scripts.length} scripts available</p>
              </div>
              <Button
                variant="outline"
                size="sm"
                onClick={loadScripts}
                className="h-8 text-xs border-slate-200 text-slate-600 hover:bg-slate-50 bg-white"
              >
                Refresh
              </Button>
            </div>
          </div>

          {/* List */}
          <div className="flex-1 min-h-0 overflow-y-auto">
            {loading ? (
              <div className="flex items-center justify-center py-16">
                <Loader2 className="w-6 h-6 animate-spin text-indigo-600" />
              </div>
            ) : scripts.length === 0 ? (
              <div className="text-center py-16 px-4">
                <div className="inline-flex items-center justify-center w-14 h-14 rounded-xl bg-slate-100 mb-4">
                  <FileText className="w-7 h-7 text-slate-400" />
                </div>
                <p className="text-sm font-medium text-slate-700">No scripts found</p>
                <p className="text-xs text-slate-500 mt-1">Add JSON scripts to your backend</p>
              </div>
            ) : (
              <div className="p-2 space-y-1">
                {scripts.map((script) => {
                  const isActive = selectedScriptId === script.id
                  return (
                    <button
                      key={script.id}
                      className={`w-full text-left p-3 rounded-xl transition-all group ${
                        isActive
                          ? "bg-gradient-to-r from-indigo-600 to-indigo-500 shadow-lg shadow-indigo-500/20"
                          : "hover:bg-slate-50"
                      }`}
                      onClick={() => loadScriptDetail(script.id)}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="flex-1 min-w-0">
                          <div className="flex items-center gap-2">
                            <span
                              className={`font-medium text-sm truncate ${isActive ? "text-white" : "text-slate-900"}`}
                            >
                              {script.id}
                            </span>
                            <span
                              className={`text-[10px] px-1.5 py-0.5 rounded font-medium ${
                                isActive ? "bg-white/20 text-white" : "bg-indigo-100 text-indigo-700"
                              }`}
                            >
                              {getLanguageDisplay(script.language)}
                            </span>
                          </div>
                          <p className={`text-xs mt-1 line-clamp-1 ${isActive ? "text-indigo-200" : "text-slate-500"}`}>
                            {script.description || "No description"}
                          </p>
                        </div>
                        <ChevronRight
                          className={`w-4 h-4 flex-shrink-0 mt-0.5 transition-transform ${
                            isActive ? "text-white/70 translate-x-0.5" : "text-slate-300 group-hover:text-slate-400"
                          }`}
                        />
                      </div>

                      {/* Stats */}
                      <div
                        className={`flex items-center gap-3 mt-2 text-[10px] ${isActive ? "text-indigo-200" : "text-slate-400"}`}
                      >
                        <span className="flex items-center gap-1">
                          <Phone className="w-3 h-3" />
                          {script.total_calls || 0} calls
                        </span>
                        <span className="flex items-center gap-1">
                          <TrendingUp className="w-3 h-3" />
                          {script.success_rate || 0}% success
                        </span>
                      </div>
                    </button>
                  )
                })}
              </div>
            )}
          </div>
        </Card>
      </div>

      {/* Script Details - Right Panel */}
      <Card className="flex-1 bg-white border-slate-200 shadow-sm overflow-hidden flex flex-col">
        {detailLoading ? (
          <div className="flex-1 flex items-center justify-center">
            <div className="text-center">
              <Loader2 className="w-8 h-8 animate-spin text-indigo-600 mx-auto mb-3" />
              <p className="text-sm text-slate-500">Loading script details...</p>
            </div>
          </div>
        ) : scriptDetail ? (
          <>
            {/* Script Header */}
            <div className="p-6 border-b border-slate-100 bg-gradient-to-r from-indigo-600 via-indigo-500 to-cyan-500">
              <div className="flex items-start justify-between">
                <div className="flex items-center gap-4">
                  <div className="w-14 h-14 rounded-2xl bg-white/20 backdrop-blur flex items-center justify-center">
                    <Sparkles className="w-7 h-7 text-white" />
                  </div>
                  <div>
                    <h2 className="text-xl font-bold text-white">{scriptDetail.script_id || selectedScriptId}</h2>
                    <div className="flex items-center gap-3 mt-1">
                      {scriptDetail.agent_name && (
                        <span className="flex items-center gap-1.5 text-sm text-indigo-100">
                          <User className="w-4 h-4" />
                          {scriptDetail.agent_name}
                        </span>
                      )}
                      <span className="flex items-center gap-1.5 text-sm text-indigo-100">
                        <Globe className="w-4 h-4" />
                        {scriptDetail.language?.primary || "English"}
                      </span>
                      {scriptDetail.agent?.company && (
                        <span className="flex items-center gap-1.5 text-sm text-indigo-100">
                          <Building2 className="w-4 h-4" />
                          {scriptDetail.agent.company}
                        </span>
                      )}
                    </div>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <span className="px-3 py-1.5 rounded-full bg-white/20 text-white text-xs font-medium backdrop-blur">
                    {scriptDetail.language?.code?.toUpperCase() || "EN"}
                  </span>
                  {isEditing ? (
                    <>
                      <Button
                        size="sm"
                        onClick={cancelEditing}
                        className="h-8 bg-white/20 hover:bg-white/30 text-white border-0"
                      >
                        <X className="w-4 h-4 mr-1" />
                        Cancel
                      </Button>
                      <Button
                        size="sm"
                        onClick={saveScript}
                        disabled={saving}
                        className="h-8 bg-white text-indigo-600 hover:bg-white/90 border-0"
                      >
                        {saving ? <Loader2 className="w-4 h-4 mr-1 animate-spin" /> : <Save className="w-4 h-4 mr-1" />}
                        Save
                      </Button>
                    </>
                  ) : (
                    <Button
                      size="sm"
                      onClick={startEditing}
                      className="h-8 bg-white/20 hover:bg-white/30 text-white border-0"
                    >
                      <Edit3 className="w-4 h-4 mr-1" />
                      Edit
                    </Button>
                  )}
                </div>
              </div>

              {isEditing && (
                <div className="flex gap-2 mt-4">
                  <button
                    onClick={() => setEditMode("visual")}
                    className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm font-medium transition-all ${
                      editMode === "visual" ? "bg-white text-indigo-600" : "bg-white/20 text-white hover:bg-white/30"
                    }`}
                  >
                    <Eye className="w-4 h-4" />
                    Visual Editor
                  </button>
                  <button
                    onClick={() => setEditMode("json")}
                    className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm font-medium transition-all ${
                      editMode === "json" ? "bg-white text-indigo-600" : "bg-white/20 text-white hover:bg-white/30"
                    }`}
                  >
                    <Code className="w-4 h-4" />
                    JSON Editor
                  </button>
                </div>
              )}
            </div>

            {/* Content */}
            <div className="flex-1 overflow-y-auto">
              <div className="p-6 space-y-6">
                {isEditing && editMode === "json" ? (
                  <div className="space-y-4">
                    {jsonError && (
                      <div className="p-3 rounded-lg bg-red-50 border border-red-200 text-red-700 text-sm">
                        {jsonError}
                      </div>
                    )}
                    <div className="rounded-xl border border-slate-200 overflow-hidden">
                      <div className="px-4 py-3 bg-slate-900 border-b border-slate-700 flex items-center justify-between">
                        <div className="flex items-center gap-2">
                          <Code className="w-4 h-4 text-emerald-400" />
                          <span className="text-sm font-semibold text-white">JSON Editor</span>
                        </div>
                        <Button
                          variant="ghost"
                          size="sm"
                          className="h-7 text-xs text-slate-400 hover:text-white hover:bg-slate-800"
                          onClick={() => copyToClipboard(jsonText, "json")}
                        >
                          {copiedField === "json" ? (
                            <>
                              <Check className="w-3 h-3 mr-1" /> Copied
                            </>
                          ) : (
                            <>
                              <Copy className="w-3 h-3 mr-1" /> Copy
                            </>
                          )}
                        </Button>
                      </div>
                      <Textarea
                        value={jsonText}
                        onChange={(e) => setJsonText(e.target.value)}
                        className="min-h-[500px] font-mono text-sm bg-slate-950 text-emerald-400 border-0 rounded-none focus-visible:ring-0 resize-none p-4"
                        placeholder="Enter JSON..."
                      />
                    </div>
                  </div>
                ) : isEditing && editMode === "visual" ? (
                  /* Visual Editor Mode */
                  <div className="space-y-5">
                    {/* Agent Information Section */}
                    <div className="rounded-xl border border-slate-200 overflow-hidden shadow-sm">
                      <div className="px-5 py-3 bg-gradient-to-r from-indigo-50 to-slate-50 border-b border-slate-200">
                        <div className="flex items-center gap-3">
                          <div className="w-8 h-8 rounded-lg bg-indigo-100 flex items-center justify-center">
                            <User className="w-4 h-4 text-indigo-600" />
                          </div>
                          <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Agent</span>
                        </div>
                        <p className="font-semibold text-slate-900">{editedScript?.agent?.name || ""}</p>
                        {editedScript?.agent?.role && (
                          <p className="text-xs text-slate-500 mt-1">{editedScript.agent.role}</p>
                        )}
                      </div>
                      <div className="p-5 bg-white space-y-4">
                        <div className="grid grid-cols-2 gap-4">
                          <div className="space-y-1.5">
                            <Label className="text-xs font-semibold text-slate-600 uppercase tracking-wide">
                              Agent Name
                            </Label>
                            <Input
                              value={editedScript?.agent?.name || ""}
                              onChange={(e) => updateField("agent.name", e.target.value)}
                              className="h-10 text-sm bg-white border-slate-300 text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-indigo-500 focus:ring-2 focus:ring-indigo-200 transition-all"
                              placeholder="e.g. Sarah"
                            />
                          </div>
                          <div className="space-y-1.5">
                            <Label className="text-xs font-semibold text-slate-600 uppercase tracking-wide">
                              Company
                            </Label>
                            <Input
                              value={editedScript?.agent?.company || ""}
                              onChange={(e) => updateField("agent.company", e.target.value)}
                              className="h-10 text-sm bg-white border-slate-300 text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-indigo-500 focus:ring-2 focus:ring-indigo-200 transition-all"
                              placeholder="e.g. Acme Corp"
                            />
                          </div>
                        </div>
                        <div className="grid grid-cols-2 gap-4">
                          <div className="space-y-1.5">
                            <Label className="text-xs font-semibold text-slate-600 uppercase tracking-wide">Role</Label>
                            <Input
                              value={editedScript?.agent?.role || ""}
                              onChange={(e) => updateField("agent.role", e.target.value)}
                              className="h-10 text-sm bg-white border-slate-300 text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-indigo-500 focus:ring-2 focus:ring-indigo-200 transition-all"
                              placeholder="e.g. Sales Representative"
                            />
                          </div>
                          <div className="space-y-1.5">
                            <Label className="text-xs font-semibold text-slate-600 uppercase tracking-wide">
                              Script ID
                            </Label>
                            <Input
                              value={editedScript?.agent_name || ""}
                              onChange={(e) => updateField("agent_name", e.target.value)}
                              className="h-10 text-sm bg-white border-slate-300 text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-indigo-500 focus:ring-2 focus:ring-indigo-200 transition-all"
                              placeholder="e.g. english_sales"
                            />
                          </div>
                        </div>
                        <div className="space-y-1.5">
                          <Label className="text-xs font-semibold text-slate-600 uppercase tracking-wide">
                            Personality
                          </Label>
                          <Textarea
                            value={editedScript?.agent?.personality || ""}
                            onChange={(e) => updateField("agent.personality", e.target.value)}
                            className="text-sm bg-white border-slate-300 text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-indigo-500 focus:ring-2 focus:ring-indigo-200 transition-all min-h-[80px] resize-none"
                            placeholder="Describe the agent's personality traits..."
                          />
                        </div>
                      </div>
                    </div>

                    {/* Language & Voice Row */}
                    <div className="grid grid-cols-2 gap-5">
                      {/* Language Settings */}
                      <div className="rounded-xl border border-slate-200 overflow-hidden shadow-sm">
                        <div className="px-5 py-3 bg-gradient-to-r from-cyan-50 to-slate-50 border-b border-slate-200">
                          <div className="flex items-center gap-3">
                            <div className="w-8 h-8 rounded-lg bg-cyan-100 flex items-center justify-center">
                              <Globe className="w-4 h-4 text-cyan-600" />
                            </div>
                            <span className="text-sm font-semibold text-slate-800">Language</span>
                          </div>
                        </div>
                        <div className="p-5 bg-white space-y-4">
                          <div className="space-y-1.5">
                            <Label className="text-xs font-semibold text-slate-600 uppercase tracking-wide">
                              Primary Language
                            </Label>
                            <Input
                              value={editedScript?.language?.primary || ""}
                              onChange={(e) => updateField("language.primary", e.target.value)}
                              className="h-10 text-sm bg-white border-slate-300 text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-cyan-500 focus:ring-2 focus:ring-cyan-200 transition-all"
                              placeholder="e.g. english"
                            />
                          </div>
                          <div className="space-y-1.5">
                            <Label className="text-xs font-semibold text-slate-600 uppercase tracking-wide">
                              Language Code
                            </Label>
                            <Input
                              value={editedScript?.language?.code || ""}
                              onChange={(e) => updateField("language.code", e.target.value)}
                              className="h-10 text-sm bg-white border-slate-300 text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-cyan-500 focus:ring-2 focus:ring-cyan-200 transition-all uppercase"
                              placeholder="e.g. EN"
                            />
                          </div>
                        </div>
                      </div>

                      {/* Voice Settings */}
                      <div className="rounded-xl border border-slate-200 overflow-hidden shadow-sm">
                        <div className="px-5 py-3 bg-gradient-to-r from-purple-50 to-slate-50 border-b border-slate-200">
                          <div className="flex items-center gap-3">
                            <div className="w-8 h-8 rounded-lg bg-purple-100 flex items-center justify-center">
                              <Mic2 className="w-4 h-4 text-purple-600" />
                            </div>
                            <span className="text-sm font-semibold text-slate-800">Voice</span>
                          </div>
                        </div>
                        <div className="p-5 bg-white space-y-4">
                          <div className="space-y-1.5">
                            <Label className="text-xs font-semibold text-slate-600 uppercase tracking-wide">
                              Voice Name
                            </Label>
                            <Input
                              value={editedScript?.voice?.voice_name || ""}
                              onChange={(e) => updateField("voice.voice_name", e.target.value)}
                              className="h-10 text-sm bg-white border-slate-300 text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-purple-500 focus:ring-2 focus:ring-purple-200 transition-all"
                              placeholder="e.g. Rachel"
                            />
                          </div>
                          <div className="space-y-1.5">
                            <Label className="text-xs font-semibold text-slate-600 uppercase tracking-wide">
                              Provider
                            </Label>
                            <Input
                              value={editedScript?.voice?.provider || ""}
                              onChange={(e) => updateField("voice.provider", e.target.value)}
                              className="h-10 text-sm bg-white border-slate-300 text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-purple-500 focus:ring-2 focus:ring-purple-200 transition-all"
                              placeholder="e.g. elevenlabs"
                            />
                          </div>
                        </div>
                      </div>
                    </div>

                    {/* Voice ID (Full Width) */}
                    <div className="rounded-xl border border-slate-200 overflow-hidden shadow-sm">
                      <div className="px-5 py-3 bg-gradient-to-r from-slate-100 to-slate-50 border-b border-slate-200">
                        <div className="flex items-center gap-3">
                          <div className="w-8 h-8 rounded-lg bg-slate-200 flex items-center justify-center">
                            <BadgeCheck className="w-4 h-4 text-slate-600" />
                          </div>
                          <span className="text-sm font-semibold text-slate-800">Voice ID</span>
                        </div>
                      </div>
                      <div className="p-5 bg-white">
                        <Input
                          value={editedScript?.voice?.voice_id || ""}
                          onChange={(e) => updateField("voice.voice_id", e.target.value)}
                          className="h-10 text-sm bg-white border-slate-300 text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-slate-500 focus:ring-2 focus:ring-slate-200 transition-all font-mono"
                          placeholder="e.g. 21m00Tcm4TlvDq8ikWAM"
                        />
                      </div>
                    </div>

                    {/* Opening Message */}
                    <div className="rounded-xl border border-slate-200 overflow-hidden shadow-sm">
                      <div className="px-5 py-3 bg-gradient-to-r from-emerald-50 to-slate-50 border-b border-slate-200">
                        <div className="flex items-center gap-3">
                          <div className="w-8 h-8 rounded-lg bg-emerald-100 flex items-center justify-center">
                            <MessageSquare className="w-4 h-4 text-emerald-600" />
                          </div>
                          <span className="text-sm font-semibold text-slate-800">Opening Message</span>
                        </div>
                      </div>
                      <div className="p-5 bg-white">
                        <Textarea
                          value={editedScript?.opening_message || ""}
                          onChange={(e) => updateField("opening_message", e.target.value)}
                          className="text-sm bg-white border-slate-300 text-slate-900 placeholder:text-slate-400 focus:bg-white focus:border-emerald-500 focus:ring-2 focus:ring-emerald-200 transition-all min-h-[100px] resize-none"
                          placeholder="Enter the opening message the agent will say when the call starts..."
                        />
                      </div>
                    </div>

                    {/* System Prompt */}
                    <div className="rounded-xl border border-slate-200 overflow-hidden shadow-sm">
                      <div className="px-5 py-3 bg-gradient-to-r from-amber-50 to-slate-50 border-b border-slate-200">
                        <div className="flex items-center gap-3">
                          <div className="w-8 h-8 rounded-lg bg-amber-100 flex items-center justify-center">
                            <FileText className="w-4 h-4 text-amber-600" />
                          </div>
                          <span className="text-sm font-semibold text-slate-800">System Prompt</span>
                          <span className="ml-auto text-xs text-slate-400">Supports multi-line formatting</span>
                        </div>
                      </div>
                      <div className="p-5 bg-white">
                        <Textarea
                          value={editedScript?.system_prompt || ""}
                          onChange={(e) => updateField("system_prompt", e.target.value)}
                          className="text-sm bg-slate-900 text-emerald-400 border-slate-700 placeholder:text-slate-500 focus:border-amber-500 focus:ring-2 focus:ring-amber-200 transition-all min-h-[300px] resize-y font-mono leading-relaxed"
                          placeholder="Enter the system prompt..."
                        />
                      </div>
                    </div>
                  </div>
                ) : (
                  /* View Mode - Original display */
                  <>
                    {/* Quick Info Grid */}
                    <div className="grid grid-cols-3 gap-4">
                      {/* Agent Card */}
                      {scriptDetail.agent && (
                        <div className="p-4 rounded-xl bg-gradient-to-br from-slate-50 to-white border border-slate-200">
                          <div className="flex items-center gap-2 mb-3">
                            <div className="w-8 h-8 rounded-lg bg-indigo-100 flex items-center justify-center">
                              <User className="w-4 h-4 text-indigo-600" />
                            </div>
                            <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Agent</span>
                          </div>
                          <p className="font-semibold text-slate-900">{scriptDetail.agent.name}</p>
                          {scriptDetail.agent.role && (
                            <p className="text-xs text-slate-500 mt-1">{scriptDetail.agent.role}</p>
                          )}
                        </div>
                      )}

                      {/* Voice Card */}
                      {scriptDetail.voice && (
                        <div className="p-4 rounded-xl bg-gradient-to-br from-slate-50 to-white border border-slate-200">
                          <div className="flex items-center gap-2 mb-3">
                            <div className="w-8 h-8 rounded-lg bg-cyan-100 flex items-center justify-center">
                              <Mic2 className="w-4 h-4 text-cyan-600" />
                            </div>
                            <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Voice</span>
                          </div>
                          <p className="font-semibold text-slate-900">{scriptDetail.voice.voice_name}</p>
                          {scriptDetail.voice.provider && (
                            <p className="text-xs text-slate-500 mt-1">{scriptDetail.voice.provider}</p>
                          )}
                        </div>
                      )}

                      {/* Tools Card */}
                      <div className="p-4 rounded-xl bg-gradient-to-br from-slate-50 to-white border border-slate-200">
                        <div className="flex items-center gap-2 mb-3">
                          <div className="w-8 h-8 rounded-lg bg-emerald-100 flex items-center justify-center">
                            <Wrench className="w-4 h-4 text-emerald-600" />
                          </div>
                          <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Tools</span>
                        </div>
                        <p className="font-semibold text-slate-900">{scriptDetail.tools?.length || 0} Available</p>
                        <p className="text-xs text-slate-500 mt-1">Function tools</p>
                      </div>
                    </div>

                    {/* Personality */}
                    {scriptDetail.agent?.personality && (
                      <div className="p-4 rounded-xl bg-amber-50 border border-amber-200">
                        <div className="flex items-center gap-2 mb-2">
                          <BadgeCheck className="w-4 h-4 text-amber-600" />
                          <span className="text-xs font-semibold text-amber-700 uppercase tracking-wider">
                            Agent Personality
                          </span>
                        </div>
                        <p className="text-sm text-amber-900">{scriptDetail.agent.personality}</p>
                      </div>
                    )}

                    {/* Opening Message */}
                    {scriptDetail.opening_message && (
                      <div className="rounded-xl border border-slate-200 overflow-hidden">
                        <div className="px-4 py-3 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
                          <div className="flex items-center gap-2">
                            <MessageSquare className="w-4 h-4 text-indigo-600" />
                            <span className="text-sm font-semibold text-slate-700">Opening Message</span>
                          </div>
                          <Button
                            variant="ghost"
                            size="sm"
                            className="h-7 text-xs text-slate-500 hover:text-slate-700"
                            onClick={() => copyToClipboard(scriptDetail.opening_message!, "opening")}
                          >
                            {copiedField === "opening" ? (
                              <>
                                <Check className="w-3 h-3 mr-1" /> Copied
                              </>
                            ) : (
                              <>
                                <Copy className="w-3 h-3 mr-1" /> Copy
                              </>
                            )}
                          </Button>
                        </div>
                        <div className="p-4 bg-white">
                          <p className="text-sm text-slate-600 leading-relaxed">{scriptDetail.opening_message}</p>
                        </div>
                      </div>
                    )}

                    {/* System Prompt */}
                    {scriptDetail.system_prompt && (
                      <div className="rounded-xl border border-slate-200 overflow-hidden">
                        <div className="px-4 py-3 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
                          <div className="flex items-center gap-2">
                            <FileText className="w-4 h-4 text-indigo-600" />
                            <span className="text-sm font-semibold text-slate-700">System Prompt</span>
                          </div>
                          <Button
                            variant="ghost"
                            size="sm"
                            className="h-7 text-xs text-slate-500 hover:text-slate-700"
                            onClick={() => copyToClipboard(scriptDetail.system_prompt!, "system")}
                          >
                            {copiedField === "system" ? (
                              <>
                                <Check className="w-3 h-3 mr-1" /> Copied
                              </>
                            ) : (
                              <>
                                <Copy className="w-3 h-3 mr-1" /> Copy
                              </>
                            )}
                          </Button>
                        </div>
                        <div className="p-4 bg-gradient-to-br from-slate-900 to-slate-800 max-h-[400px] overflow-y-auto">
                          <pre className="text-sm text-slate-200 leading-relaxed whitespace-pre-wrap font-mono">
                            {scriptDetail.system_prompt}
                          </pre>
                        </div>
                      </div>
                    )}

                    {/* Tools List */}
                    {scriptDetail.tools && scriptDetail.tools.length > 0 && (
                      <div className="rounded-xl border border-slate-200 overflow-hidden">
                        <div className="px-4 py-3 bg-slate-50 border-b border-slate-200">
                          <div className="flex items-center gap-2">
                            <Wrench className="w-4 h-4 text-indigo-600" />
                            <span className="text-sm font-semibold text-slate-700">Available Tools</span>
                            <span className="ml-2 px-2 py-0.5 rounded-full bg-indigo-100 text-indigo-700 text-xs font-medium">
                              {scriptDetail.tools.length}
                            </span>
                          </div>
                        </div>
                        <div className="p-4 bg-white">
                          <div className="grid grid-cols-2 gap-2">
                            {scriptDetail.tools.map((tool: any, idx: number) => (
                              <div
                                key={idx}
                                className="flex items-center gap-2 p-3 rounded-lg bg-slate-50 border border-slate-100"
                              >
                                <div className="w-8 h-8 rounded-lg bg-emerald-100 flex items-center justify-center flex-shrink-0">
                                  <Wrench className="w-4 h-4 text-emerald-600" />
                                </div>
                                <div className="min-w-0">
                                  <p className="text-sm font-medium text-slate-900 truncate">
                                    {tool.name || tool.type || `Tool ${idx + 1}`}
                                  </p>
                                  {tool.description && (
                                    <p className="text-xs text-slate-500 truncate">{tool.description}</p>
                                  )}
                                </div>
                              </div>
                            ))}
                          </div>
                        </div>
                      </div>
                    )}

                    {/* Voice ID (Compact) */}
                    {scriptDetail.voice?.voice_id && (
                      <div className="flex items-center justify-between p-3 rounded-lg bg-slate-50 border border-slate-200">
                        <div className="flex items-center gap-2">
                          <span className="text-xs font-medium text-slate-500">Voice ID:</span>
                          <code className="text-xs font-mono text-slate-700 bg-white px-2 py-1 rounded border border-slate-200">
                            {scriptDetail.voice.voice_id}
                          </code>
                        </div>
                        <Button
                          variant="ghost"
                          size="sm"
                          className="h-7 text-xs text-slate-500 hover:text-slate-700"
                          onClick={() => copyToClipboard(scriptDetail.voice!.voice_id, "voiceId")}
                        >
                          {copiedField === "voiceId" ? (
                            <>
                              <Check className="w-3 h-3 mr-1" /> Copied
                            </>
                          ) : (
                            <>
                              <Copy className="w-3 h-3 mr-1" /> Copy
                            </>
                          )}
                        </Button>
                      </div>
                    )}

                    {/* Complete JSON Data */}
                    <div className="rounded-xl border-2 border-indigo-200 overflow-hidden">
                      <div className="px-4 py-3 bg-indigo-50 border-b border-indigo-200 flex items-center justify-between">
                        <div className="flex items-center gap-2">
                          <Code className="w-4 h-4 text-indigo-600" />
                          <span className="text-sm font-semibold text-indigo-700">Complete JSON Data</span>
                        </div>
                        <Button
                          variant="ghost"
                          size="sm"
                          className="h-7 text-xs text-indigo-600 hover:text-indigo-700 hover:bg-indigo-100"
                          onClick={() => copyToClipboard(JSON.stringify(scriptDetail, null, 2), "fullJson")}
                        >
                          {copiedField === "fullJson" ? (
                            <>
                              <Check className="w-3 h-3 mr-1" /> Copied
                            </>
                          ) : (
                            <>
                              <Copy className="w-3 h-3 mr-1" /> Copy All
                            </>
                          )}
                        </Button>
                      </div>
                      <div className="p-4 bg-slate-950 max-h-[500px] overflow-y-auto">
                        <pre className="text-sm text-emerald-400 leading-relaxed whitespace-pre-wrap font-mono">
                          {JSON.stringify(scriptDetail, null, 2)}
                        </pre>
                      </div>
                    </div>
                  </>
                )}
              </div>
            </div>
          </>
        ) : (
          <div className="flex-1 flex items-center justify-center">
            <div className="text-center">
              <div className="inline-flex items-center justify-center w-20 h-20 rounded-2xl bg-gradient-to-br from-slate-100 to-slate-50 mb-6">
                <FileText className="w-10 h-10 text-slate-400" />
              </div>
              <h3 className="text-lg font-semibold text-slate-900 mb-2">Select a Script</h3>
              <p className="text-sm text-slate-500 max-w-sm">
                Choose a script from the library to view details and edit
              </p>
            </div>
          </div>
        )}
      </Card>
    </div>
  )
}
