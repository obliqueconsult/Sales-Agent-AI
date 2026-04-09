"use client"

import type React from "react"

import { useAuth } from "./auth-provider"

interface RoleGateProps {
  children: React.ReactNode
  roles: string[]
  fallback?: React.ReactNode
}

export function RoleGate({ children, roles, fallback = null }: RoleGateProps) {
  const { hasRole } = useAuth()

  if (!hasRole(roles)) {
    return <>{fallback}</>
  }

  return <>{children}</>
}
