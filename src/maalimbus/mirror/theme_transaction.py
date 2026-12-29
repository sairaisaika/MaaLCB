"""Persist theme selection intent until an exact successor map proves it."""
from ..common.storage import read_json,write_json
class ThemeTransaction:
    def __init__(self,path):self.path=path;self.data=read_json(path) if path.exists() else dict(pending=None,selected=[])
    def rebase_visible(self,scope):
        """Forget a selection whose floor this launch is being asked to choose again.

        A revived run keeps its scope id, but the floor it is standing on is being offered
        again, so the earlier selection belonged to an attempt that is gone.  A pending drag
        is still refused: that is the one record the game has not answered yet.
        """
        d=self.data
        if not d or d.get('scope')!=scope or d.get('pending'):
            return False
        if not d.get('selected'):
            return False
        d.setdefault('rebased',[]).append(dict(was=d['selected']))
        d['selected']=[]
        write_json(self.path,d)
        return True
    def retire_after_restart(self,scope,page):
        """A pack choice the game asks for again after a restart: nothing was paid."""
        d=self.data
        if not d or d.get('scope')!=scope or not d.get('pending'):
            raise ValueError('No pending theme choice of this run to retire')
        d.setdefault('retired_after_restart',[]).append(dict(d['pending'],page=page))
        d['pending']=None
        write_json(self.path,d)
        return True
    def intent(self,scope,floor,name,proof,*,unrecorded=False):
        d=self.data
        if d.get('pending'):raise ValueError('Theme drag remains unverified')
        if not name or not 1<=floor<=5:raise ValueError('Theme floor/name is not proven')
        if d.get('scope')!=scope:d=dict(scope=scope,pending=None,selected=[]);self.data=d
        if any(x['floor']==floor for x in d['selected']):raise ValueError('This floor theme has already been selected')
        d['pending']=dict(floor=floor,name=name,proof=str(proof))
        if unrecorded:d['pending']['unrecorded']=True
        write_json(self.path,d)

    def unrecorded_taken(self,scope):
        """How many packs the run took while they carried the card's NEW mark."""
        d=self.data
        if not d or d.get('scope')!=scope:return 0
        return sum(1 for x in d.get('selected') or () if x.get('unrecorded') and x.get('map_proof'))
    def observe(self,scope,header,catalog,proof):
        d=self.data;p=d.get('pending')
        if not p:return False
        if not self.matches(scope,header,catalog):
            raise ValueError('Selected theme successor map floor/name is not proven')
        d['selected'].append(dict(**p,map_proof=str(proof)));d['pending']=None;write_json(self.path,d);return True

    def current_floor(self,scope):
        """The floor this run is on, as far as its proven pack choices say, or None.

        The highest floor whose pack this run took with a map proof. Read for the task log
        only: before the first pack, outside a run, or for another run it is None.
        """
        d=self.data
        if not d or scope is None or d.get('scope')!=scope:
            return None
        floors=[x['floor'] for x in d.get('selected') or [] if x.get('map_proof')]
        return max(floors) if floors else None

    def held_floor(self,scope,pack,catalog):
        """The floor this run took the pack the map prints for, or None.

        The map's floor digit sits under whatever node the board has scrolled beneath the
        caption, and then it does not read (live pi-20261124-215839: 4 of 41 map reads,
        frame-2173 "ExploringFlapr"). The pack line below it still does. A pack this run
        selected, with its own map proof, for exactly one floor names that floor without
        the digit; anything else -- another run, a drag not yet proven, no selection, a
        name the record does not hold -- is None, and the caller is where it was.
        """
        d=self.data
        if not d or d.get('scope')!=scope or d.get('pending') or not pack:
            return None
        seen=catalog.identity(pack) or pack
        floors={x['floor'] for x in d.get('selected') or []
                if x.get('map_proof') and (catalog.identity(x['name']) or x['name'])==seen}
        return floors.pop() if len(floors)==1 else None

    def matches(self,scope,header,catalog):
        """Do the pending selection and the map header name the same pack and floor?

        Both sides are *readings*, so both are resolved through the catalog: the selection
        page can misspell a word and the header can truncate a long title, and neither is a
        different pack (D124).  A side the catalog cannot resolve falls back to comparing
        the raw text, which only ever matches when the two readings agree exactly.
        """
        d=self.data;p=d.get('pending')
        if not p or d.get('scope')!=scope or header is None:
            return False
        if header.floor!=p['floor']:
            return False
        wanted=catalog.identity(p['name']) or p['name']
        seen=catalog.identity(header.pack or '') or (header.pack or '')
        return wanted==seen
