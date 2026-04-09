"use client"

import type React from "react"
import { createContext, useContext, useState, useEffect, useCallback } from "react"
import { authApi, type User, type LoginCredentials } from "@/lib/auth-api"

interface AuthState {
  user: User | null
  accessToken: string | null
  isAuthenticated: boolean
  isLoading: boolean
}

interface AuthContextType extends AuthState {
  login: (credentials: LoginCredentials) => Promise<void>
  logout: () => Promise<void>
  refreshToken: () => Promise<boolean>
  updateProfile: (data: Partial<User>) => Promise<void>
  hasRole: (roles: string[]) => boolean
}

const AuthContext = createContext<AuthContextType | undefined>(undefined)

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<AuthState>({
    user: null,
    accessToken: null,
    isAuthenticated: false,
    isLoading: true,
  })
  useEffect(() => {
    initAuth()
  }, [])

  const initAuth = async () => {
    try {
      const token = localStorage.getItem("access_token")
      const refreshToken = localStorage.getItem("refresh_token")
      const userStr = localStorage.getItem("user")

      if (token && userStr) {
        const user = JSON.parse(userStr)
        setState({
          user,
          accessToken: token,
          isAuthenticated: true,
          isLoading: false,
        })
        return
      }

      if (!token && refreshToken) {
        try {
          const { access_token } = await authApi.refreshToken()
          const user = await authApi.getCurrentUser()
          setState({
            user,
            accessToken: access_token,
            isAuthenticated: true,
            isLoading: false,
          })
          return
        } catch {
          // fall through to unauthenticated state
        }
      }

      if (token && !userStr) {
        try {
          const user = await authApi.getCurrentUser()
          setState({
            user,
            accessToken: token,
            isAuthenticated: true,
            isLoading: false,
          })
          return
        } catch {
          // fall through to unauthenticated state
        }
      }

      setState({
        user: null,
        accessToken: null,
        isAuthenticated: false,
        isLoading: false,
      })
    } catch (error) {
      setState({
        user: null,
        accessToken: null,
        isAuthenticated: false,
        isLoading: false,
      })
    }
  }

  useEffect(() => {
    if (!state.accessToken || !state.isAuthenticated) return

    const refreshInterval = setInterval(
      () => {
        refreshToken()
      },
      14 * 60 * 1000,
    )

    return () => clearInterval(refreshInterval)
  }, [state.accessToken, state.isAuthenticated])

  const login = async (credentials: LoginCredentials) => {
    try {
      const response = await authApi.login(credentials)
      // Tokens are already saved in localStorage by authApi.login
      setState({
        user: response.user,
        accessToken: response.access_token,
        isAuthenticated: true,
        isLoading: false,
      })
    } catch (error: any) {
      throw new Error(error.message || "Login failed")
    }
  }

  const logout = async () => {
    try {
      await authApi.logout()
    } catch (error) {
      console.error("Logout error:", error)
    } finally {
      // Tokens are already removed by authApi.logout
      setState({
        user: null,
        accessToken: null,
        isAuthenticated: false,
        isLoading: false,
      })
    }
  }

  const refreshToken = async (): Promise<boolean> => {
    const storedRefreshToken = localStorage.getItem("refresh_token")
    if (!storedRefreshToken || !state.isAuthenticated) {
      return false
    }

    try {
      const { access_token } = await authApi.refreshToken()
      // Token is already saved in localStorage by authApi.refreshToken
      setState((prev) => ({
        ...prev,
        accessToken: access_token,
      }))
      return true
    } catch (error) {
      if (state.isAuthenticated) {
        console.error("Token refresh failed:", error)
        await logout()
      }
      return false
    }
  }

  const updateProfile = async (data: Partial<User>) => {
    try {
      const updatedUser = await authApi.updateProfile(data)
      // User is already saved in localStorage by authApi.updateProfile
      setState((prev) => ({
        ...prev,
        user: updatedUser,
      }))
    } catch (error: any) {
      throw new Error(error.message || "Profile update failed")
    }
  }

  const hasRole = useCallback(
    (roles: string[]) => {
      if (!state.user) return false
      return roles.includes(state.user.role)
    },
    [state.user],
  )

  return (
    <AuthContext.Provider
      value={{
        ...state,
        login,
        logout,
        refreshToken,
        updateProfile,
        hasRole,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (context === undefined) {
    return {
      user: null,
      accessToken: null,
      isAuthenticated: false,
      isLoading: false,
      login: async () => {},
      logout: async () => {},
      refreshToken: async () => false,
      updateProfile: async () => {},
      hasRole: () => false,
    }
  }
  return context
}
