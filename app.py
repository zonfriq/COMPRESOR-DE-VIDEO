import json, os, sys, shutil, subprocess, threading, tempfile, time, secrets, webbrowser
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parent
TOKEN = secrets.token_urlsafe(24)
LOCK = threading.RLock()
STATE = {'status':'idle','progress':0,'message':'Listo para comenzar.'}
PROC = None
CANCEL = threading.Event()
BUSY = False

def update(**kw):
    with LOCK: STATE.update(kw)

def binary(name):
    local = ROOT / (name + ('.exe' if os.name == 'nt' else ''))
    return str(local) if local.is_file() else shutil.which(name)

def probe(path):
    if not binary('ffprobe'): raise RuntimeError('FFprobe no está instalado o no está en PATH.')
    p=Path(path.strip().strip('"')).expanduser().resolve(strict=True)
    if not p.is_file(): raise ValueError('Selecciona un archivo de video.')
    r=subprocess.run([binary('ffprobe'),'-v','error','-show_format','-show_streams','-of','json',str(p)],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=60)
    if r.returncode: raise ValueError(r.stderr.strip() or 'No se pudo leer el video.')
    d=json.loads(r.stdout); streams=d['streams']; v=next((s for s in streams if s['codec_type']=='video' and not s.get('disposition',{}).get('attached_pic')),None)
    if not v: raise ValueError('No se encontró una pista de video.')
    duration=float(d['format'].get('duration') or v.get('duration') or 0)
    if duration<=0: raise ValueError('No se pudo determinar la duración.')
    return dict(path=str(p),name=p.name,size=p.stat().st_size,duration=duration,width=v['width'],height=v['height'],codec=v['codec_name'],pixel=v.get('pix_fmt',''),video_index=v['index'],audio=any(s['codec_type']=='audio' for s in streams),audio_count=sum(s['codec_type']=='audio' for s in streams),hdr=v.get('color_transfer') in ('smpte2084','arib-std-b67'),color={k:v[k] for k in ('color_space','color_transfer','color_primaries','color_range') if v.get(k) not in (None,'unknown','reserved')})

def choose(kind):
    # Separate process: native dialog does not need browser uploads.
    code='''import tkinter as t, tkinter.filedialog as f, sys\nr=t.Tk(); r.withdraw(); r.attributes('-topmost',True)\np=f.askdirectory(title='Carpeta de destino') if sys.argv[1]=='folder' else f.askopenfilename(title='Selecciona un video',filetypes=[('Videos','*.mp4 *.mkv *.mov *.avi *.webm *.m4v *.mts *.m2ts *.ts *.wmv *.flv *.mpg *.mpeg'),('Todos','*.*')])\nprint(p); r.destroy()'''
    r=subprocess.run([sys.executable,'-c',code,kind],capture_output=True,text=True,encoding='utf-8',errors='replace',env={**os.environ,'PYTHONIOENCODING':'utf-8'})
    if r.returncode: raise RuntimeError('No se pudo abrir el selector. Pega la ruta manualmente.')
    return r.stdout.strip()

def run_ff(args,duration,start,span,stage):
    global PROC
    if CANCEL.is_set(): raise InterruptedError('Proceso cancelado.')
    with tempfile.TemporaryFile(mode='w+b') as err:
        with LOCK:
            if CANCEL.is_set(): raise InterruptedError('Proceso cancelado.')
            PROC=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=err,stdin=subprocess.DEVNULL,text=True,encoding='utf-8',errors='replace',bufsize=1)
            p=PROC
        for line in p.stdout:
            if '=' not in line: continue
            k,val=line.strip().split('=',1)
            if k=='out_time_us':
                try: update(progress=round(min(start+span,start+span*max(0,int(val))/1e6/duration),1))
                except ValueError: pass
            elif k=='speed': update(speed=val)
            elif k=='fps': update(fps=val)
        code=p.wait()
        with LOCK: PROC=None
        if CANCEL.is_set(): raise InterruptedError('Proceso cancelado.')
        if code:
            err.seek(max(0,err.seek(0,2)-6000)); raise RuntimeError(err.read().decode('utf-8','replace').strip() or 'FFmpeg terminó con un error.')

def pick_encoder(codec, preset, engine, pixel, bitrate):
    """Check the encoder with a synthetic clip, never a second pass over the source."""
    cpu=('libx264' if codec=='h264' else 'libx265', ['-preset', {'fast':'veryfast','medium':'fast','slow':'medium'}[preset]], pixel)
    if engine=='cpu': return cpu
    hw_pixel='p010le' if pixel=='yuv420p10le' else 'nv12'
    prefix='h264' if codec=='h264' else 'hevc'
    choices=[(prefix+'_nvenc',['-preset',{'fast':'p1','medium':'p3','slow':'p5'}[preset],'-rc','vbr','-multipass','disabled','-rc-lookahead','0']), (prefix+'_qsv',['-preset',{'fast':'veryfast','medium':'fast','slow':'medium'}[preset]]), (prefix+'_amf',['-quality',{'fast':'speed','medium':'balanced','slow':'quality'}[preset],'-rc','vbr_peak'])]
    if engine!='auto': choices=[x for x in choices if x[0].endswith('_'+engine)]
    try:
        listed=subprocess.run([binary('ffmpeg'),'-hide_banner','-encoders'],capture_output=True,text=True,timeout=8).stdout
        choices=[x for x in choices if x[0] in listed]
    except (OSError,subprocess.TimeoutExpired): pass
    for enc,opts in choices:
        if CANCEL.is_set(): raise InterruptedError('Proceso cancelado.')
        update(message='Comprobando aceleración: '+enc+'…')
        cmd=[binary('ffmpeg'),'-hide_banner','-loglevel','error','-nostdin','-f','lavfi','-i','color=size=320x240:rate=30','-frames:v','2','-vf','format='+hw_pixel,'-c:v',enc]+opts+['-b:v',f'{bitrate}k','-maxrate',f'{max(bitrate,int(bitrate*1.25))}k','-bufsize',f'{bitrate*2}k','-f','null',os.devnull]
        try:
            r=subprocess.run(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=8)
            if r.returncode==0: return enc,opts,hw_pixel
        except (OSError,subprocess.TimeoutExpired): pass
    if engine!='auto': raise RuntimeError('El motor elegido no está disponible. Selecciona Automático o CPU.')
    return cpu

def compress(cfg):
    global BUSY
    tmpout=None
    try:
        info=probe(cfg['path']); mode=cfg.get('mode','target'); codec=cfg.get('codec','hevc'); preset=cfg.get('preset','fast'); engine=cfg.get('engine','auto'); resolution=cfg.get('resolution','original'); target=float(cfg.get('target',500)); quality=int(cfg.get('quality',18))
        if engine not in ('auto','cpu','nvenc','qsv','amf'): raise ValueError('Motor inválido.')
        if mode not in ('target','quality','lossless') or codec not in ('hevc','h264') or preset not in ('fast','medium','slow') or resolution not in ('original','1080','720','480'): raise ValueError('Configuración inválida.')
        if not 0.1<=target<=1000000 or not 10<=quality<=30: raise ValueError('Tamaño o calidad fuera de rango.')
        src=Path(info['path']); folder=Path(cfg.get('folder') or src.parent).expanduser().resolve(strict=True)
        if not folder.is_dir(): raise ValueError('La carpeta de destino no existe.')
        # Lossless uses MKV, retains decoded video pixel format and all audio streams by copy.
        ext='.mkv' if mode=='lossless' else '.mp4'; name=src.stem+'_comprimido'; dest=folder/(name+ext); n=2
        while dest.exists(): dest=folder/(f'{name}_{n}'+ext); n+=1
        tmpout=folder/(f'.{name}_{secrets.token_hex(6)}.partial'+ext)
        encoder='libx265' if codec=='hevc' or mode=='lossless' else 'libx264'
        if not binary('ffmpeg'): raise RuntimeError('FFmpeg no está instalado.')
        # Leave spare space for container overhead and rate control variability.
        duration=info['duration']; budget=target*1e6*8/duration; audio_k=128 if budget>=350000 else (64 if budget>=150000 else 32)
        if not info['audio']: audio_k=0
        vbit=int(budget*0.95/1000-audio_k)
        if mode=='target' and vbit<20: raise ValueError('El tamaño objetivo es demasiado pequeño para la duración. Aumenta el límite.')
        free=shutil.disk_usage(folder).free
        if mode=='target' and free<target*1e6+64*1024*1024: raise ValueError('Espacio libre insuficiente en la carpeta de destino.')
        if mode!='target' and free<64*1024*1024: raise ValueError('Espacio libre insuficiente.')
        pixel='yuv420p10le' if codec=='hevc' and ('10' in info['pixel'] or '12' in info['pixel'] or info['hdr']) else 'yuv420p'
        opts=['-preset',preset]
        if mode=='target':
            encoder,opts,pixel=pick_encoder(codec,preset,engine,pixel,vbit)
            update(encoder=encoder,passes=1)
        base=[binary('ffmpeg'),'-hide_banner','-loglevel','error','-nostdin','-y','-progress','pipe:1','-nostats','-i',str(src),'-map',f'0:{info["video_index"]}','-c:v',encoder]+opts
        if mode!='lossless':
            base+=['-pix_fmt',pixel]
            # Keep even dimensions for encoders; never upscale.
            if resolution=='original': base+=['-vf','pad=ceil(iw/2)*2:ceil(ih/2)*2']
            else: base+=['-vf',f"scale=-2:trunc(min(ih\\,{resolution})/2)*2"]
        else:
            base+=['-pix_fmt','+'+info['pixel']]
        for k,v in info['color'].items(): base+=['-'+('colorspace' if k=='color_space' else 'color_trc' if k=='color_transfer' else k),v]
        if mode=='lossless': audio=['-map','0:a?','-c:a','copy','-x265-params','lossless=1']
        else: audio=['-map','0:a:0?','-c:a','aac','-b:a',f'{audio_k or 128}k','-ac','2','-movflags','+faststart']
        if mode=='target':
            # ABR + a modest peak limit: one pass, no retries and no truncation.
            rate=['-b:v',f'{vbit}k','-maxrate',f'{max(vbit,int(vbit*1.25))}k','-bufsize',f'{vbit*2}k']
            # Avoid an additional full output-file relocation for faststart.
            audio=audio[:-2]
            update(status='running',progress=0,message='Comprimiendo · única pasada · '+encoder,speed='',encoder=encoder,passes=1)
            run_ff(base+rate+audio+[str(tmpout)],duration,0,99,'encode')
        else:
            update(status='running',message='Codificando sin pérdida de píxeles' if mode=='lossless' else 'Comprimiendo con calidad constante',progress=0)
            run_ff(base+([] if mode=='lossless' else ['-crf',str(quality)])+audio+[str(tmpout)],duration,0,99,'encode')
        if CANCEL.is_set(): raise InterruptedError('Proceso cancelado.')
        if not tmpout.is_file() or tmpout.stat().st_size==0: raise RuntimeError('El archivo de salida está vacío.')
        checked=probe(str(tmpout)); actual=checked['size']
        if abs(checked['duration']-duration)>max(2,duration*0.01): raise RuntimeError('La duración de salida no coincide con la entrada.')
        if dest.exists(): raise RuntimeError('El archivo de destino apareció durante el proceso; no se sobrescribió.')
        tmpout.rename(dest)
        update(status='done',progress=100,message='Video guardado.' if mode!='target' or actual<=target*1e6 else 'Video guardado, pero supera el objetivo.',output=str(dest),output_size=actual,input_size=info['size'],target_met=mode!='target' or actual<=target*1e6,speed='')
    except InterruptedError as e: update(status='cancelled',message=str(e),speed='')
    except Exception as e: update(status='error',message=str(e),speed='')
    finally:
        if tmpout:
            try: tmpout.unlink(missing_ok=True)
            except OSError: pass
        with LOCK: BUSY=False

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def send(self,obj,status=200,ctype='application/json'):
        b=json.dumps(obj,ensure_ascii=False).encode() if ctype=='application/json' else obj.encode()
        self.send_response(status); self.send_header('Content-Type',ctype+'; charset=utf-8'); self.send_header('Content-Length',str(len(b))); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.end_headers(); self.wfile.write(b)
    def valid_host(self): return self.headers.get('Host','') in (f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}')
    def do_GET(self):
        if not self.valid_host(): return self.send({'error':'Host no permitido'},403)
        if self.path=='/': return self.send((ROOT/'index.html').read_text(encoding='utf-8').replace('__TOKEN__',TOKEN),ctype='text/html')
        if self.path=='/api/status':
            with LOCK: return self.send({**STATE,'busy':BUSY,'ready':bool(binary('ffmpeg') and binary('ffprobe'))})
        self.send({'error':'No encontrado'},404)
    def do_POST(self):
        global BUSY,PROC
        if not self.valid_host() or self.headers.get('X-Local-Token')!=TOKEN: return self.send({'error':'Acceso no autorizado'},403)
        try:
            size=int(self.headers.get('Content-Length','0'))
            if size<0: raise ValueError("Longitud de solicitud inválida.")
            if size>65536: raise ValueError('Solicitud demasiado grande.')
            cfg=json.loads(self.rfile.read(size) or b'{}')
            if self.path=='/api/pick': return self.send({'path':choose(cfg.get('kind','file'))})
            if self.path=='/api/probe': return self.send(probe(cfg['path']))
            if self.path=='/api/start':
                with LOCK:
                    if BUSY: raise ValueError('Ya hay una compresión en curso.')
                    BUSY=True; CANCEL.clear(); STATE.clear(); update(status='running',progress=0,message='Preparando video…'); threading.Thread(target=compress,args=(cfg,),daemon=True).start()
                return self.send({'ok':True})
            if self.path=='/api/cancel':
                with LOCK:
                    if BUSY:
                        CANCEL.set()
                        if PROC and PROC.poll() is None: PROC.terminate()
                return self.send({'ok':True})
            self.send({'error':'No encontrado'},404)
        except Exception as e: self.send({'error':str(e)},400)

def main():
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler); url=f'http://127.0.0.1:{server.server_port}/'
    print('Compresor de Video:',url,flush=True); print('Mantén esta ventana abierta. Ctrl+C para cerrar.',flush=True)
    threading.Timer(.5,lambda:webbrowser.open(url)).start()
    try: server.serve_forever()
    except KeyboardInterrupt:
        CANCEL.set()
        with LOCK:
            if PROC and PROC.poll() is None: PROC.terminate()
    finally: server.server_close()
if __name__=='__main__': main()
