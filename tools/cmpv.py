"""Structural comparison of two Wokwi-style Verilog netlists (net names ignored)."""
import re, sys, collections
def parse(path):
    t = open(path).read()
    par = {}
    def f(x):
        while par.get(x, x) != x: x = par[x]
        return x
    def u(a, b): par.setdefault(a, a); par.setdefault(b, b); par[f(a)] = f(b)
    ends = []
    for typ, name, body in re.findall(r'^\s*(\w+_cell)\s+(\w+)\s*\((.*?)\);', t, re.M | re.S):
        for pin, net in re.findall(r'\.(\w+)\s*\(\s*([^()]*?)\s*\)', body):
            ends.append((f'{name}:{pin}', net.replace(' ', ''), typ))
    for a, b in re.findall(r'^\s*(?:assign|wire)\s+(\S+?)\s*=\s*(\S+?)\s*;', t, re.M):
        u(a.replace(' ', ''), b.replace(' ', ''))
    nets = collections.defaultdict(set); types = {}
    for ep, net, typ in ends:
        types[ep.split(':')[0]] = typ
        if not net: continue
        par.setdefault(net, net); nets[f(net)].add(ep)
    # tag nets that touch a port or constant
    for k in list(par):
        if re.match(r"(ui_in|uo_out|uio_out|uio_oe|1'b[01]|clk|rst_n|ena)", k) or (k.startswith('uio_in') and len(nets[f(k)]) > 0):
            nets[f(k)].add('PORT:' + k)
    return {frozenset(v) for v in nets.values() if len(v) > 1 or any(e.startswith('PORT') for e in v)}, types
a, ta = parse(sys.argv[1]); b, tb = parse(sys.argv[2])
print('instances', len(ta), len(tb), 'type mismatches', sum(ta.get(k) != tb.get(k) for k in set(ta) | set(tb)))
print('nets', len(a), len(b), 'only in first', len(a - b), 'only in second', len(b - a))
for s in list(a - b)[:5]: print(' A-only', sorted(s)[:6])
for s in list(b - a)[:5]: print(' B-only', sorted(s)[:6])
print('STRUCTURE_MATCH' if a == b and ta == tb else 'STRUCTURE_DIFFERS')
