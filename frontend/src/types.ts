// Shapes of the documents under users/{uid}/... in Firestore (timestamps converted to ISO strings).

export type OrderStatus = 'pending' | 'preparing' | 'delivered' | 'cancelled'

export interface Order {
  id: string
  items: { name: string; quantity: number }[]
  customerName: string | null
  deliveryAddress: string | null
  deliveryTime: string | null
  status: OrderStatus
  chatId?: string | null
  createdAt: string
  updatedAt: string
}

export interface Note {
  id: string
  text: string
  remindAt: string | null
  done?: boolean
  createdAt: string
}

export interface Application {
  id: string
  company: string
  role: string
  status: string
  createdAt: string
  updatedAt: string
}

export interface Activity {
  id: string
  tool: string
  source: 'mcp' | 'webhook' | 'app'
  inputSummary: string
  success: boolean
  error: string | null
  result: Record<string, unknown> | null
  durationMs: number | null
  createdAt: string
}
