export interface Ref { segment_id: string; quote: string }
export interface Fact { status: 'specified' | 'not_mentioned' | 'to_confirm'; value: string | null }
export interface Item { id: string; content: string; source_refs: Ref[]; edited: boolean; reviewed?: boolean; reviewed_at?: string | null }
export interface DeadlineResolution { original: string; basis: string | null; value: string | null; precision: 'date' | 'minute' | null; note: string }
export interface Action extends Item { owner: Fact; deadline: Fact; deadline_resolution?: DeadlineResolution | null }
export interface Minutes { summary: string; summary_edited: boolean; summary_reviewed?: boolean; summary_reviewed_at?: string | null; decisions: Item[]; open_questions: Item[]; action_items: Action[] }
export interface Segment { segment_id: string; text: string }
export interface Run { id: string; source_id: string; status: string; result: Minutes | null; error: string | null }
export interface Meeting { id: string; title: string; meeting_date: string | null; meeting_time: string | null; participants: string; updated_at: string; revision: number; source: {id: string; text: string; segments: Segment[]} | null; current: {id: string; number: number; source_id: string; result: Minutes; segments: Segment[]; created_at: string | null} | null; runs: Run[] }
export interface History {id: string; title: string; updated_at: string; meeting_time: string | null; meeting_date: string | null; participants: string; status: string}
