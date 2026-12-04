export type DeviceStatus = 'online' | 'offline'
export type DeviceType = 'router' | 'switch' | 'server'

export interface Device {
  device_id: string
  name: string
  device_type: DeviceType
  ip_address: string
  status: DeviceStatus
}

export interface DeviceCreate {
  device_id: string
  name: string
  device_type: DeviceType
  ip_address: string
}

export interface DeviceQuery {
  search?: string
  status?: DeviceStatus | 'all'
  deviceType?: DeviceType | 'all'
}

class ApiError extends Error {
  readonly status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      ...init,
      headers: { Accept: 'application/json', ...init?.headers },
    })
  } catch {
    throw new ApiError('Cannot reach the NetPulse API. Check that the backend is running.', 0)
  }

  const body: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = typeof body === 'object' && body !== null && 'detail' in body ? body.detail : null
    const message = Array.isArray(detail)
      ? detail.map((item) => typeof item === 'object' && item !== null && 'msg' in item ? item.msg : 'Invalid input').join(' ')
      : typeof detail === 'string' ? detail : `Request failed (${response.status}).`
    throw new ApiError(message, response.status)
  }
  return body as T
}

export function listDevices(query: DeviceQuery = {}): Promise<Device[]> {
  const params = new URLSearchParams()
  if (query.search?.trim()) params.set('search', query.search.trim())
  if (query.status && query.status !== 'all') params.set('status', query.status)
  if (query.deviceType && query.deviceType !== 'all') params.set('device_type', query.deviceType)
  const suffix = params.size ? `?${params.toString()}` : ''
  return request<Device[]>(`/devices${suffix}`)
}

export function createDevice(device: DeviceCreate): Promise<Device> {
  return request<Device>('/devices', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(device),
  })
}