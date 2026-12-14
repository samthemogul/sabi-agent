import { isRecent } from '../format'
import type { Application } from '../types'
import { Empty, ExampleBadge, Panel } from './Panel'

function statusStyle(status: string): string {
  const s = status.toLowerCase()
  if (s.includes('offer')) return 'bg-brand-100 text-brand-700 dark:bg-brand-700/30 dark:text-brand-100'
  if (s.includes('interview')) return 'bg-sky-100 text-sky-800 dark:bg-sky-900/40 dark:text-sky-300'
  if (s.includes('reject')) return 'bg-red-100 text-red-700 dark:bg-red-900/40 dark:text-red-300'
  return 'bg-stone-100 text-stone-700 dark:bg-stone-800 dark:text-stone-300'
}

export function Applications({ applications }: { applications: Application[] }) {
  return (
    <Panel title="Applications" count={applications.length}>
      {applications.length === 0 ? (
        <Empty>Nothing tracked yet. Try: “Track my ElevenLabs application, I just apply today.”</Empty>
      ) : (
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs text-stone-400">
              <th className="px-2 pb-2 font-medium">Company</th>
              <th className="px-2 pb-2 font-medium">Status</th>
              <th className="px-2 pb-2 text-right font-medium">Date</th>
            </tr>
          </thead>
          <tbody>
            {applications.map((a) => (
              <tr key={a.id} className={`border-t border-stone-100 dark:border-stone-800 ${isRecent(a.updated_at) ? 'flash-in' : ''}`}>
                <td className="px-2 py-2.5">
                  <div className="flex items-center gap-2 font-medium">
                    {a.company} {a.is_example && <ExampleBadge />}
                  </div>
                  <div className="text-xs text-stone-500 dark:text-stone-400">{a.role}</div>
                </td>
                <td className="px-2 py-2.5">
                  <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${statusStyle(a.status)}`}>{a.status}</span>
                </td>
                <td className="whitespace-nowrap px-2 py-2.5 text-right text-xs text-stone-500 dark:text-stone-400">
                  {new Date(a.created_at).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Panel>
  )
}
