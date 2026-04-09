// const backendUrl = "http://localhost:8000"; // Use on local development
// const backendUrl = "https://unoccluded-elizabeth-bumpkinly.ngrok-free.dev"; // Use ngrok url same as env
const backendUrl = "https://bipyramidal-sanora-trimly.ngrok-free.dev"; // Use ngrok url same as env

// Validate the URL format
const isValidUrl = (url: string) => {
  return url.startsWith("http://") || url.startsWith("https://")
}

// If the environment variable is not set or invalid, use a fallback
let baseUrl = backendUrl

if (!isValidUrl(baseUrl)) {
  console.warn("[v0] Invalid NEXT_PUBLIC_BACKEND_URL:", baseUrl)
  // Use the hardcoded ngrok URL as fallback
  baseUrl = "https://unoccluded-elizabeth-bumpkinly.ngrok-free.dev"
  console.log("[v0] Using fallback backend URL:", baseUrl)
}

// Remove trailing slash if present
export const API_BASE_URL = baseUrl.endsWith("/") ? baseUrl.slice(0, -1) : baseUrl

// Log the API URL on client side for debugging
if (typeof window !== "undefined") {
  console.log("[v0] API_BASE_URL configured:", API_BASE_URL)
  console.log("[v0] NEXT_PUBLIC_BACKEND_URL env:", process.env.NEXT_PUBLIC_BACKEND_URL)
}
