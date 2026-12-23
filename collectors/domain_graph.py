"""Bounded direct relationship lookup across independent domain databases."""
import sqlite3
from pathlib import Path
from contextlib import closing

# Explicit links only; no inference from matching names.
LINKS={
 'artist': [('activity_index','person_id','artist_id','activity'),('virtual_person_links','virtual_id','real_id','virtual_identity')],
 'project':[('project_groups','project_id','group_id','project_group'),('project_participants','project_id','person_id','participant'),('project_relations','project_id','target_id','project_relation')],
 'music':[('credits','recording_id','artist_id','credit'),('recordings','id','song_id','recording'),('release_tracks','release_id','recording_id','track')],
 'youtube':[('video_artists','video_id','artist_id','video_artist'),('channel_artists','channel_id','artist_id','channel_artist'),('video_projects','video_id','project_id','video_project'),('video_music','video_id','recording_id','video_music')],
}
def neighbors(paths,entity_id,limit=100):
    if not isinstance(entity_id,str) or not entity_id.strip() or type(limit) is not int or not 1<=limit<=1000:
        raise ValueError('Invalid relationship query')
    edges=[]
    for domain,links in LINKS.items():
        with closing(sqlite3.connect(Path(paths[domain]).resolve().as_uri()+'?mode=ro',uri=True)) as conn:
            for table,left,right,kind in links:
                rows=conn.execute(f'SELECT DISTINCT {left},{right} FROM {table} WHERE {left}=? OR {right}=? ORDER BY {left},{right} LIMIT ?',(entity_id,entity_id,limit+1)).fetchall()
                edges.extend({'source':a,'target':b,'type':kind,'domain':domain} for a,b in rows if a and b)
    edges.sort(key=lambda e:(e['domain'],e['type'],e['source'],e['target']))
    return {'id':entity_id,'edges':edges[:limit],'truncated':len(edges)>limit}

def explore(paths,root,depth=2,max_nodes=100,per_node=50):
    """Bounded breadth-first traversal; virtual identities remain distinct nodes."""
    if type(depth) is not int or not 0<=depth<=4 or type(max_nodes) is not int or not 1<=max_nodes<=500:
        raise ValueError('Invalid graph bounds')
    if not isinstance(root,str) or not root.strip() or type(per_node) is not int or not 1<=per_node<=1000:
        raise ValueError('Invalid root or edge limit')
    from collections import deque
    distances={root:0}
    queue=deque([root])
    edges={}
    truncated=False
    while queue:
        current=queue.popleft()
        distance=distances[current]
        if distance>=depth:continue
        result=neighbors(paths,current,per_node)
        truncated=truncated or result['truncated']
        for edge in result['edges']:
            other=edge['target'] if edge['source']==current else edge['source']
            if other not in distances:
                if len(distances)>=max_nodes:
                    truncated=True
                    continue
                distances[other]=distance+1
                queue.append(other)
            key=tuple(edge[k] for k in ('domain','type','source','target'))
            edges[key]=edge
    return {'root':root,'nodes':[{'id':eid,'distance':d} for eid,d in distances.items()],
            'edges':list(edges.values()),'truncated':truncated}
