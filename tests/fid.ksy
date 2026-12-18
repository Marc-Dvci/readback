meta:
  id: chemstation_fid
  endian: be
seq:
  - id: magic
    size: 4
instances:
  method:
    pos: 0xa0e
    type: pstr16
  instrument:
    pos: 0xc11
    type: pstr16
  t_start:
    pos: 0x11a
    type: f4
  t_end:
    pos: 0x11e
    type: f4
  scale:
    pos: 0x127c
    type: f8
  samples:
    pos: 0x1800
    type: f8le
    repeat: eos
types:
  pstr16:
    seq:
      - id: len
        type: u1
      - id: text
        type: str
        size: len * 2
        encoding: UTF-16LE
