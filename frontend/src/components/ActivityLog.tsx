import { isRecent } from '../format'
import type { Activity } from '../types'
import { Empty, Panel } from './Panel'

const SOURCE_LABEL: Record<Activity['source'], string> = {
  mcp: 'MCP',
  webhook: 'Webhook',
  app: 'App',
}

export function ActivityLog({ activity }: { activity: Activity[] }) {
  const agentCalls = activity.filter((a) => a.source !== 'app')
  const timed = agentCalls.filter((a) => a.durationMs != null)
  const avg = timed.length ? timed.reduce((s, a) => s + (a.durationMs ?? 0), 0) / timed.length : null

  return (
    <Panel
      title="Activity log"
      count={activity.length}
      hint={avg != null ? `avg tool execution ${avg.toFixed(1)} ms` : 'every tool call, as it happens'}
    >
      {activity.length === 0 ? (
        <Empty>Tool calls from the agent will stream in here.</Empty>
      ) : (
        <ol className="space-y-1 font-mono text-xs">
          {activity.map((a) => (
            <li
              key={a.id}
              className={`rounded-lg px-2 py-1.5 ${isRecent(a.createdAt) ? 'flash-in' : ''} ${
                a.success ? '' : 'bg-red-50 dark:bg-red-950/40'
              }`}
            >
              <div className="flex min-w-0 items-center gap-2">
                <span className={a.success ? 'text-brand-600' : 'text-red-600'} aria-label={a.success ? 'success' : 'failed'}>
                  {a.success ? '✓' : '✗'}
                </span>
                <span className="min-w-0 truncate font-semibold text-stone-800 dark:text-stone-100">{a.tool}</span>
                <span className="rounded bg-stone-100 px-1.5 py-px text-[10px] text-stone-500 dark:bg-stone-800 dark:text-stone-400">
                  {SOURCE_LABEL[a.source] ?? a.source}
                </span>
                <span className="ml-auto shrink-0 text-stone-400">
                  {new Date(a.createdAt).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit', second: '2-digit' })}
                  {a.durationMs != null && ` · ${a.durationMs.toFixed(0)}ms`}
                </span>
              </div>
              <p className="mt-0.5 break-all pl-5 text-stone-500 dark:text-stone-400">{a.inputSummary}</p>
              {a.error && <p className="mt-0.5 break-all pl-5 text-red-600 dark:text-red-400">{a.error}</p>}
            </li>
          ))}
        </ol>
      )}
    </Panel>
  )
}
