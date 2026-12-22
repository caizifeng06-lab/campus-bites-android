"""One short-lived offline RapidOCR process. Pixels in, positioned words out."""
import io
import json
import sys

from PIL import Image
import cv2
import numpy as np
from rapidocr_onnxruntime import RapidOCR


def detect(raw,engine=None,width=960):
    with Image.open(io.BytesIO(raw)) as im:
        if im.format!="JPEG" or min(im.size)<160 or max(im.size)>4096 or im.width*im.height>8_000_000:
            raise ValueError
        im.thumbnail((width,3000),Image.Resampling.LANCZOS)
        image=cv2.cvtColor(np.asarray(im.convert("RGB")),cv2.COLOR_RGB2BGR)
    cv2.setNumThreads(1)
    engine=engine or RapidOCR()
    words,_=engine(image,use_cls=False)
    return [[(int(box[0][0]),int(box[0][1]),text,float(score)) for box,text,score in (words or [])],image.shape[1]]


if __name__=="__main__":
    try:
        data=detect(sys.stdin.buffer.read(1_400_001))
        sys.stdout.buffer.write(json.dumps(data).encode("ascii"))
    except Exception:
        sys.exit(2)
