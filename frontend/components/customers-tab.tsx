"use client"

import type React from "react"
import { useState, useEffect, useCallback, Component, type ReactNode } from "react"
import { Card } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Checkbox } from "@/components/ui/checkbox"
import { Badge } from "@/components/ui/badge"
import { Progress } from "@/components/ui/progress"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import {
  Upload,
  Phone,
  Trash2,
  Users,
  Search,
  Plus,
  Edit2,
  Clock,
  Calendar,
  Play,
  Loader2,
  ArrowLeft,
  MoreHorizontal,
  FileText,
  PhoneCall,
  CheckCircle2,
  XCircle,
  Timer,
  Pause,
  BarChart3,
  RefreshCw,
  Download,
  UserPlus,
} from "lucide-react"
import { apiFetch } from "@/lib/api"
import { useToast } from "@/hooks/use-toast"
import { getSocket } from "@/lib/socket"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"

// Error Boundary
class ErrorBoundary extends Component<{ children: ReactNode }, { hasError: boolean; error: Error | null }> {
  constructor(props: { children: ReactNode }) {
    super(props)
    this.state = { hasError: false, error: null }
  }

  static getDerivedStateFromError(error: Error) {
    return { hasError: true, error }
  }

  componentDidCatch(error: Error, errorInfo: React.ErrorInfo) {
    console.error("[v0] CustomersTab Error:", error, errorInfo)
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="p-8 bg-red-50 border border-red-200 rounded-lg">
          <h2 className="text-lg font-semibold text-red-700 mb-2">Something went wrong</h2>
          <pre className="text-sm text-red-600 whitespace-pre-wrap">{this.state.error?.message}</pre>
        </div>
      )
    }
    return this.props.children
  }
}

// Types
interface CustomersTabProps {
  backendUrl: string
  scriptId: string
  setScriptId: (id: string) => void
  onCallCustomer: (name: string, phone: string) => void
}

interface CustomerList {
  id: number
  name: string
  description?: string
  language: string
  script_id: string
  script_name?: string
  customer_count: number
  status: string
  created_at: string
}

interface Customer {
  id: number
  name: string
  phone: string
  email?: string
  company?: string
  status: string
  call_count: number
  notes?: string
  language?: string
  list_id?: number | null
  created_at?: string
  updated_at?: string
  last_called_at?: string
}

interface Script {
  script_id: string
  name: string
  description?: string
  language?: string
  voice?: string
  id?: string
  version?: string | number
  voice_id?: string
  role?: string
}

interface Batch {
  batch_id: string
  name: string
  script_id: string
  scheduled_time?: string
  is_immediate: number
  total_calls: number
  completed_calls: number
  successful_calls: number
  failed_calls: number
  status: "pending" | "running" | "completed" | "cancelled"
  created_at: string
  started_at?: string
  completed_at?: string
}

interface BatchCall {
  call_id: string
  customer_name: string
  phone_number: string
  status: "pending" | "calling" | "completed" | "failed" | "cancelled"
  duration?: number
  outcome?: string
  started_at?: string
  completed_at?: string
}

interface BatchStats {
  total_batches: number
  pending_batches: number
  running_batches: number
  completed_batches: number
  pending_calls: number
  calling_calls: number // Added calling_calls for stats
  completed_calls: number
  failed_calls: number
  cancelled_calls: number
}

interface CsvPreview {
  headers: string[]
  rows: string[][]
}

interface CustomerStats {
  total: number
  pending: number
  called: number
  interested: number
  not_interested: number
}

// Constants
const LANGUAGE_FLAGS: Record<string, string> = {
  en: "🇺🇸",
  ar: "🇸🇦",
  ur: "🇵🇰",
  hi: "🇮🇳",
}

const LANGUAGE_NAMES: Record<string, string> = {
  en: "English",
  ar: "Arabic",
  ur: "Urdu",
  hi: "Hindi",
}

const STATUS_COLORS: Record<string, string> = {
  pending: "bg-slate-100 text-slate-700",
  called: "bg-blue-100 text-blue-700",
  interested: "bg-emerald-100 text-emerald-700",
  not_interested: "bg-red-100 text-red-700",
  active: "bg-emerald-100 text-emerald-700",
  inactive: "bg-slate-100 text-slate-600",
}

const BATCH_STATUS_CONFIG: Record<string, { color: string; bgColor: string; icon: React.ReactNode; label: string }> = {
  pending: {
    color: "text-amber-600",
    bgColor: "bg-amber-50 border-amber-200",
    icon: <Clock className="w-4 h-4" />,
    label: "Pending",
  },
  running: {
    color: "text-blue-600",
    bgColor: "bg-blue-50 border-blue-200",
    icon: <Loader2 className="w-4 h-4 animate-spin" />,
    label: "Running",
  },
  completed: {
    color: "text-emerald-600",
    bgColor: "bg-emerald-50 border-emerald-200",
    icon: <CheckCircle2 className="w-4 h-4" />,
    label: "Completed",
  },
  cancelled: {
    color: "text-slate-500",
    bgColor: "bg-slate-50 border-slate-200",
    icon: <XCircle className="w-4 h-4" />,
    label: "Cancelled",
  },
}

export function CustomersTab(props: CustomersTabProps) {
  return (
    <ErrorBoundary>
      <CustomersTabInner {...props} />
    </ErrorBoundary>
  )
}

function CustomersTabInner({ backendUrl, scriptId, setScriptId, onCallCustomer }: CustomersTabProps) {
  const { toast } = useToast()

  // State
  const [activeTab, setActiveTab] = useState<"lists" | "batches">("lists")
  const [lists, setLists] = useState<CustomerList[]>([])
  const [selectedList, setSelectedList] = useState<CustomerList | null>(null)
  const [customers, setCustomers] = useState<Customer[]>([])
  const [selectedCustomerIds, setSelectedCustomerIds] = useState<Set<number>>(new Set())
  const [scripts, setScripts] = useState<Script[]>([])
  const [batches, setBatches] = useState<Batch[]>([])
  const [batchStats, setBatchStats] = useState<BatchStats | null>(null)
  const [customerStats, setCustomerStats] = useState<CustomerStats | null>(null)
  const [allCustomers, setAllCustomers] = useState<Customer[]>([])
  const [unassignedCustomers, setUnassignedCustomers] = useState<Customer[]>([])
  const [isLoadingAllCustomers, setIsLoadingAllCustomers] = useState(false)
  const [isLoadingUnassigned, setIsLoadingUnassigned] = useState(false)
  const [isLoading, setIsLoading] = useState(true)
  const [searchTerm, setSearchTerm] = useState("")
  const [allCustomersSearch, setAllCustomersSearch] = useState("")
  const [unassignedSearch, setUnassignedSearch] = useState("")
  const [selectedUnassignedIds, setSelectedUnassignedIds] = useState<Set<number>>(new Set())

  // Modal states
  const [showCreateListModal, setShowCreateListModal] = useState(false)
  const [showEditListModal, setShowEditListModal] = useState(false)
  const [showUploadCSVModal, setShowUploadCSVModal] = useState(false)
  const [showUploadCustomersModal, setShowUploadCustomersModal] = useState(false)
  const [showCallConfirmModal, setShowCallConfirmModal] = useState(false)
  const [showScheduleModal, setShowScheduleModal] = useState(false)
  const [showAddCustomerModal, setShowAddCustomerModal] = useState(false)
  const [showAllCustomersModal, setShowAllCustomersModal] = useState(false)
  const [showAssignCustomersModal, setShowAssignCustomersModal] = useState(false)
  const [showEditCustomerModal, setShowEditCustomerModal] = useState(false)
  const [showBatchDetailsModal, setShowBatchDetailsModal] = useState(false)
  const [selectedBatch, setSelectedBatch] = useState<Batch | null>(null)
  const [batchCalls, setBatchCalls] = useState<BatchCall[]>([])
  const [isLoadingBatchCalls, setIsLoadingBatchCalls] = useState(false)

  // Form states
  const [listForm, setListForm] = useState({
    name: "",
    description: "",
    language: "en",
    script_id: "",
  })
  const [customerForm, setCustomerForm] = useState({
    name: "",
    phone: "",
    email: "",
    company: "",
  })
  const [editingCustomer, setEditingCustomer] = useState<Customer | null>(null)
  const [editCustomerForm, setEditCustomerForm] = useState({
    name: "",
    phone: "",
    email: "",
    company: "",
    language: "en",
    status: "pending",
    notes: "",
  })
  const [scheduleForm, setScheduleForm] = useState({
    date: "",
    time: "",
    name: "",
  })

  // CSV state
  const [csvFile, setCsvFile] = useState<File | null>(null)
  const [csvPreview, setCsvPreview] = useState<CsvPreview | null>(null)
  const [isUploading, setIsUploading] = useState(false)
  const [globalCsvFile, setGlobalCsvFile] = useState<File | null>(null)
  const [globalCsvPreview, setGlobalCsvPreview] = useState<CsvPreview | null>(null)
  const [isUploadingGlobal, setIsUploadingGlobal] = useState(false)

  // Call state
  const [callMode, setCallMode] = useState<"all" | "selected">("all")
  const [isCalling, setIsCalling] = useState(false)

  const [countdowns, setCountdowns] = useState<Record<string, string>>({})

  // Load lists and scripts
  const loadLists = useCallback(async () => {
    if (!backendUrl) return
    try {
      const res = await apiFetch(`${backendUrl}/api/customer-lists`)
      if (res.ok) {
        const data = await res.json()
        setLists(data.lists || [])
      }
    } catch (error) {
      // Silent fail
    }
  }, [backendUrl])

  const loadScripts = useCallback(async () => {
    if (!backendUrl) return
    try {
      const res = await apiFetch(`${backendUrl}/api/scripts`)
      if (res.ok) {
        const data = await res.json()
        const scriptsArray = Array.isArray(data.scripts) ? data.scripts : Array.isArray(data) ? data : []
        setScripts(scriptsArray)
      }
    } catch (error) {
      // Silent fail
    }
  }, [backendUrl])

  const loadListCustomers = useCallback(
    async (listId: number) => {
      if (!backendUrl) return
      try {
        let res = await apiFetch(`${backendUrl}/api/customer-lists/${listId}/customers`)
        if (!res.ok) {
          res = await apiFetch(`${backendUrl}/api/customer-lists/${listId}`)
        }
        if (res.ok) {
          const data = await res.json()
          setCustomers(data.customers || [])
          setSelectedCustomerIds(new Set())
          if (data.list) {
            setSelectedList(data.list)
          }
        }
      } catch (error) {
        // Silent fail
      }
    },
    [backendUrl],
  )

  const loadBatches = useCallback(async () => {
    if (!backendUrl) return
    try {
      const res = await apiFetch(`${backendUrl}/api/batch-calls`)
      if (res.ok) {
        const data = await res.json()
        setBatches(data.batches || [])
      }
    } catch (error) {
      // Silent fail
    }
  }, [backendUrl])

  const loadBatchStats = useCallback(async () => {
    if (!backendUrl) return
    try {
      const res = await apiFetch(`${backendUrl}/api/batch-calls/stats`)
      if (res.ok) {
        const data = await res.json()
        setBatchStats(data)
      }
    } catch (error) {
      // Silent fail
    }
  }, [backendUrl])

  const loadCustomerStats = useCallback(async () => {
    if (!backendUrl) return
    try {
      const res = await apiFetch(`${backendUrl}/api/customers/stats`)
      if (res.ok) {
        const data = await res.json()
        setCustomerStats(data)
      }
    } catch (error) {
      // Silent fail
    }
  }, [backendUrl])

  const loadAllCustomers = useCallback(async () => {
    if (!backendUrl) return
    setIsLoadingAllCustomers(true)
    try {
      let res = await apiFetch(`${backendUrl}/api/customers`)
      if (!res.ok) {
        res = await apiFetch(`${backendUrl}/customers`)
      }
      if (res.ok) {
        const data = await res.json()
        setAllCustomers(data.customers || [])
      }
    } catch (error) {
      // Silent fail
    } finally {
      setIsLoadingAllCustomers(false)
    }
  }, [backendUrl])

  const loadUnassignedCustomers = useCallback(async () => {
    if (!backendUrl) return
    setIsLoadingUnassigned(true)
    try {
      const res = await apiFetch(`${backendUrl}/api/customers/unassigned`)
      if (res.ok) {
        const data = await res.json()
        setUnassignedCustomers(data.customers || [])
      }
    } catch (error) {
      // Silent fail
    } finally {
      setIsLoadingUnassigned(false)
    }
  }, [backendUrl])

  // Load batch calls for a specific batch
  const loadBatchCalls = useCallback(
    async (batchId: string) => {
      if (!backendUrl) return
      setIsLoadingBatchCalls(true)
      try {
        // Modified API endpoint to get individual batch details including calls
        const res = await apiFetch(`${backendUrl}/api/batch-calls/${batchId}`)
        if (res.ok) {
          const data = await res.json()
          setBatchCalls(data.calls || [])
        } else {
          console.error("Failed to load batch calls:", res.status, await res.text())
          setBatchCalls([])
        }
      } catch (error) {
        console.error("Error loading batch calls:", error)
        setBatchCalls([])
      } finally {
        setIsLoadingBatchCalls(false)
      }
    },
    [backendUrl],
  )

  // Function to handle viewing batch details
  const viewBatchDetails = (batch: Batch) => {
    setSelectedBatch(batch)
    setShowBatchDetailsModal(true)
    loadBatchCalls(batch.batch_id)
  }

  useEffect(() => {
    const init = async () => {
      setIsLoading(true)
      await Promise.all([loadLists(), loadScripts(), loadBatches(), loadBatchStats(), loadCustomerStats()])
      setIsLoading(false)
    }
    init()
  }, [loadLists, loadScripts, loadBatches, loadBatchStats, loadCustomerStats])

  useEffect(() => {
    if (!selectedList) return
    loadUnassignedCustomers()
  }, [selectedList, loadUnassignedCustomers])

  useEffect(() => {
    const interval = setInterval(() => {
      const newCountdowns: Record<string, string> = {}
      batches.forEach((batch) => {
        if (batch.status === "pending" && batch.scheduled_time) {
          const scheduledDate = new Date(batch.scheduled_time)
          const now = new Date()
          const diff = scheduledDate.getTime() - now.getTime()

          if (diff > 0) {
            const hours = Math.floor(diff / (1000 * 60 * 60))
            const minutes = Math.floor((diff % (1000 * 60 * 60)) / (1000 * 60))
            const seconds = Math.floor((diff % (1000 * 60)) / 1000)
            newCountdowns[batch.batch_id] =
              `${hours.toString().padStart(2, "0")}:${minutes.toString().padStart(2, "0")}:${seconds.toString().padStart(2, "0")}`
          } else {
            // Countdown reached zero, refetch batches
            loadBatches()
          }
        }
      })
      setCountdowns(newCountdowns)
    }, 1000)

    return () => clearInterval(interval)
  }, [batches, loadBatches])

  // Socket.IO for real-time updates
  useEffect(() => {
    if (!backendUrl) return

    const socket = getSocket(backendUrl)

    const handleBatchStarted = (data: { batch_id: string; name: string; message: string }) => {
      toast({ title: "Batch Started", description: data.message || `Batch "${data.name}" has started` })
      loadBatches()
      loadBatchStats()
    }

    // Updated handleBatchUpdate to include call_id, customer_name, duration, and outcome
    const handleBatchUpdate = (data: {
      batch_id: string
      call_id: string
      status: string
      customer_name: string
      duration?: number
      outcome?: string
    }) => {
      // Update batches list
      setBatches((prev) =>
        prev.map((b) => {
          if (b.batch_id === data.batch_id) {
            return {
              ...b,
              completed_calls:
                data.status === "completed" || data.status === "failed" ? b.completed_calls + 1 : b.completed_calls,
              successful_calls: data.status === "completed" ? b.successful_calls + 1 : b.successful_calls,
              failed_calls: data.status === "failed" ? b.failed_calls + 1 : b.failed_calls,
            }
          }
          return b
        }),
      )
      if (selectedBatch?.batch_id === data.batch_id) {
        setBatchCalls((prev) =>
          prev.map((call) => {
            if (call.call_id === data.call_id) {
              return {
                ...call,
                status: data.status as BatchCall["status"],
                duration: data.duration,
                outcome: data.outcome,
              }
            }
            return call
          }),
        )
      }
      loadBatchStats()
    }

    const handleBatchComplete = (data: { batch_id: string; status: string }) => {
      toast({ title: "Batch Complete", description: `Batch calls finished with status: ${data.status}` })
      loadBatches()
      loadBatchStats()
      loadCustomerStats()
      if (selectedList) loadListCustomers(selectedList.id)
    }

    const handleCallEnded = () => {
      loadCustomerStats()
      if (selectedList) loadListCustomers(selectedList.id)
      loadLists()
    }

    socket.on("batch_started", handleBatchStarted)
    socket.on("batch_call_update", handleBatchUpdate)
    socket.on("batch_complete", handleBatchComplete)
    socket.on("call_ended", handleCallEnded)

    return () => {
      socket.off("batch_started", handleBatchStarted)
      socket.off("batch_call_update", handleBatchUpdate)
      socket.off("batch_complete", handleBatchComplete)
      socket.off("call_ended", handleCallEnded)
    }
  }, [
    backendUrl,
    toast,
    loadBatches,
    loadBatchStats,
    loadCustomerStats,
    loadListCustomers,
    loadLists,
    selectedBatch,
    selectedList,
    loadBatchCalls,
  ])

  // Create List
  const createList = async () => {
    if (!listForm.name || !listForm.script_id) {
      toast({ title: "Error", description: "Name and script are required", variant: "destructive" })
      return
    }
    try {
      const res = await apiFetch(`${backendUrl}/api/customer-lists`, {
        method: "POST",
        body: JSON.stringify(listForm),
      })
      if (res.ok) {
        toast({ title: "Success", description: "List created" })
        setShowCreateListModal(false)
        setListForm({ name: "", description: "", language: "en", script_id: "" })
        loadLists()
      }
    } catch (error) {
      toast({ title: "Error", description: "Failed to create list", variant: "destructive" })
    }
  }

  // Update List
  const updateList = async () => {
    if (!selectedList) return
    try {
      const res = await apiFetch(`${backendUrl}/api/customer-lists/${selectedList.id}`, {
        method: "PUT",
        body: JSON.stringify(listForm),
      })
      if (res.ok) {
        toast({ title: "Success", description: "List updated" })
        setShowEditListModal(false)
        loadLists()
        if (selectedList) loadListCustomers(selectedList.id)
      }
    } catch (error) {
      toast({ title: "Error", description: "Failed to update list", variant: "destructive" })
    }
  }

  // Delete List
  const deleteList = async (listId: number) => {
    if (!confirm("Delete this list?")) return
    try {
      const res = await apiFetch(`${backendUrl}/api/customer-lists/${listId}`, { method: "DELETE" })
      if (res.ok) {
        toast({ title: "Success", description: "List deleted" })
        loadLists()
      }
    } catch (error) {
      toast({ title: "Error", description: "Failed to delete list", variant: "destructive" })
    }
  }

  // CSV Handling
  const handleFileSelect = (file: File) => {
    setCsvFile(file)
    const reader = new FileReader()
    reader.onload = (e) => {
      const text = e.target?.result as string
      const lines = text.split("\n").filter((l) => l.trim())
      if (lines.length > 0) {
        const headers = lines[0].split(",").map((h) => h.trim())
        const rows = lines.slice(1, 4).map((l) => l.split(",").map((c) => c.trim()))
        setCsvPreview({ headers, rows })
      }
    }
    reader.readAsText(file)
  }

  const handleGlobalFileSelect = (file: File) => {
    setGlobalCsvFile(file)
    const reader = new FileReader()
    reader.onload = (e) => {
      const text = e.target?.result as string
      const lines = text.split("\n").filter((l) => l.trim())
      if (lines.length > 0) {
        const headers = lines[0].split(",").map((h) => h.trim())
        const rows = lines.slice(1, 4).map((l) => l.split(",").map((c) => c.trim()))
        setGlobalCsvPreview({ headers, rows })
      }
    }
    reader.readAsText(file)
  }

  const uploadCSV = async () => {
    if (!csvFile || !selectedList) return
    setIsUploading(true)
    try {
      const formData = new FormData()
      formData.append("file", csvFile)

      const res = await fetch(`${backendUrl}/api/customer-lists/${selectedList.id}/upload`, {
        method: "POST",
        body: formData,
        headers: { "ngrok-skip-browser-warning": "true" },
      })

      const data = await res.json()

      if (res.ok && data.success) {
        toast({ title: "Success", description: `Uploaded ${data.count} customers` })
        setShowUploadCSVModal(false)
        setCsvFile(null)
        setCsvPreview(null)
        if (data.customers) {
          setCustomers(data.customers)
        } else {
          loadListCustomers(selectedList.id)
        }
        loadLists()
        loadCustomerStats()
        loadAllCustomers()
      } else {
        toast({ title: "Error", description: data.error || "Failed to upload CSV", variant: "destructive" })
      }
    } catch (error) {
      toast({ title: "Error", description: "Failed to upload CSV", variant: "destructive" })
    }
    setIsUploading(false)
  }

  const uploadCustomersToDatabase = async () => {
    if (!globalCsvFile || !backendUrl) return
    setIsUploadingGlobal(true)
    try {
      const formData = new FormData()
      formData.append("file", globalCsvFile)

      const res = await fetch(`${backendUrl}/upload-customers`, {
        method: "POST",
        body: formData,
        headers: { "ngrok-skip-browser-warning": "true" },
      })

      const data = await res.json()

      if (res.ok && data.success) {
        toast({ title: "Success", description: `Uploaded ${data.count} customers` })
        setShowUploadCustomersModal(false)
        setGlobalCsvFile(null)
        setGlobalCsvPreview(null)
        setAllCustomers(data.customers || [])
        loadCustomerStats()
        loadUnassignedCustomers()
        loadLists()
      } else {
        toast({ title: "Error", description: data.error || "Failed to upload CSV", variant: "destructive" })
      }
    } catch (error) {
      toast({ title: "Error", description: "Failed to upload CSV", variant: "destructive" })
    }
    setIsUploadingGlobal(false)
  }

  const downloadTemplate = () => {
    if (!backendUrl) return
    window.open(`${backendUrl}/download-template`, "_blank")
  }

  // Add Customer
  const addCustomer = async () => {
    if (!selectedList || !customerForm.name || !customerForm.phone) {
      toast({ title: "Error", description: "Name and phone are required", variant: "destructive" })
      return
    }
    try {
      const createRes = await apiFetch(`${backendUrl}/api/customers`, {
        method: "POST",
        body: JSON.stringify({
          ...customerForm,
          language: selectedList.language,
        }),
      })
      if (createRes.ok) {
        const { customer } = await createRes.json()
        await apiFetch(`${backendUrl}/api/customer-lists/${selectedList.id}/customers`, {
          method: "POST",
          body: JSON.stringify({ customer_ids: [customer.id] }),
        })
        toast({ title: "Success", description: "Customer added to list" })
        setShowAddCustomerModal(false)
        setCustomerForm({ name: "", phone: "", email: "", company: "" })
        loadListCustomers(selectedList.id)
        loadLists()
        loadCustomerStats()
        loadAllCustomers()
      }
    } catch (error) {
      toast({ title: "Error", description: "Failed to add customer", variant: "destructive" })
    }
  }

  // Remove customers from list
  const removeCustomers = async (customerIds: number[]) => {
    if (!selectedList) return
    try {
      const res = await apiFetch(`${backendUrl}/api/customer-lists/${selectedList.id}/customers`, {
        method: "DELETE",
        body: JSON.stringify({ customer_ids: customerIds }),
      })
      if (res.ok) {
        toast({ title: "Success", description: `Removed ${customerIds.length} customer(s)` })
        setSelectedCustomerIds(new Set())
        loadListCustomers(selectedList.id)
        loadLists()
      }
    } catch (error) {
      toast({ title: "Error", description: "Failed to remove customers", variant: "destructive" })
    }
  }

  const openAssignCustomersModal = async () => {
    if (!selectedList) return
    setShowAssignCustomersModal(true)
    setUnassignedSearch("")
    setSelectedUnassignedIds(new Set())
    await loadUnassignedCustomers()
  }

  const assignUnassignedCustomers = async () => {
    if (!selectedList || selectedUnassignedIds.size === 0) return
    try {
      const res = await apiFetch(`${backendUrl}/api/customer-lists/${selectedList.id}/customers`, {
        method: "POST",
        body: JSON.stringify({ customer_ids: Array.from(selectedUnassignedIds) }),
      })
      if (res.ok) {
        toast({ title: "Success", description: "Customers assigned to list" })
        setShowAssignCustomersModal(false)
        setSelectedUnassignedIds(new Set())
        loadListCustomers(selectedList.id)
        loadLists()
        loadUnassignedCustomers()
      }
    } catch (error) {
      toast({ title: "Error", description: "Failed to assign customers", variant: "destructive" })
    }
  }

  const assignCustomersToList = async (listId: number, customerIds: number[]) => {
    if (customerIds.length === 0) return
    try {
      const res = await apiFetch(`${backendUrl}/api/customer-lists/${listId}/customers`, {
        method: "POST",
        body: JSON.stringify({ customer_ids: customerIds }),
      })
      if (res.ok) {
        toast({ title: "Success", description: "Customer assigned to list" })
        loadLists()
        loadAllCustomers()
        loadUnassignedCustomers()
        if (selectedList) loadListCustomers(selectedList.id)
      } else {
        toast({ title: "Error", description: "Failed to assign customer", variant: "destructive" })
      }
    } catch (error) {
      toast({ title: "Error", description: "Failed to assign customer", variant: "destructive" })
    }
  }

  const openEditCustomer = async (customer: Customer) => {
    setShowEditCustomerModal(true)
    setEditingCustomer(customer)
    try {
      const res = await apiFetch(`${backendUrl}/api/customers/${customer.id}`)
      if (res.ok) {
        const data = await res.json()
        const detail = data.customer || customer
        setEditingCustomer(detail)
        setEditCustomerForm({
          name: detail.name || "",
          phone: detail.phone || "",
          email: detail.email || "",
          company: detail.company || "",
          language: detail.language || "en",
          status: detail.status || "pending",
          notes: detail.notes || "",
        })
        return
      }
    } catch (error) {
      // fallback to provided customer
    }
    setEditCustomerForm({
      name: customer.name || "",
      phone: customer.phone || "",
      email: customer.email || "",
      company: customer.company || "",
      language: customer.language || "en",
      status: customer.status || "pending",
      notes: customer.notes || "",
    })
  }

  const updateCustomer = async () => {
    if (!editingCustomer) return
    try {
      const res = await apiFetch(`${backendUrl}/api/customers/${editingCustomer.id}`, {
        method: "PUT",
        body: JSON.stringify(editCustomerForm),
      })
      if (res.ok) {
        toast({ title: "Success", description: "Customer updated" })
        setShowEditCustomerModal(false)
        loadCustomerStats()
        loadAllCustomers()
        if (selectedList) loadListCustomers(selectedList.id)
      } else {
        toast({ title: "Error", description: "Failed to update customer", variant: "destructive" })
      }
    } catch (error) {
      toast({ title: "Error", description: "Failed to update customer", variant: "destructive" })
    }
  }

  const deleteCustomer = async (customerId: number) => {
    if (!confirm("Delete this customer from the database?")) return
    try {
      let res = await apiFetch(`${backendUrl}/api/customers/${customerId}`, { method: "DELETE" })
      if (!res.ok) {
        res = await apiFetch(`${backendUrl}/customers/${customerId}`, { method: "DELETE" })
      }
      if (res.ok) {
        toast({ title: "Success", description: "Customer deleted" })
        loadCustomerStats()
        loadAllCustomers()
        if (selectedList) loadListCustomers(selectedList.id)
      } else {
        toast({ title: "Error", description: "Failed to delete customer", variant: "destructive" })
      }
    } catch (error) {
      toast({ title: "Error", description: "Failed to delete customer", variant: "destructive" })
    }
  }

  const clearAllCustomers = async () => {
    if (!confirm("Clear all customers from the database? This cannot be undone.")) return
    try {
      const res = await apiFetch(`${backendUrl}/api/customers/clear`, { method: "DELETE" })
      if (res.ok) {
        toast({ title: "Success", description: "All customers cleared" })
        setAllCustomers([])
        setCustomers([])
        setUnassignedCustomers([])
        setSelectedCustomerIds(new Set())
        loadLists()
        loadCustomerStats()
      } else {
        toast({ title: "Error", description: "Failed to clear customers", variant: "destructive" })
      }
    } catch (error) {
      toast({ title: "Error", description: "Failed to clear customers", variant: "destructive" })
    }
  }

  const openAllCustomers = async () => {
    setShowAllCustomersModal(true)
    setAllCustomersSearch("")
    await loadAllCustomers()
  }

  // Start Batch Call
  const startBatchCall = async (immediate: boolean) => {
    if (!selectedList) return
    const customerIds = callMode === "all" ? customers.map((c) => c.id) : Array.from(selectedCustomerIds)

    if (customerIds.length === 0) {
      toast({ title: "Error", description: "No customers to call", variant: "destructive" })
      return
    }

    setIsCalling(true)
    try {
      const body: Record<string, unknown> = {
        customer_ids: customerIds,
        script_id: selectedList.script_id,
        name: immediate ? `${selectedList.name} - Immediate` : scheduleForm.name || `${selectedList.name} - Scheduled`,
        is_immediate: immediate,
      }

      if (!immediate && scheduleForm.date && scheduleForm.time) {
        body.scheduled_time = `${scheduleForm.date}T${scheduleForm.time}:00`
      }

      const res = await apiFetch(`${backendUrl}/api/batch-calls`, {
        method: "POST",
        body: JSON.stringify(body),
      })

      if (res.ok) {
        toast({
          title: "Success",
          description: immediate
            ? `Started calling ${customerIds.length} customers`
            : `Scheduled calls for ${customerIds.length} customers`,
        })
        setShowCallConfirmModal(false)
        setShowScheduleModal(false)
        setSelectedCustomerIds(new Set())
        loadBatches()
        loadBatchStats()
      } else {
        const err = await res.json()
        toast({ title: "Error", description: err.error || "Failed to start calls", variant: "destructive" })
      }
    } catch (error) {
      toast({ title: "Error", description: "Failed to start calls", variant: "destructive" })
    }
    setIsCalling(false)
  }

  const cancelBatch = async (batchId: string) => {
    try {
      const res = await apiFetch(`${backendUrl}/api/batch-calls/${batchId}/cancel`, { method: "POST" })
      if (res.ok) {
        toast({ title: "Success", description: "Batch cancelled" })
        loadBatches()
        loadBatchStats()
      }
    } catch (error) {
      toast({ title: "Error", description: "Failed to cancel batch", variant: "destructive" })
    }
  }

  const startBatchNow = async (batchId: string) => {
    try {
      const res = await apiFetch(`${backendUrl}/api/batch-calls/${batchId}/start`, { method: "POST" })
      if (res.ok) {
        toast({ title: "Success", description: "Batch started" })
        loadBatches()
        loadBatchStats()
      }
    } catch (error) {
      toast({ title: "Error", description: "Failed to start batch", variant: "destructive" })
    }
  }

  // Selection handlers
  const toggleCustomerSelection = (id: number) => {
    setSelectedCustomerIds((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const toggleSelectAll = () => {
    if (selectedCustomerIds.size === customers.length) {
      setSelectedCustomerIds(new Set())
    } else {
      setSelectedCustomerIds(new Set(customers.map((c) => c.id)))
    }
  }

  const toggleUnassignedSelection = (id: number) => {
    setSelectedUnassignedIds((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const toggleSelectAllUnassigned = () => {
    if (selectedUnassignedIds.size === unassignedCustomers.length) {
      setSelectedUnassignedIds(new Set())
    } else {
      setSelectedUnassignedIds(new Set(unassignedCustomers.map((c) => c.id)))
    }
  }

  // Filter customers
  const filteredCustomers = customers.filter(
    (c) =>
      c.name.toLowerCase().includes(searchTerm.toLowerCase()) ||
      c.phone.includes(searchTerm) ||
      c.email?.toLowerCase().includes(searchTerm.toLowerCase()),
  )

  const filteredAllCustomers = allCustomers.filter(
    (c) =>
      c.name.toLowerCase().includes(allCustomersSearch.toLowerCase()) ||
      c.phone.includes(allCustomersSearch) ||
      c.email?.toLowerCase().includes(allCustomersSearch.toLowerCase()),
  )

  const filteredUnassignedCustomers = unassignedCustomers.filter(
    (c) =>
      c.name.toLowerCase().includes(unassignedSearch.toLowerCase()) ||
      c.phone.includes(unassignedSearch) ||
      c.email?.toLowerCase().includes(unassignedSearch.toLowerCase()),
  )

  // Get script name
  const getScriptName = (scriptId: string) => {
    const script = scripts.find((s) => String(s.script_id || s.id) === scriptId)
    return script?.name || "Unknown Script"
  }

  const getListName = (listId?: number | null) => {
    if (!listId) return "Unassigned"
    return lists.find((l) => l.id === listId)?.name || `List ${listId}`
  }

  const getSelectedScript = (scriptIdValue: string): Script | undefined => {
    return scripts.find((s) => String(s.script_id || s.id) === scriptIdValue)
  }

  const getListScheduledBatch = (listId: number): Batch | undefined => {
    return batches.find(
      (b) =>
        b.status === "pending" && b.scheduled_time && b.name?.includes(lists.find((l) => l.id === listId)?.name || ""),
    )
  }

  // Check if list has any pending batch (scheduled or immediate)
  const hasScheduledBatch = (listId: number): boolean => {
    const list = lists.find((l) => l.id === listId)
    if (!list) return false
    return batches.some((b) => (b.status === "pending" || b.status === "running") && b.script_id === list.script_id)
  }

  const BatchCard = ({ batch }: { batch: Batch }) => {
    const statusConfig = BATCH_STATUS_CONFIG[batch.status] || BATCH_STATUS_CONFIG.pending
    const progressPercent = batch.total_calls > 0 ? (batch.completed_calls / batch.total_calls) * 100 : 0
    const pendingCalls = batch.total_calls - batch.completed_calls
    const countdown = countdowns[batch.batch_id]

    return (
      <Card className={`p-3 bg-white border-slate-200 shadow-sm hover:shadow-md transition-shadow`}>
        {/* Header */}
        <div className="flex items-start justify-between mb-2">
          <div className="flex items-center gap-2">
            <div
              className={`w-8 h-8 rounded-lg flex items-center justify-center ${
                batch.status === "running"
                  ? "bg-blue-100"
                  : batch.status === "completed"
                    ? "bg-emerald-100"
                    : batch.status === "cancelled"
                      ? "bg-slate-100"
                      : "bg-amber-100"
              }`}
            >
              <FileText
                className={`w-4 h-4 ${
                  batch.status === "running"
                    ? "text-blue-600"
                    : batch.status === "completed"
                      ? "text-emerald-600"
                      : batch.status === "cancelled"
                        ? "text-slate-500"
                        : "text-amber-600"
                }`}
              />
            </div>
            <div className="min-w-0">
              <h3 className="font-semibold text-slate-900 text-sm truncate">{batch.name}</h3>
              <p className="text-xs text-slate-500 truncate">Script: {getScriptName(batch.script_id)}</p>
            </div>
          </div>
          <Badge className={`${statusConfig.bgColor} ${statusConfig.color} border font-medium text-xs px-1.5 py-0.5`}>
            <span className="mr-1">{statusConfig.icon}</span>
            {statusConfig.label}
          </Badge>
        </div>

        {/* Countdown for pending */}
        {batch.status === "pending" && countdown && (
          <div className="mb-2 p-2 bg-amber-50 rounded-md border border-amber-200">
            <div className="flex items-center gap-2 text-amber-700">
              <Timer className="w-3.5 h-3.5" />
              <span className="text-xs font-medium">Starts in:</span>
              <span className="text-sm font-bold font-mono">{countdown}</span>
            </div>
            <p className="text-xs text-amber-600 mt-0.5">{batch.total_calls} calls scheduled</p>
          </div>
        )}

        {/* Progress for running/completed */}
        {(batch.status === "running" || batch.status === "completed") && (
          <div className="mb-2">
            <div className="flex items-center justify-between mb-1">
              <span className="text-xs text-slate-600">Progress</span>
              <span className="text-xs font-semibold text-slate-900">{Math.round(progressPercent)}%</span>
            </div>
            <Progress
              value={progressPercent}
              className={`h-1.5 ${batch.status === "running" ? "[&>div]:bg-blue-500" : "[&>div]:bg-emerald-500"}`}
            />
            <p className="text-xs text-slate-500 mt-1">
              {batch.completed_calls}/{batch.total_calls} calls done
            </p>
          </div>
        )}

        {/* Stats */}
        <div className="grid grid-cols-3 gap-1 mb-2 py-2 border-y border-slate-100">
          <div className="text-center">
            <div className="flex items-center justify-center gap-1 text-emerald-600">
              <CheckCircle2 className="w-3 h-3" />
              <span className="text-xs font-bold">{batch.successful_calls}</span>
            </div>
            <p className="text-xs text-slate-500">Success</p>
          </div>
          <div className="text-center">
            <div className="flex items-center justify-center gap-1 text-red-600">
              <XCircle className="w-3 h-3" />
              <span className="text-xs font-bold">{batch.failed_calls}</span>
            </div>
            <p className="text-xs text-slate-500">Failed</p>
          </div>
          <div className="text-center">
            <div className="flex items-center justify-center gap-1 text-slate-600">
              <Clock className="w-3 h-3" />
              <span className="text-xs font-bold">{pendingCalls}</span>
            </div>
            <p className="text-xs text-slate-500">Pending</p>
          </div>
        </div>

        {/* Actions */}
        <div className="flex items-center gap-1">
          {batch.status === "pending" && (
            <Button
              size="sm"
              onClick={(e) => {
                e.stopPropagation()
                startBatchNow(batch.batch_id)
              }}
              className="h-7 text-xs bg-indigo-600 hover:bg-indigo-700 text-white"
            >
              <Play className="w-3 h-3 mr-1" />
              Start Now
            </Button>
          )}
          {batch.status === "running" && (
            <Button
              size="sm"
              variant="outline"
              onClick={(e) => {
                e.stopPropagation()
                cancelBatch(batch.batch_id)
              }}
              className="h-7 text-xs border-red-200 text-red-600 hover:bg-red-50 bg-transparent"
            >
              <Pause className="w-3 h-3 mr-1" />
              Cancel
            </Button>
          )}
          <Button
            size="sm"
            variant="outline"
            onClick={(e) => {
              e.stopPropagation()
              viewBatchDetails(batch)
            }}
            className="h-7 text-xs border-slate-200 text-slate-700 hover:bg-slate-50 bg-transparent"
          >
            <BarChart3 className="w-3 h-3 mr-1" />
            Details
          </Button>
        </div>
      </Card>
    )
  }

  // Render loading
  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="text-center">
          <Loader2 className="h-8 w-8 animate-spin text-indigo-600 mx-auto mb-3" />
          <p className="text-sm text-slate-500">Loading...</p>
        </div>
      </div>
    )
  }

  const globalModals = (
    <>
      {/* Upload Customers to Database */}
      <Dialog open={showUploadCustomersModal} onOpenChange={setShowUploadCustomersModal}>
        <DialogContent className="sm:max-w-xl bg-white max-h-[85vh] overflow-hidden flex flex-col border-slate-200 shadow-xl">
          <DialogHeader>
            <DialogTitle className="text-slate-900">Upload Customers to Database</DialogTitle>
          </DialogHeader>
          <div className="space-y-4 flex-1 overflow-y-auto">
            <div className="flex items-center justify-between gap-3">
              <p className="text-xs text-slate-500">
                Customers will be added to the database and remain unassigned to any list.
              </p>
              <Button
                variant="outline"
                size="sm"
                onClick={downloadTemplate}
                className="border-slate-200 text-slate-600 hover:bg-slate-50"
              >
                <Download className="h-3.5 w-3.5 mr-1.5" />
                Template
              </Button>
            </div>
            <div
              className="border-2 border-dashed border-slate-300 rounded-xl p-8 text-center cursor-pointer hover:border-indigo-400 hover:bg-indigo-50/50 transition-all bg-slate-50"
              onClick={() => document.getElementById("global-csv-upload")?.click()}
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault()
                const file = e.dataTransfer.files[0]
                if (file) handleGlobalFileSelect(file)
              }}
            >
              <div className="inline-flex items-center justify-center w-14 h-14 rounded-xl bg-slate-200 mb-3">
                <Upload className="h-7 w-7 text-slate-500" />
              </div>
              <p className="text-slate-700 font-medium">Drag & drop CSV file or click to browse</p>
              <p className="text-xs text-slate-500 mt-1">Expected columns: name, phone, email, company, language</p>
              <input
                id="global-csv-upload"
                type="file"
                accept=".csv"
                className="hidden"
                onChange={(e) => e.target.files?.[0] && handleGlobalFileSelect(e.target.files[0])}
              />
            </div>
            {globalCsvPreview && (
              <div className="border border-slate-200 rounded-xl overflow-hidden">
                <div className="bg-slate-50 px-4 py-2.5 border-b border-slate-200 flex items-center gap-2">
                  <FileText className="w-4 h-4 text-slate-500" />
                  <span className="font-medium text-sm text-slate-700">{globalCsvFile?.name}</span>
                </div>
                <div className="overflow-x-auto max-h-48">
                  <Table>
                    <TableHeader>
                      <TableRow className="bg-slate-50">
                        {globalCsvPreview.headers.map((h, i) => (
                          <TableHead key={i} className="text-xs text-slate-600 whitespace-nowrap font-semibold">
                            {h}
                          </TableHead>
                        ))}
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {globalCsvPreview.rows.map((row, i) => (
                        <TableRow key={i} className="bg-white">
                          {row.map((cell, j) => (
                            <TableCell
                              key={j}
                              className="text-xs text-slate-700 whitespace-nowrap max-w-[150px] truncate"
                            >
                              {cell}
                            </TableCell>
                          ))}
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              </div>
            )}
          </div>
          <DialogFooter className="mt-4">
            <Button
              variant="outline"
              onClick={() => {
                setShowUploadCustomersModal(false)
                setGlobalCsvFile(null)
                setGlobalCsvPreview(null)
              }}
              className="bg-white border-slate-200 text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </Button>
            <Button
              onClick={uploadCustomersToDatabase}
              disabled={!globalCsvFile || isUploadingGlobal}
              className="bg-indigo-600 hover:bg-indigo-700 text-white"
            >
              {isUploadingGlobal && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}
              Upload
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* All Customers Modal */}
      <Dialog open={showAllCustomersModal} onOpenChange={setShowAllCustomersModal}>
        <DialogContent className="bg-white border-slate-200 shadow-xl max-w-5xl max-h-[90vh] overflow-hidden flex flex-col">
          <DialogHeader>
            <DialogTitle className="text-slate-900">All Customers</DialogTitle>
          </DialogHeader>
          <div className="flex items-center gap-2 mb-3">
            <div className="relative flex-1">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-slate-400" />
              <Input
                placeholder="Search by name, phone, email..."
                value={allCustomersSearch}
                onChange={(e) => setAllCustomersSearch(e.target.value)}
                className="pl-10 bg-white border-slate-200 text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:ring-indigo-500/20"
              />
            </div>
            <Button
              variant="outline"
              size="sm"
              onClick={loadAllCustomers}
              className="border-slate-200 text-slate-600 hover:bg-slate-50"
            >
              <RefreshCw className="h-4 w-4 mr-2" />
              Refresh
            </Button>
          </div>
          <div className="flex-1 min-h-0 border border-slate-200 rounded-lg overflow-hidden">
            {isLoadingAllCustomers ? (
              <div className="flex items-center justify-center py-8">
                <Loader2 className="w-6 h-6 animate-spin text-slate-400" />
              </div>
            ) : filteredAllCustomers.length === 0 ? (
              <div className="flex items-center justify-center py-8 text-slate-500">No customers found</div>
            ) : (
              <div className="max-h-[420px] overflow-auto">
                <Table className="min-w-[900px]">
                  <TableHeader>
                    <TableRow className="bg-slate-50">
                      <TableHead className="text-slate-600 text-xs">Name</TableHead>
                      <TableHead className="text-slate-600 text-xs">Phone</TableHead>
                      <TableHead className="text-slate-600 text-xs">Email</TableHead>
                      <TableHead className="text-slate-600 text-xs">Company</TableHead>
                      <TableHead className="text-slate-600 text-xs">List</TableHead>
                      <TableHead className="text-slate-600 text-xs">Status</TableHead>
                      <TableHead className="text-slate-600 text-xs">Calls</TableHead>
                      <TableHead className="text-slate-600 text-xs w-12"></TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {filteredAllCustomers.map((customer) => (
                      <TableRow key={customer.id} className="hover:bg-slate-50">
                        <TableCell className="text-sm font-medium text-slate-900">{customer.name}</TableCell>
                        <TableCell className="text-sm text-slate-600 font-mono">{customer.phone}</TableCell>
                        <TableCell className="text-sm text-slate-600">{customer.email || "-"}</TableCell>
                        <TableCell className="text-sm text-slate-600">{customer.company || "-"}</TableCell>
                        <TableCell className="text-sm text-slate-600">{getListName(customer.list_id)}</TableCell>
                        <TableCell>
                          <Badge
                            className={`${STATUS_COLORS[customer.status] || "bg-slate-100 text-slate-700"} border-0 font-medium`}
                          >
                            {customer.status || "pending"}
                          </Badge>
                        </TableCell>
                        <TableCell className="text-sm text-slate-600">{customer.call_count ?? 0}</TableCell>
                        <TableCell>
                          <DropdownMenu>
                            <DropdownMenuTrigger asChild>
                              <Button
                                variant="ghost"
                                size="sm"
                                className="h-8 w-8 p-0 text-slate-500 hover:text-slate-700 hover:bg-slate-100"
                              >
                                <MoreHorizontal className="h-4 w-4" />
                              </Button>
                            </DropdownMenuTrigger>
                            <DropdownMenuContent align="end" className="bg-white border-slate-200 shadow-lg">
                              <DropdownMenuItem
                                onClick={() => openEditCustomer(customer)}
                                className="text-slate-700 hover:bg-slate-50 cursor-pointer"
                              >
                                <Edit2 className="h-4 w-4 mr-2 text-slate-600" />
                                Edit
                              </DropdownMenuItem>
                              {lists.length === 0 ? (
                                <DropdownMenuItem className="text-slate-400 cursor-not-allowed">
                                  No lists available
                                </DropdownMenuItem>
                              ) : (
                                <>
                                  {lists.map((list) => (
                                    <DropdownMenuItem
                                      key={`assign-${customer.id}-${list.id}`}
                                      onClick={() => assignCustomersToList(list.id, [customer.id])}
                                      className="text-slate-700 hover:bg-slate-50 cursor-pointer"
                                    >
                                      <UserPlus className="h-4 w-4 mr-2 text-indigo-600" />
                                      Assign to {list.name}
                                    </DropdownMenuItem>
                                  ))}
                                </>
                              )}
                              <DropdownMenuItem
                                onClick={() => deleteCustomer(customer.id)}
                                className="text-red-700 hover:bg-red-50 cursor-pointer"
                              >
                                <Trash2 className="h-4 w-4 mr-2" />
                                Delete
                              </DropdownMenuItem>
                            </DropdownMenuContent>
                          </DropdownMenu>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            )}
          </div>
          <DialogFooter className="mt-4">
            <Button variant="outline" onClick={() => setShowAllCustomersModal(false)}>
              Close
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Edit Customer Modal */}
      <Dialog
        open={showEditCustomerModal}
        onOpenChange={(open) => {
          setShowEditCustomerModal(open)
          if (!open) setEditingCustomer(null)
        }}
      >
        <DialogContent className="bg-white border-slate-200 shadow-xl">
          <DialogHeader>
            <DialogTitle className="text-slate-900">Edit Customer</DialogTitle>
          </DialogHeader>
          <div className="space-y-4">
            <div>
              <Label className="text-sm font-medium text-slate-700">Name *</Label>
              <Input
                value={editCustomerForm.name}
                onChange={(e) => setEditCustomerForm({ ...editCustomerForm, name: e.target.value })}
                className="mt-1.5 bg-white border-slate-300 text-slate-900 focus:border-indigo-500 focus:ring-indigo-500/20"
              />
            </div>
            <div>
              <Label className="text-sm font-medium text-slate-700">Phone *</Label>
              <Input
                value={editCustomerForm.phone}
                onChange={(e) => setEditCustomerForm({ ...editCustomerForm, phone: e.target.value })}
                className="mt-1.5 bg-white border-slate-300 text-slate-900 focus:border-indigo-500 focus:ring-indigo-500/20"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <Label className="text-sm font-medium text-slate-700">Email</Label>
                <Input
                  value={editCustomerForm.email}
                  onChange={(e) => setEditCustomerForm({ ...editCustomerForm, email: e.target.value })}
                  className="mt-1.5 bg-white border-slate-300 text-slate-900 focus:border-indigo-500 focus:ring-indigo-500/20"
                />
              </div>
              <div>
                <Label className="text-sm font-medium text-slate-700">Company</Label>
                <Input
                  value={editCustomerForm.company}
                  onChange={(e) => setEditCustomerForm({ ...editCustomerForm, company: e.target.value })}
                  className="mt-1.5 bg-white border-slate-300 text-slate-900 focus:border-indigo-500 focus:ring-indigo-500/20"
                />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <Label className="text-sm font-medium text-slate-700">Language</Label>
                <Select
                  value={editCustomerForm.language}
                  onValueChange={(v) => setEditCustomerForm({ ...editCustomerForm, language: v })}
                >
                  <SelectTrigger className="mt-1.5 bg-white border-slate-300 text-slate-900">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent className="bg-white border-slate-200">
                    <SelectItem value="en">ðŸ‡ºðŸ‡¸ English</SelectItem>
                    <SelectItem value="ar">ðŸ‡¸ðŸ‡¦ Arabic</SelectItem>
                    <SelectItem value="ur">ðŸ‡µðŸ‡° Urdu</SelectItem>
                    <SelectItem value="hi">ðŸ‡®ðŸ‡³ Hindi</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div>
                <Label className="text-sm font-medium text-slate-700">Status</Label>
                <Select
                  value={editCustomerForm.status}
                  onValueChange={(v) => setEditCustomerForm({ ...editCustomerForm, status: v })}
                >
                  <SelectTrigger className="mt-1.5 bg-white border-slate-300 text-slate-900">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent className="bg-white border-slate-200">
                    <SelectItem value="pending">Pending</SelectItem>
                    <SelectItem value="called">Called</SelectItem>
                    <SelectItem value="interested">Interested</SelectItem>
                    <SelectItem value="not_interested">Not Interested</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>
            <div>
              <Label className="text-sm font-medium text-slate-700">Notes</Label>
              <Textarea
                value={editCustomerForm.notes}
                onChange={(e) => setEditCustomerForm({ ...editCustomerForm, notes: e.target.value })}
                className="mt-1.5 bg-white border-slate-300 text-slate-900 focus:border-indigo-500 focus:ring-indigo-500/20"
                rows={3}
              />
            </div>
          </div>
          <DialogFooter className="mt-6">
            <Button
              variant="outline"
              onClick={() => setShowEditCustomerModal(false)}
              className="bg-white border-slate-200 text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </Button>
            <Button onClick={updateCustomer} className="bg-indigo-600 hover:bg-indigo-700 text-white">
              Save Changes
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )

  if (selectedList) {
    return (
      <div className="flex flex-col lg:flex-row gap-6 lg:h-[calc(100vh-180px)]">
        {/* Left Panel - List Info & Quick Actions */}
        <div className="w-full lg:w-80 flex-shrink-0">
          <Card className="h-full max-h-[calc(100dvh-140px)] flex flex-col bg-white border-slate-200 shadow-sm overflow-y-auto">
            {/* Header with gradient */}
            <div className="p-5 bg-gradient-to-br from-indigo-600 via-indigo-500 to-cyan-500">
              <Button
                variant="ghost"
                size="sm"
                onClick={() => {
                  setSelectedList(null)
                  setCustomers([])
                  setSelectedCustomerIds(new Set())
                }}
                className="text-white/80 hover:text-white hover:bg-white/20 -ml-2 mb-3"
              >
                <ArrowLeft className="h-4 w-4 mr-1" />
                Back
              </Button>
              <div className="flex items-center gap-3">
                <div className="w-12 h-12 rounded-xl bg-white/20 backdrop-blur flex items-center justify-center">
                  <Users className="w-6 h-6 text-white" />
                </div>
                <div className="flex-1 min-w-0">
                  <h2 className="text-lg font-bold text-white truncate">{selectedList.name}</h2>
                  <p className="text-xs text-indigo-100 truncate">{selectedList.description || "No description"}</p>
                </div>
              </div>
              <div className="flex items-center gap-2 mt-4">
                <span className="px-2.5 py-1 rounded-full bg-white/20 text-white text-xs font-medium backdrop-blur">
                  {LANGUAGE_FLAGS[selectedList.language]}{" "}
                  {LANGUAGE_NAMES[selectedList.language] || selectedList.language}
                </span>
                <span className="px-2.5 py-1 rounded-full bg-white/20 text-white text-xs font-medium backdrop-blur truncate max-w-[120px]">
                  {getScriptName(selectedList.script_id)}
                </span>
              </div>
            </div>

            {/* Stats */}
            <div className="p-4 border-b border-slate-100 bg-slate-50/50">
              <div className="grid grid-cols-2 gap-3">
                <div className="bg-white rounded-xl p-3 border border-slate-200">
                  <div className="flex items-center gap-2 text-slate-500 mb-1">
                    <Users className="w-4 h-4" />
                    <span className="text-xs font-medium">Customers</span>
                  </div>
                  <p className="text-xl font-bold text-slate-900">{customers.length}</p>
                </div>
                <div className="bg-white rounded-xl p-3 border border-slate-200">
                  <div className="flex items-center gap-2 text-slate-500 mb-1">
                    <PhoneCall className="w-4 h-4" />
                    <span className="text-xs font-medium">Selected</span>
                  </div>
                  <p className="text-xl font-bold text-indigo-600">{selectedCustomerIds.size}</p>
                </div>
              </div>
            </div>

            {unassignedCustomers.length > 0 && (
              <div className="mx-4 mt-4 rounded-xl border border-amber-200 bg-amber-50 p-3">
                <p className="text-xs font-medium text-amber-700">
                  {unassignedCustomers.length} customer{unassignedCustomers.length === 1 ? "" : "s"} unassigned
                </p>
                <p className="text-xs text-amber-600 mt-1">Assign them to this list to start calling.</p>
                <Button
                  size="sm"
                  onClick={openAssignCustomersModal}
                  className="mt-2 bg-amber-600 hover:bg-amber-700 text-white"
                >
                  <UserPlus className="h-3.5 w-3.5 mr-1.5" />
                  Add Existing Customers
                </Button>
              </div>
            )}

            {/* Actions */}
            <div className="p-4 space-y-2">
              <Button
                className="w-full justify-start bg-indigo-600 hover:bg-indigo-700 text-white"
                onClick={() => {
                  setCallMode("all")
                  setShowCallConfirmModal(true)
                }}
                disabled={customers.length === 0}
              >
                <Phone className="h-4 w-4 mr-2" />
                Call All Customers
              </Button>
              {selectedCustomerIds.size > 0 && (
                <Button
                  className="w-full justify-start bg-emerald-600 hover:bg-emerald-700 text-white"
                  onClick={() => {
                    setCallMode("selected")
                    setShowCallConfirmModal(true)
                  }}
                >
                  <PhoneCall className="h-4 w-4 mr-2" />
                  Call Selected ({selectedCustomerIds.size})
                </Button>
              )}
              <Button
                variant="outline"
                className="w-full justify-start bg-white border-slate-200 text-slate-700 hover:bg-slate-50"
                onClick={() => setShowUploadCSVModal(true)}
              >
                <Upload className="h-4 w-4 mr-2" />
                Upload CSV
              </Button>
              <Button
                variant="outline"
                className="w-full justify-start bg-white border-slate-200 text-slate-700 hover:bg-slate-50"
                onClick={() => setShowAddCustomerModal(true)}
              >
                <Plus className="h-4 w-4 mr-2" />
                Add Customer
              </Button>
              <Button
                variant="outline"
                className="w-full justify-start bg-white border-slate-200 text-slate-700 hover:bg-slate-50"
                onClick={openAssignCustomersModal}
              >
                <UserPlus className="h-4 w-4 mr-2" />
                Add Existing Customers
                {unassignedCustomers.length > 0 ? ` (${unassignedCustomers.length})` : ""}
              </Button>
              <Button
                variant="outline"
                className="w-full justify-start bg-white border-slate-200 text-slate-700 hover:bg-slate-50"
                onClick={downloadTemplate}
              >
                <Download className="h-4 w-4 mr-2" />
                Download Template
              </Button>
              <Button
                variant="outline"
                className="w-full justify-start bg-white border-red-200 text-red-600 hover:bg-red-50"
                onClick={clearAllCustomers}
              >
                <Trash2 className="h-4 w-4 mr-2" />
                Clear Customers
              </Button>
              <Button
                variant="outline"
                className="w-full justify-start bg-white border-slate-200 text-slate-700 hover:bg-slate-50"
                onClick={() => {
                  setShowEditListModal(true)
                  setListForm({
                    name: selectedList.name,
                    description: selectedList.description || "",
                    language: selectedList.language,
                    script_id: selectedList.script_id,
                  })
                }}
              >
                <Edit2 className="h-4 w-4 mr-2" />
                Edit List
              </Button>
            </div>
          </Card>
        </div>

        {/* Right Panel - Customers Table */}
        <Card className="flex-1 min-w-0 bg-white border-slate-200 shadow-sm overflow-hidden flex flex-col">
          {/* Search Header */}
          <div className="p-4 border-b border-slate-100 bg-gradient-to-r from-slate-50 to-white">
            <div className="flex items-center justify-between">
              <div className="relative flex-1 max-w-md">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-slate-400" />
                <Input
                  placeholder="Search customers by name, phone, email..."
                  value={searchTerm}
                  onChange={(e) => setSearchTerm(e.target.value)}
                  className="pl-10 bg-white border-slate-200 text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:ring-indigo-500/20"
                />
              </div>
              <div className="flex items-center gap-2 flex-wrap justify-end">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setShowUploadCSVModal(true)}
                  className="h-9 text-xs border-slate-200 text-slate-600 hover:bg-slate-50 bg-white"
                >
                  <Upload className="h-3 w-3 mr-1" />
                  Upload CSV
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setShowAddCustomerModal(true)}
                  className="h-9 text-xs border-slate-200 text-slate-600 hover:bg-slate-50 bg-white"
                >
                  <Plus className="h-3 w-3 mr-1" />
                  Add Customer
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={openAssignCustomersModal}
                  className="h-9 text-xs border-slate-200 text-slate-600 hover:bg-slate-50 bg-white"
                >
                  <UserPlus className="h-3 w-3 mr-1" />
                  Assign
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => loadListCustomers(selectedList.id)}
                  className="h-9 text-xs border-slate-200 text-slate-600 hover:bg-slate-50 bg-white"
                >
                  Refresh
                </Button>
                {selectedCustomerIds.size > 0 && (
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => removeCustomers(Array.from(selectedCustomerIds))}
                    className="h-9 text-xs text-red-600 border-red-200 hover:bg-red-50 bg-white"
                  >
                    <Trash2 className="h-3 w-3 mr-1" />
                    Remove ({selectedCustomerIds.size})
                  </Button>
                )}
              </div>
            </div>
          </div>

          {/* Table */}
          <ScrollArea className="max-h-[420px] lg:flex-1 lg:max-h-none">
            <Table>
              <TableHeader className="sticky top-0 bg-slate-50 z-10">
                <TableRow className="border-b border-slate-200 hover:bg-slate-50">
                  <TableHead className="w-12 bg-slate-50">
                    <Checkbox
                      checked={selectedCustomerIds.size === customers.length && customers.length > 0}
                      onCheckedChange={toggleSelectAll}
                      className="border-slate-300 data-[state=checked]:bg-indigo-600 data-[state=checked]:border-indigo-600"
                    />
                  </TableHead>
                  <TableHead className="text-xs font-semibold text-slate-600 uppercase tracking-wider bg-slate-50">
                    Name
                  </TableHead>
                  <TableHead className="text-xs font-semibold text-slate-600 uppercase tracking-wider bg-slate-50">
                    Phone
                  </TableHead>
                  <TableHead className="text-xs font-semibold text-slate-600 uppercase tracking-wider bg-slate-50">
                    Email
                  </TableHead>
                  <TableHead className="text-xs font-semibold text-slate-600 uppercase tracking-wider bg-slate-50">
                    Company
                  </TableHead>
                  <TableHead className="text-xs font-semibold text-slate-600 uppercase tracking-wider bg-slate-50">
                    Status
                  </TableHead>
                  <TableHead className="text-xs font-semibold text-slate-600 uppercase tracking-wider bg-slate-50">
                    Calls
                  </TableHead>
                  <TableHead className="w-16 bg-slate-50"></TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {filteredCustomers.length === 0 ? (
                  <TableRow className="hover:bg-white">
                    <TableCell colSpan={8} className="text-center py-16 bg-white">
                      <div className="inline-flex items-center justify-center w-16 h-16 rounded-2xl bg-slate-100 mb-4">
                        <Users className="h-8 w-8 text-slate-400" />
                      </div>
                      <p className="text-slate-700 font-medium mb-1">No customers yet</p>
                      <p className="text-sm text-slate-500">Upload a CSV or add customers manually</p>
                    </TableCell>
                  </TableRow>
                ) : (
                  filteredCustomers.map((customer) => (
                    <TableRow
                      key={customer.id}
                      className={`border-b border-slate-100 transition-colors ${
                        selectedCustomerIds.has(customer.id) ? "bg-indigo-50/50" : "hover:bg-slate-50 bg-white"
                      }`}
                    >
                      <TableCell>
                        <Checkbox
                          checked={selectedCustomerIds.has(customer.id)}
                          onCheckedChange={() => toggleCustomerSelection(customer.id)}
                          className="border-slate-300 data-[state=checked]:bg-indigo-600 data-[state=checked]:border-indigo-600"
                        />
                      </TableCell>
                      <TableCell className="font-medium text-slate-900">{customer.name}</TableCell>
                      <TableCell className="text-slate-600 font-mono text-sm">{customer.phone}</TableCell>
                      <TableCell className="text-slate-500">{customer.email || "-"}</TableCell>
                      <TableCell className="text-slate-500">{customer.company || "-"}</TableCell>
                      <TableCell>
                        <Badge
                          className={`${STATUS_COLORS[customer.status] || "bg-slate-100 text-slate-700"} border-0 font-medium`}
                        >
                          {customer.status}
                        </Badge>
                      </TableCell>
                      <TableCell>
                        <span className="inline-flex items-center gap-1 text-slate-600">
                          <Phone className="w-3 h-3" />
                          {customer.call_count}
                        </span>
                      </TableCell>
                      <TableCell>
                        <DropdownMenu>
                          <DropdownMenuTrigger asChild>
                            <Button
                              variant="ghost"
                              size="sm"
                              className="h-8 w-8 p-0 text-slate-500 hover:text-slate-700 hover:bg-slate-100"
                            >
                              <MoreHorizontal className="h-4 w-4" />
                            </Button>
                          </DropdownMenuTrigger>
                          <DropdownMenuContent align="end" className="bg-white border-slate-200 shadow-lg">
                            <DropdownMenuItem
                              onClick={() => onCallCustomer(customer.name, customer.phone)}
                              className="text-slate-700 hover:bg-slate-50 cursor-pointer"
                            >
                              <Phone className="h-4 w-4 mr-2 text-indigo-600" />
                              Call Now
                            </DropdownMenuItem>
                            <DropdownMenuItem
                              onClick={() => openEditCustomer(customer)}
                              className="text-slate-700 hover:bg-slate-50 cursor-pointer"
                            >
                              <Edit2 className="h-4 w-4 mr-2 text-slate-600" />
                              Edit
                            </DropdownMenuItem>
                            <DropdownMenuItem
                              onClick={() => removeCustomers([customer.id])}
                              className="text-red-600 hover:bg-red-50 cursor-pointer"
                            >
                              <Trash2 className="h-4 w-4 mr-2" />
                              Remove
                            </DropdownMenuItem>
                            <DropdownMenuItem
                              onClick={() => deleteCustomer(customer.id)}
                              className="text-red-700 hover:bg-red-50 cursor-pointer"
                            >
                              <Trash2 className="h-4 w-4 mr-2" />
                              Delete
                            </DropdownMenuItem>
                          </DropdownMenuContent>
                        </DropdownMenu>
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </ScrollArea>
        </Card>

        {/* Modals for list detail view */}
        {/* Edit List Modal */}
        <Dialog open={showEditListModal} onOpenChange={setShowEditListModal}>
          <DialogContent className="bg-white border-slate-200 shadow-xl">
            <DialogHeader>
              <DialogTitle className="text-slate-900">Edit List</DialogTitle>
            </DialogHeader>
            <div className="space-y-4">
              <div>
                <Label className="text-sm font-medium text-slate-700">Name *</Label>
                <Input
                  value={listForm.name}
                  onChange={(e) => setListForm({ ...listForm, name: e.target.value })}
                  className="mt-1.5 bg-white border-slate-300 text-slate-900 focus:border-indigo-500 focus:ring-indigo-500/20"
                />
              </div>
              <div>
                <Label className="text-sm font-medium text-slate-700">Description</Label>
                <Textarea
                  value={listForm.description}
                  onChange={(e) => setListForm({ ...listForm, description: e.target.value })}
                  className="mt-1.5 bg-white border-slate-300 text-slate-900 focus:border-indigo-500 focus:ring-indigo-500/20"
                  rows={3}
                />
              </div>
              <div>
                <Label className="text-sm font-medium text-slate-700">Language *</Label>
                <Select value={listForm.language} onValueChange={(v) => setListForm({ ...listForm, language: v })}>
                  <SelectTrigger className="mt-1.5 bg-white border-slate-300 text-slate-900">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent className="bg-white border-slate-200">
                    <SelectItem value="en">🇺🇸 English</SelectItem>
                    <SelectItem value="ar">🇸🇦 Arabic</SelectItem>
                    <SelectItem value="ur">🇵🇰 Urdu</SelectItem>
                    <SelectItem value="hi">🇮🇳 Hindi</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div>
                <Label className="text-sm font-medium text-slate-700">Call Script *</Label>
                <Select value={listForm.script_id} onValueChange={(v) => setListForm({ ...listForm, script_id: v })}>
                  <SelectTrigger className="mt-1.5 bg-white border-slate-300 text-slate-900">
                    <SelectValue placeholder="Select script" />
                  </SelectTrigger>
                  <SelectContent className="bg-white border-slate-200">
                    {scripts.map((script) => (
                      <SelectItem
                        key={String(script.script_id || script.id)}
                        value={String(script.script_id || script.id || "")}
                      >
                        {String(script.name || "Unnamed")}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </div>
            <DialogFooter className="mt-6">
              <Button
                variant="outline"
                onClick={() => setShowEditListModal(false)}
                className="bg-white border-slate-200 text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </Button>
              <Button onClick={updateList} className="bg-indigo-600 hover:bg-indigo-700 text-white">
                Save Changes
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>

        {/* Upload CSV Modal */}
        <Dialog open={showUploadCSVModal} onOpenChange={setShowUploadCSVModal}>
          <DialogContent className="sm:max-w-xl bg-white max-h-[85vh] overflow-hidden flex flex-col border-slate-200 shadow-xl">
            <DialogHeader>
              <DialogTitle className="text-slate-900">Upload CSV to {selectedList.name}</DialogTitle>
            </DialogHeader>
            <div className="space-y-4 flex-1 overflow-y-auto">
              <div
                className="border-2 border-dashed border-slate-300 rounded-xl p-8 text-center cursor-pointer hover:border-indigo-400 hover:bg-indigo-50/50 transition-all bg-slate-50"
                onClick={() => document.getElementById("csv-upload")?.click()}
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault()
                  const file = e.dataTransfer.files[0]
                  if (file) handleFileSelect(file)
                }}
              >
                <div className="inline-flex items-center justify-center w-14 h-14 rounded-xl bg-slate-200 mb-3">
                  <Upload className="h-7 w-7 text-slate-500" />
                </div>
                <p className="text-slate-700 font-medium">Drag & drop CSV file or click to browse</p>
                <p className="text-xs text-slate-500 mt-1">Expected columns: name, phone, email, company, notes</p>
                <input
                  id="csv-upload"
                  type="file"
                  accept=".csv"
                  className="hidden"
                  onChange={(e) => e.target.files?.[0] && handleFileSelect(e.target.files[0])}
                />
              </div>
              {csvPreview && (
                <div className="border border-slate-200 rounded-xl overflow-hidden">
                  <div className="bg-slate-50 px-4 py-2.5 border-b border-slate-200 flex items-center gap-2">
                    <FileText className="w-4 h-4 text-slate-500" />
                    <span className="font-medium text-sm text-slate-700">{csvFile?.name}</span>
                  </div>
                  <div className="overflow-x-auto max-h-48">
                    <Table>
                      <TableHeader>
                        <TableRow className="bg-slate-50">
                          {csvPreview.headers.map((h, i) => (
                            <TableHead key={i} className="text-xs text-slate-600 whitespace-nowrap font-semibold">
                              {h}
                            </TableHead>
                          ))}
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {csvPreview.rows.map((row, i) => (
                          <TableRow key={i} className="bg-white">
                            {row.map((cell, j) => (
                              <TableCell
                                key={j}
                                className="text-xs text-slate-700 whitespace-nowrap max-w-[150px] truncate"
                              >
                                {cell}
                              </TableCell>
                            ))}
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                </div>
              )}
            </div>
            <DialogFooter className="mt-4">
              <Button
                variant="outline"
                onClick={() => {
                  setShowUploadCSVModal(false)
                  setCsvFile(null)
                  setCsvPreview(null)
                }}
                className="bg-white border-slate-200 text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </Button>
              <Button
                onClick={uploadCSV}
                disabled={!csvFile || isUploading}
                className="bg-indigo-600 hover:bg-indigo-700 text-white"
              >
                {isUploading && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}
                Upload
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>

        {/* Add Customer Modal */}
        <Dialog open={showAddCustomerModal} onOpenChange={setShowAddCustomerModal}>
          <DialogContent className="bg-white border-slate-200 shadow-xl">
            <DialogHeader>
              <DialogTitle className="text-slate-900">Add Customer</DialogTitle>
            </DialogHeader>
            <div className="space-y-4">
              <div>
                <Label className="text-sm font-medium text-slate-700">Name *</Label>
                <Input
                  value={customerForm.name}
                  onChange={(e) => setCustomerForm({ ...customerForm, name: e.target.value })}
                  className="mt-1.5 bg-white border-slate-300 text-slate-900 focus:border-indigo-500 focus:ring-indigo-500/20"
                  placeholder="John Doe"
                />
              </div>
              <div>
                <Label className="text-sm font-medium text-slate-700">Phone *</Label>
                <Input
                  value={customerForm.phone}
                  onChange={(e) => setCustomerForm({ ...customerForm, phone: e.target.value })}
                  className="mt-1.5 bg-white border-slate-300 text-slate-900 focus:border-indigo-500 focus:ring-indigo-500/20"
                  placeholder="+1234567890"
                />
              </div>
              <div>
                <Label className="text-sm font-medium text-slate-700">Email</Label>
                <Input
                  value={customerForm.email}
                  onChange={(e) => setCustomerForm({ ...customerForm, email: e.target.value })}
                  className="mt-1.5 bg-white border-slate-300 text-slate-900 focus:border-indigo-500 focus:ring-indigo-500/20"
                  placeholder="john@example.com"
                />
              </div>
              <div>
                <Label className="text-sm font-medium text-slate-700">Company</Label>
                <Input
                  value={customerForm.company}
                  onChange={(e) => setCustomerForm({ ...customerForm, company: e.target.value })}
                  className="mt-1.5 bg-white border-slate-300 text-slate-900 focus:border-indigo-500 focus:ring-indigo-500/20"
                  placeholder="Acme Corp"
                />
              </div>
            </div>
            <DialogFooter className="mt-6">
              <Button
                variant="outline"
                onClick={() => setShowAddCustomerModal(false)}
                className="bg-white border-slate-200 text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </Button>
              <Button onClick={addCustomer} className="bg-indigo-600 hover:bg-indigo-700 text-white">
                Add Customer
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>

        {/* Assign Existing Customers Modal */}
        <Dialog open={showAssignCustomersModal} onOpenChange={setShowAssignCustomersModal}>
          <DialogContent className="bg-white border-slate-200 shadow-xl w-[calc(100vw-24px)] sm:max-w-4xl max-h-[90vh] overflow-hidden flex flex-col">
            <DialogHeader className="flex-shrink-0">
              <DialogTitle className="text-slate-900">
                Assign Existing Customers{selectedList ? ` to ${selectedList.name}` : ""}
              </DialogTitle>
            </DialogHeader>
            <div className="flex flex-col gap-3 flex-1 min-h-0">
              <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
                <div className="relative flex-1">
                  <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-slate-400" />
                  <Input
                    placeholder="Search unassigned customers..."
                    value={unassignedSearch}
                    onChange={(e) => setUnassignedSearch(e.target.value)}
                    className="pl-10 bg-white border-slate-200 text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:ring-indigo-500/20"
                  />
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={loadUnassignedCustomers}
                  className="border-slate-200 text-slate-600 hover:bg-slate-50"
                >
                  <RefreshCw className="h-4 w-4 mr-2" />
                  Refresh
                </Button>
              </div>
              <div className="flex-1 min-h-0 border border-slate-200 rounded-lg overflow-hidden">
                {isLoadingUnassigned ? (
                  <div className="flex items-center justify-center py-8">
                    <Loader2 className="w-6 h-6 animate-spin text-slate-400" />
                  </div>
                ) : filteredUnassignedCustomers.length === 0 ? (
                  <div className="flex items-center justify-center py-8 text-slate-500">No unassigned customers</div>
                ) : (
                  <div className="max-h-[55vh] overflow-auto">
                    <Table className="min-w-[800px]">
                      <TableHeader className="sticky top-0 bg-slate-50 z-10">
                        <TableRow className="bg-slate-50">
                          <TableHead className="w-12 bg-slate-50">
                            <Checkbox
                              checked={
                                selectedUnassignedIds.size === unassignedCustomers.length &&
                                unassignedCustomers.length > 0
                              }
                              onCheckedChange={toggleSelectAllUnassigned}
                              className="border-slate-300 data-[state=checked]:bg-indigo-600 data-[state=checked]:border-indigo-600"
                            />
                          </TableHead>
                          <TableHead className="text-slate-600 text-xs">Name</TableHead>
                          <TableHead className="text-slate-600 text-xs">Phone</TableHead>
                          <TableHead className="text-slate-600 text-xs">Email</TableHead>
                          <TableHead className="text-slate-600 text-xs">Company</TableHead>
                          <TableHead className="text-slate-600 text-xs">Status</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {filteredUnassignedCustomers.map((customer) => (
                          <TableRow key={customer.id} className="hover:bg-slate-50">
                            <TableCell>
                              <Checkbox
                                checked={selectedUnassignedIds.has(customer.id)}
                                onCheckedChange={() => toggleUnassignedSelection(customer.id)}
                                className="border-slate-300 data-[state=checked]:bg-indigo-600 data-[state=checked]:border-indigo-600"
                              />
                            </TableCell>
                            <TableCell className="text-sm font-medium text-slate-900">{customer.name}</TableCell>
                            <TableCell className="text-sm text-slate-600 font-mono">{customer.phone}</TableCell>
                            <TableCell className="text-sm text-slate-600">{customer.email || "-"}</TableCell>
                            <TableCell className="text-sm text-slate-600">{customer.company || "-"}</TableCell>
                            <TableCell>
                              <Badge
                                className={`${STATUS_COLORS[customer.status] || "bg-slate-100 text-slate-700"} border-0 font-medium`}
                              >
                                {customer.status || "pending"}
                              </Badge>
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                )}
              </div>
            </div>
            <DialogFooter className="mt-4 flex-shrink-0">
              <Button
                variant="outline"
                onClick={() => setShowAssignCustomersModal(false)}
                className="bg-white border-slate-200 text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </Button>
              <Button
                onClick={assignUnassignedCustomers}
                disabled={selectedUnassignedIds.size === 0}
                className="bg-indigo-600 hover:bg-indigo-700 text-white"
              >
                Assign Selected ({selectedUnassignedIds.size})
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>

        {/* Call Confirm Modal */}
        <Dialog open={showCallConfirmModal} onOpenChange={setShowCallConfirmModal}>
          <DialogContent className="bg-white border-slate-200 shadow-xl">
            <DialogHeader>
              <DialogTitle className="text-slate-900">Start Batch Calls</DialogTitle>
            </DialogHeader>
            <div className="space-y-4">
              <div className="bg-gradient-to-br from-indigo-50 to-slate-50 rounded-xl p-5 space-y-3 border border-indigo-100">
                <div className="flex justify-between items-center">
                  <span className="text-slate-600 text-sm">Customers to call</span>
                  <span className="text-xl font-bold text-indigo-600">
                    {callMode === "all" ? customers.length : selectedCustomerIds.size}
                  </span>
                </div>
                <div className="h-px bg-indigo-200/50" />
                <div className="flex justify-between items-center">
                  <span className="text-slate-600 text-sm">Script</span>
                  <span className="font-semibold text-slate-900">{getScriptName(selectedList.script_id)}</span>
                </div>
              </div>
            </div>
            <DialogFooter className="flex gap-2 mt-6">
              <Button
                variant="outline"
                onClick={() => setShowCallConfirmModal(false)}
                className="bg-white border-slate-200 text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </Button>
              <Button
                variant="outline"
                onClick={() => {
                  setShowCallConfirmModal(false)
                  setShowScheduleModal(true)
                }}
                className="bg-white border-slate-200 text-slate-700 hover:bg-slate-50"
              >
                <Calendar className="h-4 w-4 mr-2" />
                Schedule
              </Button>
              <Button
                onClick={() => startBatchCall(true)}
                disabled={isCalling}
                className="bg-indigo-600 hover:bg-indigo-700 text-white"
              >
                {isCalling && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}
                <Play className="h-4 w-4 mr-2" />
                Call Now
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>

        {/* Schedule Modal */}
        <Dialog open={showScheduleModal} onOpenChange={setShowScheduleModal}>
          <DialogContent className="bg-white border-slate-200 shadow-xl">
            <DialogHeader>
              <DialogTitle className="text-slate-900">Schedule Calls</DialogTitle>
            </DialogHeader>
            <div className="space-y-4">
              <div>
                <Label className="text-sm font-medium text-slate-700">Batch Name</Label>
                <Input
                  placeholder={`${selectedList.name} - Scheduled`}
                  value={scheduleForm.name}
                  onChange={(e) => setScheduleForm({ ...scheduleForm, name: e.target.value })}
                  className="mt-1.5 bg-white border-slate-300 text-slate-900 focus:border-indigo-500 focus:ring-indigo-500/20"
                />
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <Label className="text-sm font-medium text-slate-700">Date *</Label>
                  <Input
                    type="date"
                    value={scheduleForm.date}
                    onChange={(e) => setScheduleForm({ ...scheduleForm, date: e.target.value })}
                    min={new Date().toISOString().split("T")[0]}
                    className="mt-1.5 bg-white border-slate-300 text-slate-900 focus:border-indigo-500 focus:ring-indigo-500/20"
                  />
                </div>
                <div>
                  <Label className="text-sm font-medium text-slate-700">Time *</Label>
                  <Input
                    type="time"
                    value={scheduleForm.time}
                    onChange={(e) => setScheduleForm({ ...scheduleForm, time: e.target.value })}
                    className="mt-1.5 bg-white border-slate-300 text-slate-900 focus:border-indigo-500 focus:ring-indigo-500/20"
                  />
                </div>
              </div>
              <div className="bg-gradient-to-br from-indigo-50 to-slate-50 rounded-xl p-4 space-y-2 border border-indigo-100">
                <div className="flex justify-between text-sm">
                  <span className="text-slate-600">Customers</span>
                  <span className="font-semibold text-slate-900">
                    {callMode === "all" ? customers.length : selectedCustomerIds.size}
                  </span>
                </div>
                <div className="flex justify-between text-sm">
                  <span className="text-slate-600">Script</span>
                  <span className="font-semibold text-slate-900">{getScriptName(selectedList.script_id)}</span>
                </div>
              </div>
            </div>
            <DialogFooter className="mt-6">
              <Button
                variant="outline"
                onClick={() => setShowScheduleModal(false)}
                className="bg-white border-slate-200 text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </Button>
              <Button
                onClick={() => startBatchCall(false)}
                disabled={isCalling || !scheduleForm.date || !scheduleForm.time}
                className="bg-indigo-600 hover:bg-indigo-700 text-white"
              >
                {isCalling && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}
                <Clock className="h-4 w-4 mr-2" />
                Schedule Calls
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>

        {globalModals}
      </div>
    )
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-2xl font-bold text-slate-900">Customers</h2>
          <p className="text-slate-500 text-sm mt-1">Manage customer lists and batch calls</p>
        </div>
        <div className="flex items-center gap-3">
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              loadBatches()
              loadBatchStats()
              loadLists()
              loadCustomerStats()
            }}
            className="border-slate-200 text-slate-600 hover:bg-slate-50"
          >
            <RefreshCw className="h-4 w-4 mr-2" />
            Refresh
          </Button>
          <Button
            onClick={() => setShowCreateListModal(true)}
            className="bg-indigo-600 hover:bg-indigo-700 text-white shadow-lg shadow-indigo-500/20"
          >
            <Plus className="h-4 w-4 mr-2" />
            Create List
          </Button>
        </div>
      </div>

      {/* Customer Stats */}
      {customerStats && (
        <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-4">
          <Card className="p-4 bg-white border-slate-200">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-slate-100 flex items-center justify-center">
                <Users className="w-5 h-5 text-slate-600" />
              </div>
              <div>
                <p className="text-2xl font-bold text-slate-900">{customerStats.total}</p>
                <p className="text-xs text-slate-500">Total Customers</p>
              </div>
            </div>
          </Card>
          <Card className="p-4 bg-white border-slate-200">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-amber-100 flex items-center justify-center">
                <Clock className="w-5 h-5 text-amber-600" />
              </div>
              <div>
                <p className="text-2xl font-bold text-amber-600">{customerStats.pending}</p>
                <p className="text-xs text-slate-500">Pending</p>
              </div>
            </div>
          </Card>
          <Card className="p-4 bg-white border-slate-200">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-blue-100 flex items-center justify-center">
                <PhoneCall className="w-5 h-5 text-blue-600" />
              </div>
              <div>
                <p className="text-2xl font-bold text-blue-600">{customerStats.called}</p>
                <p className="text-xs text-slate-500">Called</p>
              </div>
            </div>
          </Card>
          <Card className="p-4 bg-white border-slate-200">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-emerald-100 flex items-center justify-center">
                <CheckCircle2 className="w-5 h-5 text-emerald-600" />
              </div>
              <div>
                <p className="text-2xl font-bold text-emerald-600">{customerStats.interested}</p>
                <p className="text-xs text-slate-500">Interested</p>
              </div>
            </div>
          </Card>
          <Card className="p-4 bg-white border-slate-200">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-red-100 flex items-center justify-center">
                <XCircle className="w-5 h-5 text-red-600" />
              </div>
              <div>
                <p className="text-2xl font-bold text-red-600">{customerStats.not_interested}</p>
                <p className="text-xs text-slate-500">Not Interested</p>
              </div>
            </div>
          </Card>
        </div>
      )}

      {/* Customer Database Tools */}
      <Card className="p-4 bg-white border-slate-200">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">Customer Database</h3>
            <p className="text-xs text-slate-500">Upload, review, and manage all customers</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => setShowUploadCustomersModal(true)}
              className="border-slate-200 text-slate-700 hover:bg-slate-50"
            >
              <Upload className="h-4 w-4 mr-2" />
              Upload Customers
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={downloadTemplate}
              className="border-slate-200 text-slate-700 hover:bg-slate-50"
            >
              <Download className="h-4 w-4 mr-2" />
              Download Template
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={openAllCustomers}
              className="border-slate-200 text-slate-700 hover:bg-slate-50"
            >
              <Users className="h-4 w-4 mr-2" />
              View All Customers
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={clearAllCustomers}
              className="border-red-200 text-red-600 hover:bg-red-50"
            >
              <Trash2 className="h-4 w-4 mr-2" />
              Clear Customers
            </Button>
          </div>
        </div>
      </Card>

      {/* Stats Summary - Added calling_calls and improved layout to 6 columns */}
      {batchStats && (
        <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4">
          <Card className="p-4 bg-white border-slate-200">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-slate-100 flex items-center justify-center">
                <BarChart3 className="w-5 h-5 text-slate-600" />
              </div>
              <div>
                <p className="text-2xl font-bold text-slate-900">{batchStats.total_batches || 0}</p>
                <p className="text-xs text-slate-500">Total Batches</p>
              </div>
            </div>
          </Card>
          <Card className="p-4 bg-white border-slate-200">
            <div className="flex items-center gap-3">
              <div
                className={`w-10 h-10 rounded-xl flex items-center justify-center ${(batchStats.running_batches || 0) > 0 ? "bg-blue-100 animate-pulse" : "bg-blue-100"}`}
              >
                <Loader2
                  className={`w-5 h-5 text-blue-600 ${(batchStats.running_batches || 0) > 0 ? "animate-spin" : ""}`}
                />
              </div>
              <div>
                <p className="text-2xl font-bold text-blue-600">{batchStats.running_batches || 0}</p>
                <p className="text-xs text-slate-500">Running</p>
              </div>
            </div>
          </Card>
          <Card className="p-4 bg-white border-slate-200">
            <div className="flex items-center gap-3">
              <div
                className={`w-10 h-10 rounded-xl flex items-center justify-center ${(batchStats.calling_calls || 0) > 0 ? "bg-cyan-100 animate-pulse" : "bg-cyan-100"}`}
              >
                <PhoneCall
                  className={`w-5 h-5 text-cyan-600 ${(batchStats.calling_calls || 0) > 0 ? "animate-bounce" : ""}`}
                />
              </div>
              <div>
                <p className="text-2xl font-bold text-cyan-600">{batchStats.calling_calls || 0}</p>
                <p className="text-xs text-slate-500">Calling Now</p>
              </div>
            </div>
          </Card>
          <Card className="p-4 bg-white border-slate-200">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-amber-100 flex items-center justify-center">
                <Clock className="w-5 h-5 text-amber-600" />
              </div>
              <div>
                <p className="text-2xl font-bold text-amber-600">{batchStats.pending_calls || 0}</p>
                <p className="text-xs text-slate-500">Pending Calls</p>
              </div>
            </div>
          </Card>
          <Card className="p-4 bg-white border-slate-200">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-emerald-100 flex items-center justify-center">
                <CheckCircle2 className="w-5 h-5 text-emerald-600" />
              </div>
              <div>
                <p className="text-2xl font-bold text-emerald-600">{batchStats.completed_calls || 0}</p>
                <p className="text-xs text-slate-500">Completed</p>
              </div>
            </div>
          </Card>
          <Card className="p-4 bg-white border-slate-200">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-red-100 flex items-center justify-center">
                <XCircle className="w-5 h-5 text-red-600" />
              </div>
              <div>
                <p className="text-2xl font-bold text-red-600">{batchStats.failed_calls || 0}</p>
                <p className="text-xs text-slate-500">Failed</p>
              </div>
            </div>
          </Card>
        </div>
      )}

      {/* Tabs */}
      <Tabs value={activeTab} onValueChange={(v) => setActiveTab(v as "lists" | "batches")}>
        <TabsList className="bg-slate-100 p-1">
          <TabsTrigger value="lists" className="data-[state=active]:bg-white data-[state=active]:shadow-sm">
            <Users className="w-4 h-4 mr-2" />
            Customer Lists
          </TabsTrigger>
          <TabsTrigger value="batches" className="data-[state=active]:bg-white data-[state=active]:shadow-sm">
            <Phone className="w-4 h-4 mr-2" />
            Batch Calls
            {batches.filter((b) => b.status === "running").length > 0 && (
              <Badge className="ml-2 bg-blue-100 text-blue-700 border-0">
                {batches.filter((b) => b.status === "running").length} active
              </Badge>
            )}
          </TabsTrigger>
        </TabsList>

        {/* Lists Tab - Made list cards more compact */}
        <TabsContent value="lists" className="mt-4">
          {lists.length === 0 ? (
            <Card className="p-12 text-center bg-white border-slate-200 shadow-sm">
              <div className="inline-flex items-center justify-center w-16 h-16 rounded-xl bg-gradient-to-br from-indigo-100 to-slate-100 mb-4">
                <Users className="h-8 w-8 text-indigo-500" />
              </div>
              <h3 className="text-lg font-semibold text-slate-900 mb-1">No lists yet</h3>
              <p className="text-slate-500 mb-4 max-w-sm mx-auto text-sm">
                Create your first customer list to start organizing contacts and trigger batch calls
              </p>
              <Button
                onClick={() => setShowCreateListModal(true)}
                className="bg-indigo-600 hover:bg-indigo-700 text-white shadow-lg shadow-indigo-500/20"
              >
                <Plus className="h-4 w-4 mr-2" />
                Create Your First List
              </Button>
            </Card>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3">
              {lists.map((list) => (
                <Card
                  key={list.id}
                  className="group p-3 cursor-pointer hover:shadow-lg hover:border-indigo-300 transition-all bg-white border-slate-200 shadow-sm overflow-hidden relative"
                  role="button"
                  tabIndex={0}
                  onClick={() => {
                    setSelectedList(list)
                    loadListCustomers(list.id)
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault()
                      setSelectedList(list)
                      loadListCustomers(list.id)
                    }
                  }}
                >
                  <div className="absolute top-0 right-0 w-24 h-24 bg-gradient-to-br from-indigo-500/5 to-cyan-500/5 rounded-full -translate-y-1/2 translate-x-1/2 group-hover:scale-150 transition-transform pointer-events-none" />

                  {hasScheduledBatch(list.id) && (
                    <div className="absolute top-2 right-2 z-10">
                      <div
                        className="w-6 h-6 rounded-full bg-amber-100 border border-amber-300 flex items-center justify-center"
                        title="Scheduled"
                      >
                        <Calendar className="w-3 h-3 text-amber-600" />
                      </div>
                    </div>
                  )}

                  <div className="relative">
                    <div className="flex items-start justify-between mb-2">
                      <div className="flex items-center gap-2">
                        <div className="w-9 h-9 rounded-lg bg-gradient-to-br from-indigo-500 to-cyan-500 flex items-center justify-center shadow-sm shadow-indigo-500/20 flex-shrink-0">
                          <Users className="w-4 h-4 text-white" />
                        </div>
                        <h3 className="font-semibold text-slate-900 group-hover:text-indigo-600 transition-colors text-sm line-clamp-1">
                          {list.name}
                        </h3>
                      </div>
                      <DropdownMenu>
                        <DropdownMenuTrigger asChild>
                          <Button
                            variant="ghost"
                            size="sm"
                            className="h-7 w-7 p-0 text-slate-400 hover:text-slate-700 hover:bg-slate-100 opacity-0 group-hover:opacity-100 transition-opacity"
                            onClick={(e) => e.stopPropagation()}
                          >
                            <MoreHorizontal className="h-4 w-4" />
                          </Button>
                        </DropdownMenuTrigger>
                        <DropdownMenuContent align="end" className="bg-white border-slate-200 shadow-lg">
                          <DropdownMenuItem
                            onClick={(e) => {
                              e.stopPropagation()
                              setSelectedList(list)
                              setListForm({
                                name: list.name,
                                description: list.description || "",
                                language: list.language,
                                script_id: list.script_id,
                              })
                              setShowEditListModal(true)
                            }}
                            className="text-slate-700 hover:bg-slate-50 cursor-pointer"
                          >
                            <Edit2 className="h-4 w-4 mr-2 text-indigo-600" />
                            Edit List
                          </DropdownMenuItem>
                          <DropdownMenuItem
                            onClick={(e) => {
                              e.stopPropagation()
                              deleteList(list.id)
                            }}
                            className="text-red-600 hover:bg-red-50 cursor-pointer"
                          >
                            <Trash2 className="h-4 w-4 mr-2" />
                            Delete List
                          </DropdownMenuItem>
                        </DropdownMenuContent>
                      </DropdownMenu>
                    </div>

                    <p className="text-xs text-slate-500 line-clamp-1 mb-2">{list.description || "No description"}</p>

                    <div className="flex items-center gap-1.5 mb-2 flex-wrap">
                      <Badge variant="outline" className="text-xs px-1.5 py-0 bg-white border-slate-200 text-slate-600">
                        {LANGUAGE_FLAGS[list.language]} {LANGUAGE_NAMES[list.language] || list.language}
                      </Badge>
                      <Badge className="text-xs px-1.5 py-0 bg-indigo-100 text-indigo-700 border-0 truncate max-w-[100px]">
                        <FileText className="h-2.5 w-2.5 mr-0.5" />
                        {getScriptName(list.script_id)}
                      </Badge>
                    </div>

                    <div className="flex items-center justify-between pt-2 border-t border-slate-100">
                      <div className="flex items-center gap-1 text-slate-600">
                        <Users className="w-3.5 h-3.5 text-slate-400" />
                        <span className="text-xs font-semibold">{list.customer_count}</span>
                        <span className="text-xs text-slate-400">customers</span>
                      </div>
                      <Button
                        size="sm"
                        variant="ghost"
                        className="h-6 text-xs text-indigo-600 hover:text-indigo-700 hover:bg-indigo-50 px-2"
                        onClick={(e) => {
                          e.stopPropagation()
                          setSelectedList(list)
                          loadListCustomers(list.id)
                          setCallMode("all")
                          setShowCallConfirmModal(true)
                        }}
                      >
                        <Phone className="h-3 w-3 mr-1" />
                        Call All
                      </Button>
                    </div>
                  </div>
                </Card>
              ))}
            </div>
          )}
        </TabsContent>

        {/* Batches Tab */}
        <TabsContent value="batches" className="mt-6">
          {batches.length === 0 ? (
            <Card className="p-16 text-center bg-white border-slate-200 shadow-sm">
              <div className="inline-flex items-center justify-center w-20 h-20 rounded-2xl bg-gradient-to-br from-blue-100 to-slate-100 mb-6">
                <Phone className="h-10 w-10 text-blue-500" />
              </div>
              <h3 className="text-xl font-semibold text-slate-900 mb-2">No batch calls yet</h3>
              <p className="text-slate-500 mb-6 max-w-sm mx-auto">
                Start by selecting a customer list and triggering a batch call
              </p>
              <Button
                onClick={() => setActiveTab("lists")}
                className="bg-indigo-600 hover:bg-indigo-700 text-white shadow-lg shadow-indigo-500/20"
              >
                <Users className="h-4 w-4 mr-2" />
                View Customer Lists
              </Button>
            </Card>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
              {batches.map((batch) => (
                <BatchCard key={batch.batch_id} batch={batch} />
              ))}
            </div>
          )}
        </TabsContent>
      </Tabs>

      {/* Create List Modal */}
      <Dialog open={showCreateListModal} onOpenChange={setShowCreateListModal}>
        <DialogContent className="bg-white border-slate-200 shadow-xl">
          <DialogHeader>
            <DialogTitle className="text-slate-900">Create New List</DialogTitle>
          </DialogHeader>
          <div className="space-y-4">
            <div>
              <Label className="text-sm font-medium text-slate-700">Name *</Label>
              <Input
                value={listForm.name}
                onChange={(e) => setListForm({ ...listForm, name: e.target.value })}
                placeholder="e.g. VIP Customers"
                className="mt-1.5 bg-white border-slate-300 text-slate-900 focus:border-indigo-500 focus:ring-indigo-500/20"
              />
            </div>
            <div>
              <Label className="text-sm font-medium text-slate-700">Description</Label>
              <Textarea
                value={listForm.description}
                onChange={(e) => setListForm({ ...listForm, description: e.target.value })}
                placeholder="Optional description..."
                className="mt-1.5 bg-white border-slate-300 text-slate-900 focus:border-indigo-500 focus:ring-indigo-500/20"
                rows={3}
              />
            </div>
            <div>
              <Label className="text-sm font-medium text-slate-700">Language *</Label>
              <Select value={listForm.language} onValueChange={(v) => setListForm({ ...listForm, language: v })}>
                <SelectTrigger className="mt-1.5 bg-white border-slate-300 text-slate-900">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent className="bg-white border-slate-200">
                  <SelectItem value="en">🇺🇸 English</SelectItem>
                  <SelectItem value="ar">🇸🇦 Arabic</SelectItem>
                  <SelectItem value="ur">🇵🇰 Urdu</SelectItem>
                  <SelectItem value="hi">🇮🇳 Hindi</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div>
              <Label className="text-sm font-medium text-slate-700">Call Script *</Label>
              <Select value={listForm.script_id} onValueChange={(v) => setListForm({ ...listForm, script_id: v })}>
                <SelectTrigger className="mt-1.5 bg-white border-slate-300 text-slate-900">
                  <SelectValue placeholder="Select a script" />
                </SelectTrigger>
                <SelectContent className="bg-white border-slate-200">
                  {scripts.map((script) => (
                    <SelectItem
                      key={String(script.script_id || script.id)}
                      value={String(script.script_id || script.id || "")}
                    >
                      {String(script.name || "Unnamed")}
                      {typeof script.language === "string" && script.language
                        ? ` (${script.language.toUpperCase()})`
                        : ""}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>
          <DialogFooter className="mt-6">
            <Button
              variant="outline"
              onClick={() => setShowCreateListModal(false)}
              className="bg-white border-slate-200 text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </Button>
            <Button onClick={createList} className="bg-indigo-600 hover:bg-indigo-700 text-white">
              Create List
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Batch Details Modal */}
      <Dialog open={showBatchDetailsModal} onOpenChange={setShowBatchDetailsModal}>
        <DialogContent className="bg-white border-slate-200 shadow-xl max-w-4xl max-h-[90vh] overflow-hidden flex flex-col">
          <DialogHeader>
            <DialogTitle className="text-slate-900">Batch Details</DialogTitle>
          </DialogHeader>
          {selectedBatch && (
            <div className="space-y-4 flex-1 overflow-hidden flex flex-col">
              {/* Header with batch info */}
              <div className="bg-gradient-to-br from-indigo-50 to-slate-50 rounded-xl p-4 border border-indigo-100">
                <div className="flex items-center justify-between">
                  <div>
                    <h3 className="font-semibold text-slate-900">{selectedBatch.name}</h3>
                    <p className="text-sm text-slate-600">Script: {getScriptName(selectedBatch.script_id)}</p>
                  </div>
                  <Badge
                    className={`${BATCH_STATUS_CONFIG[selectedBatch.status]?.bgColor} ${BATCH_STATUS_CONFIG[selectedBatch.status]?.color} border font-medium`}
                  >
                    {BATCH_STATUS_CONFIG[selectedBatch.status]?.icon}
                    <span className="ml-1">{BATCH_STATUS_CONFIG[selectedBatch.status]?.label}</span>
                  </Badge>
                </div>
                {/* Progress bar */}
                <div className="mt-3">
                  <div className="flex justify-between text-xs text-slate-600 mb-1">
                    <span>Progress</span>
                    <span>
                      {selectedBatch.completed_calls}/{selectedBatch.total_calls} calls
                    </span>
                  </div>
                  <Progress
                    value={
                      selectedBatch.total_calls > 0
                        ? (selectedBatch.completed_calls / selectedBatch.total_calls) * 100
                        : 0
                    }
                    className="h-2"
                  />
                </div>
              </div>

              {/* Live stats */}
              <div className="grid grid-cols-4 gap-3">
                <div className="bg-blue-50 border border-blue-200 rounded-lg p-3 text-center">
                  <PhoneCall className="w-4 h-4 text-blue-600 mx-auto mb-1" />
                  <p className="text-lg font-bold text-blue-700">
                    {batchCalls.filter((c) => c.status === "calling").length}
                  </p>
                  <p className="text-xs text-blue-600">Calling</p>
                </div>
                <div className="bg-emerald-50 border border-emerald-200 rounded-lg p-3 text-center">
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 mx-auto mb-1" />
                  <p className="text-lg font-bold text-emerald-700">{selectedBatch.successful_calls}</p>
                  <p className="text-xs text-emerald-600">Completed</p>
                </div>
                <div className="bg-red-50 border border-red-200 rounded-lg p-3 text-center">
                  <XCircle className="w-4 h-4 text-red-600 mx-auto mb-1" />
                  <p className="text-lg font-bold text-red-700">{selectedBatch.failed_calls}</p>
                  <p className="text-xs text-red-600">Failed</p>
                </div>
                <div className="bg-slate-50 border border-slate-200 rounded-lg p-3 text-center">
                  <Clock className="w-4 h-4 text-slate-600 mx-auto mb-1" />
                  <p className="text-lg font-bold text-slate-700">
                    {selectedBatch.total_calls - selectedBatch.completed_calls}
                  </p>
                  <p className="text-xs text-slate-600">Pending</p>
                </div>
              </div>

              {/* Calls table */}
              <div className="flex-1 min-h-0 border border-slate-200 rounded-lg overflow-hidden">
                <div className="bg-slate-50 px-4 py-2 border-b border-slate-200 flex items-center justify-between">
                  <h4 className="text-sm font-medium text-slate-700">Calls</h4>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => loadBatchCalls(selectedBatch.batch_id)}
                    className="h-7 text-xs"
                  >
                    <RefreshCw className="w-3 h-3 mr-1" />
                    Refresh
                  </Button>
                </div>
                <ScrollArea className="h-[300px]">
                  {isLoadingBatchCalls ? (
                    <div className="flex items-center justify-center py-8">
                      <Loader2 className="w-6 h-6 animate-spin text-slate-400" />
                    </div>
                  ) : batchCalls.length === 0 ? (
                    <div className="flex items-center justify-center py-8 text-slate-500">No calls in this batch</div>
                  ) : (
                    <Table>
                      <TableHeader>
                        <TableRow className="bg-slate-50">
                          <TableHead className="text-slate-600 text-xs">Customer</TableHead>
                          <TableHead className="text-slate-600 text-xs">Phone</TableHead>
                          <TableHead className="text-slate-600 text-xs">Status</TableHead>
                          <TableHead className="text-slate-600 text-xs">Duration</TableHead>
                          <TableHead className="text-slate-600 text-xs">Outcome</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {batchCalls.map((call) => {
                          const statusConfig: Record<string, { color: string; bg: string; label: string }> = {
                            pending: { color: "text-slate-600", bg: "bg-slate-100", label: "Pending" },
                            calling: { color: "text-blue-600", bg: "bg-blue-100", label: "Calling" },
                            completed: { color: "text-emerald-600", bg: "bg-emerald-100", label: "Completed" },
                            failed: { color: "text-red-600", bg: "bg-red-100", label: "Failed" },
                            cancelled: { color: "text-slate-500", bg: "bg-slate-100", label: "Cancelled" },
                          }
                          const status = statusConfig[call.status] || statusConfig.pending

                          return (
                            <TableRow key={call.call_id} className="hover:bg-slate-50">
                              <TableCell className="text-sm font-medium text-slate-900">{call.customer_name}</TableCell>
                              <TableCell className="text-sm text-slate-600 font-mono">{call.phone_number}</TableCell>
                              <TableCell>
                                <Badge className={`${status.bg} ${status.color} text-xs font-medium`}>
                                  {call.status === "calling" && <Loader2 className="w-3 h-3 mr-1 animate-spin" />}
                                  {status.label}
                                </Badge>
                              </TableCell>
                              <TableCell className="text-sm text-slate-600">
                                {call.duration ? `${Math.floor(call.duration / 60)}m ${call.duration % 60}s` : "-"}
                              </TableCell>
                              <TableCell>
                                {call.outcome ? (
                                  <Badge
                                    className={`text-xs font-medium ${
                                      call.outcome === "interested"
                                        ? "bg-emerald-100 text-emerald-700"
                                        : call.outcome === "not_interested"
                                          ? "bg-red-100 text-red-700"
                                          : "bg-slate-100 text-slate-600"
                                    }`}
                                  >
                                    {call.outcome.replace(/_/g, " ")}
                                  </Badge>
                                ) : (
                                  <span className="text-slate-400">-</span>
                                )}
                              </TableCell>
                            </TableRow>
                          )
                        })}
                      </TableBody>
                    </Table>
                  )}
                </ScrollArea>
              </div>

              {/* Timestamps */}
              <div className="grid grid-cols-2 gap-3 text-xs">
                {selectedBatch.scheduled_time && (
                  <div className="bg-slate-50 border border-slate-200 rounded-lg p-2">
                    <span className="text-slate-500">Scheduled:</span>{" "}
                    <span className="text-slate-700 font-medium">
                      {new Date(selectedBatch.scheduled_time).toLocaleString()}
                    </span>
                  </div>
                )}
                {selectedBatch.created_at && (
                  <div className="bg-slate-50 border border-slate-200 rounded-lg p-2">
                    <span className="text-slate-500">Created:</span>{" "}
                    <span className="text-slate-700 font-medium">
                      {new Date(selectedBatch.created_at).toLocaleString()}
                    </span>
                  </div>
                )}
              </div>
            </div>
          )}
          <DialogFooter className="mt-4">
            <Button variant="outline" onClick={() => setShowBatchDetailsModal(false)}>
              Close
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {globalModals}
    </div>
  )
}
