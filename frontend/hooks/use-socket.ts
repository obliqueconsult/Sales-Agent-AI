"use client"

import { useState, useEffect, useRef } from "react"
import { getSocket, type CallStartedEvent, type CallEndedEvent } from "@/lib/socket"

interface UseSocketOptions {
  backendUrl: string
  onCallStarted?: (data: CallStartedEvent) => void
  onCallEnded?: (data: CallEndedEvent) => void
  onRefreshNeeded?: () => void
}

export function useSocket({ backendUrl, onCallStarted, onCallEnded, onRefreshNeeded }: UseSocketOptions) {
  const [isConnected, setIsConnected] = useState(false)
  const [activeCalls, setActiveCalls] = useState<number>(0)
  const setupDoneRef = useRef(false)

  // Store callbacks in ref to avoid re-running effect
  const callbacksRef = useRef({ onCallStarted, onCallEnded, onRefreshNeeded })
  callbacksRef.current = { onCallStarted, onCallEnded, onRefreshNeeded }

  useEffect(() => {
    if (!backendUrl || setupDoneRef.current) return

    const socket = getSocket(backendUrl)
    setupDoneRef.current = true

    // Connection handlers
    const handleConnect = () => {
      console.log("[v0] Socket connected")
      setIsConnected(true)
    }

    const handleDisconnect = (reason: string) => {
      console.log("[v0] Socket disconnected:", reason)
      setIsConnected(false)
    }

    const handleConnectError = (error: Error) => {
      console.log("[v0] Socket error:", error.message)
      setIsConnected(false)
    }

    // Event handlers
    const handleCallStarted = (data: CallStartedEvent) => {
      console.log("[v0] Call started event:", data)
      setActiveCalls((prev) => prev + 1)
      callbacksRef.current.onCallStarted?.(data)
      callbacksRef.current.onRefreshNeeded?.()
    }

    const handleCallEnded = (data: CallEndedEvent) => {
      console.log("[v0] Call ended event:", data)
      setActiveCalls((prev) => Math.max(0, prev - 1))
      callbacksRef.current.onCallEnded?.(data)
      setTimeout(() => callbacksRef.current.onRefreshNeeded?.(), 500)
    }

    // Register listeners
    socket.on("connect", handleConnect)
    socket.on("disconnect", handleDisconnect)
    socket.on("connect_error", handleConnectError)
    socket.on("call_started", handleCallStarted)
    socket.on("call_ended", handleCallEnded)

    // Set initial state
    setIsConnected(socket.connected)

    // Connect if not already connected
    if (!socket.connected) {
      socket.connect()
    }

    // Cleanup: Remove listeners but DO NOT disconnect socket
    return () => {
      socket.off("connect", handleConnect)
      socket.off("disconnect", handleDisconnect)
      socket.off("connect_error", handleConnectError)
      socket.off("call_started", handleCallStarted)
      socket.off("call_ended", handleCallEnded)
      setupDoneRef.current = false
    }
  }, [backendUrl]) // Only depend on backendUrl - empty array would prevent URL changes

  return {
    isConnected,
    activeCalls,
  }
}
