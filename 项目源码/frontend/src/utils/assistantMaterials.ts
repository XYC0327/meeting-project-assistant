import type { Segment } from '../api/types'

export type MaterialEvidence = { source_kind?: 'transcript' | 'meeting_metadata'; label?: string; id: string; meeting_title: string; source_id: string; revision_number: number; segment_id: string; quote: string }
export type MaterialSource = { id: string; segments: Segment[] }
export type MaterialUpdate = { evidence?: MaterialEvidence[]; sources?: MaterialSource[]; coverage?: { mode?: 'overview' | 'on_demand'; more_available?: boolean; complete_source?: boolean } | null }

// One saved source/evidence ID always identifies the same version. Keep earlier
// answers' references when a later question retrieves a different meeting.
export function mergeMaterials(current: { evidence: MaterialEvidence[]; sources: MaterialSource[] }, update: MaterialUpdate) {
 const evidence = new Map(current.evidence.map(e => [e.id, e]))
 const sources = new Map(current.sources.map(s => [s.id, s]))
 for (const item of update.evidence || []) evidence.set(item.id, item)
 for (const source of update.sources || []) sources.set(source.id, source)
 return { evidence: [...evidence.values()], sources: [...sources.values()] }
}
