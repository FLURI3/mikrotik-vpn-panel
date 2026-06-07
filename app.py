#!/usr/bin/env python3
import base64, hashlib, hmac, html, ipaddress, json, os, re, subprocess, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs
BASE=Path(os.getenv('VPN_PANEL_HOME','/opt/vpn-panel')); CFG=BASE/'config.json'; ENV=Path(os.getenv('MIHOMO_ENV','/opt/mihomo/.env')); LOCK=threading.Lock(); LAN=os.getenv('VPN_LAN','192.168.88.0/24'); MT=os.getenv('MIKROTIK_HOST','192.168.88.1')
SERVERS=['Германия','Литва','Япония','Литва #2','Нидерланды','Швеция #2','Швеция','Сингапур','Финляндия','Россия | YouTube','США']
def run(cmd,check=True,timeout=60):
 p=subprocess.run(cmd,text=True,capture_output=True,timeout=timeout)
 if check and p.returncode: raise RuntimeError((p.stderr or p.stdout).strip())
 return p.stdout
def sh(x): return run(['bash','-lc',x])
def cfg(): return json.loads(CFG.read_text())
def save(x): CFG.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n');os.chmod(CFG,0o600)
def valid_ip(x):
 try:
  a=ipaddress.ip_address(x);return str(a) if a in ipaddress.ip_network(LAN) else None
 except:return None
def mt(cmd):
 c=cfg();return run(['sshpass','-p',c['mikrotik_password'],'ssh','-o','StrictHostKeyChecking=no','-o','ConnectTimeout=8',f"{c['mikrotik_user']}@{MT}",cmd],timeout=30)
def env_values(): return dict(x.split('=',1) for x in ENV.read_text().splitlines() if '=' in x)
def subscription_url(): return base64.b64decode(env_values()['SUBSCRIPTION_URL_B64']).decode()
def set_subscription(url):
 if not re.fullmatch(r'https://sub\.capybara\.support/[A-Za-z0-9_-]+',url):raise ValueError('Нужна ссылка Capybara')
 v=env_values();v['SUBSCRIPTION_URL_B64']=base64.b64encode(url.encode()).decode();ENV.write_text('\n'.join(f'{k}={z}' for k,z in v.items())+'\n');os.chmod(ENV,0o600);run(['systemctl','restart','happ-headless'],timeout=150)
def happ_current():
 c=cfg()
 if c.get('current_server'): return c['current_server']
 m=re.search(r'(?m)^lastServerName=(.+)$',Path('/root/.config/Happ.conf').read_text(errors='ignore'));return m.group(1).strip() if m else '—'
def select_server(name):
 if not name or len(name)>80:raise ValueError('Неверное имя сервера')
 run(['/usr/local/sbin/happ-select-server',name],timeout=60);start=time.time();run(['curl','-sS','--max-time','20','--socks5-hostname','127.0.0.1:10808','https://www.gstatic.com/generate_204']);lat=round((time.time()-start)*1000)
 c=cfg();c.setdefault('server_latencies',{})[name]=lat;c['current_server']=name;save(c);return lat
def ping_device(ip):
 ip=valid_ip(ip)
 if not ip:raise ValueError('Неверный IP')
 out=run(['ping','-c','3','-W','2',ip],check=False,timeout=10);m=re.search(r'= [0-9.]+/([0-9.]+)/',out);return m.group(1)+' ms' if m else 'нет ответа'
def parse_domains(text):
 direct=[];block=[]
 for raw in text.splitlines():
  raw=raw.strip()
  if not raw or raw.startswith('#') or ':' not in raw:continue
  action,value=raw.split(':',1);value=value.strip().lstrip('*.').rstrip('.')
  if re.fullmatch(r'[A-Za-z0-9._-]+',value):(direct if action.strip()=='direct' else block if action.strip()=='block' else []).append(value)
 return direct,block
def apply_domains(text):
 direct,block=parse_domains(text);sh('ipset create VPNCTL_DIRECT hash:ip timeout 86400 -exist; ipset create VPNCTL_BLOCK hash:ip timeout 86400 -exist; ipset flush VPNCTL_DIRECT; ipset flush VPNCTL_BLOCK')
 lines=['port=53','listen-address=127.0.0.1,192.168.67.123','server=1.1.1.1','server=8.8.8.8','cache-size=5000']+[f'ipset=/{x}/VPNCTL_DIRECT' for x in direct]+[f'ipset=/{x}/VPNCTL_BLOCK' for x in block]
 Path('/etc/dnsmasq.d/vpn-panel.conf').write_text('\n'.join(lines)+'\n');run(['systemctl','restart','dnsmasq'])
def local_rules(mode,ips):
 ips=[x for x in (valid_ip(i) for i in ips) if x]
 l=['ipset create VPNCTL_DIRECT hash:ip timeout 86400 -exist','ipset create VPNCTL_BLOCK hash:ip timeout 86400 -exist','iptables -t nat -N VPNCTL_NAT 2>/dev/null || true','iptables -t nat -F VPNCTL_NAT','iptables -t nat -D PREROUTING -j VPNCTL_NAT 2>/dev/null || true','iptables -t nat -I PREROUTING 1 -j VPNCTL_NAT','iptables -N VPNCTL_FILTER 2>/dev/null || true','iptables -F VPNCTL_FILTER','iptables -D FORWARD -j VPNCTL_FILTER 2>/dev/null || true','iptables -I FORWARD 1 -j VPNCTL_FILTER','iptables -t nat -D POSTROUTING -s 192.168.88.0/24 -m set --match-set VPNCTL_DIRECT dst -o eth0 -j MASQUERADE 2>/dev/null || true','iptables -t nat -I POSTROUTING 1 -s 192.168.88.0/24 -m set --match-set VPNCTL_DIRECT dst -o eth0 -j MASQUERADE']
 def vpn(ip):return [f'iptables -t nat -A VPNCTL_NAT -s {ip} -p udp --dport 53 -j REDIRECT --to-ports 53',f'iptables -t nat -A VPNCTL_NAT -s {ip} -p tcp --dport 53 -j REDIRECT --to-ports 53',f'iptables -t nat -A VPNCTL_NAT -s {ip} -m set --match-set VPNCTL_BLOCK dst -j RETURN',f'iptables -t nat -A VPNCTL_NAT -s {ip} -m set --match-set VPNCTL_DIRECT dst -j RETURN',f'iptables -A VPNCTL_FILTER -s {ip} -m set --match-set VPNCTL_DIRECT dst -j ACCEPT',f'iptables -A VPNCTL_FILTER -s {ip} -m set --match-set VPNCTL_BLOCK dst -j REJECT',f'iptables -t nat -A VPNCTL_NAT -s {ip} -p tcp -j REDIRECT --to-ports 12345',f'iptables -A VPNCTL_FILTER -s {ip} -j REJECT']
 if mode=='selected':
  for ip in ips:l+=vpn(ip+'/32')
 else:
  for ip in ips:l += [f'iptables -t nat -A VPNCTL_NAT -s {ip}/32 -j RETURN',f'iptables -A VPNCTL_FILTER -s {ip}/32 -j RETURN']
  l+=vpn(LAN)
 sh('\n'.join(l))
def mt_rules(mode,ips):
 ips=[x for x in (valid_ip(i) for i in ips) if x];c=['/routing rule remove [find where comment~"VPN-UI"]','/ip firewall filter remove [find where comment~"VPN-UI"]','/routing rule remove [find where comment="TV-VPN"]','/ip firewall filter remove [find where comment~"TV-VPN"]']
 if mode=='selected':
  for ip in ips:c += [f'/routing rule add src-address={ip}/32 action=lookup-only-in-table table=via-happ comment=VPN-UI-route',f'/ip firewall filter add chain=forward src-address={ip} connection-state=established,related action=accept place-before=[find where action=fasttrack-connection] comment=VPN-UI-src',f'/ip firewall filter add chain=forward dst-address={ip} connection-state=established,related action=accept place-before=[find where action=fasttrack-connection] comment=VPN-UI-dst']
 else:
  for ip in ips:c.append(f'/routing rule add src-address={ip}/32 action=lookup table=main comment=VPN-UI-bypass')
  c += [f'/routing rule add src-address={LAN} action=lookup-only-in-table table=via-happ comment=VPN-UI-all',f'/ip firewall filter add chain=forward src-address={LAN} connection-state=established,related action=accept place-before=[find where action=fasttrack-connection] comment=VPN-UI-src-all',f'/ip firewall filter add chain=forward dst-address={LAN} connection-state=established,related action=accept place-before=[find where action=fasttrack-connection] comment=VPN-UI-dst-all']
 mt('; '.join(c))
def apply_all(mode,ips):
 with LOCK:
  apply_domains(cfg().get('domain_rules',''));local_rules(mode,ips);mt_rules(mode,ips)
def leases():
 out=mt('/ip dhcp-server lease print terse');r=[]
 for z in out.splitlines():
  v=lambda k:(re.search(r'(?:^|\s)'+re.escape(k)+r'=([^\s]+)',z).group(1) if re.search(r'(?:^|\s)'+re.escape(k)+r'=([^\s]+)',z) else '')
  ip=v('address')
  if valid_ip(ip):r.append({'ip':ip,'name':v('host-name') or 'Без имени','mac':v('mac-address'),'status':v('status')})
 return sorted({x['ip']:x for x in r}.values(),key=lambda x:tuple(map(int,x['ip'].split('.'))))
def status():
 active=lambda s:subprocess.run(['systemctl','is-active','--quiet',s]).returncode==0
 try:vp=run(['curl','-sS','--max-time','10','--socks5-hostname','127.0.0.1:10808','https://ifconfig.me']).strip()
 except:vp='—'
 return active('happ-headless'),active('redsocks'),vp
def traffic_counts():
 out=run(['journalctl','-u','redsocks','--since','30 minutes ago','--no-pager'],check=False,timeout=15)
 counts={}
 for ip in re.findall(r'\[(192\.168\.88\.\d+):\d+->',out): counts[ip]=counts.get(ip,0)+1
 return counts
def configured_cards(ips,known,counts):
 out=[]
 for ip in ips:
  live=counts.get(ip,0)
  cls='live' if live else 'idle'
  name=html.escape(known.get(ip,{}).get('name','Добавлен вручную'))
  text=f'VPN работает: {live} соединений за 30 мин' if live else 'Правило применено, свежего трафика нет'
  out.append(f'<div class="state {cls}"><b>{ip}</b><small>{name}</small><span>{text}</span></div>')
 return ''.join(out)
def page(msg=''):
 c=cfg();ls=leases();chosen=set(c['ips']);cur=happ_current();lat=c.get('server_latencies',{});ha,red,vip=status();counts=traffic_counts();known={d['ip']:d for d in ls};manual=', '.join(x for x in c['ips'] if x not in known);configured=configured_cards(c['ips'],known,counts)
 dev=''.join(f'<label class="dev"><input type="checkbox" name="ips" value="{x["ip"]}" {"checked" if x["ip"] in chosen else ""}><span><b>{html.escape(x["name"])}</b><small>{x["ip"]} · {x["mac"]}</small><button form="pingdev" name="ip" value="{x["ip"]}">Ping</button></span></label>' for x in ls)
 srv=''.join(f'<button class="server {"chosen" if n==cur else ""}" name="server" value="{html.escape(n)}"><b>{html.escape(n)}</b><small>{lat.get(n,"—")} ms</small></button>' for n in SERVERS)
 return f'''<!doctype html><html lang=ru><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>VPN Control</title><style>*{{box-sizing:border-box}}body{{margin:0;background:#0b1020;color:#eef2ff;font:15px system-ui}}main{{max-width:1050px;margin:auto;padding:25px}}.panel{{background:#151c32;border:1px solid #293352;border-radius:18px;padding:20px;margin:18px 0}}input[type=text],textarea{{width:100%;padding:12px;background:#0d1428;color:white;border:1px solid #384563;border-radius:10px}}textarea{{min-height:140px;font-family:monospace}}button{{padding:9px 14px;border:0;border-radius:10px;background:#7667ff;color:white;font-weight:700;cursor:pointer}}.row,.status{{display:flex;gap:9px;flex-wrap:wrap}}.pill,.mode{{background:#26304b;padding:9px 12px;border-radius:10px}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:10px}}.dev{{display:flex;gap:10px;padding:12px;background:#0f172c;border-radius:12px}}.server{{text-align:left;background:#202943}}.server.chosen{{outline:2px solid #67e8a5}}.state{{padding:12px;border-radius:12px;background:#202943}}.state.live{{border-left:5px solid #67e8a5}}.state.idle{{border-left:5px solid #f5c86b}}.state span{{display:block;margin-top:6px}}small{{display:block;color:#9ca9c8;margin:5px}}.msg,.ok{{color:#67e8a5}}code{{color:#c7c2ff}}</style></head><body><main><h1>VPN Control</h1><div class=status><span class=pill>Happ: {"OK" if ha else "ERROR"}</span><span class=pill>Redsocks: {"OK" if red else "ERROR"}</span><span class=pill>VPN IP: {vip}</span><span class=pill>Сервер: {html.escape(cur)}</span></div><p class=msg>{html.escape(msg)}</p><section class=panel><h2>VPN-серверы</h2><form method=post action=/server><div class=grid>{srv}</div><p><input name=custom_server placeholder="Точное имя другого сервера"><button>Выбрать</button></p></form></section><section class=panel><h2>Применённые IP</h2><div class=grid>{configured}</div><p><small>Зелёный: замечен трафик через VPN за последние 30 минут. Жёлтый: правило установлено, но устройство сейчас не передаёт трафик.</small></p></section><form method=post action=/save><section class=panel><h2>Устройства</h2><div class=row><label class=mode><input type=radio name=mode value=selected {"checked" if c["mode"]=="selected" else ""}> VPN только выбранным</label><label class=mode><input type=radio name=mode value=all_except {"checked" if c["mode"]=="all_except" else ""}> VPN всем, кроме выбранных</label></div><div class=grid>{dev}</div><p><input name=manual_ips value="{html.escape(manual)}" placeholder="Дополнительные IP"></p></section><section class=panel><h2>Доменные правила</h2><p><code>direct:*.ru</code> — напрямую; <code>block:ads.example</code> — блокировать.</p><textarea name=domain_rules>{html.escape(c.get("domain_rules","direct:*.ru"))}</textarea></section><button>Применить конфигурацию</button></form><form id=pingdev method=post action=/ping></form><form method=post action=/subscription><section class=panel><h2>Подписка</h2><input name=url value="{html.escape(subscription_url())}"><p><button>Сменить ссылку</button></p></section></form><form method=post action=/reconnect><button>Переподключить VPN</button></form></main></body></html>'''
class H(BaseHTTPRequestHandler):
 def auth(self):
  c=cfg()
  try:u,p=base64.b64decode(self.headers.get('Authorization','').split(' ',1)[1]).decode().split(':',1)
  except:u=p=''
  return hmac.compare_digest(u,c['panel_user']) and hmac.compare_digest(hashlib.sha256(p.encode()).hexdigest(),c['panel_password_sha256'])
 def guard(self):
  if self.auth():return True
  self.send_response(401);self.send_header('WWW-Authenticate','Basic realm="VPN Control"');self.end_headers();return False
 def show(self,msg='',code=200):
  try:b=page(msg).encode()
  except Exception as e:b=html.escape(str(e)).encode();code=500
  self.send_response(code);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
 def do_GET(self):
  if self.guard():self.show()
 def do_POST(self):
  if not self.guard():return
  q=parse_qs(self.rfile.read(int(self.headers.get('Content-Length','0'))).decode());msg=''
  try:
   if self.path=='/save':
    mode=q.get('mode',['selected'])[0];raw=q.get('ips',[])+re.split(r'[,;\s]+',q.get('manual_ips',[''])[0]);ips=sorted(set(x for x in raw if valid_ip(x)),key=lambda x:tuple(map(int,x.split('.'))));c=cfg();c['mode']=mode;c['ips']=ips;c['domain_rules']=q.get('domain_rules',[''])[0];save(c);apply_all(mode,ips);msg='Конфигурация применена.'
   elif self.path=='/server':
    name=q.get('server',q.get('custom_server',['']))[0].strip();msg=f'Выбран {name}, задержка {select_server(name)} ms.'
   elif self.path=='/ping':msg=f"Ping {q.get('ip',[''])[0]}: {ping_device(q.get('ip',[''])[0])}"
   elif self.path=='/subscription':set_subscription(q.get('url',[''])[0].strip());msg='Ссылка изменена.'
   elif self.path=='/reconnect':run(['systemctl','restart','happ-headless'],timeout=150);msg='VPN переподключён.'
  except Exception as e:msg='Ошибка: '+str(e)
  self.show(msg)
 def log_message(self,f,*a):print(f%a,flush=True)
if __name__=='__main__':ThreadingHTTPServer(('0.0.0.0',8765),H).serve_forever()
