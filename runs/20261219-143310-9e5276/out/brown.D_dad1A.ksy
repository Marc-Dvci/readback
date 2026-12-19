meta:
  id: chemstation_ch
  endian: be
seq:
  - id: magic
    contents: [0x02, 0x33, 0x30, 0x00, 0x0c]
  - id: file_type
    type: str
    size: 12
    encoding: ISO-8859-1
  - id: header_rest
    size: 0x3e8
instances:
  test_name:
    pos: 0x95
    type: str
    size: 0x1e
    encoding: ISO-8859-1
  date:
    pos: 0xb3
    type: str
    size: 0x1e
    encoding: ISO-8859-1
  method:
    pos: 0xe5
    type: str
    size: 0x1e
    encoding: ISO-8859-1
  instrument:
    pos: 0x143
    type: str
    size: 0x1e
    encoding: ISO-8859-1
  software:
    pos: 0x164
    type: str
    size: 0x1e
    encoding: ISO-8859-1
  rev:
    pos: 0x196
    type: str
    size: 0x1e
    encoding: ISO-8859-1
  signal_desc:
    pos: 0x255
    type: str
    size: 0x1e
    encoding: ISO-8859-1
  wavelength:
    pos: 0x60f
    type: u2
  axis_start_raw:
    pos: 0x11a
    type: s4
  axis_end_raw:
    pos: 0x11e
    type: s4
  y_scale_num:
    pos: 0x214
    type: u2
  signal:
    pos: 0x400
    type: signal_data
types:
  signal_data:
    seq:
      - id: segments
        type: segment
        repeat: eos
  segment:
    seq:
      - id: marker
        type: u1
      - id: count
        type: u1
      - id: steps
        type: step
        repeat: expr
        repeat-expr: count
  step:
    seq:
      - id: raw
        type: s2
      - id: absolute
        type: s4
        if: raw == -32768
