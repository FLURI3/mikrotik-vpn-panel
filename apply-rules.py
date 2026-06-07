#!/usr/bin/env python3
import importlib.util,json
s=importlib.util.spec_from_file_location('panel','/opt/vpn-panel/app.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
c=json.load(open('/opt/vpn-panel/config.json'));m.apply_domains(c.get('domain_rules',''));m.local_rules(c['mode'],c['ips'])
