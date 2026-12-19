#!/usr/bin/env python3
"""A port tied to a constant is that constant, not an unconnected port.

A net nothing drives is a free variable, named alike on both sides when it is
a port, so a driver the reader drops makes any two drivers prove equal.  Each
case drives the output `o` some way on each side -- constants, buses, part
selects, concatenations, buses that do not start at bit 0, from Verilog and
from JSON -- and says whether the two are equal.

Usage: test_const_ports.py --lvs-equiv <exe>
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile


def netlist_json(bits,**kw):
    n = {'c':[2],'d':[3],'q':[4]}
    if bits is not None:
        n['o'] = bits
    return json.dumps({'modules':{'top':{'attributes':{'top':'1'},'ports':{'c':{'direction':'input','bits':[2]},'d':{'direction':'input','bits':[3]},'q':{'direction':'output','bits':[4]},'o':dict({'direction':'output','bits':bits},**kw)},
     'cells':{'x':{'type':'FDRE','parameters':{'INIT':'0'},'attributes':{},'connections':{'C':[2],'D':[3],'CE':['1'],'R':['0'],'Q':[4]}}},
     'netnames':{k:dict({'bits':b,'attributes':{}},**(kw if k=='o' else {})) for k,b in n.items()}}}})
def verilog(decl,body): return f"module top(input c,input d,output q,output {decl} o);\n FDRE #(.INIT(1'b0)) x(.Q(q),.C(c),.D(d),.CE(1'b1),.R(1'b0));\n {body}\nendmodule\n"


# name, gold, gate, equal
CASES = [
    ('json bus 01/01',netlist_json(['1','0']),netlist_json(['1','0']),1),
    ('json bus 01/11',netlist_json(['1','0']),netlist_json(['1','1']),0),
    ('json mix d,0/d,1',netlist_json([3,'0']),netlist_json([3,'1']),0),
    ('json offset',netlist_json(['1','0'],offset=4),netlist_json(['0','0'],offset=4),0),
    ('json offset eq',netlist_json(['1','0'],offset=4),netlist_json(['1','0'],offset=4),1),
    ('json 1bit offset',netlist_json(['1'],offset=4),netlist_json(['0'],offset=4),0),
    ('json upto',netlist_json(['1','0'],upto=1),netlist_json(['0','1'],upto=1),0),
    ('v [5:4]',verilog('[5:4]',"assign o=2'b01;"),verilog('[5:4]',"assign o=2'b00;"),0),
    ('v [5:4] logic',verilog('[5:4]',"assign o={d,d};"),verilog('[5:4]',"assign o={d,c};"),0),
    ('v [5:4]=json',verilog('[5:4]',"assign o=2'b01;"),netlist_json(['1','0'],offset=4),1),
    ('v [4:4]=json',verilog('[4:4]',"assign o=1'b1;"),netlist_json(['1'],offset=4),1),
    ('v [0:1]',verilog('[0:1]',"assign o=2'b01;"),verilog('[0:1]',"assign o[0]=1'b0; assign o[1]=1'b1;"),1),
    ('v 80 bits',verilog('[79:0]',"assign o=80'h8000_0000_0000_0000_0000;"),verilog('[79:0]',"assign o=80'h0;"),0),
    ('v zero-extend',verilog('[3:0]',"assign o=2'b11;"),verilog('[3:0]',"assign o=4'b0011;"),1),
    ('v bus alias',verilog('[1:0]',"wire [1:0] w; assign w={c,d}; assign o=w;"),verilog('[1:0]',"assign o={d,c};"),0),
    ('v bus alias eq',verilog('[1:0]',"wire [1:0] w; assign w={c,d}; assign o=w;"),verilog('[1:0]',"assign o={c,d};"),1),
    ('json 0/undriven',netlist_json(['0']),netlist_json([9]),0),
    ('json 1/undriven',netlist_json(['1']),netlist_json([9]),0),
    ('json 0/x',netlist_json(['0']),netlist_json(['x']),0),
    ('json 0/z',netlist_json(['0']),netlist_json(['z']),0),
    ('json 0/logic d',netlist_json(['0']),netlist_json([3]),0),
    ('v bit 0/0',verilog('',"assign o=1'b0;"),verilog('',"assign o=1'b0;"),1),
    ('v bit 0/1',verilog('',"assign o=1'b0;"),verilog('',"assign o=1'b1;"),0),
    ('v bit 0/undriven',verilog('',"assign o=1'b0;"),verilog('',""),0),
    ('v bus 01/01',verilog('[1:0]',"assign o=2'b01;"),verilog('[1:0]',"assign o=2'b01;"),1),
    ('v bus 01/11',verilog('[1:0]',"assign o=2'b01;"),verilog('[1:0]',"assign o=2'b11;"),0),
    ('v bus 01/00',verilog('[1:0]',"assign o=2'b01;"),verilog('[1:0]',"assign o=2'b00;"),0),
    ('v bus hex',verilog('[3:0]',"assign o=4'h8;"),verilog('[3:0]',"assign o=4'h0;"),0),
    ('v range/range',verilog('[3:0]',"assign o[3:2]=2'b10; assign o[1:0]=2'b00;"),verilog('[3:0]',"assign o[3:2]=2'b00; assign o[1:0]=2'b00;"),0),
    ('v concat',verilog('[1:0]',"assign o={d,1'b0};"),verilog('[1:0]',"assign o={d,1'b1};"),0),
    ('v bits=bus',verilog('[1:0]',"assign o[1]=1'b1; assign o[0]=1'b0;"),verilog('[1:0]',"assign o=2'b10;"),1),
    ('v/json bus',verilog('[1:0]',"assign o=2'b10;"),netlist_json(['0','1']),1),
    ('v/json bus ne',verilog('[1:0]',"assign o=2'b10;"),netlist_json(['0','0']),0)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--lvs-equiv', required=True)
    exe = os.path.abspath(ap.parse_args().lvs_equiv)
    bad = 0
    with tempfile.TemporaryDirectory() as tmp:
        for name, gold, gate, equal in CASES:
            paths = []
            for side, text in (('gold', gold), ('gate', gate)):
                paths.append(os.path.join(tmp, side + ('.json' if text[0] == '{' else '.v')))
                with open(paths[-1], 'w') as fh:
                    fh.write(text)
            p = subprocess.run([exe, '--gold', paths[0], '--gate', paths[1], '--top', 'top'],
                               capture_output=True, text=True)
            if 'solver not found' in p.stderr:
                print('SKIP: no solver')
                return 77
            ok = p.returncode == 0 if equal else p.returncode == 1 and '  DIFFER  o' in p.stdout
            print(f"{'ok  ' if ok else 'FAIL'} {name}: {'equal' if equal else 'different'}")
            if not ok:
                bad += 1
                print(p.stdout + p.stderr)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
