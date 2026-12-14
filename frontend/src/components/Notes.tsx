import { formatDateTime, isRecent, timeAgo } from '../format'
import type { Note } from '../types'
import { Empty, ExampleBadge, Panel } from './Panel'

export function Notes({ notes }: { notes: Note[] }) {
  return (
    <Panel title="Notes & reminders" count={notes.length}>
      {notes.length === 0 ? (
        <Empty>No notes yet. Try: “Remind me say I get supervisor meeting Wednesday 3pm.”</Empty>
      ) : (
        <ul className="space-y-2">
          {notes.map((n) => (
            <li key={n.id} className={`rounded-xl border border-stone-200 p-3 dark:border-stone-800 ${isRecent(n.created_at) ? 'flash-in' : ''}`}>
              <div className="flex items-start justify-between gap-2">
                <p className="leading-snug">{n.text}</p>
                {n.is_example && <ExampleBadge />}
              </div>
              <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-stone-500 dark:text-stone-400">
                {n.remind_at && (
                  <span className="rounded-full bg-violet-100 px-2 py-0.5 font-medium text-violet-800 dark:bg-violet-900/40 dark:text-violet-300">
                    ⏰ {formatDateTime(n.remind_at)}
                  </span>
                )}
                <span>saved {timeAgo(n.created_at)}</span>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  )
}
