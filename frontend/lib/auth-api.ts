import { API_BASE_URL } from "./config" // Assuming config file exists for API_BASE_URL

type RefreshResponse = {
  access_token: string
  refresh_token?: string
  token_type?: string
}

async function requestTokenRefresh(refreshToken: string): Promise<RefreshResponse | null> {
  const response = await fetch(`${API_BASE_URL}/api/auth/refresh`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "ngrok-skip-browser-warning": "true",
    },
    body: JSON.stringify({ refresh_token: refreshToken }),
  })

  if (!response.ok) {
    return null
  }

  const data = await response.json()
  if (typeof window !== "undefined" && data.refresh_token) {
    localStorage.setItem("refresh_token", data.refresh_token)
  }
  return data
}

async function authFetch(endpoint: string, options: RequestInit = {}) {
  const token = typeof window !== "undefined" ? localStorage.getItem("access_token") : null

  const response = await fetch(`${API_BASE_URL}${endpoint}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      "ngrok-skip-browser-warning": "true",
      ...(token && { Authorization: `Bearer ${token}` }),
      ...options.headers,
    },
  })

  if (response.status === 401) {
    if (typeof window !== "undefined") {
      const refreshToken = localStorage.getItem("refresh_token")
      if (refreshToken && endpoint !== "/api/auth/refresh") {
        const refreshed = await requestTokenRefresh(refreshToken)
        if (refreshed?.access_token) {
          localStorage.setItem("access_token", refreshed.access_token)
          const retryResponse = await fetch(`${API_BASE_URL}${endpoint}`, {
            ...options,
            headers: {
              "Content-Type": "application/json",
              "ngrok-skip-browser-warning": "true",
              ...options.headers,
              Authorization: `Bearer ${refreshed.access_token}`,
            },
          })

          if (retryResponse.ok) {
            return retryResponse.json()
          }
        }
      }

      localStorage.removeItem("access_token")
      localStorage.removeItem("refresh_token")
      localStorage.removeItem("user")
      if (window.location.pathname !== "/login") {
        window.location.href = "/login"
      }
    }
    throw new Error("Session expired")
  }

  if (!response.ok) {
    const error = await response.json().catch(() => ({ message: "Request failed" }))
    throw new Error(error.message || "Request failed")
  }

  return response.json()
}

export interface User {
  id: string
  email: string
  full_name: string
  role: "admin" | "manager" | "agent"
  is_active: boolean
  avatar_url?: string
  created_at: string
  last_login?: string
}

export interface LoginCredentials {
  email: string
  password: string
  remember_me?: boolean
}

export interface LoginResponse {
  access_token: string
  refresh_token?: string
  user: User
}

export interface RegisterData {
  full_name: string
  email: string
  password: string
  role?: "admin" | "manager" | "agent"
}

export interface ChangePasswordData {
  current_password: string
  new_password: string
}

export interface ResetPasswordData {
  token: string
  new_password: string
}

// Auth API methods
export const authApi = {
  async login(credentials: LoginCredentials): Promise<LoginResponse> {
    const loginUrl = `${API_BASE_URL}/api/auth/login`
    console.log("[v0] API_BASE_URL value:", API_BASE_URL)
    console.log("[v0] Full login URL:", loginUrl)
    console.log("[v0] Login attempt:", { email: credentials.email })

    const response = await fetch(loginUrl, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "ngrok-skip-browser-warning": "true",
      },
      body: JSON.stringify(credentials),
    })

    console.log("[v0] Login response status:", response.status)
    console.log("[v0] Login response URL:", response.url)

    const contentType = response.headers.get("content-type")
    console.log("[v0] Login response content-type:", contentType)

    if (contentType?.includes("text/html")) {
      throw new Error("Backend returned HTML - check ngrok URL and header configuration")
    }

    if (!response.ok) {
      const text = await response.text()
      console.log("[v0] Login error response:", text.substring(0, 200))

      try {
        const error = JSON.parse(text)
        throw new Error(error.detail || error.message || "Login failed")
      } catch (e) {
        throw new Error(`Login failed with status ${response.status}`)
      }
    }

    const data = await response.json()
    console.log("[v0] Login successful:", { hasToken: !!data.access_token, hasUser: !!data.user })

    if (typeof window !== "undefined") {
      localStorage.setItem("access_token", data.access_token)
      if (data.refresh_token) {
        localStorage.setItem("refresh_token", data.refresh_token)
      }
      localStorage.setItem("user", JSON.stringify(data.user))
    }

    return data
  },

  async logout(): Promise<void> {
    try {
      await authFetch("/api/auth/logout", {
        method: "POST",
      })
    } finally {
      if (typeof window !== "undefined") {
        localStorage.removeItem("access_token")
        localStorage.removeItem("refresh_token")
        localStorage.removeItem("user")
      }
    }
  },

  async refreshToken(): Promise<{ access_token: string }> {
    if (typeof window === "undefined") {
      throw new Error("Refresh token unavailable")
    }

    const refreshToken = localStorage.getItem("refresh_token")
    if (!refreshToken) {
      throw new Error("Refresh token unavailable")
    }

    const response = await requestTokenRefresh(refreshToken)
    if (!response?.access_token) {
      throw new Error("Refresh token invalid or expired")
    }

    localStorage.setItem("access_token", response.access_token)

    return response
  },

  async getCurrentUser(): Promise<User> {
    const response = await authFetch("/api/auth/me")

    if (typeof window !== "undefined") {
      localStorage.setItem("user", JSON.stringify(response.user ?? response))
    }

    return response.user ?? response
  },

  async updateProfile(data: Partial<User>): Promise<User> {
    const response = await authFetch("/api/auth/me", {
      method: "PUT",
      body: JSON.stringify(data),
    })

    if (typeof window !== "undefined") {
      localStorage.setItem("user", JSON.stringify(response.user ?? response))
    }

    return response.user ?? response
  },

  async changePassword(data: ChangePasswordData): Promise<void> {
    await authFetch("/api/auth/change-password", {
      method: "POST",
      body: JSON.stringify(data),
    })
  },

  async forgotPassword(email: string): Promise<void> {
    await fetch(`${API_BASE_URL}/api/auth/forgot-password`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "ngrok-skip-browser-warning": "true",
      },
      body: JSON.stringify({ email }),
    })
  },

  async resetPassword(data: ResetPasswordData): Promise<void> {
    await fetch(`${API_BASE_URL}/api/auth/reset-password`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "ngrok-skip-browser-warning": "true",
      },
      body: JSON.stringify(data),
    })
  },

  async register(data: RegisterData): Promise<void> {
    await fetch(`${API_BASE_URL}/api/auth/register`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "ngrok-skip-browser-warning": "true",
      },
      body: JSON.stringify(data),
    })
  },
}

// Users API (admin only)
export const usersApi = {
  async getUsers(params?: {
    search?: string
    role?: string
    is_active?: boolean
    limit?: number
    offset?: number
  }): Promise<{
    users: User[]
    total?: number
    limit?: number
    offset?: number
    has_more?: boolean
  }> {
    const query = new URLSearchParams(params as any).toString()
    const response = await authFetch(`/api/users${query ? `?${query}` : ""}`)
    return {
      users: response.items || [],
      total: response.total,
      limit: response.limit,
      offset: response.offset,
      has_more: response.has_more,
    }
  },

  async getUser(id: string): Promise<User> {
    const response = await authFetch(`/api/users/${id}`)
    return response.user
  },

  async createUser(data: Partial<User> & { password?: string }): Promise<User> {
    const response = await authFetch("/api/users", {
      method: "POST",
      body: JSON.stringify(data),
    })
    return response.user
  },

  async updateUser(id: string, data: Partial<User>): Promise<User> {
    const response = await authFetch(`/api/users/${id}`, {
      method: "PUT",
      body: JSON.stringify(data),
    })
    return response.user
  },

  async deleteUser(id: string): Promise<void> {
    await authFetch(`/api/users/${id}`, {
      method: "DELETE",
    })
  },

  async getUserStats(): Promise<{
    total: number
    active: number
    inactive: number
    by_role: Record<string, number>
    recently_active: number
  }> {
    const response = await authFetch("/api/users/stats")
    return response
  },

  async activateUser(id: string): Promise<void> {
    await authFetch(`/api/users/${id}/activate`, {
      method: "POST",
    })
  },

  async deactivateUser(id: string): Promise<void> {
    await authFetch(`/api/users/${id}/deactivate`, {
      method: "POST",
    })
  },

  async resetUserPassword(id: string, newPassword: string): Promise<void> {
    await authFetch(`/api/users/${id}/reset-password`, {
      method: "POST",
      body: JSON.stringify({ new_password: newPassword }),
    })
  },
}
