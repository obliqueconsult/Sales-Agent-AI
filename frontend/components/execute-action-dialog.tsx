"use client"

import type React from "react"

import { useState } from "react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { useToast } from "@/hooks/use-toast"
import { apiFetch } from "@/lib/api"
import { cn } from "@/lib/utils"
import { Mail, FileText, Phone, AlertTriangle, CheckSquare, MoreHorizontal, Play, Loader2 } from "lucide-react"

type ActionType = "SEND_EMAIL" | "SEND_DOCUMENT" | "FOLLOWUP_CALL" | "ESCALATE" | "CREATE_TASK" | "OTHER"

interface Action {
  id: string
  action_type: ActionType
  title: string
  description?: string
  customer_phone?: string
  customer_name?: string
}

const ACTION_TYPE_CONFIG: Record<
  ActionType,
  { icon: React.ElementType; label: string; color: string; bgColor: string }
> = {
  SEND_EMAIL: { icon: Mail, label: "Send Email", color: "text-blue-600", bgColor: "bg-blue-100" },
  SEND_DOCUMENT: { icon: FileText, label: "Send Document", color: "text-purple-600", bgColor: "bg-purple-100" },
  FOLLOWUP_CALL: { icon: Phone, label: "Follow-up Call", color: "text-emerald-600", bgColor: "bg-emerald-100" },
  ESCALATE: { icon: AlertTriangle, label: "Escalate", color: "text-red-600", bgColor: "bg-red-100" },
  CREATE_TASK: { icon: CheckSquare, label: "Create Task", color: "text-amber-600", bgColor: "bg-amber-100" },
  OTHER: { icon: MoreHorizontal, label: "Other", color: "text-slate-600", bgColor: "bg-slate-100" },
}

interface ExecuteActionDialogProps {
  action: Action | null
  open: boolean
  onOpenChange: (open: boolean) => void
  backendUrl: string
  onExecuted: () => void
}

export function ExecuteActionDialog({ action, open, onOpenChange, backendUrl, onExecuted }: ExecuteActionDialogProps) {
  const { toast } = useToast()
  const [loading, setLoading] = useState(false)
  const [formData, setFormData] = useState<Record<string, string>>({})

  if (!action) return null

  const handleSubmit = async () => {
    setLoading(true)
    try {
      if (backendUrl) {
        await apiFetch(`${backendUrl}/api/actions/${action.id}/execute`, {
          method: "POST",
          body: JSON.stringify(formData),
        })
      }
      toast({ title: "Action executed successfully" })
      onExecuted()
      onOpenChange(false)
    } catch (error) {
      toast({ title: "Failed to execute action", variant: "destructive" })
    } finally {
      setLoading(false)
    }
  }

  const Icon = ACTION_TYPE_CONFIG[action.action_type]?.icon || MoreHorizontal

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Icon className={cn("w-5 h-5", ACTION_TYPE_CONFIG[action.action_type]?.color || "text-slate-600")} />
            Execute: {ACTION_TYPE_CONFIG[action.action_type]?.label || "Action"}
          </DialogTitle>
        </DialogHeader>

        <div className="space-y-4 py-4">
          {action.action_type === "SEND_EMAIL" && (
            <>
              <div>
                <Label>To Email</Label>
                <Input
                  type="email"
                  placeholder="customer@email.com"
                  value={formData.to || ""}
                  onChange={(e) => setFormData({ ...formData, to: e.target.value })}
                />
              </div>
              <div>
                <Label>Subject</Label>
                <Input
                  value={formData.subject || action.title}
                  onChange={(e) => setFormData({ ...formData, subject: e.target.value })}
                />
              </div>
              <div>
                <Label>Body</Label>
                <Textarea
                  rows={5}
                  placeholder="Email body..."
                  value={formData.body || ""}
                  onChange={(e) => setFormData({ ...formData, body: e.target.value })}
                />
              </div>
            </>
          )}

          {action.action_type === "FOLLOWUP_CALL" && (
            <>
              <div>
                <Label>Phone Number</Label>
                <Input
                  type="tel"
                  value={formData.phone || action.customer_phone || ""}
                  onChange={(e) => setFormData({ ...formData, phone: e.target.value })}
                />
              </div>
              <div>
                <Label>Scheduled Time</Label>
                <Input
                  type="datetime-local"
                  value={formData.scheduled_time || ""}
                  onChange={(e) => setFormData({ ...formData, scheduled_time: e.target.value })}
                />
              </div>
              <div>
                <Label>Notes</Label>
                <Textarea
                  rows={3}
                  placeholder="Call notes..."
                  value={formData.notes || ""}
                  onChange={(e) => setFormData({ ...formData, notes: e.target.value })}
                />
              </div>
            </>
          )}

          {action.action_type === "SEND_DOCUMENT" && (
            <>
              <div>
                <Label>Recipient Email</Label>
                <Input
                  type="email"
                  placeholder="customer@email.com"
                  value={formData.email || ""}
                  onChange={(e) => setFormData({ ...formData, email: e.target.value })}
                />
              </div>
              <div>
                <Label>Document Type</Label>
                <Select
                  value={formData.doc_type || ""}
                  onValueChange={(v) => setFormData({ ...formData, doc_type: v })}
                >
                  <SelectTrigger>
                    <SelectValue placeholder="Select document type" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="pricing">Pricing Document</SelectItem>
                    <SelectItem value="brochure">Brochure</SelectItem>
                    <SelectItem value="contract">Contract</SelectItem>
                    <SelectItem value="other">Other</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div>
                <Label>Message</Label>
                <Textarea
                  rows={3}
                  placeholder="Optional message..."
                  value={formData.message || ""}
                  onChange={(e) => setFormData({ ...formData, message: e.target.value })}
                />
              </div>
            </>
          )}

          {action.action_type === "ESCALATE" && (
            <>
              <div>
                <Label>Escalate To</Label>
                <Select
                  value={formData.escalate_to || ""}
                  onValueChange={(v) => setFormData({ ...formData, escalate_to: v })}
                >
                  <SelectTrigger>
                    <SelectValue placeholder="Select team/person" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="manager">Manager</SelectItem>
                    <SelectItem value="support">Support Team</SelectItem>
                    <SelectItem value="sales">Sales Team</SelectItem>
                    <SelectItem value="technical">Technical Team</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div>
                <Label>Urgency</Label>
                <Select value={formData.urgency || ""} onValueChange={(v) => setFormData({ ...formData, urgency: v })}>
                  <SelectTrigger>
                    <SelectValue placeholder="Select urgency" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="low">Low</SelectItem>
                    <SelectItem value="medium">Medium</SelectItem>
                    <SelectItem value="high">High</SelectItem>
                    <SelectItem value="critical">Critical</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div>
                <Label>Details</Label>
                <Textarea
                  rows={4}
                  placeholder="Escalation details..."
                  value={formData.details || action.description || ""}
                  onChange={(e) => setFormData({ ...formData, details: e.target.value })}
                />
              </div>
            </>
          )}

          {(action.action_type === "CREATE_TASK" || action.action_type === "OTHER") && (
            <>
              <div>
                <Label>Task Title</Label>
                <Input
                  value={formData.title || action.title}
                  onChange={(e) => setFormData({ ...formData, title: e.target.value })}
                />
              </div>
              <div>
                <Label>Description</Label>
                <Textarea
                  rows={4}
                  placeholder="Task description..."
                  value={formData.description || action.description || ""}
                  onChange={(e) => setFormData({ ...formData, description: e.target.value })}
                />
              </div>
              <div>
                <Label>Due Date</Label>
                <Input
                  type="datetime-local"
                  value={formData.due_date || ""}
                  onChange={(e) => setFormData({ ...formData, due_date: e.target.value })}
                />
              </div>
            </>
          )}
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button onClick={handleSubmit} disabled={loading}>
            {loading ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Play className="w-4 h-4 mr-2" />}
            Execute
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
