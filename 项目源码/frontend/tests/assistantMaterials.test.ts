import test from 'node:test'
import assert from 'node:assert/strict'
import { mergeMaterials } from '../src/utils/assistantMaterials.ts'

test('later meeting retrieval preserves earlier answer evidence and its saved source', () => {
 const first = { evidence: [{ id: 'Ea', source_id: 'old', meeting_title: '第一场', revision_number: 1, segment_id: 'a', quote: '最初安排' }], sources: [{ id: 'old', segments: [{ segment_id: 'a', text: '最初安排' }] }] }
 const next = { evidence: [{ id: 'Eb', source_id: 'new', meeting_title: '第二场', revision_number: 2, segment_id: 'b', quote: '改为周五' }], sources: [{ id: 'new', segments: [{ segment_id: 'b', text: '改为周五' }] }] }
 const merged = mergeMaterials(first, next)
 assert.equal(merged.evidence.length, 2)
 assert.equal(merged.evidence.find(e => e.id === 'Ea')?.quote, '最初安排')
 assert.equal(merged.sources.find(s => s.id === 'old')?.segments[0]?.text, '最初安排')
 assert.equal(mergeMaterials(merged, next).evidence.length, 2)
 assert.equal(first.evidence.length, 1)
})
