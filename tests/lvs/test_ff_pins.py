#!/usr/bin/env python3
"""A cut register's pins are compared like any output of the logic.

Every flip-flop is reduced to a plain D register: its enable, synchronous
set/reset and built-in inversions are logic in front of it.  What is left --
its data, clock, asynchronous clear and preset -- are outputs of the miter,
labelled reg/D, reg/C, reg/CLR and reg/PRE.  So two spellings of one register
(FDRE with an enable, or a mux in front of one without) prove equal, and
registers on another clock or edge, or reset with a clock instead of without,
do not.  Also: an output tied off in a JSON netlist is that constant, not a
free net.

Usage: test_ff_pins.py --lvs-equiv <exe>
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

HEAD = 'module top(input c, input c2, input d, input e, input r, output q);\n  wire w;\n'
PLAIN = ".CE(1'b1),.R(1'b0)"


def ff(pins, cell='FDRE', par='', pre=''):
    return f"{HEAD}  {pre}\n  {cell} #(.INIT(1'b0){par}) x (.Q(q),{pins});\nendmodule\n"


def lut1_inv(net):
    return f"LUT1 #(.INIT(2'b01)) m (.I0({net}),.O(w));"


MUX = "LUT3 #(.INIT(8'hca)) m (.I0(q),.I1(d),.I2(e),.O(w));"
MUX_R = "LUT4 #(.INIT(16'h00ca)) m (.I0(q),.I1(d),.I2(e),.I3(r),.O(w));"
BASE = ff('.C(c),.D(d),' + PLAIN)

# name, gold, gate, the label that must differ (None: they are equal)
CASES = [
    ('an enable is a mux on the data', ff(".C(c),.D(d),.CE(e),.R(1'b0)"), ff('.C(c),.D(w),' + PLAIN, pre=MUX), None),
    ('so is a synchronous reset', ff('.C(c),.D(d),.CE(e),.R(r)'), ff('.C(c),.D(w),' + PLAIN, pre=MUX_R), None),
    ('an enable left out', ff(".C(c),.D(d),.CE(e),.R(1'b0)"), BASE, 'q/D'),
    ('a falling edge is an inverted clock', ff('.C(c),.D(d),' + PLAIN, 'FDRE_1'),
     ff('.C(w),.D(d),' + PLAIN, pre=lut1_inv('c')), None),
    ('by type or by parameter', ff('.C(c),.D(d),' + PLAIN, 'FDRE_1'),
     ff('.C(c),.D(d),' + PLAIN, par=",.IS_C_INVERTED(1'b1)"), None),
    ('the other edge', BASE, ff('.C(c),.D(d),' + PLAIN, 'FDRE_1'), 'q/C'),
    ('the other edge, inverted in a LUT', BASE, ff('.C(w),.D(d),' + PLAIN, pre=lut1_inv('c')), 'q/C'),
    ('another clock', BASE, ff('.C(c2),.D(d),' + PLAIN), 'q/C'),
    ('IS_D_INVERTED is an inverter', ff('.C(c),.D(d),' + PLAIN, par=",.IS_D_INVERTED(1'b1)"),
     ff('.C(c),.D(w),' + PLAIN, pre=lut1_inv('d')), None),
    ('... which counts', ff('.C(c),.D(d),' + PLAIN, par=",.IS_D_INVERTED(1'b1)"), BASE, 'q/D'),
    ('IS_CLR_INVERTED too', ff(".C(c),.D(d),.CE(1'b1),.CLR(r)", 'FDCE', ",.IS_CLR_INVERTED(1'b1)"),
     ff(".C(c),.D(d),.CE(1'b1),.CLR(w)", 'FDCE', pre=lut1_inv('r')), None),
    ('reset without a clock, and with', ff(".C(c),.D(d),.CE(1'b1),.CLR(r)", 'FDCE'),
     ff(".C(c),.D(d),.CE(1'b1),.R(r)"), 'q/CLR'),
    ('preset for clear', ff(".C(c),.D(d),.CE(1'b1),.CLR(r)", 'FDCE'),
     ff(".C(c),.D(d),.CE(1'b1),.PRE(r)", 'FDPE'), 'q/PRE'),
]


def tied(value):
    """A JSON netlist: one register, and an output tied to value."""
    return json.dumps({'modules': {'top': {
        'attributes': {'top': '1'},
        'ports': {'c': {'direction': 'input', 'bits': [2]}, 'd': {'direction': 'input', 'bits': [3]},
                  'q': {'direction': 'output', 'bits': [4]}, 'o': {'direction': 'output', 'bits': [value]}},
        'cells': {'x': {'type': 'FDRE', 'parameters': {'INIT': '0'}, 'attributes': {},
                        'connections': {'C': [2], 'D': [3], 'CE': ['1'], 'R': ['0'], 'Q': [4]}}},
        'netnames': {n: {'bits': [b], 'attributes': {}} for n, b in (('c', 2), ('d', 3), ('q', 4), ('o', value))}}}})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--lvs-equiv', required=True)
    exe = os.path.abspath(ap.parse_args().lvs_equiv)
    cases = [(*c, '.v') for c in CASES]
    cases += [('outputs tied alike', tied('0'), tied('0'), None, '.json'),
              ('outputs tied to 0 and 1', tied('0'), tied('1'), 'o', '.json')]
    bad = 0
    with tempfile.TemporaryDirectory() as tmp:
        for name, gold, gate, differs, ext in cases:
            paths = []
            for side, text in (('gold', gold), ('gate', gate)):
                paths.append(os.path.join(tmp, side + ext))
                with open(paths[-1], 'w') as fh:
                    fh.write(text)
            p = subprocess.run([exe, '--gold', paths[0], '--gate', paths[1], '--top', 'top'],
                               capture_output=True, text=True)
            if 'solver not found' in p.stderr:
                print('SKIP: no solver')
                return 77
            found = [ln.split()[1] for ln in p.stdout.splitlines() if ln.startswith('  DIFFER')]
            ok = p.returncode == 0 and ' 0 differ' in p.stdout if differs is None \
                else p.returncode == 1 and differs in found
            print(f"{'ok  ' if ok else 'FAIL'} {name}: {'equal' if differs is None else differs + ' differs'}")
            if not ok:
                bad += 1
                print(p.stdout + p.stderr)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
