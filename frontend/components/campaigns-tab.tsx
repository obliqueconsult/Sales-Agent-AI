"use client"

import { useState, useEffect } from "react"
import { Card } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Plus, Play, Pause, Megaphone, Calendar, Users, CheckCircle2, Clock } from "lucide-react"
import { apiFetch } from "@/lib/api"

interface CampaignsTabProps {
  backendUrl: string
}

interface Campaign {
  id: number
  name: string
  script_id: string
  status: string
  total_leads: number
  called: number
  successful: number
  scheduled_time?: string
  created_at: string
}

export function CampaignsTab({ backendUrl }: CampaignsTabProps) {
  const [campaigns, setCampaigns] = useState<Campaign[]>([])
  const [isCreating, setIsCreating] = useState(false)
  const [newCampaignName, setNewCampaignName] = useState("")
  const [newCampaignScript, setNewCampaignScript] = useState("english_sales")

  useEffect(() => {
    loadCampaigns()
  }, [backendUrl])

  const loadCampaigns = async () => {
    try {
      const response = await apiFetch(`${backendUrl}/api/campaigns`)
      const data = await response.json()
      setCampaigns(data.campaigns || [])
    } catch (error) {
      console.error("Error loading campaigns:", error)
    }
  }

  const createCampaign = async () => {
    if (!newCampaignName) {
      alert("Please enter a campaign name")
      return
    }

    try {
      const response = await apiFetch(`${backendUrl}/api/campaigns`, {
        method: "POST",
        body: JSON.stringify({
          name: newCampaignName,
          script_id: newCampaignScript,
          customer_ids: [],
        }),
      })

      const result = await response.json()

      if (result.success) {
        alert("Campaign created successfully!")
        setNewCampaignName("")
        setIsCreating(false)
        loadCampaigns()
      } else {
        alert("Error creating campaign")
      }
    } catch (error) {
      alert(`Error: ${error}`)
    }
  }

  const startCampaign = async (campaignId: number) => {
    try {
      const response = await apiFetch(`${backendUrl}/api/campaigns/${campaignId}/start`, {
        method: "POST",
      })

      const result = await response.json()

      if (result.success) {
        alert("Campaign started!")
        loadCampaigns()
      }
    } catch (error) {
      alert(`Error: ${error}`)
    }
  }

  const pauseCampaign = async (campaignId: number) => {
    try {
      const response = await apiFetch(`${backendUrl}/api/campaigns/${campaignId}/pause`, {
        method: "POST",
      })

      const result = await response.json()

      if (result.success) {
        alert("Campaign paused!")
        loadCampaigns()
      }
    } catch (error) {
      alert(`Error: ${error}`)
    }
  }

  const getStatusConfig = (status: string) => {
    switch (status) {
      case "active":
        return { bg: "bg-emerald-50", text: "text-emerald-700", border: "border-emerald-200", icon: Play }
      case "paused":
        return { bg: "bg-amber-50", text: "text-amber-700", border: "border-amber-200", icon: Pause }
      default:
        return { bg: "bg-slate-50", text: "text-slate-700", border: "border-slate-200", icon: Clock }
    }
  }

  return (
    <div className="space-y-6">
      <Card className="p-6 bg-white border-slate-200 shadow-sm rounded-xl">
        {/* Header */}
        <div className="flex items-center justify-between mb-6">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-gradient-to-br from-indigo-500 to-indigo-600 shadow-md shadow-indigo-500/20">
              <Megaphone className="w-5 h-5 text-white" />
            </div>
            <div>
              <h2 className="text-xl font-bold text-slate-900">Campaigns</h2>
              <p className="text-sm text-slate-500">Manage your outbound calling campaigns</p>
            </div>
          </div>
          <Button
            onClick={() => setIsCreating(!isCreating)}
            className="h-10 px-5 bg-gradient-to-r from-indigo-600 to-indigo-500 hover:from-indigo-700 hover:to-indigo-600 text-white font-medium shadow-md shadow-indigo-500/20 transition-all duration-200"
          >
            {isCreating ? (
              "Cancel"
            ) : (
              <>
                <Plus className="w-4 h-4 mr-2" />
                Create Campaign
              </>
            )}
          </Button>
        </div>

        {/* Create Campaign Form */}
        {isCreating && (
          <div className="mb-6 p-5 bg-gradient-to-br from-slate-50 to-indigo-50/30 rounded-xl border border-slate-200 space-y-4">
            <h3 className="text-sm font-semibold text-slate-900">New Campaign</h3>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="space-y-2">
                <Label htmlFor="campaign-name" className="text-sm font-medium text-slate-700">
                  Campaign Name
                </Label>
                <Input
                  id="campaign-name"
                  placeholder="Enter campaign name"
                  value={newCampaignName}
                  onChange={(e) => setNewCampaignName(e.target.value)}
                  className="h-10 bg-white border-slate-200 focus:border-indigo-500 focus:ring-indigo-500/20"
                />
              </div>

              <div className="space-y-2">
                <Label htmlFor="campaign-script" className="text-sm font-medium text-slate-700">
                  Script
                </Label>
                <select
                  id="campaign-script"
                  value={newCampaignScript}
                  onChange={(e) => setNewCampaignScript(e.target.value)}
                  className="flex h-10 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 focus:border-indigo-500"
                >
                  <option value="english_sales">English Sales</option>
                  <option value="arabic_sales">Arabic Sales</option>
                </select>
              </div>
            </div>

            <Button
              onClick={createCampaign}
              className="w-full h-11 bg-gradient-to-r from-indigo-600 to-indigo-500 hover:from-indigo-700 hover:to-indigo-600 text-white font-medium shadow-md shadow-indigo-500/20 transition-all duration-200"
            >
              <Plus className="w-4 h-4 mr-2" />
              Create Campaign
            </Button>
          </div>
        )}

        {/* Campaigns List */}
        <ScrollArea className="h-[550px]">
          {campaigns.length === 0 ? (
            <div className="text-center py-16">
              <div className="inline-flex items-center justify-center w-16 h-16 rounded-2xl bg-gradient-to-br from-slate-100 to-slate-50 mb-4">
                <Megaphone className="w-8 h-8 text-slate-400" />
              </div>
              <p className="text-slate-900 font-medium">No campaigns yet</p>
              <p className="text-sm text-slate-500 mt-1">Create your first campaign to get started</p>
            </div>
          ) : (
            <div className="space-y-3">
              {campaigns.map((campaign) => {
                const statusConfig = getStatusConfig(campaign.status)
                const StatusIcon = statusConfig.icon
                return (
                  <div
                    key={campaign.id}
                    className="p-5 rounded-xl bg-gradient-to-br from-white to-slate-50/50 border border-slate-200 hover:border-slate-300 hover:shadow-md transition-all duration-200"
                  >
                    <div className="flex items-start justify-between mb-4">
                      <div className="flex items-center gap-3">
                        <div className="p-2 rounded-lg bg-indigo-50">
                          <Megaphone className="w-4 h-4 text-indigo-600" />
                        </div>
                        <div>
                          <h3 className="font-semibold text-slate-900">{campaign.name}</h3>
                          <p className="text-sm text-slate-500">Script: {campaign.script_id}</p>
                        </div>
                      </div>
                      <div className="flex items-center gap-2">
                        <span
                          className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium ${statusConfig.bg} ${statusConfig.text} border ${statusConfig.border}`}
                        >
                          <StatusIcon className="w-3 h-3" />
                          {campaign.status}
                        </span>
                        {campaign.status === "draft" || campaign.status === "paused" ? (
                          <Button
                            size="sm"
                            onClick={() => startCampaign(campaign.id)}
                            className="h-8 px-4 bg-gradient-to-r from-emerald-600 to-emerald-500 hover:from-emerald-700 hover:to-emerald-600 text-white font-medium shadow-sm shadow-emerald-500/20 transition-all duration-200"
                          >
                            <Play className="w-3.5 h-3.5 mr-1.5" />
                            Start
                          </Button>
                        ) : (
                          <Button
                            size="sm"
                            onClick={() => pauseCampaign(campaign.id)}
                            className="h-8 px-4 bg-gradient-to-r from-amber-500 to-amber-400 hover:from-amber-600 hover:to-amber-500 text-white font-medium shadow-sm shadow-amber-500/20 transition-all duration-200"
                          >
                            <Pause className="w-3.5 h-3.5 mr-1.5" />
                            Pause
                          </Button>
                        )}
                      </div>
                    </div>

                    {/* Stats Grid */}
                    <div className="grid grid-cols-3 gap-4">
                      <div className="p-3 rounded-lg bg-slate-50 border border-slate-100">
                        <div className="flex items-center gap-2 text-slate-500 mb-1">
                          <Users className="w-3.5 h-3.5" />
                          <span className="text-xs font-medium">Total Leads</span>
                        </div>
                        <div className="text-lg font-bold text-slate-900">{campaign.total_leads}</div>
                      </div>
                      <div className="p-3 rounded-lg bg-slate-50 border border-slate-100">
                        <div className="flex items-center gap-2 text-slate-500 mb-1">
                          <Calendar className="w-3.5 h-3.5" />
                          <span className="text-xs font-medium">Called</span>
                        </div>
                        <div className="text-lg font-bold text-slate-900">{campaign.called}</div>
                      </div>
                      <div className="p-3 rounded-lg bg-slate-50 border border-slate-100">
                        <div className="flex items-center gap-2 text-slate-500 mb-1">
                          <CheckCircle2 className="w-3.5 h-3.5" />
                          <span className="text-xs font-medium">Successful</span>
                        </div>
                        <div className="text-lg font-bold text-emerald-600">{campaign.successful}</div>
                      </div>
                    </div>

                    <div className="flex items-center gap-2 mt-4 pt-3 border-t border-slate-100">
                      <Clock className="w-3.5 h-3.5 text-slate-400" />
                      <span className="text-xs text-slate-500">
                        Created: {new Date(campaign.created_at).toLocaleString()}
                      </span>
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </ScrollArea>
      </Card>
    </div>
  )
}
