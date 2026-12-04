"""Date-strict, label-free historical metadata features; same-day rows never interact."""
from __future__ import annotations

import csv
import math
from collections import deque
from dataclasses import dataclass, field
from datetime import date
from itertools import groupby

import numpy as np

ENTITY_FEATURES = ['log_count','log_distinct_counterparts','rating_mean','rating_std',
                   'log_age_days','log_gap_days','log_count_7d','log_count_30d','no_history']
FEATURE_NAMES = [f'{kind}_{feature}' for kind in ('user','item') for feature in ENTITY_FEATURES]


@dataclass(frozen=True, slots=True)
class Event:
    record: int
    day: int
    user: str
    item: str
    rating: float


def scan_events(path, excluded_users):
    """Read identity/date/rating only; label/tag/text are never used in features."""
    events, excluded, total = [], 0, 0
    with open(path,encoding='utf-8-sig',newline='') as stream:
        reader = csv.reader(stream,strict=True)
        if next(reader,None) != ['', 'user_id','prod_id','rating','label','date','text','tag']:
            raise ValueError('unexpected source header')
        for record, row in enumerate(reader,start=1):
            total += 1
            if len(row) != 8:
                raise ValueError(f'malformed metadata row {record}')
            user = row[1].strip()
            if user in excluded_users:
                excluded += 1
                continue
            item,day,rating = row[2].strip(),date.fromisoformat(row[5].strip()).toordinal(),float(row[3])
            if not user or not item or not math.isfinite(rating) or rating not in (1,2,3,4,5):
                raise ValueError(f'invalid history metadata {record}')
            events.append(Event(record,day,user,item,rating))
    events.sort(key=lambda e:(e.day,e.record))
    return events, {'source_rows':total,'excluded_user_rows':excluded,'eligible_context_rows':len(events),
                    'label_tag_text_used':False,'temporal_resolution':'day','same_day_policy':'exclude all'}


@dataclass(slots=True)
class History:
    count: int = 0
    rating_sum: float = 0
    rating_sum2: float = 0
    first: int = 0
    last: int = 0
    counterparts: set = field(default_factory=set)
    recent7: deque = field(default_factory=deque)
    recent30: deque = field(default_factory=deque)

    def values(self,day):
        if self.count == 0:
            return [0.,0.,0.,0.,0.,0.,0.,0.,1.]
        if self.last >= day:
            raise ValueError('history includes same-day or future event')
        while self.recent7 and self.recent7[0] < day-7:
            self.recent7.popleft()
        while self.recent30 and self.recent30[0] < day-30:
            self.recent30.popleft()
        mean = self.rating_sum/self.count
        variance = max(0.,self.rating_sum2/self.count-mean*mean)
        return [math.log1p(self.count),math.log1p(len(self.counterparts)),mean,math.sqrt(variance),
                math.log1p(day-self.first),math.log1p(day-self.last),
                math.log1p(len(self.recent7)),math.log1p(len(self.recent30)),0.]

    def add(self,event,counterpart):
        if self.count and event.day < self.last:
            raise ValueError('history stream not chronological')
        if not self.count:
            self.first = event.day
        self.count += 1
        self.last = event.day
        self.rating_sum += event.rating
        self.rating_sum2 += event.rating*event.rating
        self.counterparts.add(counterpart)
        self.recent7.append(event.day)
        self.recent30.append(event.day)


def build_history(events, target_records):
    """Consume events by whole date; query all targets before updating that date."""
    if len(set(target_records)) != len(target_records):
        raise ValueError('duplicate target records')
    if any(events[i].day > events[i+1].day for i in range(len(events)-1)):
        raise ValueError('events must be chronological')
    positions = {record:i for i,record in enumerate(target_records)}
    features = np.zeros((len(target_records),len(FEATURE_NAMES)),dtype=np.float64)
    # Trace columns: target day, latest prior user day, latest prior item day,
    # prior user count, prior item count. Zero represents no prior event.
    trace = np.zeros((len(target_records),5),dtype=np.int64)
    users,items,seen = {},{},set()
    relevant_users = {e.user for e in events if e.record in positions}
    relevant_items = {e.item for e in events if e.record in positions}
    for day, grouped in groupby(events,key=lambda e:e.day):
        today = list(grouped)
        for event in today:
            if event.record not in positions:
                continue
            if event.record in seen:
                raise ValueError('duplicate event ID')
            seen.add(event.record)
            u = users.get(event.user,History())
            v = items.get(event.item,History())
            pos = positions[event.record]
            features[pos] = u.values(day)+v.values(day)
            trace[pos] = [day,u.last,v.last,u.count,v.count]
        for event in today:
            if event.user in relevant_users:
                users.setdefault(event.user,History()).add(event,event.item)
            if event.item in relevant_items:
                items.setdefault(event.item,History()).add(event,event.user)
    if seen != set(target_records):
        raise ValueError('target missing from permitted context stream')
    if not np.isfinite(features).all() or (trace[:,1:3] >= trace[:,0,None]).any():
        raise ValueError('invalid or nonhistorical feature')
    return features,trace


def coverage(trace):
    u,i = trace[:,3],trace[:,4]
    n = len(trace)
    return {'rows':n,'user_no_history':int((u==0).sum()),'user_1_4':int(((u>=1)&(u<5)).sum()),
            'user_ge5':int((u>=5).sum()),'item_no_history':int((i==0).sum()),
            'both_no_history':int(((u==0)&(i==0)).sum()),
            'user_history_fraction':float((u>0).mean()) if n else 0.,
            'item_history_fraction':float((i>0).mean()) if n else 0.}
