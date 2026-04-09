import type { Lead, LeadStatus } from "@/types/lead"

export interface CallQueueItem {
  lead: Lead
  priority: number
  scheduledFor: Date
  attempts: number
  maxAttempts: number
  campaign_id?: string
}

export interface CallingCampaign {
  id: string
  name: string
  status: "active" | "paused" | "completed"
  filters: {
    statuses?: LeadStatus[]
    sources?: string[]
    tags?: string[]
    scoreMin?: number
    scoreMax?: number
  }
  schedule: {
    daysOfWeek: number[] // 0-6, Sunday-Saturday
    startTime: string // HH:mm format
    endTime: string // HH:mm format
  }
  callSettings: {
    maxAttemptsPerLead: number
    retryDelayMinutes: number
    script_id?: string
  }
  stats: {
    totalLeads: number
    called: number
    successful: number
    failed: number
    pending: number
  }
  createdAt: Date
  updatedAt: Date
}

export class AutoCallerQueue {
  private queue: CallQueueItem[] = []
  private isRunning = false
  private currentCall: CallQueueItem | null = null

  addToQueue(lead: Lead, campaign?: CallingCampaign): void {
    const priority = this.calculatePriority(lead)
    const scheduledFor = campaign ? this.getNextScheduledTime(campaign.schedule) : new Date()

    const queueItem: CallQueueItem = {
      lead,
      priority,
      scheduledFor,
      attempts: 0,
      maxAttempts: campaign?.callSettings.maxAttemptsPerLead || 3,
      campaign_id: campaign?.id,
    }

    this.queue.push(queueItem)
    this.sortQueue()
  }

  private calculatePriority(lead: Lead): number {
    let priority = 50 // Base priority

    // Higher priority for leads with higher scores
    priority += lead.score || 0

    // Increase priority based on status
    if (lead.status === "new") priority += 20
    if (lead.status === "contacted") priority += 10
    if (lead.status === "qualified") priority += 30

    // Decrease priority for leads attempted recently
    if (lead.last_contacted) {
      const daysSinceContact = Math.floor(
        (Date.now() - new Date(lead.last_contacted).getTime()) / (1000 * 60 * 60 * 24),
      )
      if (daysSinceContact < 1) priority -= 30
      else if (daysSinceContact < 7) priority -= 10
    }

    return Math.max(0, Math.min(100, priority))
  }

  private getNextScheduledTime(schedule: CallingCampaign["schedule"]): Date {
    const now = new Date()
    const currentDay = now.getDay()
    const currentTime = `${now.getHours().toString().padStart(2, "0")}:${now.getMinutes().toString().padStart(2, "0")}`

    // Check if current time is within schedule today
    if (
      schedule.daysOfWeek.includes(currentDay) &&
      currentTime >= schedule.startTime &&
      currentTime <= schedule.endTime
    ) {
      return now // Can call now
    }

    // Find next available day
    for (let i = 1; i <= 7; i++) {
      const nextDay = (currentDay + i) % 7
      if (schedule.daysOfWeek.includes(nextDay)) {
        const nextDate = new Date(now)
        nextDate.setDate(nextDate.getDate() + i)
        const [hours, minutes] = schedule.startTime.split(":").map(Number)
        nextDate.setHours(hours, minutes, 0, 0)
        return nextDate
      }
    }

    return now // Fallback
  }

  private sortQueue(): void {
    this.queue.sort((a, b) => {
      // First by scheduled time
      if (a.scheduledFor.getTime() !== b.scheduledFor.getTime()) {
        return a.scheduledFor.getTime() - b.scheduledFor.getTime()
      }
      // Then by priority
      return b.priority - a.priority
    })
  }

  getNextCall(): CallQueueItem | null {
    const now = new Date()
    const nextItem = this.queue.find((item) => item.scheduledFor <= now)

    if (nextItem) {
      this.currentCall = nextItem
      this.queue = this.queue.filter((item) => item !== nextItem)
    }

    return nextItem || null
  }

  markCallComplete(leadId: string, success: boolean): void {
    if (this.currentCall?.lead.id === leadId) {
      if (!success && this.currentCall.attempts < this.currentCall.maxAttempts) {
        // Retry later
        this.currentCall.attempts++
        this.currentCall.scheduledFor = new Date(Date.now() + 30 * 60 * 1000) // Retry in 30 minutes
        this.addToQueue(this.currentCall.lead)
      }
      this.currentCall = null
    }
  }

  getQueueStatus() {
    return {
      total: this.queue.length,
      pending: this.queue.filter((item) => item.scheduledFor <= new Date()).length,
      scheduled: this.queue.filter((item) => item.scheduledFor > new Date()).length,
      currentCall: this.currentCall,
    }
  }

  pauseQueue(): void {
    this.isRunning = false
  }

  resumeQueue(): void {
    this.isRunning = true
  }

  clearQueue(): void {
    this.queue = []
    this.currentCall = null
  }
}

// Singleton instance
export const autoCallerQueue = new AutoCallerQueue()
