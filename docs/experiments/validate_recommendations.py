"""Synthetic recommendation validation. No external database URL accepted."""
import argparse
import csv
import hashlib
import json
import os
import secrets
import subprocess
import sys
import time
from contextlib import contextmanager
from dataclasses import asdict, replace
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path
from statistics import mean, median
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
if not __debug__:
    raise RuntimeError("Run without -O")

from app.api.routes.recommendations import generate_recommendations
from app.db.base import Base
from app.models import (ActivityEntry, CatalogActivity, RecommendationBatch,
                        SavedActivity, Tag, User, UserTagPreference, UserFeaturePreference)
from app.services import catalog_recommendations as rec
from scripts.import_catalog import import_catalog, DATA_DIR

C = rec.DEFAULT_CATALOG_RECOMMENDATION_CONFIG
ROUNDS = 8
# Manual lists based on activity descriptions, frozen before scoring.
LABELS = {
    "M": """walk park_walk architecture_walk errand_walk gentle_movement seated_movement
        desk_mobility dance dance_steps dance_turns soft_ball indoor_laps outdoor_hopscotch
        balloon_volley table_pingpong step_and_tap orientation_stroll mirror_steps hallway_route
        rhythm_walk basket_shots nature_trail_walk bike_ride home_stretch home_workout park_frisbee
        phone_free_stroll evening_yoga evening_stroll""",
    "C": """quiet_reading poem_reading audiobook_pause nature_watch cloud_shapes bird_listening
        tea_pause coloring window_break knitting_sample comic_pause day_highlights soft_video
        library_corner slow_snack garden_reading music_listening nature_sounds_pause
        breathing_pause evening_yoga reading_nook""",
    "R": """quiet_reading poem_reading comic_pause library_corner garden_reading small_reading_club
        local_history curious_article hobby_article""",
    "A": """sketch gesture_sketch shadow_sketch paper_craft paper_collage paper_folds watercolor_card
        fabric_pattern comic_strip lettering postcard_message room_moodboard still_life paper_puppet
        book_cover imaginary_map digital_collage joint_collage coloring photo_frame_craft""",
    "N": """nature_trail_walk park_walk nature_watch cloud_shapes bird_listening garden_reading
        plant_guide garden_water plant_corner flower_arrangement weather_notes""",
}
B, Q, T, S, H = "bike_ride", "quiet_reading", "tea_pause", "sketch", "home_workout"
MOVE = [(B,5,2,5),(H,4,3,4)]
REST = [(Q,5,2,4),(T,4,2,5)]
# quiz, history (code, rating, before, after), intent, saved codes
CASES = {
    "start": ("", [], "", []),
    "ruchQ": ("movement", [], "M", []),
    "ciszaQ": ("calm", [], "C", []),
    "lekturaQ": ("reading", [], "R", []),
    "naturaQ": ("nature", [], "N", []),
    "plus": ("", [(B,5,None,3)], "M", []),
    "minus": ("", [(B,1,None,3)], "", []),
    "neutral": ("", [(B,3,3,3)], "", []),
    "poprawa": ("", [(B,3,1,5)], "M", []),
    "spadek": ("", [(B,3,5,1)], "", []),
    "brak1": ("", [(B,4,None,1)], "M", []),
    "brak5": ("", [(B,4,None,5)], "M", []),
    "historia": ("", REST, "C", []),
    "rysunek": ("", [(S,5,2,5)], "A", []),
    "ruch": ("movement physical_activity outdoor", MOVE, "M", []),
    "spokoj": ("calm reading indoor alone", REST, "C", []),
    "konflikt": ("reading calm", MOVE, "", []),
    "zapis": ("movement physical_activity outdoor", MOVE, "M", ["walk","park_walk"]),
    "mieszany": ("movement calm", [(B,4,1,5),(Q,4,5,1)], "M", []),
    "odwrotny": ("movement calm", [(B,4,5,1),(Q,4,1,5)], "C", []),
    "czesciowy": ("reading", [(Q,4,1,4),(B,2,None,5)], "R", []),
}
VARIANTS = ["B","Q","P","H","F","L","M","R"]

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
                     "-p","127.0.0.1::5432","-e","POSTGRES_PASSWORD","-e","POSTGRES_DB=activity_rotation_test_eval","postgres:16")
    try:
        host,port=docker("port",container,"5432/tcp").split(":")
        assert host=="127.0.0.1" and int(port)>1024 and int(port)!=5432
        url=sa.URL.create("postgresql+psycopg",username="postgres",password=secret,host=host,port=int(port),database="activity_rotation_test_eval")
        engine=sa.create_engine(url)
        for _ in range(60):
            try:
                with engine.connect() as c:
                    assert c.exec_driver_sql("select current_database()").scalar()=="activity_rotation_test_eval"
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



def save(out, name, rows):
    with (out / (name+".csv")).open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def seed(db, uid, quiz, history, saved, items, tags):
    user = User(id=uid, email=f"case{uid.int}@example.test")
    db.add(user)
    db.flush()
    for word in quiz.split():
        if word in rec.QUIZ_TAG_CODES:
            db.add(UserTagPreference(user_id=uid, tag_id=tags[word]))
        else:
            kind = {"outdoor":"location","indoor":"location","physical_activity":"category","alone":"company"}[word]
            db.add(UserFeaturePreference(user_id=uid, kind=kind, value=word))
    for code, rating, before, after in history:
        x = items[code]
        db.add(ActivityEntry(user_id=uid, catalog_activity_id=x.id, activity_name=x.name,
            date=datetime(2026,1,1,tzinfo=timezone.utc), rating=rating, mood_before=before,
            mood_after=after, emotions=["calm"], categories=[x.category], company_type="alone",
            location_type="outdoor" if code == B else "indoor"))
    for code in saved:
        db.add(SavedActivity(user_id=uid, catalog_activity_id=items[code].id,
                             name=items[code].name, from_recommendation=True))
    db.commit()
    return user


def run(out, engine):
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    print(import_catalog(factory))
    rows, times, signals = [], [], []
    with factory() as db:
        tags = {t.code:t.id for t in db.scalars(sa.select(Tag))}
        items = {x.code:rec._catalog_candidate(x,C) for x in db.scalars(
            sa.select(CatalogActivity).where(CatalogActivity.is_active).order_by(CatalogActivity.code))}
        by_id = {x.id:x for x in items.values()}
        assert len(items)==168 and all(set(v.split()) <= items.keys() for v in LABELS.values())
        for i,(name,(quiz,hist,label,saved)) in enumerate(CASES.items(),1):
            uid = UUID(int=i)
            user = seed(db,uid,quiz,hist,saved,items,tags)
            pool = [x for x in items.values() if x.code not in saved]
            full = rec.build_user_profile(db,uid)
            def sim(x, p=full):
                return rec.cosine_similarity(p.vector,x.vector)

            # Simple ranking uses all eligible codes, including zero and negative ties.
            fixed = {"B": sorted(pool,key=lambda x: hashlib.sha256(("42/"+x.code).encode()).digest())[:3]}
            for v, cfg in zip("QPHF", [replace(C,rating_weight=0,mood_weight=0),
                    replace(C,quiz_weight=0,mood_weight=0),replace(C,quiz_weight=0),C]):
                p = rec.build_user_profile(db,uid,cfg)
                fixed[v] = sorted(pool,key=lambda x:(-round(sim(x,p),12),x.code))[:3]
                if not p.vector:
                    fixed[v] = fixed["B"]
                signals.append(dict(case=name,variant=v,bike=round(sim(items[B],p),8),
                    book=round(sim(items[Q],p),8),workout=round(sim(items[H],p),8),
                    dimensions=len(p.vector)))
            for v,cfg in [("L",replace(C,mmr_lambda=1)),("M",C)]:
                fixed[v] = [r.candidate for r in rec.rank_with_mmr(pool,full.vector,full.performed_ids,cfg,
                            category_tags=full.category_tags,recent_ranks={})]
            seen = set()
            for n in range(1, ROUNDS+1):
                key = UUID(int=n)
                start = time.perf_counter_ns()
                result = generate_recommendations(user,db,key)
                ms = (time.perf_counter_ns()-start)/1e6
                times.append(dict(case=name,batch=n,ms=round(ms,4)))
                batch = [by_id[r.catalog_activity_id] for r in result.recommendations]
                assert n!=1 or batch==fixed["M"]
                assert all(r.reason.strip() for r in result.recommendations)
                assert result.reused_previous == bool(seen.intersection(x.code for x in batch))
                seen.update(x.code for x in batch)
                if n==1:
                    assert generate_recommendations(user,db,key)==result
                for v, selection in {**fixed,"R":batch}.items():
                    codes = [x.code for x in selection]
                    assert len(set(codes))==len(codes)<=3 and not set(saved).intersection(codes)
                    prev = set(rows[-len(VARIANTS)]["codes"].split()) if n>1 else set()
                    distances = [1-rec.cosine_similarity(a.vector,b.vector) for a,b in combinations(selection,2)]
                    rows.append(dict(case=name,variant=v,batch=n,label=label,codes=" ".join(codes),
                        count=len(codes),hits=len(set(codes)&set(LABELS[label].split())) if label else "",
                        cosine=round(mean(map(sim,selection)),8) if selection and full.vector else "",
                        ild=round(mean(distances),8) if distances else "",
                        repeats=len(prev.intersection(codes)) if n>1 else "",
                        reasons=" | ".join(x.reason for x in result.recommendations) if v=="R" else ""))
            assert len(list(db.scalars(sa.select(RecommendationBatch).where(
                RecommendationBatch.user_id==uid))))==ROUNDS
    out.mkdir(parents=True,exist_ok=True)
    with factory() as db:
        # Two identical users. Remove the first result for only one of them.
        stress = []
        for i in [51,52]:
            user = seed(db,UUID(int=i),"reading",[] ,[],items,tags)
            seen = set()
            for n in range(1,53):
                response = generate_recommendations(user,db,UUID(int=n))
                codes = [by_id[x.catalog_activity_id].code for x in response.recommendations]
                if n==1 and i==51:
                    original = codes
                if n==1 and i==52:
                    assert original==codes
                    db.add(SavedActivity(user_id=user.id,catalog_activity_id=items[codes[0]].id,
                                         name=items[codes[0]].name,from_recommendation=True))
                    db.commit()
                    replay = generate_recommendations(user,db,UUID(int=n))
                    assert [by_id[x.catalog_activity_id].code for x in replay.recommendations]==codes[1:]
                if i==52 and n>1:
                    assert original[0] not in codes
                count = db.scalar(sa.select(sa.func.count()).select_from(RecommendationBatch)
                                  .where(RecommendationBatch.user_id==user.id))
                assert count==min(n,50)
                stress.append(dict(saved=i==52,batch=n,codes=" ".join(codes),
                    repeated=len(seen.intersection(codes)),stored=count))
                seen.update(codes)
            if i==51:
                assert any(original[0] in r["codes"].split() for r in stress[1:])
    save(out,"stress",stress)
    save(out,"series",rows)
    save(out,"time",times)
    save(out,"signals",signals)
    (out/"design.json").write_text(json.dumps(dict(cases=CASES,labels={k:v.split() for k,v in LABELS.items()},
        config=asdict(C),penalty=rec.RECENCY_PENALTY,
        catalog_sha256=hashlib.sha256((DATA_DIR/"activities.tsv").read_bytes()).hexdigest()),indent=2)+"\n")
    summarize(out,rows,signals)
    print("ms median, p95 nearest rank",median(t["ms"] for t in times), sorted(t["ms"] for t in times)[-9])

def summarize(out, rows, signals):
    table = []
    for v in VARIANTS:
        rr = [r for r in rows if r["variant"]==v]
        after = [r for r in rr if r["batch"]>1]
        def avg(k):
            return round(mean(r[k] for r in rr if r[k]!=""),5)
        matched = [r for r in rr if r["case"] not in ("start","neutral","minus","spadek")]
        joint = [r for r in rr if r["label"] and all(CASES[r["case"]][:2])]
        distinct = {(r["case"],x) for r in rr for x in r["codes"].split()}
        table.append(dict(variant=v,p3=round(mean(r["hits"]/3 for r in rr if r["label"]),5),cos=avg("cosine"),ild=avg("ild"),
            n_cos=sum(r["cosine"]!="" for r in rr), n_ild=sum(r["ild"]!="" for r in rr),
            repeats=sum(r["repeats"] for r in after),slots=sum(r["count"] for r in after),
            unique=round(mean(len({x for r in rr if r["case"]==c for x in r["codes"].split()}) for c in CASES),3),
            cos17=round(mean(r["cosine"] for r in matched),5),
            p3_joint=round(mean(r["hits"]/3 for r in joint),5),
            repeats_any=sum(r["count"] for r in rr)-len(distinct),
            total=sum(r["count"] for r in rr),empty=sum(not r["count"] for r in rr)))
    save(out,"summary",table)
    s = {(r["case"],r["variant"]):r for r in signals}
    first = {r["case"]:r["codes"] for r in rows if r["variant"]=="M" and r["batch"]==1}
    assert first["ruchQ"]!=first["ciszaQ"]
    assert s["plus","F"]["workout"]>0>s["minus","F"]["workout"]
    assert s["poprawa","F"]["workout"]>0>s["spadek","F"]["workout"]
    assert first["brak1"]==first["brak5"] and s["neutral","F"]["dimensions"]==0
    assert s["mieszany","P"]["bike"]==s["odwrotny","P"]["bike"]
    assert s["mieszany","F"]["bike"]>s["odwrotny","F"]["bike"]
    assert s["mieszany","F"]["book"]<s["odwrotny","F"]["book"]
    assert not set(first["zapis"].split()) & {"walk","park_walk"}

    trend = []
    for n in range(1,ROUNDS+1):
        rr = [r for r in rows if r["variant"]=="R" and r["batch"]==n]
        trend.append(dict(batch=n,p3=round(mean(r["hits"]/3 for r in rr if r["label"]),5),
            cosine=round(mean(r["cosine"] for r in rr if r["cosine"]!=""),5),
            ild=round(mean(r["ild"] for r in rr if r["ild"]!=""),5)))
    save(out,"trend",trend)
    chart(out/"variants.svg","Trafność syntetyczna i różnorodność",
          ["B · baza","Q · quiz","P · oceny","H · historia","F · pełny","L · filtry","M · MMR","R · rotacja"],
          table,"ild","ILD","16 profili z etykietą  /  ILD dla serii z co najmniej dwiema pozycjami")
    chart(out/"rotation.svg","Kolejne serie z rotacją",[f"Seria {n}" for n in range(1,9)],
          trend,"cosine","Cosinus","16 profili z etykietą  /  17 profili z niezerowym wektorem i wynikami")


def chart(path,title,labels,data,metric,legend,note):
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="880" height="590" viewBox="0 0 880 590">',
           '<rect width="880" height="590" fill="white"/><g font-family="Arial,sans-serif" fill="#152e46">']
    def write(x,y,t,size=16):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}">{t}</text>')
    write(25,36,title,25)
    write(25,63,note,15)
    for i in range(6):
        x = 155+124*i
        svg.append(f'<path d="M{x} 115v433" stroke="#d3dde6"/>')
        write(x-8,570,str(i/5).replace(".",","),14)
    for j,(key,color,desc) in enumerate([("p3","#125995","Precision@3"),(metric,"#ad4b19",legend)]):
        svg.append(f'<rect x="{155+j*210}" y="83" width="24" height="14" fill="{color}"/>')
        write(189+j*210,96,desc)
        for i,(label,r) in enumerate(zip(labels,data)):
            y = 121+i*54+j*19
            if j==0:
                write(25,y+22,label)
            width = 620*r[key]
            svg.append(f'<rect x="155" y="{y}" width="{width}" height="15" fill="{color}"/>')
            write(162+width,y+13,format(r[key],".3f").replace(".",","),14)
    path.write_text("\n".join(svg+["</g></svg>"])+"\n", encoding="utf-8")

if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--postgres",action="store_true")
    parser.add_argument("--tests",action="store_true",help="Run regression tests in a separate disposable PostgreSQL")
    parser.add_argument("--out",required=True,type=Path)
    args = parser.parse_args()
    with isolated_engine(args.postgres) as engine:
        run(args.out,engine)
    if args.tests:
        with isolated_engine(True) as engine:
            env = dict(os.environ, RECOMMENDATION_TEST_DATABASE_URL=engine.url.render_as_string(hide_password=False))
            subprocess.run([sys.executable,"-B","-m","pytest","-p","no:cacheprovider","-q",
                            "tests/test_catalog_recommendations.py","tests/test_catalog_recommendations_api.py",
                            "tests/test_recommendation_rotation.py"],cwd=ROOT,env=env,check=True)
