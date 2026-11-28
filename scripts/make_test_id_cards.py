"""Draws fake ID cards (made-up data, valid checksums) to test sr_customisation.id_reader without real IDs.
Run: python scripts/make_test_id_cards.py ; pictures go to /tmp/idtest. Needs Pillow and DejaVu fonts."""
import os
os.makedirs("/tmp/idtest", exist_ok=True)
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import glob, random
fp=glob.glob('/usr/share/fonts/**/DejaVuSans.ttf',recursive=True)[0]
fm=glob.glob('/usr/share/fonts/**/DejaVuSansMono.ttf',recursive=True)[0]
_D=((0,1,2,3,4,5,6,7,8,9),(1,2,3,4,0,6,7,8,9,5),(2,3,4,0,1,7,8,9,5,6),(3,4,0,1,2,8,9,5,6,7),(4,0,1,2,3,9,5,6,7,8),(5,9,8,7,6,0,4,3,2,1),(6,5,9,8,7,1,0,4,3,2),(7,6,5,9,8,2,1,0,4,3),(8,7,6,5,9,3,2,1,0,4),(9,8,7,6,5,4,3,2,1,0))
_P=((0,1,2,3,4,5,6,7,8,9),(1,5,7,6,2,8,3,0,9,4),(5,8,0,3,7,9,6,1,4,2),(8,9,1,6,0,4,3,5,2,7),(9,4,5,3,1,2,6,8,7,0),(4,2,8,6,5,7,3,9,0,1),(2,7,9,3,8,0,6,4,1,5),(7,0,4,6,9,1,3,2,5,8))
INV=(0,4,3,2,1,5,6,7,8,9)
def vcheck(n):
    c=0
    for i,ch in enumerate(reversed(n)): c=_D[c][_P[(i+1)%8][int(ch)]]
    return str(INV[c])
aad="4999"+"1234"+"567"; aad+=vcheck(aad)
def card(name,lines,size=34,font=fp,bg=(245,240,225),w=1000):
    im=Image.new("RGB",(w,120+len(lines)*62),bg); d=ImageDraw.Draw(im); f=ImageFont.truetype(font,size)
    y=40
    for ln in lines: d.text((50,y),ln,fill=(20,20,20),font=f); y+=58
    im.save(f"/tmp/idtest/{name}.png")
    # camera-like: rotate + blur + noise
    im2=im.rotate(2,expand=True,fillcolor=bg).filter(ImageFilter.GaussianBlur(0.8))
    im2.save(f"/tmp/idtest/{name}_cam.jpg",quality=70)
card("aadhaar",["Government of India","Ravi Kumar","DOB: 15/08/1990","MALE",aad[:4]+" "+aad[4:8]+" "+aad[8:]])
card("aadhaar_back",["Address:","S/O Suresh Kumar, 12 MG Road,","Indiranagar, Bengaluru,","Karnataka - 560038",aad[:4]+" "+aad[4:8]+" "+aad[8:]])
card("pan",["INCOME TAX DEPARTMENT","Permanent Account Number Card","ABCPK1234F","Name","RAVI KUMAR","Father's Name","SURESH KUMAR","Date of Birth","15/08/1990"])
card("dl",["Driving Licence","DL No: KA03 20110012345","Name: RAVI KUMAR","DOB: 15/08/1990","Address: 12 MG Road, Bengaluru 560038"])
card("voter",["ELECTION COMMISSION OF INDIA","ELECTOR PHOTO IDENTITY CARD","ABC1234567","Elector's Name : Ravi Kumar","Father's Name : Suresh Kumar"])
card("passport",["P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<","L898902C36UTO7408122F1204159ZE184226B<<<<<10"],size=24,font=fm,bg=(250,250,250),w=1000)
print(aad)
