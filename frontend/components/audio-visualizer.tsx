"use client"

import { useEffect, useState } from "react"
import { Card } from "@/components/ui/card"

interface AudioVisualizerProps {
  audioLevel: number
  isActive: boolean
}

export function AudioVisualizer({ audioLevel, isActive }: AudioVisualizerProps) {
  const [bars, setBars] = useState<number[]>(new Array(20).fill(0))

  useEffect(() => {
    if (isActive) {
      const interval = setInterval(() => {
        setBars((prev) => prev.map(() => (audioLevel > 0 ? Math.random() * audioLevel : Math.random() * 0.3)))
      }, 100)
      return () => clearInterval(interval)
    } else {
      setBars(new Array(20).fill(0))
    }
  }, [isActive, audioLevel])

  return (
    <Card className="p-6 backdrop-blur-xl bg-white/80 border-green-500/30">
      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-medium text-gray-700">Audio Activity</h3>
          <div className="flex items-center gap-2">
            <span className="relative flex h-3 w-3">
              {isActive && (
                <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-green-500 opacity-75"></span>
              )}
              <span
                className={`relative inline-flex rounded-full h-3 w-3 ${isActive ? "bg-green-500" : "bg-gray-300"}`}
              ></span>
            </span>
            <span className="text-xs text-gray-600">{isActive ? "Active" : "Inactive"}</span>
          </div>
        </div>

        <div className="flex items-center justify-center gap-1 h-32">
          {bars.map((height, index) => (
            <div
              key={index}
              className="flex-1 bg-green-500 rounded-full transition-all duration-100 ease-out"
              style={{
                height: `${Math.max(height * 100, 8)}%`,
                opacity: isActive ? 0.7 + height * 0.3 : 0.3,
              }}
            />
          ))}
        </div>
      </div>
    </Card>
  )
}
