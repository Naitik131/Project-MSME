import { Link } from 'react-router-dom'
import type { Memory } from '../api/types'
import { MEMORY_TYPE_LABELS } from '../lib/eventStyles'

const ORDER = ['preference', 'interest', 'commitment', 'context']

export function MemoryPanel({ memories }: { memories: Memory[] }) {
  const groups = new Map<string, Memory[]>()
  for (const memory of memories) {
    groups.set(memory.type, [...(groups.get(memory.type) ?? []), memory])
  }
  const types = [...groups.keys()].sort(
    (a, b) => (ORDER.indexOf(a) + 1 || 99) - (ORDER.indexOf(b) + 1 || 99),
  )

  return (
    <div className="divide-y divide-zinc-100">
      {types.map((type) => (
        <div key={type} className="px-5 py-3.5">
          <p className="mb-2 text-[11px] font-semibold tracking-wider text-zinc-400 uppercase">
            {MEMORY_TYPE_LABELS[type] ?? type}
          </p>
          <ul className="space-y-2">
            {groups.get(type)!.map((memory) => (
              <li key={memory.id} className="text-sm text-zinc-700">
                <p className="leading-snug">{memory.content}</p>
                <p className="mt-0.5 text-[11px] text-zinc-400">
                  {Math.round(memory.confidence * 100)}% confidence
                  {memory.source_message_id != null && memory.conversation_id != null && (
                    <>
                      {' · '}
                      <Link
                        to={`/conversations/${memory.conversation_id}#message-${memory.source_message_id}`}
                        className="hover:text-zinc-700"
                      >
                        source message #{memory.source_message_id}
                      </Link>
                    </>
                  )}
                  {memory.source_message_id != null && memory.conversation_id == null && (
                    <> · source message #{memory.source_message_id}</>
                  )}
                </p>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  )
}
