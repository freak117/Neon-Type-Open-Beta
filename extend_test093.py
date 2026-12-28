from pathlib import Path
p=Path("test_v093.py");s=p.read_text(encoding="utf-8-sig")
s=s.replace("import tempfile, hashlib, io, zipfile","import tempfile, hashlib, io, zipfile, json, os")
old='    print("Window adaptive Apply/approval, clean+mask, protected SFX, PNG/ZIP, project persistence PASS")\n    return 0'
new='''    print("Window adaptive Apply/approval, clean+mask, protected SFX, PNG/ZIP, project persistence PASS")
    if os.environ.get("NEON093_LAB"):
        real_check(Path(os.environ["NEON093_LAB"]))
    return 0

def real_check(stage2):
    import adaptive_bridge as bridge
    d=stage2/"cases"/"GT03-01"
    im=Image.open(d/"input.png").convert("RGB")
    original=np.array(im);truth=np.array(Image.open(d/"truth.png").convert("RGB"))
    ink=np.array(Image.open(d/"target.png").convert("L"))>0
    before=hashlib.sha256(im.tobytes()).hexdigest()
    try:
        cleaned,mask,info=ac.execute(im)
        assert info.get("backend")=="anime_lama" and "SAM" in info.get("models",[]),info
        score=float(np.abs(np.array(cleaned).astype(float)-truth)[ink].mean())
        assert score<20,score
        assert np.array_equal(np.array(cleaned)[mask==0],original[mask==0])
        r=ec.Region([0,0,im.width,im.height],source_text="ORIGINAL",kind="Название",approved=True,force=True,cleanup_model="adaptive",mask_model="hybrid")
        page=ec.Page("actual",im,[r])
        notes=[];ids=set();tile,errors=ec.render_page(page,mode="clean",notices=notes,rendered_ids=ids)
        assert not errors and r.region_id in ids,(errors,notes)
        assert tile.tobytes()==cleaned.tobytes()
        masked,errors=ec.render_page(page,mode="mask")
        assert not errors and np.array_equal(np.array(masked)[mask==0],original[mask==0])
        assert hashlib.sha256(im.tobytes()).hexdigest()==before
        if os.environ.get("NEON093_ACTUAL_REPORT"):
            Path(os.environ["NEON093_ACTUAL_REPORT"]).write_text(json.dumps({"pass":True,"route":info,"MAE":score,"actual_clean_pixel_parity":True,"mask_outside_unchanged":True},ensure_ascii=False,indent=2),encoding="utf8")
        print("Real CTD/CTM/SAM+Anime-LaMa via production render_page PASS: MAE",score)
    finally:bridge._stop()
'''
assert old in s;s=s.replace(old,new,1);p.write_text(s,encoding="utf-8")
