// Shapes of the documents under users/{uid}/... in Firestore (timestamps converted to ISO strings).

export interface Note {
  id: string
  text: string
  remindAt: string | null
  done?: boolean
  chatId?: string | null
  createdAt: string
}

/** Google Docs / Sheets / Slides Sabi creates. */
export interface SabiDoc {
  id: string
  kind: 'doc' | 'sheet' | 'slides'
  title: string
  url: string
  summary?: string
  chatId?: string | null
  createdAt: string
}

export interface Application {
  id: string
  company: string
  role: string
  status: string
  chatId?: string | null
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
