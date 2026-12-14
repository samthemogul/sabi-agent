export type OrderStatus = 'pending' | 'preparing' | 'delivered' | 'cancelled'

export interface Order {
  id: number
  items: { name: string; quantity: number }[]
  customer_name: string | null
  delivery_address: string | null
  delivery_time: string | null
  status: OrderStatus
  is_example: boolean
  created_at: string
  updated_at: string
}

export interface Note {
  id: number
  text: string
  remind_at: string | null
  is_example: boolean
  created_at: string
}

export interface Application {
  id: number
  company: string
  role: string
  status: string
  is_example: boolean
  created_at: string
  updated_at: string
}

export interface Activity {
  id: number
  tool: string
  source: 'mcp' | 'webhook' | 'rest' | 'dashboard'
  input_summary: string
  success: boolean
  error: string | null
  result: Record<string, unknown> | null
  duration_ms: number | null
  created_at: string
}

export interface DashboardState {
  orders: Order[]
  notes: Note[]
  applications: Application[]
  activity: Activity[]
}
