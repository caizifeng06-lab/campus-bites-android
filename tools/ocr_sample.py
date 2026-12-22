"""Generate a fictional order-history screenshot. No customer input is read."""
from pathlib import Path
import sys

from PIL import Image,ImageDraw,ImageFont


def sample(dest):
    canvas=Image.new("RGB",(960,2080),"#f5f5f5")
    d=ImageDraw.Draw(canvas)

    def label(x,y,s,size=32,bold=False,color="#111111"):
        font=ImageFont.truetype("C:/Windows/Fonts/msyh"+("bd" if bold else "")+".ttc",size)
        d.text((x,y),s,font=font,fill=color)

    label(406,104,"全部订单",40,True)
    orders=[("南门面馆","鸡蛋汤面","9.50","2026-01-02 12:16"),
            ("清粥小店","紫薯小米粥","8.00","2026-01-03 08:26"),
            ("东门食堂","香菇鸡肉饭","12.30","2026-01-04 18:20")]
    for index,(shop,dish,total,stamp) in enumerate(orders):
        y=365+index*491
        d.rounded_rectangle((25,y,935,y+457),radius=22,fill="#ffffff")
        d.rounded_rectangle((54,y+38,145,y+127),radius=15,fill="#ffe800")
        label(168,y+41,shop,36,True)
        label(810,y+43,"已完成",32)
        label(168,y+103,stamp,28,False,"#555555")
        d.rounded_rectangle((56,y+156,234,y+318),radius=10,fill="#feeddd")
        label(259,y+215,dish,33)
        label(787,y+211,"¥"+total,34,True)
        label(803,y+259,"共1件",29)
        label(744,y+366,"再来一单",31)
    with dest.open("xb") as f:
        canvas.save(f,"JPEG",quality=96)


if __name__=="__main__":
    sample(Path(sys.argv[1]))
