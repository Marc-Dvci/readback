meta:
  id: chemstation_ch
  endian: le
seq:
  - id: version
    type: u1
  - id: version_text
    type: str
    size: 3
    encoding: ISO-8859-1
instances:
  time_start_raw:
    pos: 0x11a
    type: f4be
  time_end_raw:
    pos: 0x11e
    type: f4be
  method:
    pos: 0xa0f
    type: str
    size: 37
    encoding: UTF-16LE
  instrument:
    pos: 0xc12
    type: str
    size: 34
    encoding: UTF-16LE
  date:
    pos: 0x958
    type: str
    size: 38
    encoding: UTF-16LE
  signal_name:
    pos: 0x1076
    type: str
    size: 24
    encoding: UTF-16LE
  signal_scale:
    pos: 0x127c
    type: f8be
  samples:
    pos: 0x1800
    type: f8le
    repeat: expr
    repeat-expr: (_io.size - 0x1800) / 8
