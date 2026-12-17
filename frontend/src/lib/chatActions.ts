import { createContext, useContext } from 'react'
import type { ResearchJob } from '../types'

/** What message cards can do in the open chat: send a reply (choice buttons) and report research progress. */
export interface ChatActions {
  uid: string
  send: (text: string) => void
  /** Called on every snapshot of a research job; `sawRunning` is true if this card saw it while running. */
  researchUpdate: (job: ResearchJob, sawRunning: boolean) => void
}

export const ChatActionsContext = createContext<ChatActions | null>(null)
export const useChatActions = () => useContext(ChatActionsContext)
