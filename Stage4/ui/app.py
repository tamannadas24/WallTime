import json
import time
import uuid
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox
from PIL import Image, ImageOps, ImageDraw, ImageTk

from core.config import ConfigStore
from core.models import AppConfig, format_time_12h, normalize_time_str
from core.scheduler import evaluate_schedule
from system.wallpaper import validate_image
from background import windows
from background.bridge import publish

from ui.clock import clock
from math import sin, cos, pi, ceil

def palette(dark):
    global BG,INK,SOFT,VIOLET,LILAC,WHITE,LINE,ACCENT,ACCENT_TEXT,HOVER,GREEN
    if dark:
        BG,INK,SOFT,VIOLET,LILAC,WHITE,LINE,ACCENT,ACCENT_TEXT,HOVER,GREEN = (
            '#17161d','#f7f2fb','#bbb4c8','#d8c1ff','#342c46','#23222c',
            '#302e39','#cbb0f5','#291c3b','#e0ccff','#98d5ba')
    else:
        BG,INK,SOFT,VIOLET,LILAC,WHITE,LINE,ACCENT,ACCENT_TEXT,HOVER,GREEN = (
            '#f8f6f2','#302b38','#6a6375','#644787','#ede6f7','#ffffff',
            '#eeebef','#684c8b','#ffffff','#8062a7','#327057')

def countdown(end, now):
    n=max(0,ceil((end-now).total_seconds()))
    return f'{n//3600:02}:{n//60%60:02}:{n%60:02}'

MODES = ('college', 'home')


def title_bar(window, dark):
    """Request matching caption colours. Keep native controls and fallback."""
    import ctypes as ct
    from ctypes import wintypes as wt
    try:
        ancestor = ct.windll.user32.GetAncestor
        ancestor.argtypes = [wt.HWND, wt.UINT]
        ancestor.restype = wt.HWND
        hwnd = ancestor(window.winfo_id(), 2)
        set_attr = ct.windll.dwmapi.DwmSetWindowAttribute
        set_attr.argtypes = [wt.HWND, wt.DWORD, ct.c_void_p, wt.DWORD]
        set_attr.restype = ct.c_long
        if not hwnd:
            return
        def rgb(value):
            return int.from_bytes(bytes.fromhex(value[1:]), 'little')
        for attr, number in [(20, int(dark)), (35, rgb(BG)), (36, rgb(INK))]:
            value = wt.DWORD(number)
            set_attr(hwnd, attr, ct.byref(value), ct.sizeof(value))
    except (OSError, AttributeError, tk.TclError):
        pass


def confirmation(action, mode):
    if action in MODES:
        return action.title() + ' wallpaper applied'
    if action == 'picture':
        return mode.title() + ' picture saved'
    return {'times':'Schedule saved', 'resume':'Schedule resumed',
            'disable':'Auto switch disabled', 'startup':'Sign-in setting saved',
            'pause':'Schedule updated'}.get(action, 'Updated')


class Dashboard:
    def __init__(self, root, running, launch):
        self.root, self.running, self.launch = root, running, launch
        self.path = ConfigStore().path
        self.pending = self.signature = None
        self.photos, self.sources = {}, {}
        self.note = ''
        self.until = 0
        self.pref = self.path.with_name("appearance.json")
        try:
            self.dark = json.loads(self.pref.read_text()) == "dark"
        except (OSError, ValueError):
            self.dark = True
        palette(self.dark)
        self.logo = ImageTk.PhotoImage(clock(44))
        self.icons = [ImageTk.PhotoImage(clock(n)) for n in (16,32,48,64)]
        root.iconphoto(True,*self.icons)
        root.after(120, lambda: title_bar(root,self.dark))
        self.controls = []
        self.focus_index = -1
        root.bind('<Tab>',lambda e:self.move_focus(1))
        root.bind('<Shift-Tab>',lambda e:self.move_focus(-1))
        root.bind('<Return>',self.activate)
        root.bind('<space>',self.activate)
        self.dialog = None
        root.geometry('960x640')
        root.minsize(710, 540)
        root.configure(bg=BG)
        self.c = tk.Canvas(root, bg=BG, highlightthickness=0)
        self.c.pack(fill='both', expand=True)
        self.c.bind('<Configure>', self.resize)
        self.timer = None
        self.c.bind('<Motion>',self.motion)
        self.c.bind('<Button-1>',self.click)
        root.bind('<Control-d>',lambda e:self.theme())
        root.bind('<Control-e>',lambda e:self.times(self.cfg) if hasattr(self,'cfg') else None)
        self.tick()

    def resize(self, event):
        self.signature = None
        if self.timer:
            self.root.after_cancel(self.timer)
        self.timer = self.root.after(100, self.refresh)

    def refresh(self):
        self.timer = None
        self.signature = None
        self.draw()

    def flash(self, text):
        self.note, self.until = text, time.monotonic() + 2.6
        self.signature = None

    def tick(self):
        try:
            if self.pending:
                token, start, action, mode = self.pending
                path = self.path.with_name('dashboard-reply.json')
                reply = json.loads(path.read_text()) if path.exists() else {}
                if reply.get('id') == token:
                    self.pending = None
                    if 'error' in reply:
                        messagebox.showerror('WallTime', reply['error'])
                    else:
                        self.flash(confirmation(action,mode))
                elif time.monotonic() - start > 22:
                    self.pending = None
                    self.flash('No reply. Check the tray log.')
            self.draw()
        except Exception as exc:
            self.signature = None
            self.c.delete('all')
            self.controls.clear()
            self.text(32, 50, 'Unable to load WallTime', 22, bold=True)
            self.text(32, 95, str(exc), 14)
        finally:
            self.root.after(750, self.tick)

    def send(self, action, **data):
        if self.pending:
            self.root.bell()
            return
        if not self.running():
            self.launch()
            self.flash('Starting scheduler. Try again in a moment.')
            return
        token = uuid.uuid4().hex
        try:
            publish(self.path.with_name('dashboard-request.json'),
                    dict(id=token, time=time.time(), action=action, **data))
            self.pending = token, time.monotonic(), action, data.get('mode','')
            self.signature = None
            self.draw()
        except OSError as exc:
            messagebox.showerror('WallTime', str(exc))

    def text(self, x, y, value, size=14, color=None, bold=False, anchor='w', serif=False):
        self.c.create_text(x, y, text=value, anchor=anchor, fill=color or INK,
                           font=('Georgia' if serif else 'Segoe UI', -size,
                                 'bold' if bold else 'normal'))

    def box(self, x, y, w, h, color, radius=16):
        r = min(radius, h//2, w//2)
        self.c.create_polygon(x+r,y,x+w-r,y,x+w,y,x+w,y+r,x+w,y+h-r,x+w,y+h,
                              x+w-r,y+h,x+r,y+h,x,y+h,x,y+h-r,x,y+r,x,y,
                              smooth=True, splinesteps=24, fill=color)

    def settings(self):
        panel = tk.Toplevel(self.root)
        panel.title('Settings')
        panel.configure(bg=BG)
        panel.transient(self.root)
        panel.resizable(False,False)
        panel.after(90,lambda:title_bar(panel,self.dark))
        panel.bind('<Escape>',lambda e:panel.destroy())
        def pick(dark):
            panel.destroy()
            if self.dark != dark:
                self.theme()
        tk.Label(panel,text='Appearance',bg=BG,fg=INK,font=('Georgia',-23)).pack(
            anchor='w',padx=24,pady=(22,6))
        tk.Label(panel,text='Choose a theme for WallTime.',bg=BG,fg=SOFT,
                 font=('Segoe UI',-14)).pack(anchor='w',padx=24,pady=(0,14))
        for dark,label in [(True,'Dark mode'),(False,'Light mode')]:
            selected = self.dark == dark
            b = tk.Button(panel,text=label+('     ✓' if selected else ''),
                     command=lambda d=dark:pick(d),bg=ACCENT if selected else WHITE,
                     fg=ACCENT_TEXT if selected else INK,activebackground=LILAC,
                     activeforeground=VIOLET,relief='flat',cursor='hand2',
                     font=('Segoe UI',-15,'bold'),width=27,pady=8)
            b.pack(fill='x',padx=24,pady=4)
            if selected:
                b.focus_set()
        tk.Label(panel,text='Ctrl + D   ·   Switch theme',bg=BG,fg=SOFT,
                 font=('Segoe UI',-12)).pack(pady=(12,18))
        tk.Frame(panel,bg=LINE,height=1).pack(fill='x',padx=24)
        tk.Label(panel,text='ABOUT',font=('Segoe UI',-11,'bold'),bg=BG,fg=SOFT).pack(pady=(15,6))
        tk.Label(panel,image=self.logo,bg=BG).pack()
        tk.Label(panel,text='WallTime',font=('Georgia',-22),fg=INK,bg=BG).pack(pady=(4,0))
        for label in ('Version 1.0.0','Your desktop, in its own time.','Designed & developed by Tamanna Das.'):
            tk.Label(panel,text=label,font=('Segoe UI',-13),fg=SOFT,bg=BG).pack(padx=18)
        tk.Frame(panel,bg=BG,height=18).pack()
        panel.update_idletasks()
        x=self.root.winfo_rootx()+(self.root.winfo_width()-panel.winfo_reqwidth())//2
        y=self.root.winfo_rooty()+(self.root.winfo_height()-panel.winfo_reqheight())//2
        panel.geometry(f'+{max(0,x)}+{max(0,y)}')
        panel.grab_set()

    def gear(self,x,y):
        self.box(x,y,40,40,WHITE,14)
        shape=self.c.find_all()[-1]
        self.c.create_text(x+20,y+20,text='⚙',font=('Segoe UI Symbol',-24),fill=VIOLET)
        self.controls.append((x,y,40,40,self.settings,shape,WHITE,LILAC))

    def theme(self):
        try:
            publish(self.pref, 'light' if self.dark else 'dark')
        except OSError as exc:
            messagebox.showerror('Appearance',str(exc))
            return
        self.dark = not self.dark
        palette(self.dark)
        self.root.configure(bg=BG)
        self.c.configure(bg=BG)
        title_bar(self.root,self.dark)
        self.signature=None
        self.draw()

    def move_focus(self,delta):
        if self.controls:
            self.focus_index=(self.focus_index+delta)%len(self.controls)
            self.ring()
        return 'break'

    def ring(self):
        self.c.delete('ring')
        if 0<=self.focus_index<len(self.controls):
            x,y,w,h,*_=self.controls[self.focus_index]
            self.c.create_rectangle(x-3,y-3,x+w+3,y+h+3,outline=VIOLET,dash=(3,2),tags='ring')

    def activate(self,event):
        if 0<=self.focus_index<len(self.controls):
            self.controls[self.focus_index][4]()

    def motion(self,event):
        hover=False
        for x,y,w,h,cmd,shape,normal,over in self.controls:
            inside=x<=event.x<=x+w and y<=event.y<=y+h
            hover |= inside
            if shape:
                self.c.itemconfigure(shape,fill=over if inside else normal)
        self.c.configure(cursor='hand2' if hover else '')

    def click(self,event):
        for x,y,w,h,cmd,*rest in self.controls:
            if x<=event.x<=x+w and y<=event.y<=y+h:
                self.focus_index=-1
                self.ring()
                cmd()
                return

    def button(self,x,y,width,label,command,primary=False):
        color=ACCENT if primary else WHITE
        self.box(x,y,width,35,ACCENT if primary else LINE,14)
        self.box(x+1,y+1,width-2,33,color,13)
        shape=self.c.find_all()[-1]
        self.text(x+width/2,y+17,label,13,ACCENT_TEXT if primary else VIOLET,True,'center')
        self.controls.append((x,y,width,35,command,shape,color,HOVER if primary else LILAC))

    def toggle(self,x,y,label,on,action,width):
        track=ACCENT if on else ('#615e70' if self.dark else '#a49fae')
        self.c.create_line(x+11,y+12,x+31,y+12,width=23,capstyle='round',fill=track)
        cx=x+(31 if on else 11)
        self.c.create_oval(cx-8,y+4,cx+8,y+20,fill=ACCENT_TEXT if on else '#ffffff',outline='')
        self.text(x+50,y+11,label,14,INK,True)
        self.controls.append((x,y,width,25,lambda:self.send(action),None,None,None))

    def symbol(self,x,y,sun):
        if sun:
            color='#f5bc71' if self.dark else '#ab601f'
            self.c.create_oval(x-5,y-5,x+5,y+5,outline=color,width=2)
            for i in range(8):
                a=i*pi/4
                self.c.create_line(x+8*cos(a),y+8*sin(a),x+11*cos(a),y+11*sin(a),fill=color,width=2)
        else:
            self.c.create_oval(x-9,y-9,x+9,y+9,fill=VIOLET,outline='')
            self.c.create_oval(x-3,y-12,x+12,y+3,fill=WHITE,outline='')

    def choose(self, key):
        name = filedialog.askopenfilename(title='Choose wallpaper', filetypes=[
            ('Pictures','*.png *.jpg *.jpeg *.webp *.bmp'), ('All files','*.*')])
        if name:
            self.send('picture', mode=key, path=name)

    def preview(self, key, path, version, x, y, w, h):
        if not version:
            self.box(x,y,w,h,LILAC)
            self.text(x+w/2,y+h/2,'Choose a picture',16,VIOLET,anchor='center')
            return
        try:
            if self.sources.get(key, (None,))[0] != version:
                result = validate_image(path)
                if not result.success:
                    raise ValueError(result.error)
                with Image.open(path) as source:
                    source.thumbnail((1500,1000))
                    im = ImageOps.exif_transpose(source).convert('RGBA')
                    base = Image.new('RGB', im.size, (24,24,24))
                    base.paste(im, mask=im.getchannel('A'))
                self.sources[key] = version, base
            tag = version,w,h
            if self.photos.get(key,(None,))[0] != tag:
                im = ImageOps.fit(self.sources[key][1], (w,h), Image.Resampling.LANCZOS)
                mask = Image.new('L',(w,h))
                ImageDraw.Draw(mask).rounded_rectangle((0,0,w-1,h-1),14,fill=255)
                im.putalpha(mask)
                self.photos[key] = tag, ImageTk.PhotoImage(im)
            self.c.create_image(x,y,image=self.photos[key][1],anchor='nw')
        except (ValueError, OSError):
            self.text(x+w/2,y+h/2,'Image unavailable',15,SOFT,anchor='center')

    def draw(self):
        w,h = self.c.winfo_width(), self.c.winfo_height()
        if w < 500 or h < 400:
            return
        raw = self.path.read_text(encoding='utf-8-sig')
        cfg = AppConfig.from_dict(json.loads(raw))
        now = datetime.now()
        d = evaluate_schedule(cfg, now)
        online, startup = self.running(), windows.enabled()
        note = 'Updating…' if self.pending else self.note if time.monotonic()<self.until else ''
        versions = []
        for key in MODES:
            path = Path(cfg.get_mode(key).wallpaper_path)
            try:
                versions.append((str(path),path.stat().st_mtime_ns) if path.is_file() else None)
            except OSError:
                versions.append(None)
        sig = raw,now.strftime('%Y%m%d%H%M'),d.status,online,startup,note,versions
        self.cfg=cfg
        deadline=d.paused_until if d.status=='paused' else d.next_switch_at
        if sig == self.signature:
            if deadline:
                self.c.itemconfigure('countdown',text=countdown(deadline,now))
            return
        self.signature = sig
        self.c.delete('all')
        self.controls.clear()
        x=max(22,(w-1070)//2)
        span=w-2*x
        self.c.create_image(x+22,42,image=self.logo)
        self.text(x+56,30,'WallTime',27,serif=True)
        self.text(x+56,56,'Your desktop, in its own time.',13,SOFT)
        self.text(w-x-60,31,format_time_12h(now.strftime('%H:%M')),19,INK,True,'e')
        self.text(w-x-60,55,now.strftime('%A, %d %B'),13,SOFT,anchor='e')
        self.gear(w-x-40,22)
        self.box(x,80,span,84,LILAC,22)
        mode = d.effective_mode
        active = online and d.status in ('active','manual_override') and mode
        title = 'Scheduler stopped' if not online else {
            'disabled':'Automatic switching off','paused':'Paused until '+(
                d.paused_until.strftime('%H:%M') if d.paused_until else ''),
            'no_modes':'No schedule'}.get(d.status,mode.name if mode else 'No schedule')
        if active and d.status=='manual_override':
            title += '  ·  Manual'
        detail = 'Resume to follow your schedule'
        if active and d.next_mode:
            detail = 'Next   '+d.next_mode.name+' at '+format_time_12h(d.next_mode.start_time)
            if mode.id in MODES and not versions[MODES.index(mode.id)]:
                detail = 'Picture missing. Choose a replacement below.'
        if not online:
            detail = 'Start the tray app to switch wallpapers'
        self.text(x+22,108,title,22,VIOLET,True)
        self.text(x+22,138,detail,14,SOFT)
        if online and deadline and d.status in ('active','paused','manual_override'):
            center=w-x-241
            self.text(center,106,'RESUMES IN' if d.status=='paused' else 'NEXT SWITCH IN',
                      11,VIOLET,True,'center')
            self.c.create_text(center,134,text=countdown(deadline,now),tags='countdown',
                               fill=INK,font=('Consolas',-22,'bold'))
        if not online:
            self.button(w-x-150,104,130,'Start scheduler',self.launch,True)
        elif d.status=='active':
            self.button(w-x-150,104,130,'Pause 30 min',lambda:self.send('pause'))
        else:
            self.button(w-x-150,104,130,'Resume now',lambda:self.send('resume'),True)
        self.text(x,192,'Daily schedule',21,serif=True)
        self.button(w-x-114,175,114,'Edit times',lambda:self.times(cfg))
        cw = (span-18)//2
        ph = min(h-417, round((cw-28)*9/16))
        y = 218
        for i,key in enumerate(MODES):
            m = cfg.get_mode(key)
            left = x+i*(cw+18)
            self.box(left,y,cw,ph+119,LINE,21)
            self.box(left+1,y+1,cw-2,ph+117,WHITE,20)
            self.preview(key,m.wallpaper_path,versions[i],left+13,y+13,cw-26,ph)
            line = y+ph+38
            self.symbol(left+27,line,i==0)
            self.text(left+46,line,m.name,16,INK,True)
            self.text(left+cw-16,line,format_time_12h(m.start_time),15,VIOLET,True,'e')
            if active and mode.id==key:
                self.c.create_oval(left+159,line-4,left+167,line+4,fill=GREEN,outline='')
                if cw>=365:
                    self.text(left+174,line,'Manual' if d.status=='manual_override' else 'Active',12,GREEN,True)
            self.button(left+14,line+28,cw-143,'Change picture',lambda k=key:self.choose(k))
            self.button(left+cw-120,line+28,106,'Apply now',lambda k=key:self.send(k),True)
        bottom = y+ph+134
        self.toggle(x,bottom+5,'Auto switch',cfg.auto_switch_enabled,
                    'disable' if cfg.auto_switch_enabled else 'resume',157)
        self.toggle(x+172,bottom+5,'Start at sign-in',startup,'startup',165)
        if note and len(note)<=30:
            self.box(w-x-246,bottom,246,34,LILAC,17)
            self.text(w-x-123,bottom+17,note,14,VIOLET,True,'center')
        else:
            self.text(w-x,bottom+16,note or 'Closing keeps WallTime in the tray',13,SOFT,anchor='e')

        self.ring()

    def times(self,cfg):
        dialog = tk.Toplevel(self.root)
        dialog.title('Daily schedule')
        dialog.after(90,lambda:title_bar(dialog,self.dark))
        dialog.configure(bg=BG)
        dialog.geometry(f'+{max(0,self.root.winfo_rootx()+self.root.winfo_width()//2-155)}+{max(0,self.root.winfo_rooty()+self.root.winfo_height()//2-110)}')
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.resizable(False,False)
        tk.Label(dialog,text='Start times  ·  24-hour clock',font=('Georgia',15),
                 bg=BG,fg=INK).grid(row=0,columnspan=2,padx=26,pady=20)
        entries = {}
        for row,key in enumerate(MODES,1):
            mode = cfg.get_mode(key)
            tk.Label(dialog,text=mode.name,bg=BG,fg=INK).grid(row=row,column=0,pady=8)
            entries[key] = tk.StringVar(value=mode.start_time)
            tk.Entry(dialog,textvariable=entries[key],width=7,justify='center',bg=WHITE,fg=INK,insertbackground=INK,
                     font=('Segoe UI',13)).grid(row=row,column=1,padx=20)
        def reset():
            entries['college'].set('08:00')
            entries['home'].set('17:00')
        def save():
            try:
                values = {k:normalize_time_str(v.get()) for k,v in entries.items()}
                if len(set(values.values())) < 2:
                    raise ValueError('Choose different start times.')
            except ValueError as exc:
                messagebox.showerror('Check times',str(exc),parent=dialog)
                return
            dialog.destroy()
            self.send('times',**values)
        for col,(label,cmd) in enumerate([('Reset defaults',reset),('Save times',save)]):
            tk.Button(dialog,text=label,command=cmd,bg=ACCENT,fg=ACCENT_TEXT,relief='flat',
                      padx=12,pady=6).grid(row=3,column=col,padx=14,pady=20)
        dialog.bind('<Return>',lambda e:save())
        dialog.bind('<Escape>',lambda e:dialog.destroy())
