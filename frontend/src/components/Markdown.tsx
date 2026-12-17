import ReactMarkdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'

/** Sabi's replies: GitHub-flavoured Markdown (lists, tables, bold, links, code), styled for the chat bubble. */
const components: Components = {
  p: ({ children }) => <p className="my-2 first:mt-0 last:mb-0">{children}</p>,
  h1: ({ children }) => <h3 className="mb-1.5 mt-4 text-base font-semibold first:mt-0">{children}</h3>,
  h2: ({ children }) => <h3 className="mb-1.5 mt-4 text-base font-semibold first:mt-0">{children}</h3>,
  h3: ({ children }) => <h4 className="mb-1 mt-3 font-semibold first:mt-0">{children}</h4>,
  h4: ({ children }) => <h4 className="mb-1 mt-3 font-semibold first:mt-0">{children}</h4>,
  ul: ({ children }) => <ul className="my-2 list-disc space-y-1 pl-5 marker:text-stone-400">{children}</ul>,
  ol: ({ children }) => <ol className="my-2 list-decimal space-y-1 pl-5 marker:text-stone-400">{children}</ol>,
  li: ({ children }) => <li className="pl-0.5">{children}</li>,
  strong: ({ children }) => <strong className="font-semibold">{children}</strong>,
  a: ({ href, children }) => (
    <a href={href} target="_blank" rel="noreferrer" className="font-medium text-brand-700 underline underline-offset-2 dark:text-brand-500">
      {children}
    </a>
  ),
  blockquote: ({ children }) => <blockquote className="my-2 border-l-2 border-stone-300 pl-3 text-stone-600 dark:border-stone-700 dark:text-stone-300">{children}</blockquote>,
  hr: () => <hr className="my-3 border-stone-200 dark:border-white/10" />,
  code: ({ className, children }) =>
    className ? (
      <code className={`${className} text-[13px]`}>{children}</code>
    ) : (
      <code className="rounded bg-stone-100 px-1 py-0.5 text-[13px] dark:bg-stone-800">{children}</code>
    ),
  pre: ({ children }) => <pre className="my-2 overflow-x-auto rounded-xl bg-stone-100 p-3 dark:bg-stone-800">{children}</pre>,
  table: ({ children }) => (
    <div data-scroll-x className="my-2 overflow-x-auto">
      <table className="w-max min-w-full border-collapse text-left text-[13px]">{children}</table>
    </div>
  ),
  th: ({ children }) => <th className="min-w-[5.5rem] max-w-[16rem] border-b border-stone-200 px-2 py-1.5 font-semibold dark:border-stone-700">{children}</th>,
  td: ({ children }) => <td className="min-w-[5.5rem] max-w-[16rem] border-b border-stone-100 px-2 py-1.5 align-top dark:border-white/10">{children}</td>,
}

export function Markdown({ text }: { text: string }) {
  return (
    <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
      {text}
    </ReactMarkdown>
  )
}
