import type React from "react"
import { ProtectedRoute } from "@/components/auth/protected-route"

export default function UsersLayout({ children }: { children: React.ReactNode }) {
  return <ProtectedRoute roles={["admin"]}>{children}</ProtectedRoute>
}
