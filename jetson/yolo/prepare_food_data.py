"""1단계: 음식 평가·보정용 이미지 준비 (COCO val2017에서 5종 음식이 있는 사진만 골라냄).

    python3 jetson/yolo/prepare_food_data.py                       # COCO 내려받기(약 1GB) + 변환
    python3 jetson/yolo/prepare_food_data.py --extra-calib ~/my_apples   # 직접 찍은 사진을 INT8 보정에 추가

- YOLO26n은 COCO로 학습된 모델이라 바나나·사과·오렌지·브로콜리·당근을 이미 안다. 따로 학습하지 않는다.
- 사진을 '보정용(calib)'과 '평가용(eval)'으로 겹치지 않게 나눈다. INT8 보정에 쓴 사진으로 정확도를 재면 안 되기 때문.
- 라벨은 음식 5종만 남긴다. 그래서 평가 mAP는 음식 5종 기준이다.
"""
import argparse
import json
import os
import random
import shutil
import sys
import urllib.request
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CALIB_YAML, EVAL_YAML, FOODS, MODEL, WORK, name_to_id  # noqa: E402

COCO_IMG = "http://images.cocodataset.org/zips/val2017.zip"
COCO_ANN = "http://images.cocodataset.org/annotations/annotations_trainval2017.zip"


def download(url, dst):
    if os.path.exists(dst):
        return
    print("내려받는 중:", url)
    tmp = dst + ".part"
    urllib.request.urlretrieve(url, tmp)
    os.replace(tmp, dst)


def write_yaml(path, root, split_dir, names):
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"path: {root}\ntrain: {split_dir}\nval: {split_dir}\nnames:\n")  # train은 형식상 필요 (학습 안 함)
        for i in sorted(names):
            f.write(f"  {i}: {names[i]}\n")


def main(args):
    from ultralytics import YOLO
    names = YOLO(MODEL).names                       # COCO 80종 이름 (모델 순서)
    nid = name_to_id(names)
    food_ids = {n: nid[n] for n in FOODS}

    coco = os.path.join(WORK, "coco")
    os.makedirs(coco, exist_ok=True)
    ann_json = os.path.join(coco, "annotations", "instances_val2017.json")
    img_dir = os.path.join(coco, "val2017")
    if not os.path.exists(ann_json):
        z = os.path.join(coco, "annotations.zip"); download(COCO_ANN, z)
        zipfile.ZipFile(z).extractall(coco)
    if not os.path.isdir(img_dir):
        z = os.path.join(coco, "val2017.zip"); download(COCO_IMG, z)
        zipfile.ZipFile(z).extractall(coco)

    ann = json.load(open(ann_json))
    cat2name = {c["id"]: c["name"] for c in ann["categories"]}
    imgs = {im["id"]: im for im in ann["images"]}
    labels = {}
    for a in ann["annotations"]:
        n = cat2name[a["category_id"]]
        if n not in food_ids or a.get("iscrowd"):
            continue
        im = imgs[a["image_id"]]
        x, y, w, h = a["bbox"]
        W, H = im["width"], im["height"]
        line = f"{food_ids[n]} {(x + w / 2) / W:.6f} {(y + h / 2) / H:.6f} {w / W:.6f} {h / H:.6f}"
        labels.setdefault(a["image_id"], []).append(line)

    ids = sorted(labels)
    random.Random(12).shuffle(ids)
    calib_ids, eval_ids = ids[:args.calib], ids[args.calib:]
    out = os.path.join(WORK, "food")
    if os.path.isdir(out):
        shutil.rmtree(out)
    counts = {}
    for split, sid in [("calib", calib_ids), ("eval", eval_ids)]:
        os.makedirs(f"{out}/{split}/images", exist_ok=True); os.makedirs(f"{out}/{split}/labels", exist_ok=True)
        c = {n: 0 for n in FOODS}
        for i in sid:
            fn = imgs[i]["file_name"]
            shutil.copy(os.path.join(img_dir, fn), f"{out}/{split}/images/{fn}")
            with open(f"{out}/{split}/labels/{fn.rsplit('.', 1)[0]}.txt", "w") as f:
                f.write("\n".join(labels[i]) + "\n")
            for l in labels[i]:
                c[names[int(l.split()[0])]] += 1
        counts[split] = {"images": len(sid), "boxes": c}

    if args.extra_calib:   # 직접 찍은 사진 (라벨 없이 보정에만 사용)
        n = 0
        for fn in sorted(os.listdir(args.extra_calib)):
            if fn.lower().endswith((".jpg", ".jpeg", ".png")):
                shutil.copy(os.path.join(args.extra_calib, fn), f"{out}/calib/images/own_{fn}")
                open(f"{out}/calib/labels/own_{fn.rsplit('.', 1)[0]}.txt", "w").close()
                n += 1
        counts["calib"]["own_photos"] = n

    write_yaml(CALIB_YAML, out, "calib/images", names)
    write_yaml(EVAL_YAML, out, "eval/images", names)
    json.dump(counts, open(os.path.join(WORK, "food_data.json"), "w"), ensure_ascii=False, indent=1)
    print(json.dumps(counts, ensure_ascii=False, indent=1))
    print(f"✅ 보정용 {CALIB_YAML}\n✅ 평가용 {EVAL_YAML}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--calib", type=int, default=100, help="INT8 보정에 쓸 COCO 사진 수 (나머지는 평가용)")
    ap.add_argument("--extra-calib", help="직접 찍은 사진 폴더 (보정용에만 추가)")
    main(ap.parse_args())
