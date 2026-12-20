"""Validate current statistics and run one-factor experiments. No external DB."""
from collections import Counter, defaultdict
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, replace
from datetime import datetime, timezone
from fractions import Fraction as F
from itertools import product
from pathlib import Path
from unittest.mock import patch
from uuid import UUID
import csv
import json
import sys
import subprocess
import time
import secrets
import os

import sqlalchemy as sa
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from pattern_sensitivity import HISTORIES, Row  # historical inputs only
from app.db.base import Base
from app.models import ActivityEntry, User
from app.services import activity_patterns as patterns
from app.services import analytics
from app.services.activity_metrics import mood_comparison

if not __debug__:
    raise RuntimeError("Run without -O so that all assertions are enabled.")

# The expected ORDERED labels are specified before calling the application.
# Z+/-/= = change, P = pleasure, S = after; ? = preliminary.
def block(n, *, delta=None, after=3, rating=3, cat="physical_activity",
          place="indoor", company="alone", names=("Marsz", "Bieg")):
    def at(x, i):
        return x[i] if isinstance(x, list) else x

    result = []
    for i in range(n):
        change = at(delta, i)
        end = at(after, i)
        start = None if change is None else end - change
        assert start is None or 1 <= start <= 5
        result.append(Row(i + 1, names[i % len(names)], tuple(cat.split()),
                          place, company, at(rating, i), end, start))
    return result


def pairs(changes):
    # Unique activities isolate the share and mean gates from within-activity effects.
    return block(len(changes), delta=changes, after=[5 if x > 0 else 1 for x in changes],
                 names=[f"A{i}" for i in range(len(changes))])


def gap(n, extra, m=None):
    return block(n, rating=[4] * extra + [3] * (n-extra), place="outdoor") + block(m or n)


def coverage(n):
    return block(n, cat="physical_activity relaxation", delta=1) + block(10-n, delta=1)


UP = "Z+ physical_activity"
P = "P outdoor"
CASES = [
    ("Pusta historia", [], ""),
    ("Tylko pomiary po", block(6, after=5), ""),
    ("Poprawa 2 → 4", block(6, delta=2, after=4), UP),
    ("Pogorszenie 4 → 2", block(6, delta=-2, after=2), "Z- physical_activity"),
    ("Wszystkie oceny bez zmiany", block(6, delta=0), "Z= physical_activity"),
    ("Przyjemność 5, nastrój stały", block(6, delta=0, rating=5), "Z= physical_activity"),
    ("Jedna para", block(1, delta=1), ""),
    ("Dwie zgodne pary", block(2, delta=1), "?" + UP),
    ("Cztery zgodne pary", block(4, delta=1), "?" + UP),
    ("Trzy poprawy na cztery", pairs([1]*3+[0]), ""),
    ("Pięć zgodnych par", block(5, delta=1), UP),
    ("Dwie kategorie na wpis", block(6, cat="learning relaxation", rating=5)
     + block(6, cat="relaxation", rating=2), "P learning"),
    ("Miejsce i towarzystwo", block(6, place="outdoor", rating=5, after=2)
     + block(6, company="withOthers", rating=2, after=4), "P outdoor|S withOthers"),
    ("Powtarzany tylko marsz", block(30, delta=2, names=("Marsz",)), ""),
    ("Dwie pisownie jednej nazwy", block(6, delta=1, names=("Żółty  marsz", "ŻÓŁTY marsz")), ""),
    ("Niepełne pomiary", block(4, delta=1) + block(12, after=5), "?" + UP),
    ("Mediana parzysta, różne znaki", pairs([-2, 0, 1, 2]), ""),
    ("Udział 60%", pairs([1]*6+[0]*4), ""),
    ("Udział 70%", pairs([1]*7+[0]*3), UP),
    ("Udział 7/11", pairs([1]*7+[0]*4), ""),
    ("Zmiana +0,50", pairs([1]*7+[0]*2+[-2]), UP),
    ("Zmiana +0,40", pairs([1]*7+[0]*2+[-3]), ""),
    ("Zmiana −0,50", pairs([-1]*7+[0]*2+[2]), "Z- physical_activity"),
    ("Bez zmian 80%, średnia +0,5", pairs([0]*8+[2,3]), ""),
    ("Bez zmian 80%, średnia +0,4", pairs([0]*8+[2,2]), "Z= physical_activity"),
    ("Różnica średnich 0,4", gap(10,4), ""),
    ("Różnica średnich 0,5", gap(10,5), P),
    ("Różnica średnich 0,6", gap(10,6), P),
    ("Porównanie 4 do 5", gap(4,3,5), ""),
    ("Porównanie 5 do 5", gap(5,3), P),
    ("Trzy oceny 4/5", block(3, rating=4), "?P physical_activity"),
    ("Jedna ocena poniżej 4", block(4, rating=[5,5,5,3]), ""),
    ("Pięć ocen 5 bez grupy odniesienia", block(5, rating=5), ""),
    ("Tylko jeden rodzaj wspiera zmianę", block(5, delta=1, names=("A",))
     + block(1, delta=0, names=("B",)), ""),
    ("Niższa kategoria bez odwracania", block(5, cat="learning other", rating=1)
     + block(5, cat="other", rating=5), ""),
    ("Po bez przed, różnica miejsc", block(5, place="outdoor", after=4)
     + block(5, after=2), "S outdoor"),
    ("Identyczne porównania dwóch miar", block(6, rating=5, after=5, place="outdoor")
     + block(6, rating=2, after=2), P),
    ("Dwie miary o przeciwnym kierunku", block(6, rating=5, after=2, place="outdoor")
     + block(6, rating=2, after=5), "P outdoor|S indoor"),
    ("Jaccard 8/10", coverage(8), UP),
    ("Jaccard 7/10", coverage(7), UP + "|Z+ relaxation"),
    ("Wstępna zmiana i przyjemność", block(3, delta=1, rating=5), "?" + UP),
    ("Pełna i wstępna", block(6, delta=1) + block(3, cat="other", rating=5),
     UP+"|?P other"),
    ("Limit trzech i remis", sum([block(5, cat=k, rating=5) for k in
     ("physical_activity","relaxation","creativity","learning")], []) + block(15, cat="other", rating=1),
     "P creativity|P learning|P physical_activity"),
    ("Pierwszeństwo dziesięciu par", block(10, delta=[1]*8+[0]*2, cat="learning")
     + block(9, delta=-1, cat="other"), "Z+ learning|Z- other"),
    ("Wsparcie średniej tylko przez jedną nazwę",
     block(5, place="outdoor", rating=5, names=("A",)) +
     block(1, place="outdoor", rating=3, names=("B",)) + block(6), ""),
    ("Dwie skrajności, średnia zero", pairs([4,-4]*5), ""),
    ("Brak zmiany w dwóch parach", block(2, delta=0), "?Z= physical_activity"),
    ("Wstępne pogorszenie", block(3, delta=-1), "?Z- physical_activity"),
    ("Zaokrąglenie 50/101 do 0,50", gap(101,50,5), ""),
    ("Jedna wysoka aktywność w dwóch miejscach",
     block(6, place="outdoor", rating=5, names=("A",)) + block(6, names=("A",)), ""),
    ("Miejsce × towarzystwo, układ 2×2", sum([
        block(4, place=p, company=c, rating=5 if p=="outdoor" else 2, after=4 if c=="withOthers" else 2)
        for p,c in product(["outdoor","indoor"],["alone","withOthers"])], []), "P outdoor|S withOthers"),
    ("Średnia ujemna przy 70% popraw", pairs([1]*7+[-4]*3), ""),
    # Six of twelve pairs overlap (Jaccard 0.5). After P outdoor, one slot
    # remains and the key indoor precedes outdoor for the tied stable groups.
    ("Wysoka przyjemność bez poprawy, porównanie", block(6, delta=0, rating=5, place="outdoor")
     + block(6, delta=0, rating=2), "Z= physical_activity|P outdoor|Z= indoor"),
    ("Dwie oceny 5 bez par", block(2,rating=5), ""),
    ("Połowa par w każdą stronę", pairs([1,-1]*4), ""),
    ("Sześć zer bez pomiarów w dwóch wpisach", block(6,delta=0) + block(2,after=5), "Z= physical_activity"),
]

# Reference calculations use integer counts, rational averages and sorted middle indices.
def avg(values):
    return F(sum(values), len(values)) if values else None


def summary(rows):
    pairs = [(r.mood_before, r.mood_after) for r in rows if r.mood_before is not None]
    d = sorted(y-x for x,y in pairs)
    n = len(d)
    return dict(observations=n, mean_before=avg([x for x,y in pairs]),
                mean_after=avg([y for x,y in pairs]), mean_change=avg(d),
                median_change=F(d[(n-1)//2]+d[n//2], 2) if n else None,
                improved=sum(x>0 for x in d), unchanged=d.count(0), worsened=sum(x<0 for x in d))


def number(x):
    return None if x is None else float(x)


def rounded(x):
    return None if x is None else round(float(x), 2)


def compare(comp, rows):
    expected = summary(rows)
    for k,v in expected.items():
        value = rounded(v) if k in ("mean_before","mean_after") else number(v)
        assert getattr(comp,k) == value, (k,value,comp)


def groups(rows):
    result = {k: defaultdict(list) for k in ("category","location","company","activity")}
    for row in rows:
        for key in row.categories:
            result["category"][key].append(row)
        result["location"][row.place].append(row)
        result["company"][row.company].append(row)
        result["activity"][" ".join(row.activity.lower().split())].append(row)
    return result


def averages(stats, rows):
    ref = groups(rows)
    assert stats.total_entries == len(rows)
    assert stats.distinct_activities == stats.diversity.unique_activities == len(ref["activity"])
    assert stats.distinct_categories == stats.diversity.unique_categories == len(ref["category"])
    assert {v.value:v.count for v in stats.mood_after_distribution} == Counter(r.mood_after for r in rows)
    check = summary(rows)
    assert stats.mean_mood_change.observations == check["observations"]
    assert stats.mean_mood_change.mean == rounded(check["mean_change"])
    checked = 0
    for kind,actual in zip(ref, [stats.categories,stats.location_types,stats.company_types,stats.activity_occurrences]):
        assert len(actual) == len(ref[kind])
        for item in actual:
            label = " ".join(item.activity_name.lower().split()) if kind=="activity" else item.name
            data = ref[kind][label]
            assert item.count == item.mean_rating.observations == item.mean_mood_after.observations == len(data)
            assert item.mean_rating.mean == rounded(avg([x.rating for x in data]))
            assert item.mean_mood_after.mean == rounded(avg([x.mood_after for x in data]))
            compare(item.mood_comparison, data)
            checked += 1
    return checked
KEYS = dict(n="MINIMUM_OBSERVATIONS", gap="MINIMUM_MEAN_GAP", share="MINIMUM_DIRECTION_SHARE",
            change="MINIMUM_MEAN_CHANGE", support="MINIMUM_SUPPORTING_ACTIVITIES",
            overlap="DUPLICATE_OVERLAP", priority="PRIORITY_OBSERVATIONS")
BASE = dict(n=5, gap=F(1,2), share=F(7,10), change=F(1,2), support=2, overlap=F(4,5), priority=10)
VARIANTS = {"bazowy": BASE}
for key,values in dict(n=[4,6,8], gap=[F(3,10),F(3,4)], share=[F(3,5),F(4,5)],
                       change=[F(1,4),F(3,4)], support=[1,3], overlap=[F(7,10),F(9,10)],
                       priority=[8,12]).items():
    for v in values:
        VARIANTS[f"{key}={float(v):g}"] = {**BASE, key:v}

LABELS = dict(physical_activity="Ruch", relaxation="Relaks", learning="Nauka", creativity="Kreatywność",
              other="Inne", socializing="Spotkania", outdoor="Na zewnątrz", indoor="Wewnątrz",
              mixed="W obu środowiskach", alone="Samodzielnie", withOthers="Z innymi")


def fmt(x):
    return f"{float(x):.2f}".rstrip("0").rstrip(".").replace(".", ",")


def code(item):
    return ("?" if item.pattern.preliminary else "") + {
        "moodChange": "Z"+{1:"+",0:"=",-1:"-",None:""}[item.direction],
        "rating":"P", "moodAfter":"S"}[item.pattern.metric]


def reference(rows, cfg):
    """Enumerate eligible observations independently of production helpers and selection."""
    answers = {}
    def split(rs):
        return list(groups(rs)["activity"].values())

    def direction(ds, preliminary):
        if not ds:
            return None
        threshold = 1 if preliminary else cfg["share"]
        for sign in (-1,0,1):
            count = sum((x>0)-(x<0)==sign for x in ds)
            if count < threshold*len(ds):
                continue
            if (sign and sign*sum(ds)>=cfg["change"]*len(ds)) or (
                    not sign and abs(sum(ds))<cfg["change"]*len(ds)):
                return sign
        return None

    def deltas(rs):
        return [r.mood_after-r.mood_before for r in rs if r.mood_before is not None]

    for dim,partition in groups(rows).items():
        if dim=="activity":
            continue
        for key,rs in partition.items():
            ds = deltas(rs)
            early = len(ds)<cfg["n"]
            sign = direction(ds,early)
            paired_groups = [deltas(g) for g in split(rs) if deltas(g)]
            agree = sum(direction(d,early)==sign for d in paired_groups)
            if len(ds)>=2 and sign is not None and agree>=cfg["support"]:
                kind = ("?" if early else "") + "Z" + {-1:"-",0:"=",1:"+"}[sign]
                events = sum((x>0)-(x<0)==sign for x in ds)
                answers[dim,(key,),kind] = ([f"{events} z {len(ds)} pełnych pomiarów",
                    fmt(avg(ds))+" pkt"], [f"{agree} z {len(paired_groups)} "])
            if 3<=len(rs)<cfg["n"] and min(r.rating for r in rs)>=4 and len(split(rs))>=cfg["support"]:
                answers[dim,(key,),"?P"] = ([fmt(avg([r.rating for r in rs]))+"/5"],[f" {len(split(rs))} różnych"])
            if len(rs)<cfg["n"]:
                continue
            others = {"rest:"+key:[r for r in rows if key not in r.categories]} if dim=="category" else partition
            for other,low in others.items():
                if other==key or len(low)<cfg["n"]:
                    continue
                for metric,field in [("P","rating"),("S","mood_after")]:
                    def calc(data):
                        return avg([getattr(r,field) for r in data])
                    hi,lo = calc(rs),calc(low)
                    if hi-lo<cfg["gap"]:
                        continue
                    a = sum(calc(g)>lo for g in split(rs))
                    b = sum(calc(g)<hi for g in split(low))
                    if min(a,b)>=cfg["support"]:
                        answers[dim,(key,other),metric] = ([fmt(hi)+"/5",fmt(lo)+"/5"],
                            [f" {a} z {len(split(rs))} ", f" {b} z {len(split(low))} "])
    return answers


def verify_candidates(items, ref):
    actual = {(c.dimension,c.key,code(c)) for c in items}
    assert len(items)==len(actual) and actual==set(ref), actual.symmetric_difference(ref)
    for c in items:
        p = c.pattern
        k = code(c)
        figures,counts = ref[c.dimension,c.key,k]
        assert p.group_key==c.key[0] and p.group_dimension==c.dimension
        assert [x.value for x in p.figures]==figures
        assert all(x in p.diversity for x in counts), (p.diversity,counts)
        assert p.description and p.details and figures[0] in p.evidence
        if "Z" in k:
            assert p.evidence==figures[0] and figures[1] in p.details
            assert {"+":"lepiej","-":"gorzej","=":"nie zmienia"}[k[-1]] in p.title
            assert ("Pierwsze pomiary" in p.title)==p.preliminary
        else:
            assert p.title.startswith({"P":"Wyżej oceniasz","?P":"Na razie","S":"Samopoczucie po"}[k])
            sizes = [len(c.higher)] + ([len(c.lower)] if c.lower else [])
            for f,n in zip(p.figures,sizes):
                assert f.note.split()[0]==str(n) and f.note in p.evidence
            if c.lower:
                assert [f.label for f in p.figures]==[LABELS[c.key[0]], LABELS.get(c.key[1],"Pozostałe wpisy")]
                assert figures[1] in p.evidence


def grid():
    # 221 paired histories, 70 contrasts, 7 rating histories and 4 overlap probes.
    for n in range(2,15):
        for k in range(n+1):
            yield f"pary {k}/{n}", pairs([1]*k+[0]*(n-k))
            if k:
                yield f"spadki {k}/{n}", pairs([-1]*k+[0]*(n-k))
    for n,k in product([4,5,6,7,8,10,12],range(5)):
        data=gap(n,k)
        yield f"różnica P n={n} k={k}",data
        yield f"różnica S n={n} k={k}",[replace(r,mood_after=r.rating,rating=3) for r in data]
    for n in range(2,9):
        yield f"przyjemność {n}",block(n,rating=4)
    for n in range(6,10):
        yield f"pokrycie {n}",coverage(n)


def workload():
    for i,(name,rs,expected) in enumerate(CASES,1):
        yield f"K{i:02}",name,rs,expected
    for letter,inputs in [("H",HISTORIES.items()),("G",grid())]:
        for i,(name,rs) in enumerate(inputs,1):
            yield f"{letter}{i:03}",name,rs,None


def evaluate(rows, cfg):
    with ExitStack() as stack:
        if cfg!=BASE:
            for k,v in cfg.items():
                if v!=BASE[k]:
                    stack.enter_context(patch.object(patterns, KEYS[k], float(v) if k=="change" else v))
        parts = groups(rows)
        keys = {r.id:" ".join(r.activity.lower().split()) for r in rows}
        candidates = patterns.build_candidates(rows, keys, parts["category"], parts["location"], parts["company"])
        verify_candidates(candidates, reference(rows,cfg))
        selected = patterns.select_patterns(candidates)
        assert selected==patterns.select_patterns(list(reversed(candidates)))
        assert len(selected)<=3 and sum(p.preliminary for p in selected)<=1
        chosen = [next(c for c in candidates if c.pattern is p) for p in selected]
        return candidates,chosen


def export(path, data):
    with path.open("w",encoding="utf-8",newline="") as out:
        writer=csv.DictWriter(out,fieldnames=list(data[0]),lineterminator="\n")
        writer.writeheader()
        writer.writerows(data)


def brief(items):
    return "|".join(code(c)+" "+c.key[0] for c in items)


def identity(items):
    return [(code(c),c.dimension,c.key) for c in items]


@contextmanager
def isolated_engine(postgres):
    if not postgres:
        yield sa.create_engine("sqlite+pysqlite:///:memory:")
        return

    # No external URL, no host volumes, no app .env, random credentials.
    secret=secrets.token_hex(24)
    def docker(*args):
        return subprocess.check_output(["docker",*args],text=True,
            env={**os.environ,"POSTGRES_PASSWORD":secret}).strip()

    container=docker("run","--rm","--pull=never","-d","--tmpfs","/var/lib/postgresql/data:rw,size=512m",
                     "-p","127.0.0.1::5432","-e","POSTGRES_PASSWORD","-e","POSTGRES_DB=validation_stats","postgres:16")
    try:
        host,port=docker("port",container,"5432/tcp").split(":")
        assert host=="127.0.0.1" and int(port)>1024 and int(port)!=5432
        url=sa.URL.create("postgresql+psycopg",username="postgres",password=secret,host=host,port=int(port),database="validation_stats")
        engine=sa.create_engine(url)
        for _ in range(60):
            try:
                with engine.connect() as c:
                    assert c.exec_driver_sql("select current_database()").scalar()=="validation_stats"
                    print("PostgreSQL",c.exec_driver_sql("show server_version").scalar())
                    assert not sa.inspect(c).get_table_names()
                break
            except sa.exc.OperationalError:
                time.sleep(0.5)
        else:
            raise TimeoutError("Temporary PostgreSQL did not start")
        yield engine
        engine.dispose()
    finally:
        docker("stop",container)


def run(out,engine):
    assert all(getattr(patterns,KEYS[k])==v for k,v in BASE.items())
    assert (patterns.MAX_PATTERNS,patterns.MINIMUM_PRELIMINARY_PAIRS)==(3,2)
    Base.metadata.create_all(engine)
    controls, results, metrics, history, messages = [],[],[],[],{}
    checked=0
    with Session(engine,expire_on_commit=False) as session:
        for i,(idx,name,source,expected) in enumerate(workload(),1):
            rows=[replace(r,id=j) for j,r in enumerate(source,1)]
            history.extend({"case":idx,**asdict(r),"categories":" ".join(r.categories)} for r in rows)
            owner=UUID(int=i)
            session.add(User(id=owner,email=f"case{i}@example.test"))
            session.flush()
            entries=[ActivityEntry(user_id=owner,activity_name=r.activity,date=datetime(2026,1,1,tzinfo=timezone.utc),
                categories=list(r.categories),location_type=r.place,company_type=r.company,
                mood_before=r.mood_before,mood_after=r.mood_after,rating=r.rating,emotions=["calm"]) for r in rows]
            session.add_all(entries)
            session.flush()
            stats=analytics.build_statistics(session,owner)
            checked+=averages(stats,rows)
            comp=mood_comparison(entries)
            compare(comp,rows)
            metrics.append(dict(case=idx,profile=name,entries=len(rows),groups=len(groups(rows)["activity"]),
                                **{"ref_"+k:str(v) for k,v in summary(rows).items()},**comp.model_dump()))
            for variant,cfg in VARIANTS.items():
                try:
                    candidates,chosen=evaluate(rows,cfg)
                except AssertionError:
                    print("Mismatch",idx,name,variant)
                    raise
                if variant=="bazowy":
                    assert stats.patterns==[c.pattern for c in chosen],idx
                    baseline=identity(chosen)
                    messages[idx]=[p.model_dump(by_alias=True) for p in stats.patterns]
                    if expected is not None:
                        controls.append(dict(case=idx,profile=name,expected=expected,observed=brief(chosen),
                                             status="PASS" if brief(chosen)==expected else "FAIL"))
                counts=Counter(code(c) for c in chosen)
                results.append(dict(case=idx,variant=variant,qualified=len(candidates),shown=len(chosen),
                    changed=int(identity(chosen)!=baseline),selected=brief(chosen),**{k:counts[k] for k in TYPES}))
    export(out/"scenarios.csv",controls)
    export(out/"metrics.csv",metrics)
    export(out/"inputs.csv",history)
    export(out/"runs.csv",results)
    (out/"messages.json").write_text(json.dumps(messages,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    totals=[]
    for group in ["K","H","G","KHG"]:
        for variant in VARIANTS:
            subset=[r for r in results if r["case"][0] in group and r["variant"]==variant]
            totals.append(dict(corpus=group,variant=variant,profiles=len(subset),with_result=sum(r["shown"]>0 for r in subset),
                **{k:sum(r[k] for r in subset) for k in ["qualified","shown","changed",*TYPES]}))
    export(out/"sensitivity.csv",totals)
    failures=[c for c in controls if c["status"]!="PASS"]
    print(len(metrics),"histories,",len(history),"entries,",checked,"groups,",len(results),"runs")
    print("Predefined selections:",len(controls)-len(failures),"/",len(controls))
    for c in failures:
        print(c)
    assert not failures


TYPES=("Z+","Z-","Z=","P","S","?Z+","?Z-","?Z=","?P")
if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("destination",type=Path,nargs="?",default=ROOT/"docs"/"validation")
    parser.add_argument("--postgres",action="store_true")
    args=parser.parse_args()
    destination=args.destination
    destination.mkdir(parents=True,exist_ok=True)
    with isolated_engine(args.postgres) as db:
        run(destination,db)
