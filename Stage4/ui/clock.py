"""Shared clock mark, drawn at high resolution for crisp small icons."""
from PIL import Image, ImageDraw
from math import cos, sin, pi

def clock(size):
    image = Image.new('RGBA',(512,512))
    draw = ImageDraw.Draw(image)
    draw.ellipse((8,8,504,504),fill='#725994',outline='#d1bbed',width=15)
    for i in range(12):
        angle = i*pi/6
        x,y = 256+192*cos(angle),256+192*sin(angle)
        r = 13 if i%3==0 else 7
        draw.ellipse((x-r,y-r,x+r,y+r),fill='#fff8ed')
    for x,y in [(163,197),(380,174)]:
        draw.line((256,256,x,y),fill='#fff8ed',width=33)
        draw.ellipse((x-16,y-16,x+16,y+16),fill='#fff8ed')
    draw.ellipse((230,230,282,282),fill='#ffd1ad')
    return image.resize((size,size),Image.Resampling.LANCZOS)
