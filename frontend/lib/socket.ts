import { io, type Socket } from "socket.io-client"

// Singleton socket instance - created ONCE and reused throughout the app
let socket: Socket | null = null
let currentUrl: string | null = null

export interface CallStartedEvent {
  call_sid: string
  customer_name: string
  customer_phone: string
  script_id: string
  status: "connected"
}

export interface CallEndedEvent {
  call_sid: string
  status: "completed" | "disconnected" | "error"
}

export function getSocket(backendUrl: string): Socket {
  // Return existing socket if URL hasn't changed
  if (socket && currentUrl === backendUrl && socket.connected) {
    return socket
  }

  // Disconnect old socket if URL changed
  if (socket && currentUrl !== backendUrl) {
    socket.disconnect()
    socket = null
  }

  // Create new socket only if needed
  if (!socket) {
    currentUrl = backendUrl
    socket = io(backendUrl, {
      transports: ["websocket"],
      reconnection: true,
      reconnectionAttempts: 5,
      reconnectionDelay: 1000,
      reconnectionDelayMax: 5000,
      extraHeaders: {
        "ngrok-skip-browser-warning": "true",
      },
    })
  }

  return socket
}

export function disconnectSocket(): void {
  if (socket) {
    socket.disconnect()
    socket = null
    currentUrl = null
  }
}

export function isSocketConnected(): boolean {
  return socket?.connected ?? false
}
