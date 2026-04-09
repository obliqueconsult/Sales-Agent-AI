"use client"

import { useState, useCallback, useEffect } from "react"
import { CallInterface } from "@/components/call-interface"
import { ConnectionStatus } from "@/components/connection-status"
import { StatsOverview } from "@/components/stats-overview"
import { CallHistoryTab } from "@/components/call-history-tab"
import { AnalyticsTab } from "@/components/analytics-tab"
import { CustomersTab } from "@/components/customers-tab"
import { CampaignsTab } from "@/components/campaigns-tab"
import { SettingsTab } from "@/components/settings-tab"
import { ReportsTab } from "@/components/reports-tab"
import { ActionsTab } from "@/components/actions-tab"
import { useToast } from "@/hooks/use-toast"
import { useSocket } from "@/hooks/use-socket"
import { useAuth } from "@/components/auth/auth-provider"
import { ProtectedRoute } from "@/components/auth/protected-route"
import { UsersManagement } from "@/components/users/users-management"
import { Card } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Phone,
  BarChart3,
  Users,
  Megaphone,
  Settings,
  UserCog,
  Headphones,
  ChevronRight,
  Zap,
  ClipboardList,
  ListTodo,
} from "lucide-react"
import { cn } from "@/lib/utils"

type TabType =
  | "control"
  | "calls"
  | "analytics"
  | "reports"
  | "actions"
  | "customers"
  | "campaigns"
  | "settings"
  | "users"

const baseNavigation = [
  { id: "control" as TabType, label: "Control Panel", icon: Headphones, description: "Make and manage calls" },
  { id: "calls" as TabType, label: "Call History", icon: Phone, description: "View past conversations" },
  { id: "analytics" as TabType, label: "Analytics", icon: BarChart3, description: "Performance metrics" },
  { id: "reports" as TabType, label: "Reports", icon: ClipboardList, description: "Call reports & actions" },
  { id: "actions" as TabType, label: "Actions", icon: ListTodo, description: "Manage action items" },
  { id: "customers" as TabType, label: "Customers", icon: Users, description: "Customer database" },
  { id: "campaigns" as TabType, label: "Campaigns", icon: Megaphone, description: "Outbound campaigns" },
  { id: "settings" as TabType, label: "Settings", icon: Settings, description: "Configuration" },
]

export default function Home() {
  // const backendUrl = process.env.NEXT_PUBLIC_BACKEND_URL || "https://unoccluded-elizabeth-bumpkinly.ngrok-free.dev"
  const backendUrl = process.env.NEXT_PUBLIC_BACKEND_URL || "https://bipyramidal-sanora-trimly.ngrok-free.dev"
  const defaultScriptId = "oblique_sales_english"
  
  const [customerName, setCustomerName] = useState("")
  const [customerPhone, setCustomerPhone] = useState("")
  const [scriptId, setScriptId] = useState(defaultScriptId)
  const [activeTab, setActiveTab] = useState<TabType>("control")
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [refreshKey, setRefreshKey] = useState(0)
  const [isLoggingOut, setIsLoggingOut] = useState(false)

  const { toast } = useToast()
  const { user, logout } = useAuth()
  const isAdmin = user?.role === "admin"
  const isManager = user?.role === "manager"
  const canViewUsers = isAdmin || isManager
  const navigation = [
    ...baseNavigation,
    ...(canViewUsers
      ? [{ id: "users" as TabType, label: "Users", icon: UserCog, description: "User management" }]
      : []),
  ]

  const handleRefreshNeeded = useCallback(() => {
    setRefreshKey((prev) => prev + 1)
  }, [])

  const { isConnected: socketConnected, activeCalls } = useSocket({
    backendUrl,
    onCallStarted: (data) => {
      toast({
        title: "Call Started",
        description: `Call to ${data.customer_name} (${data.customer_phone}) has started`,
      })
    },
    onCallEnded: (data) => {
      toast({
        title: "Call Ended",
        description: `Call ${data.call_sid.slice(-8)} ended with status: ${data.status}`,
        variant: data.status === "error" ? "destructive" : "default",
      })
    },
    onRefreshNeeded: handleRefreshNeeded,
  })

  const handleLogout = async () => {
    if (isLoggingOut) return
    setIsLoggingOut(true)
    try {
      await logout()
    } catch {
      // ignore logout errors
    } finally {
      setIsLoggingOut(false)
    }
  }

  useEffect(() => {
    if (!canViewUsers && activeTab === "users") {
      setActiveTab("control")
    }
  }, [canViewUsers, activeTab])

  const activeNav = navigation.find((n) => n.id === activeTab)

  return (
    <ProtectedRoute>
      <div className="min-h-screen bg-gradient-to-br from-slate-50 via-white to-indigo-50/30 flex">
        {/* Sidebar Navigation */}
        <aside
          className={cn(
            "fixed left-0 top-0 h-full bg-white border-r border-slate-200/80 flex flex-col z-50 transition-all duration-300",
            sidebarCollapsed ? "w-[72px]" : "w-64",
          )}
        >
          {/* Logo */}
          <div className="h-16 flex items-center px-4 border-b border-slate-100">
            <div className="flex items-center gap-3">
              <div className="flex items-center justify-center w-10 h-10 rounded-xl bg-gradient-to-br from-indigo-500 to-cyan-500 shadow-md flex-shrink-0">
                <Zap className="w-5 h-5 text-white" />
              </div>
              {!sidebarCollapsed && (
                <div>
                  <h1 className="text-lg font-bold text-slate-900">Voxa</h1>
                  <p className="text-[10px] text-slate-500 -mt-0.5">Voice AI Platform</p>
                </div>
              )}
            </div>
          </div>

          {/* Navigation Menu */}
          <nav className="flex-1 p-3 space-y-1 overflow-y-auto">
            {navigation.map((item) => {
              const Icon = item.icon
              const isActive = activeTab === item.id
              return (
                <button
                  key={item.id}
                  onClick={() => setActiveTab(item.id)}
                  className={cn(
                    "w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-left transition-all group",
                    isActive
                      ? "bg-gradient-to-r from-indigo-500 to-cyan-500 text-white shadow-md shadow-indigo-500/25"
                      : "text-slate-600 hover:bg-slate-100 hover:text-slate-900",
                  )}
                >
                  <Icon
                    className={cn(
                      "w-5 h-5 flex-shrink-0",
                      isActive ? "text-white" : "text-slate-500 group-hover:text-slate-700",
                    )}
                  />
                  {!sidebarCollapsed && (
                    <>
                      <div className="flex-1 min-w-0">
                        <p className={cn("text-sm font-medium truncate", isActive ? "text-white" : "text-slate-700")}>
                          {item.label}
                        </p>
                        <p className={cn("text-[10px] truncate", isActive ? "text-white/70" : "text-slate-400")}>
                          {item.description}
                        </p>
                      </div>
                      {isActive && <ChevronRight className="w-4 h-4 text-white/70" />}
                    </>
                  )}
                </button>
              )
            })}
          </nav>

          {/* Sidebar Footer */}
          <div className="p-3 border-t border-slate-100">
            <button
              onClick={() => setSidebarCollapsed(!sidebarCollapsed)}
              className="w-full flex items-center justify-center gap-2 px-3 py-2 text-xs font-medium text-slate-500 hover:text-slate-700 hover:bg-slate-50 rounded-lg transition-colors"
            >
              <ChevronRight className={cn("w-4 h-4 transition-transform", sidebarCollapsed ? "" : "rotate-180")} />
              {!sidebarCollapsed && <span>Collapse</span>}
            </button>
          </div>
        </aside>

        {/* Main Content Area */}
        <div className={cn("flex-1 transition-all duration-300", sidebarCollapsed ? "ml-[72px]" : "ml-64")}>
          {/* Top Header */}
          <header className="sticky top-0 z-40 h-16 bg-white/80 backdrop-blur-xl border-b border-slate-200/80 flex items-center justify-between px-6">
            <div>
            <h2 className="text-lg font-semibold text-slate-900">
              {activeNav?.label || "Dashboard"}
            </h2>
            <p className="text-xs text-slate-500">{activeNav?.description || ""}</p>
          </div>

            <div className="flex items-center gap-4">
              {activeCalls > 0 && (
                <div className="flex items-center gap-2 px-3 py-1.5 bg-emerald-50 border border-emerald-200 rounded-lg">
                  <span className="relative flex h-2 w-2">
                    <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75" />
                    <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500" />
                  </span>
                  <span className="text-sm font-semibold text-emerald-700">{activeCalls} Active</span>
                </div>
              )}

              <div className="flex items-center gap-2">
                <span
                  className={cn("w-2 h-2 rounded-full", socketConnected ? "bg-emerald-500" : "bg-red-500")}
                  title={socketConnected ? "Real-time connected" : "Real-time disconnected"}
                />
                <ConnectionStatus backendUrl={backendUrl} />
              </div>

              <div className="flex items-center gap-2">
                <div className="px-3 py-1.5 bg-slate-100 border border-slate-200 rounded-lg text-sm text-slate-700">
                  {user?.full_name || user?.email || "Authenticated"}
                </div>
                <button
                  onClick={handleLogout}
                  disabled={isLoggingOut}
                  className="h-9 px-3 rounded-lg border border-slate-200 text-sm font-medium text-slate-600 hover:text-slate-900 hover:border-slate-300 transition-colors disabled:opacity-60 disabled:cursor-not-allowed"
                >
                  {isLoggingOut ? "Signing out..." : "Logout"}
                </button>
              </div>
            </div>
          </header>

          {/* Page Content */}
          <main className="p-6 space-y-6">
            {activeTab === "control" && (
              <>
                <StatsOverview backendUrl={backendUrl} key={`stats-${refreshKey}`} />
                <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
                  <div className="lg:col-span-2">
                    <CallInterface
                      backendUrl={backendUrl}
                      customerName={customerName}
                      customerPhone={customerPhone}
                      scriptId={scriptId}
                    />
                  </div>
                  <div>
                    <Card className="p-5 bg-white border-slate-200/80 shadow-sm rounded-xl">
                      <h3 className="text-sm font-semibold text-slate-900 mb-4">Call Configuration</h3>
                      <div className="space-y-4">
                        <div className="space-y-1.5">
                          <Label className="text-xs font-medium text-slate-600">Customer Name</Label>
                          <Input
                            placeholder="Enter customer name"
                            value={customerName}
                            onChange={(e) => setCustomerName(e.target.value)}
                            className="h-9 bg-white border-slate-300 text-slate-900 placeholder:text-slate-400 text-sm rounded-lg focus:border-indigo-500 focus:ring-indigo-500/20"
                          />
                        </div>
                        <div className="space-y-1.5">
                          <Label className="text-xs font-medium text-slate-600">Phone Number</Label>
                          <Input
                            type="tel"
                            placeholder="+1234567890"
                            value={customerPhone}
                            onChange={(e) => setCustomerPhone(e.target.value)}
                            className="w-full h-9 px-3 bg-white border border-slate-300 rounded-lg text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 focus:border-indigo-500"
                          />
                        </div>
                      </div>
                    </Card>
                  </div>
                </div>
              </>
            )}

            {activeTab === "calls" && <CallHistoryTab backendUrl={backendUrl} key={`calls-${refreshKey}`} />}
            {activeTab === "analytics" && <AnalyticsTab backendUrl={backendUrl} key={`analytics-${refreshKey}`} />}
            {activeTab === "reports" && <ReportsTab backendUrl={backendUrl} key={`reports-${refreshKey}`} />}
            {activeTab === "actions" && <ActionsTab backendUrl={backendUrl} key={`actions-${refreshKey}`} />}
            {activeTab === "customers" && (
              <CustomersTab
                backendUrl={backendUrl}
                scriptId={scriptId}
                setScriptId={setScriptId}
                onCallCustomer={(name, phone) => {
                  setCustomerName(name)
                  setCustomerPhone(phone)
                  setActiveTab("control")
                }}
              />
            )}
            {activeTab === "campaigns" && <CampaignsTab backendUrl={backendUrl} />}
            {activeTab === "settings" && <SettingsTab backendUrl={backendUrl} />}
            {activeTab === "users" && canViewUsers && <UsersManagement />}
          </main>
        </div>

      </div>
    </ProtectedRoute>
  )
}
