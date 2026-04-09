export const DEFAULT_PAGE_SIZE = 50

export interface PaginatedResponse<T> {
  items: T[]
  total: number
  limit: number
  offset: number
  has_more: boolean
}

export interface PaginationInfo {
  currentPage: number
  totalPages: number
  pageSize: number
  total: number
  hasNext: boolean
  hasPrevious: boolean
}

// Convert offset/limit to page format for UI
export function paginationToPage(offset: number, limit: number, total: number): PaginationInfo {
  const currentPage = Math.floor(offset / limit) + 1
  const totalPages = Math.ceil(total / limit)

  return {
    currentPage,
    totalPages,
    pageSize: limit,
    total,
    hasNext: offset + limit < total,
    hasPrevious: offset > 0,
  }
}

// Convert page to offset/limit for API
export function pageToOffset(page: number, pageSize: number): { offset: number; limit: number } {
  return {
    offset: (page - 1) * pageSize,
    limit: pageSize,
  }
}

// Hook for managing pagination state
export function usePagination(total: number, currentPage: number, pageSize: number): PaginationInfo {
  const totalPages = Math.ceil(total / pageSize)
  const offset = (currentPage - 1) * pageSize

  return {
    currentPage,
    totalPages,
    pageSize,
    total,
    hasNext: currentPage < totalPages,
    hasPrevious: currentPage > 1,
  }
}
