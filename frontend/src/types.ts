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

export interface ResearchStep {
  text: string
  status: 'todo' | 'doing' | 'done' | 'skipped'
  finding: string | null
}

export interface Product {
  title: string
  priceNgn: number | null
  priceText: string | null
  store: string
  url: string
  imageUrl: string | null
  rating: number | null
  note: string | null
}

export interface ResearchJob {
  id: string
  task: string
  chatId: string | null
  status: 'running' | 'done' | 'failed' | 'cancelled'
  plan: ResearchStep[]
  log: { kind: 'plan' | 'search' | 'read' | 'finding' | 'products' | 'done' | 'error'; text: string; at: string }[]
  sources: { url: string; title: string; site: string }[]
  products: Product[]
  choices: { question: string; options: string[] } | null
  summary: string | null
  error: string | null
  cancelRequested?: boolean
  createdAt: string
  updatedAt: string
  finishedAt?: string
}
