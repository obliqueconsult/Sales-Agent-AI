"use client"

import { useState, useEffect } from "react"
import { apiFetch } from "@/lib/api"

interface ConnectionStatusProps {
  backendUrl: string
}

export function ConnectionStatus({ backendUrl }: ConnectionStatusProps) {
  const [isConnected, setIsConnected] = useState(false)
  const [isChecking, setIsChecking] = useState(true)

  backendUrl = "https://unoccluded-elizabeth-bumpkinly.ngrok-free.dev";

  useEffect(() => {
    const checkConnection = async () => {
      try {
        const response = await apiFetch(`https://unoccluded-elizabeth-bumpkinly.ngrok-free.dev/health`)
        setIsConnected(response.ok)
      } catch (error) {
        setIsConnected(false)
      } finally {
        setIsChecking(false)
      }
    }

    checkConnection()
    const interval = setInterval(checkConnection, 10000)

    return () => clearInterval(interval)
  }, [backendUrl])

  return (
    <div className="flex items-center gap-2 px-3 py-1.5 rounded-full bg-slate-100 border border-slate-200">
      <div className="relative flex items-center justify-center">
        {isConnected && (
          <span className="absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75 animate-ping" />
        )}
        <span
          className={`relative inline-flex rounded-full h-2 w-2 ${
            isChecking ? "bg-slate-300" : isConnected ? "bg-emerald-500" : "bg-red-500"
          }`}
        />
      </div>
      <span className="text-xs font-medium text-slate-700">
        {isChecking ? "Connecting..." : isConnected ? "Connected" : "Disconnected"}
      </span>
    </div>
  )
}
