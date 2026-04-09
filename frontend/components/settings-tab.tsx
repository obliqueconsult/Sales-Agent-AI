"use client"

import { useState, useEffect } from "react"
import { Card } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import { apiFetch } from "@/lib/api"

interface SettingsTabProps {
  backendUrl: string
}

interface Settings {
  auto_refresh_interval?: number
  theme?: string
  notification_sound?: boolean
  [key: string]: any
}

export function SettingsTab({ backendUrl }: SettingsTabProps) {
  const [settings, setSettings] = useState<Settings>({
    auto_refresh_interval: 10000,
    theme: "light",
    notification_sound: true,
  })

  useEffect(() => {
    loadSettings()
  }, [backendUrl])

  const loadSettings = async () => {
    try {
      const response = await apiFetch(`${backendUrl}/api/settings`)
      const data = await response.json()
      setSettings(data || {})
    } catch (error) {
      console.error("Error loading settings:", error)
    }
  }

  const saveSettings = async () => {
    try {
      const response = await apiFetch(`${backendUrl}/api/settings`, {
        method: "PUT",
        body: JSON.stringify(settings),
      })
      const result = await response.json()

      if (result.success) {
        alert("Settings saved successfully!")
      } else {
        alert("Error saving settings")
      }
    } catch (error) {
      alert(`Error: ${error}`)
    }
  }

  return (
    <Card className="p-6 bg-white/90 backdrop-blur-sm border-slate-200/80 shadow-sm max-w-2xl">
      <h2 className="text-2xl font-bold mb-6 text-slate-900">Settings</h2>

      <div className="space-y-6">
        <div className="space-y-2">
          <Label htmlFor="refresh-interval" className="text-slate-900 font-medium">
            Auto-Refresh Interval
          </Label>
          <select
            id="refresh-interval"
            value={settings.auto_refresh_interval}
            onChange={(e) => setSettings({ ...settings, auto_refresh_interval: Number.parseInt(e.target.value) })}
            className="flex h-10 w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 ring-offset-background focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2"
          >
            <option value="5000">5 seconds</option>
            <option value="10000">10 seconds</option>
            <option value="30000">30 seconds</option>
            <option value="60000">60 seconds</option>
            <option value="0">Disabled</option>
          </select>
        </div>

        <div className="space-y-2">
          <Label htmlFor="theme" className="text-slate-900 font-medium">
            Theme
          </Label>
          <select
            id="theme"
            value={settings.theme}
            onChange={(e) => setSettings({ ...settings, theme: e.target.value })}
            className="flex h-10 w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 ring-offset-background focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2"
          >
            <option value="light">Light (Default)</option>
            <option value="dark">Dark</option>
          </select>
        </div>

        <div className="space-y-2">
          <Label htmlFor="notification-sound" className="text-slate-900 font-medium">
            Notification Sound
          </Label>
          <select
            id="notification-sound"
            value={settings.notification_sound ? "enabled" : "disabled"}
            onChange={(e) => setSettings({ ...settings, notification_sound: e.target.value === "enabled" })}
            className="flex h-10 w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 ring-offset-background focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2"
          >
            <option value="enabled">Enabled</option>
            <option value="disabled">Disabled</option>
          </select>
        </div>

        <Button
          onClick={saveSettings}
          className="w-full bg-gradient-to-r from-indigo-600 to-blue-600 hover:from-indigo-700 hover:to-blue-700 shadow-md"
        >
          Save Settings
        </Button>
      </div>
    </Card>
  )
}
