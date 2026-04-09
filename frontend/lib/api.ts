// Utility for making API calls to the backend with proper headers for ngrok

const BACKEND_URL = process.env.NEXT_PUBLIC_BACKEND_URL || ""

export async function apiFetch(url: string, options: RequestInit = {}): Promise<Response> {
  const headers = new Headers(options.headers)
  headers.set("Content-Type", "application/json")
  headers.set("Accept", "application/json")
  headers.set("ngrok-skip-browser-warning", "true")
  if (typeof window !== "undefined") {
    const token = localStorage.getItem("access_token")
    if (token) {
      headers.set("Authorization", `Bearer ${token}`)
    }
  }

  return fetch(url, {
    ...options,
    mode: "cors",
    headers,
  })
}

// API client with typed methods
export const api = {
  async get<T>(endpoint: string): Promise<T> {
    const url = endpoint.startsWith("http") ? endpoint : `${BACKEND_URL}${endpoint}`
    const response = await apiFetch(url, { method: "GET" })
    
    if (!response.ok) {
      const error = await response.json().catch(() => ({ message: "Request failed" }))
      throw new Error(error.message || `HTTP ${response.status}`)
    }
    
    return response.json()
  },

  async post<T>(endpoint: string, data?: unknown): Promise<T> {
    const url = endpoint.startsWith("http") ? endpoint : `${BACKEND_URL}${endpoint}`
    const response = await apiFetch(url, {
      method: "POST",
      body: data ? JSON.stringify(data) : undefined,
    })
    
    if (!response.ok) {
      const error = await response.json().catch(() => ({ message: "Request failed" }))
      throw new Error(error.message || `HTTP ${response.status}`)
    }
    
    return response.json()
  },

  async put<T>(endpoint: string, data?: unknown): Promise<T> {
    const url = endpoint.startsWith("http") ? endpoint : `${BACKEND_URL}${endpoint}`
    const response = await apiFetch(url, {
      method: "PUT",
      body: data ? JSON.stringify(data) : undefined,
    })
    
    if (!response.ok) {
      const error = await response.json().catch(() => ({ message: "Request failed" }))
      throw new Error(error.message || `HTTP ${response.status}`)
    }
    
    return response.json()
  },

  async patch<T>(endpoint: string, data?: unknown): Promise<T> {
    const url = endpoint.startsWith("http") ? endpoint : `${BACKEND_URL}${endpoint}`
    const response = await apiFetch(url, {
      method: "PATCH",
      body: data ? JSON.stringify(data) : undefined,
    })
    
    if (!response.ok) {
      const error = await response.json().catch(() => ({ message: "Request failed" }))
      throw new Error(error.message || `HTTP ${response.status}`)
    }
    
    return response.json()
  },

  async delete<T>(endpoint: string): Promise<T> {
    const url = endpoint.startsWith("http") ? endpoint : `${BACKEND_URL}${endpoint}`
    const response = await apiFetch(url, { method: "DELETE" })
    
    if (!response.ok) {
      const error = await response.json().catch(() => ({ message: "Request failed" }))
      throw new Error(error.message || `HTTP ${response.status}`)
    }
    
    return response.json()
  },
}
