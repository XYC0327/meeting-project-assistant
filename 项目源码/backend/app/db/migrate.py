"""Additive SQLite migration; legacy unknown timestamps stay NULL."""
from sqlalchemy import inspect, text

def migrate(engine):
    columns = {
        't2_tasks': {'number':'INTEGER'},
        't2_changes': {'confirmation_method':"TEXT NOT NULL DEFAULT 'manual'"},
        't2_projects': {'deleted':'BOOLEAN NOT NULL DEFAULT 0'},
        't2_audio': {'segments':"JSON NOT NULL DEFAULT '[]'",'corrected_segments':"JSON NOT NULL DEFAULT '[]'",'speaker_names':"JSON NOT NULL DEFAULT '{}'",'participants':"JSON NOT NULL DEFAULT '[]'",'parent_id':'TEXT','base_meeting_revision':'INTEGER','deleted':'BOOLEAN NOT NULL DEFAULT 0'},
        't2_batches': {'prompt_version':"TEXT NOT NULL DEFAULT 'legacy-unknown'",'model':"TEXT NOT NULL DEFAULT 'legacy-unknown'"},
        't1_sources': {'meeting_time':'TEXT'},
        't1_meetings': {'meeting_time':'TEXT', 'participants':"TEXT NOT NULL DEFAULT ''", 'deleted':'BOOLEAN NOT NULL DEFAULT 0'},
        't1_revisions': {'created_at':'TEXT', 'meeting_time':'TEXT', 'participants':"TEXT NOT NULL DEFAULT ''"},
    }
    with engine.begin() as conn:
        for table, additions in columns.items():
            if not inspect(conn).has_table(table):
                continue
            existing={c['name'] for c in inspect(conn).get_columns(table)}
            for name, declaration in additions.items():
                if name not in existing:
                    conn.execute(text(f'ALTER TABLE {table} ADD COLUMN {name} {declaration}'))
        if inspect(conn).has_table('t2_tasks') and inspect(conn).has_table('t2_changes'):
            for pid, in conn.execute(text('SELECT DISTINCT project_id FROM t2_tasks')):
                last=conn.execute(text('SELECT COALESCE(MAX(number),0) FROM t2_tasks WHERE project_id=:pid'),{'pid':pid}).scalar()
                rows=conn.execute(text('SELECT id FROM t2_tasks WHERE project_id=:pid AND number IS NULL ORDER BY COALESCE((SELECT MIN(created_at) FROM t2_changes WHERE task_id=t2_tasks.id),updated_at),id'),{'pid':pid}).fetchall()
                for offset,(tid,) in enumerate(rows,1):
                    conn.execute(text('UPDATE t2_tasks SET number=:number WHERE id=:id'),{'number':last+offset,'id':tid})
